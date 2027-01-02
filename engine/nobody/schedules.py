"""What is done by itself, while `nobody serve` runs: jobs, captures, clearing up, and trying things again. And the queue, for jobs
that wait for one another. Each is the same command that a person would give."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from . import people, report
from .desk import Desk, parser
from .errors import Refused
from .store import Records

WHAT = {
    "make": "a job, whose copy takes the place of the one before",
    "capture": "keep the machine as it is, sealed",
    "regress": "compare the last job of each source with the one before",
    "fixes": "try every accepted fix in the newest copy",
    "expire": "remove what is over",
    "recover": "clear up after what was interrupted",
    "look": "ask every environment how it is",
    "renew": "a job for each copy whose time ends within a day",
    "comply": "check the policies against the organisation's rules",
}
NEEDS = {"make": "policy", "capture": "source"}
SPAN = re.compile(r"([1-9]\d{0,3})([mhd])")
AFTER = re.compile(r"after:([A-Za-z0-9][A-Za-z0-9._-]{0,39})")
NEVER = 1 << 40
CLOCK = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
KEPT = 50
WAITS = (60, 300, 900)
"""Seconds before each new try."""


def records(home: Path) -> Records:
    return Records(home / "schedules", "schedule")


def queue(home: Path) -> Records:
    return Records(home / "queue", "waiting job")


def after(when: str, last: float) -> float:
    """The first time after LAST: `6h` is so long after it, `03:30` is the next such time of the day on this machine, and
    `after:NAME` is when that schedule has ended well, which its end brings about."""
    if AFTER.fullmatch(when):
        return NEVER
    if span := SPAN.fullmatch(when):
        return last + int(span[1]) * {"m": 60, "h": 3600, "d": 86400}[span[2]]
    clock = CLOCK.fullmatch(when)
    if not clock:
        raise Refused("a time is a span such as 30m, 6h or 1d, a time of the day such as 03:30, or after:NAME of another schedule")
    here = datetime.fromtimestamp(last)
    at = here.replace(hour=int(clock[1]), minute=int(clock[2]), second=0, microsecond=0).timestamp()
    return at if at > last else at + 86400


def add(home: Path, name: str, what: str, when: str, *, policy: str | None = None, source: str | None = None, retries: int = 0, priority: int = 5) -> dict:
    if what not in WHAT:
        raise Refused("what is done is one of " + ", ".join(WHAT))
    if (need := NEEDS.get(what)) and not {"policy": policy, "source": source}[need]:
        raise Refused(f"{what} needs a {need}")
    if not 0 <= retries <= len(WAITS) or not 1 <= priority <= 9:
        raise Refused(f"retries are 0 to {len(WAITS)}, and a priority is 1, the first, to 9")
    now = time.time()
    first = after(when, now)
    return records(home).add({"name": name, "what": what, "when": when, "policy": policy, "source": source, "retries": retries, "priority": priority, "paused": False, "by": people.me(), "next": int(first), "tries": 0, "runs": []})


def lines(one: dict, home: Path, jobs: Path) -> list[list[str]]:
    """The commands of a schedule."""
    what = one["what"]
    if what == "make":
        return [["make", f"--policy={one['policy']}", "--replace"]]
    if what == "capture":
        return [["capture", "new", f"{one['name'][:28]}-{int(time.time())}", one["source"]]]
    if what == "fixes":
        return [["fix", "again"]]
    if what == "look":
        from . import environments

        return [["env", "look", e["name"]] for e in environments.records(home).all()]
    if what == "renew":
        from . import library

        newest: dict[tuple, library.Copy] = {(c.source, c.bug): c for c in library.copies(jobs) if not c.revoked}
        out = []
        for copy in newest.values():
            told = json.loads((jobs / f"{copy.job}.json").read_text(encoding="utf-8"))
            if copy.expires_at < time.time() + 86400 and told.get("policy_file"):
                bug = [f"--bug={told['bug_file']}"] if told.get("bug_file") else []
                name = [f"--name={copy.name}"] if copy.name else []
                out.append(["make", copy.source, f"--policy={told['policy_file']}", "--replace", *bug, *name])
        return out
    return [["policy", "comply"]] if what == "comply" else [[what]]


def put(home: Path, name: str, line: list[str], person: str, *, priority: int = 5, schedule: str | None = None) -> dict:
    """Into the queue. NAME is the job's id for a make."""
    from .resources import limits

    there = queue(home).all()
    if len(there) >= limits(home).values["waiting"]:
        raise Refused(f"{len(there)} jobs wait already, and no more may")
    return queue(home).add({"name": name, "line": line, "person": person, "priority": priority, "at": time.time(), "schedule": schedule})


def first(waiting: list[dict]) -> dict | None:
    return min(waiting, key=lambda w: (w["priority"], w["at"]), default=None)


class Runner:
    """One program at a time, started as the service starts them. It works from files, so it goes on after a restart."""

    def __init__(self, home: Path, jobs: Path, start: Callable[[dict, Path], subprocess.Popen], busy: Callable[[], str | None]) -> None:
        self.home, self.jobs, self.start, self.busy = home, jobs, start, busy
        self.now: tuple[subprocess.Popen, dict] | None = None
        self.lock = threading.Lock()

    def due(self, now: float) -> None:
        """Puts what is due into the queue, once each time: what was missed while the service was down is done once."""
        for one in records(self.home).all():
            if one["paused"] or one["next"] > now or any(w["schedule"] == one["name"] for w in queue(self.home).all()) or (self.now and self.now[1]["schedule"] == one["name"]):
                continue
            every = lines(one, self.home, self.jobs)
            try:
                for number, line in enumerate(every):
                    put(self.home, f"{one['name'][:28]}.{int(now) % 10_000_000}.{number}"[:40], line, one["by"], priority=one["priority"], schedule=one["name"])
            except Refused as why:
                self.wrote(one["name"], now, None, str(why))
            # Counted from now, so that a long job does not bring a row of late ones.
            records(self.home).change(one["name"], lambda r: r.update(next=int(after(r["when"], now))))

    def wrote(self, name: str, began: float, code: int | None, words: str) -> None:
        def how(r: dict) -> None:
            r["runs"] = [*r["runs"], {"at": int(began), "seconds": round(time.time() - began, 1), "code": code, "said": words[:300]}][-KEPT:]
            again = code != 0 and r["tries"] < r["retries"]
            r["tries"] = r["tries"] + 1 if again else 0
            if again:
                r["next"] = min(r["next"], int(time.time()) + WAITS[r["tries"] - 1])

        try:
            records(self.home).change(name, how)
        except Refused:
            return  # Removed while it ran.
        for one in records(self.home).all() if code == 0 else []:
            if one["when"] == f"after:{name}" and not one["paused"]:
                records(self.home).change(one["name"], lambda r: r.update(next=int(time.time())))

    def log(self, one: dict) -> Path:
        """A job's is where the service looks for it."""
        return (self.jobs if one["name"].startswith("job-") else self.home / "queue") / f"{one['name']}.log"

    def ended(self) -> None:
        if not self.now or self.now[0].poll() is None:
            return
        (done, one), self.now = self.now, None
        said = self.log(one).read_text(encoding="utf-8", errors="replace").strip().splitlines()
        if one["schedule"]:
            words = ""
            try:
                told = json.loads("\n".join(said[next(n for n, line in enumerate(said) if line.startswith("{")) :]))
                words = str(told.get("why") or told.get("result") or "done")
            except (ValueError, StopIteration, AttributeError):
                words = said[-1] if said else ""
            self.wrote(one["schedule"], one["began"], done.returncode, words)
        people.Audit(self.home / "audit.log").write(one["person"], f"queue {one['line'][0]}", one["name"] if one["name"].startswith("job-") else one["schedule"] or "", "done" if done.returncode == 0 else f"ended with {done.returncode}")
        if self.log(one).parent != self.jobs:
            self.log(one).unlink(missing_ok=True)

    def step(self) -> None:
        with self.lock:
            self.ended()
            self.due(time.time())
            if self.now or self.busy():
                return
            one = first(queue(self.home).all())
            if not one:
                return
            queue(self.home).remove(one["name"])
            one["began"] = time.time()
            self.now = self.start(one, self.log(one)), one

    def running(self) -> str | None:
        return self.now[1]["name"] if self.now and self.now[0].poll() is None else None

    def watch(self) -> None:
        def go() -> None:
            while True:
                try:
                    self.step()
                except Exception as why:  # noqa: BLE001  One bad record must not stop the clock.
                    print(f"schedules: {type(why).__name__}: {why}", file=sys.stderr, flush=True)
                time.sleep(2)

        threading.Thread(target=go, daemon=True).start()


def commands(do: argparse._SubParsersAction) -> None:
    then = parser(do, "schedule", "what is done by itself while nobody serve runs")
    then.add_parser("list")
    one = then.add_parser("add", help="; ".join(f"{k}: {v}" for k, v in WHAT.items()))
    one.add_argument("name")
    one.add_argument("what", choices=list(WHAT))
    one.add_argument("when", help="every 30m, 6h or 1d, each day at a time such as 03:30, or after:NAME")
    one.add_argument("--policy", type=Path)
    one.add_argument("--source")
    one.add_argument("--retries", type=int, default=0)
    one.add_argument("--priority", type=int, default=5, help="1 is before 9")
    for what, words in (("pause", None), ("resume", None), ("now", "do it at the next moment"), ("show", "with how it went each time"), ("remove", None)):
        then.add_parser(what, help=words).add_argument("name")


def run(given: argparse.Namespace, desk: Desk) -> int:
    what, kept = given.then, records(desk.home)
    if what == "list":
        there = kept.all()
        words = [f"{s['name']:20} {s['what']:8} {s['when']:6} " + ("paused" if s["paused"] else "" if s["next"] == NEVER else f"next {report.when(s['next'])}") + (f", last: {s['runs'][-1]['said'][:60]}" if s["runs"] else "") for s in there]
        desk.answer({"schedules": there}, "\n".join(words) or "no schedules")
        return 0
    if what == "add":
        if given.policy and not given.policy.exists():
            raise Refused("there is no such policy")
        one = add(desk.home, given.name, given.what, given.when, policy=str(given.policy.resolve()) if given.policy else None, source=given.source, retries=given.retries, priority=given.priority)
    elif what == "show":
        one = kept.get(given.name)
        desk.answer(one, json.dumps(one, indent=2))
        return 0
    elif what == "remove":
        kept.remove(given.name)
        one = {"removed": given.name, "name": given.name}
    else:
        now = time.time()
        one = kept.change(given.name, lambda r: r.update({"pause": {"paused": True}, "resume": {"paused": False, "next": int(after(r["when"], now))}, "now": {"next": int(now)}}[what]))
    desk.note(f"{what} schedule", given.name)
    desk.answer(one, f"{what}: {given.name}")
    return 0
