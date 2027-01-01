"""Proposed fixes, from people or coding agents. Each is a script that changes the app inside a machine. It is tried in a fresh
fork of a verified copy that still has the bug, never where it was written, and beside every other fix for the same copy.
Nothing here reaches production: an accepted fix is a file to take away, and another person than its author accepts it."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import virtax

from . import people, recover, state
from .cluster import Cluster, Guest
from .desk import Desk, parser
from .errors import Refused
from .store import Records
from .workspaces import check, copy_file, open_copy, policy_of, start

MOST = 1 << 20


def records(home: Path) -> Records:
    return Records(home / "fixes", "fix")


def shown(home: Path, person: str | None = None) -> list[dict]:
    """Without the scripts. PERSON narrows it to their own."""
    return [{k: v for k, v in one.items() if k != "script"} for one in records(home).all() if person in (None, one["by"])]


def add(desk: Desk, name: str, copy: str, script: str, *, workspace: str | None = None, incident: str | None = None) -> dict:
    if not script.strip() or len(script.encode()) > MOST:
        raise Refused("a fix is a script of 1 byte to 1 MiB")
    one = {"name": name, "copy": copy_file(desk, copy).stem, "by": people.me(), "at": int(time.time()), "state": "new", "workspace": workspace, "incident": incident}
    return records(desk.home).add(one | {"digest": hashlib.sha256(script.encode()).hexdigest(), "tries": [], "script": script})


def judged(before: dict, after: dict, code: int) -> str:
    if code:
        return "did not run"
    if after["health"] == "failed":
        return "broke the app"
    return {"absent": "works", "present": "the bug is still there"}.get(after["bug"], "the bug's check failed")


def try_all(desk: Desk, client: virtax.Client, names: list[str], policy: Path | None = None, copy: str | None = None) -> dict:
    """All of them against one copy, each from the same moment. COPY is another one than they were written for."""
    given = [records(desk.home).get(name) for name in names]
    file = copy_file(desk, copy or given[0]["copy"])
    if not copy and any(one["copy"] != given[0]["copy"] for one in given):
        raise Refused("fixes are only compared on one copy: name it with --copy")
    asked, folder = policy_of(desk, {"copy": file.stem}, policy)
    guest, job = open_copy(desk, client, file)
    cleaner = (desk.programs / "nobody-clean").read_bytes()
    cluster = Cluster(client)
    try:
        # Taken before the bug is tried, so that each fix meets the copy as it was released.
        base = cluster.capture(guest.machine, f"{job}-base")
        plain = check(client, guest.machine, asked, folder)
        if plain["bug"] != "present":
            raise Refused("the copy does not show the bug, so no fix can be tried in it")
        told = []
        for number, one in enumerate(given):
            machine = start(client, base.id, job, f"fix{number}")
            fork = Guest(client, machine)
            fork.put("/run/nobody-clean", cleaner)
            was = state.take(fork, asked)
            began = time.monotonic()
            done = fork.run(["bash", "-s"], one["script"].encode(), seconds=300)
            took = round(time.monotonic() - began, 2)
            after = check(client, machine, asked, folder) if done.code == 0 else {"health": "not tried", "bug": "not tried"}
            changed = state.briefly(state.changes(was, state.take(fork, asked), asked.may_change)) if done.code == 0 else []
            cluster.remove(machine)
            result = {"at": int(time.time()), "copy": file.stem, "digest": one["digest"], "result": judged(plain, after, done.code), "code": done.code, "seconds": took, "changes": changed}
            result |= after | {"said": done.errors[-2000:].decode(errors="replace") if done.code else ""}

            def write(record: dict, result: dict = result) -> None:
                record["tries"].append(result)
                if record["state"] in ("new", "works", "fails"):
                    record["state"] = "works" if result["result"] == "works" else "fails"

            records(desk.home).change(one["name"], write)
            told.append({"name": one["name"], "by": one["by"]} | result)
    finally:
        left = recover.remove(cluster, job)
        if left:
            print("left behind: " + ", ".join(left), file=sys.stderr)
    return {"copy": file.stem, "without": plain, "fixes": told}


def words(told: dict) -> str:
    lines = [f"without a fix: the bug is {told['without']['bug']}; {told['without']['health']}"]
    for one in told["fixes"]:
        lost = [c["what"] for c in one["changes"] if c["how"] == "lost"]
        lines.append(f"{one['name']:20} {one['result']:24} {one['seconds']:6.1f} s  {len(one['changes'])} changes" + (f"; gone: {', '.join(lost[:5])}" if lost else ""))
    return "\n".join(lines)


def decide(desk: Desk, name: str, yes: bool, why: str) -> dict:
    def how(one: dict) -> None:
        last = one["tries"][-1] if one["tries"] else None
        if yes and (not last or last["result"] != "works" or last["digest"] != one["digest"]):
            raise Refused("only a fix that was tried and works can be accepted")
        if yes and one["by"] == people.me():
            raise Refused(f"another person has to accept this: {one['by']} wrote it")
        one |= {"state": "accepted" if yes else "rejected", "decided": {"by": people.me(), "at": int(time.time()), "why": why}}

    return records(desk.home).change(name, how)


def commands(do: argparse._SubParsersAction) -> None:
    then = parser(do, "fix", "scripts that repair the app, tried against the bug in fresh sealed machines")
    then.add_parser("list")
    one = then.add_parser("add", help="from standard input, unless --file is given")
    one.add_argument("name")
    one.add_argument("--copy", required=True, help="a job, a source or a copy's name")
    one.add_argument("--file", type=Path)
    one.add_argument("--workspace")
    one.add_argument("--incident")
    one = then.add_parser("try", help="each in a machine of its own, from the same moment")
    one.add_argument("names", nargs="+")
    one.add_argument("--policy", type=Path)
    one.add_argument("--copy", help="another copy than they were written for")
    one = then.add_parser("again", help="try every accepted fix in the newest copy of its source; fails when one does not work any more")
    one.add_argument("--policy", type=Path)
    for what in ("accept", "reject"):
        one = then.add_parser(what, help="by another person than who wrote it" if what == "accept" else None)
        one.add_argument("name")
        one.add_argument("--why", default="")
    for what in ("show", "remove"):
        then.add_parser(what).add_argument("name")


def run(given: argparse.Namespace, desk: Desk) -> int:
    what, kept = given.then, records(desk.home)
    if what == "list":
        there = shown(desk.home, people.me() if people.role() == "agent" else None)
        desk.answer({"fixes": there}, "\n".join(f"{f['name']:20} {f['state']:9} by {f['by']:16} for {f['copy']}" for f in there) or "no fixes")
        return 0
    if what == "add":
        one = add(desk, given.name, given.copy, given.file.read_text(encoding="utf-8") if given.file else sys.stdin.read(), workspace=given.workspace, incident=given.incident)
        if given.incident:
            from . import incidents

            incidents.records(desk.home).change(given.incident, lambda r: r["fixes"].append(given.name))
        desk.answer({k: v for k, v in one.items() if k != "script"}, f"added: {given.name}")
        return 0
    if what == "try":
        if people.role() == "agent" and any(kept.get(name)["by"] != people.me() for name in given.names):
            raise Refused("an agent tries its own fixes only")
        with desk.virtax() as client:
            told = try_all(desk, client, given.names, given.policy, given.copy)
        desk.answer(told, words(told))
        return 0 if all(f["result"] == "works" for f in told["fixes"]) else 1
    if what == "again":
        by_source: dict[str, list[str]] = {}
        for one in kept.all():
            if one["state"] == "accepted":
                source = json.loads((desk.jobs / f"{one['copy']}.json").read_text(encoding="utf-8"))["source"]
                by_source.setdefault(source, []).append(one["name"])
        told = []
        for source, names in by_source.items():
            with desk.virtax() as client:
                told.append({"source": source} | try_all(desk, client, names, given.policy, source))
        desk.answer({"tried": told}, "\n".join(f"{t['source']}, {t['copy']}\n{words(t)}" for t in told) or "no fix was accepted yet")
        return 0 if all(f["result"] == "works" for t in told for f in t["fixes"]) else 1
    if what in ("accept", "reject"):
        one = decide(desk, given.name, what == "accept", given.why)
        desk.note(f"{what} fix", given.name)
        desk.answer({k: v for k, v in one.items() if k != "script"}, f"{one['state']}: {given.name}")
        return 0
    one = kept.get(given.name)
    if people.role() == "agent" and one["by"] != people.me():
        raise Refused(f"there is no fix called {given.name}")
    if what == "remove":
        kept.remove(given.name)
        desk.note("remove fix", given.name)
        desk.answer({"removed": given.name, "name": given.name}, f"removed: {given.name}")
        return 0
    desk.answer(one, one["script"])
    return 0
