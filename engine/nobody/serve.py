"""The HTTP API and the web page. Neither can do anything the command cannot: each action starts the same `nobody` command,
and all that is shown is read from the journals and signed files that it writes.

It listens on this computer only. Policies are files in one folder: nobody can send a policy or a script, as a policy's
scripts run in copies. Two tokens, made at the first start: one for everything, and one that can only read. Each person can have
one of their own, with a role (people.py). What is asked for beside reading goes into the audit log, also when it is refused.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from dataclasses import dataclass, field
from pathlib import Path


from . import captures, challenge, compare, copies, environments, evidence, fixes, hooks, incidents, library, pdf, people, policies, policy, recover, release, report, schedules, sso, workspaces
from .desk import Desk
from .errors import Refused

NAME = people.NAME
JOB = re.compile(r"job-[0-9a-f]{10}")
KINDS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".json": "application/json"}
SHOWN = ("job", "person", "approval", "what", "source", "group", "began", "result", "why", "released", "removed", "cleared", "stages")


class Problem(Exception):
    def __init__(self, status: int, why: str) -> None:
        super().__init__(why)
        self.status = status


def token(path: Path) -> str:
    """Kept in a file only its owner reads, and never written in a log."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            file.write(secrets.token_urlsafe(32))
    return path.read_text().strip()


class Service:
    def __init__(self, *, jobs: Path, policies: Path, key: Path, programs: Path, home: Path, command: list[str] | None = None, url: str | None = None) -> None:
        self.jobs, self.policies, self.key, self.programs = jobs, policies, key, programs
        self.home = home
        self.command = command or [sys.executable, "-m", "nobody", "--json", "--programs", str(programs), "--key", str(key), "--jobs", str(jobs)]
        self.all, self.read = token(home / "api.token"), token(home / "api-read.token")
        self.people, self.audit = people.People(home / "people.json"), people.Audit(home / "audit.log")
        self.door, self.url = sso.SignOn(home), url.rstrip("/") if url else None
        if self.url and not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?", self.url):
            raise SystemExit("--url is https:// and a name, with no path")
        self.asks = threading.local()
        self.sources: dict[str, str] = {}
        """Of jobs that were asked for and have no journal yet."""
        self.lock = threading.Lock()
        self.running: dict[str, subprocess.Popen] = {}
        self.runner = schedules.Runner(home, jobs, self.begin, self.busy)

    def who(self, given: str) -> people.Person | None:
        for own, name, role in ((self.all, "api.token", "admin"), (self.read, "api-read.token", "auditor")):
            if hmac.compare_digest(given.encode(), own.encode()):
                return people.Person(name, role, "")
        return self.people.who(given)

    # Somebody who has only some projects sees only what comes from their machines. All else is as if it were not there.

    def sees(self, source: str | None) -> bool:
        projects = self.asks.person.projects
        return projects is None or any(source and source in (e["source"], e["name"]) and e["project"] in projects for e in environments.records(self.home).all())

    def source_of(self, kind: str, name: str) -> str | None:
        if kind == "jobs":
            return self.journal(name).get("source")
        if kind == "copies":
            return next((c.source for c in reversed(library.copies(self.jobs)) if name in (c.job, c.name, c.source)), None)
        if kind == "policies":
            path = self.named().get(name)
            return policies.looked(path, self.home).get("source") if path else None
        try:
            if kind == "fixes":
                return self.journal(fixes.records(self.home).get(name)["copy"]).get("source")
            one = {"captures": captures.records, "incidents": incidents.records, "schedules": schedules.records, "environments": environments.records}[kind](self.home).get(name)
        except Refused:
            return None
        return one.get("source") or (policies.looked(Path(one["policy"]), self.home).get("source") if one.get("policy") else None)

    def fence(self, route: Route, names: list[str], body: dict) -> None:
        projects, parts = self.asks.person.projects, route.path.split("/")
        if projects is None:
            return
        if parts[2] in ("audit", "records", "people", "hooks", "limits", "rules") and route.right != "read":
            raise Problem(403, "this is for who sees every project")
        kinds = [parts[2]] * len(names) if parts[2] in ("jobs", "policies", "copies", "captures", "incidents", "schedules", "environments", "fixes") else []
        kinds += [{"copy": "copies", "policy": "policies", "job": "jobs", "capture": "captures", "incident": "incidents"}[k] for k in body if k in ("copy", "policy", "job", "capture", "incident")]
        asked = [*names[: len(kinds)], *(body[k] for k in body if k in ("copy", "policy", "job", "capture", "incident"))]
        for kind, name in zip(kinds, asked):
            if not self.sees(self.source_of(kind, name)):
                raise Problem(404, f"{name} is not there, or not in your projects")
        if "source" in body and not self.sees(body["source"]) and parts[2] != "environments":
            raise Problem(404, f"{body['source']} is not there, or not in your projects")
        # Which machine belongs to which project decides who sees what, so nobody can take one into their own.
        if parts[2] == "environments" and ((route.method == "POST" and not names) or "source" in body or body.get("project", projects[0] if projects else None) not in projects):
            raise Problem(403, "who sees every project says which machines belong to one")
        if route.method == "POST" and not names and parts[2] in ("schedules", "incidents") and not {"source", "policy"} & set(body):
            raise Problem(403, "say which source or policy it is for: you do not see every project")

    def cut(self, said: dict) -> dict:
        if self.asks.person.projects is None:
            return said

        def mine(one: object) -> bool:
            if not isinstance(one, dict):
                return True
            kind = next((k for k in ("copy", "job") if k in one), None)
            return self.sees(one.get("source") or (self.source_of("jobs", one[kind]) if kind else None) or (self.source_of("schedules", one["name"]) if "when" in one else None))

        return {k: [one for one in v if mine(one)] if isinstance(v, list) else {s: x for s, x in v.items() if self.sees(s)} if k == "spent" else v for k, v in said.items()}

    def env(self) -> dict[str, str]:
        """The command knows for whom it acts."""
        return os.environ | {"NOBODY_PERSON": self.asks.person.name, "NOBODY_ROLE": self.asks.person.role}

    def me(self) -> dict:
        person = self.asks.person
        return {"name": person.name, "role": person.role, "until": person.until, "projects": person.projects, "may": sorted(people.ROLES[person.role])}

    # What there is.

    def journal(self, job: str) -> dict:
        path = self.jobs / f"{job}.json"
        if JOB.fullmatch(job) and (wait := self.waits(job)):
            return {"job": job, "what": "make", "result": "waiting", "source": self.sources.get(job) or policies.looked(Path(wait["line"][1].partition("=")[2]), self.home).get("source"), "person": wait["person"], "released": False, "stages": [], "proof": False}
        one = self.running.get(job)
        if one and not path.exists():
            # Started here, and it has not come to its first line yet, or never will.
            if one.poll() is None:
                return {"job": job, "what": "make", "result": "running", "source": self.sources.get(job), "released": False, "stages": [], "proof": False}
            last = (self.jobs / f"{job}.log").read_text(errors="replace").strip().splitlines() or ["it said nothing"]
            return {"job": job, "what": "make", "result": "interrupted", "source": self.sources.get(job), "why": last[-1][:300], "released": False, "stages": [], "proof": False}
        if not JOB.fullmatch(job) or not path.exists():
            raise Problem(404, "there is no such job")
        told = json.loads(path.read_text(encoding="utf-8"))
        out = {name: told[name] for name in SHOWN if name in told}
        proof = self.jobs / f"{job}.proof"
        out["proof"] = proof.exists()
        revoked = self.jobs / "revoked"
        out["revoked"] = revoked.exists() and job in revoked.read_text(encoding="utf-8").split()
        if out["proof"] and told.get("approval"):
            out["approved_by"] = people.approved_by(proof, self.jobs)
        if told["result"] == "running" and not recover.running(told.get("by", {})):
            out["result"] = "interrupted"
        return out

    def list(self) -> list[dict]:
        every = [self.journal(path.stem) for path in self.jobs.glob("job-*.json")]
        every += [self.journal(w["name"]) | {"began": "9"} for w in schedules.queue(self.home).all() if w["name"].startswith("job-")]
        return [{k: v for k, v in one.items() if k != "stages" and v != "9"} for one in sorted(every, key=lambda j: j.get("began", ""), reverse=True)]

    def named(self) -> dict[str, Path]:
        return {path.stem: path for path in sorted(self.policies.glob("*.yaml"), key=lambda p: p.stem)}

    def rules(self) -> list[dict]:
        out = []
        for name, path in self.named().items():
            try:
                read = policy.load(path)
                out.append({"name": name, "source": read.source, "fields": [str(f) for f in read.fields], "credentials": len(read.credentials), "digest": read.digest, "breaks": policies.broken(read, policies.rules(self.home))})
            except policy.BadPolicy as why:
                out.append({"name": name, "wrong": str(why)})
        return out

    def rule(self, name: str) -> dict:
        if not (path := self.named().get(name)):
            raise Problem(404, "there is no such policy")
        return policies.looked(path, self.home) | {"text": path.read_text(encoding="utf-8"), "scripts": sorted(p.relative_to(self.policies).as_posix() for p in self.policies.rglob("*.sh"))}

    def waits(self, job: str) -> dict | None:
        try:
            return schedules.queue(self.home).get(job)
        except Refused:
            return None

    def judged(self, job: str) -> tuple[Path, dict]:
        self.journal(job)
        file = self.jobs / f"{job}.proof"
        if not file.exists():
            raise Problem(404, "this job has no signed file")
        said = evidence.verify(self.programs / "nobody-proof", file, self.key.with_name(self.key.name + ".pub"), self.jobs / "revoked")
        return file, people.held(said, file, self.jobs)

    def evidence(self, job: str) -> dict:
        file, said = self.judged(job)
        if not said["genuine"]:
            raise Problem(409, "the signed file is not genuine: " + "; ".join(said["why"]))
        return {"evidence": release.signed(file), "said": said}

    def pdf(self, job: str) -> bytes:
        told = self.evidence(job)
        return pdf.page(told["evidence"], told["said"])

    def map(self, job: str) -> dict:
        self.journal(job)
        file = self.jobs / f"{job}.map"
        if not file.exists():
            raise Problem(404, "this job kept no map of its memory")
        return json.loads(file.read_text(encoding="utf-8"))

    def page(self, job: str) -> str:
        file, said = self.judged(job)
        if not said["genuine"]:
            raise Problem(409, "the signed file is not genuine: " + "; ".join(said["why"]))
        return report.page(release.signed(file), said)

    # What can be done.

    def start(self, *what: str, name: str) -> None:
        with (self.jobs / f"{name}.log").open("wb") as log:
            self.running[name] = subprocess.Popen([*self.command, *what], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, env=self.env())

    def begin(self, one: dict, log: Path) -> subprocess.Popen:
        """What waited its turn, for the person who asked for it."""
        job = one["name"] if one["name"].startswith("job-") else None
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("wb") as out:
            env = os.environ | {"NOBODY_PERSON": one["person"], "NOBODY_ROLE": "operator"}
            ran = subprocess.Popen([*self.command, *(["--id", job] if job else []), *one["line"]], stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True, env=env)
        self.running[one["name"]] = ran
        return ran

    def busy(self) -> str | None:
        # poll() also lets go of a program that ended. One that never came to a journal is kept, to say why.
        self.running = {job: one for job, one in self.running.items() if one.poll() is None or (JOB.fullmatch(job) and not (self.jobs / f"{job}.json").exists())}
        return next((job for job, one in self.running.items() if one.poll() is None), None)

    def make(self, asked: dict, key: str | None) -> tuple[int, dict]:
        """The same key is the same job, also after this service was started again."""
        path = self.named().get(asked["policy"])
        if not path:
            raise Problem(404, "there is no such policy")
        job = "job-" + (hashlib.sha256(f"{asked['policy']}\0{key}".encode()).hexdigest()[:10] if key else secrets.token_hex(5))
        with self.lock:
            if job in self.running or (self.jobs / f"{job}.json").exists() or self.waits(job):
                return 200, {"job": job}
            self.sources[job] = policies.looked(path, self.home).get("source", "")
            line = ["make", f"--policy={path}", *self.more(asked, "name", "capture", "incident")]
            if now := self.busy():
                if not asked.get("wait"):
                    raise Problem(409, f"{now} is running: one at a time. With wait, it waits its turn")
                if not 1 <= asked.get("priority", 5) <= 9:
                    raise Problem(400, "a priority is 1, the first, to 9")
                try:
                    schedules.put(self.home, job, line, self.asks.person.name, priority=asked.get("priority", 5))
                except Refused as why:
                    raise Problem(409, str(why)) from None
                return 202, {"job": job, "waits_for": now}
            self.jobs.mkdir(parents=True, exist_ok=True)
            self.start("--id", job, *line, name=job)
        return 202, {"job": job}

    def cancel(self, job: str) -> dict:
        if self.waits(job):
            schedules.queue(self.home).remove(job)
            return {"job": job, "result": "cancelled"}
        with self.lock:
            self.busy()
            one = self.running.get(job)
            if not one or one.poll() is not None:
                raise Problem(409, "this job is not running, or was not started here")
            one.send_signal(signal.SIGTERM)
            one.wait(30)
            self.start("recover", name=f"{job}-recover")
        return {"job": job, "result": "interrupted"}

    def approve(self, job: str) -> dict:
        self.judged(job)
        return self.now("approve", job)

    def revoke(self, job: str) -> dict:
        self.journal(job)
        return self.now("revoke", job)

    def open(self, job: str) -> dict:
        file, said = self.judged(job)
        if not said["release"]:
            raise Problem(409, "the signed file allows no release: " + "; ".join(said["why"]))
        return self.now("open", str(file))

    def close(self, job: str) -> dict:
        self.journal(job)
        return self.now("close", job)

    def compare(self, old: str, new: str) -> dict:
        for job in (old, new):
            self.judged(job)
        return self.now("compare", old, new, fine=(0, 1))

    @staticmethod
    def more(asked: dict, *names: str) -> list[str]:
        return [f"--{name}={asked[name]}" for name in names if name in asked]

    @staticmethod
    def path(asked: dict) -> str:
        if not asked["path"].startswith("/"):
            raise Problem(400, "a whole path is needed, such as /app/main.py")
        return asked["path"]

    def label(self, copy: str, asked: dict) -> dict:
        told = {"job": copy}
        if "tags" in asked:
            told = self.now("copy", "tag", copy, *asked["tags"])
        return self.now("copy", "name", copy, asked["called"]) if "called" in asked else told

    def own(self, every: Callable[[Path, str, str | None], list[dict]]) -> list[dict]:
        return every(self.home, self.asks.person.name, self.asks.person.role)

    def workspace(self, name: str) -> dict:
        one = next((w for w in self.own(workspaces.shown) if w["name"] == name), None)
        if not one:
            raise Problem(404, "there is no such workspace")
        return one | {"log": workspaces.log(self.home, name)[-500:]}

    def fixes(self) -> list[dict]:
        return fixes.shown(self.home, self.asks.person.name if self.asks.person.role == "agent" else None)

    def environment(self, name: str) -> dict:
        try:
            one = environments.records(self.home).get(name)
        except Refused as why:
            raise Problem(404, str(why)) from None
        return one | environments.past(self.jobs, self.home, one["source"])

    def incident(self, name: str) -> dict:
        try:
            return incidents.story(self.home, incidents.records(self.home).get(name))
        except Refused as why:
            raise Problem(404, str(why)) from None

    def records(self) -> str:
        with tempfile.TemporaryDirectory() as folder:
            self.now("records", "report", f"--out={folder}/it.html")
            return Path(folder, "it.html").read_text(encoding="utf-8")

    def invite(self, asked: dict) -> dict:
        given = ["person", "add" if asked.get("service") else "invite", asked["name"], f"--role={asked['role']}", *self.more(asked, "days", "email"), *(f"--project={p}" for p in asked.get("projects", []))]
        return self.now(*given, *(["--service"] if asked.get("service") else []))

    def pack(self, name: str) -> bytes:
        with tempfile.TemporaryDirectory() as folder:
            self.now("incident", "export", name, f"--out={folder}/it.zip")
            return Path(folder, "it.zip").read_bytes()

    def policy_path(self, asked: dict) -> list[str]:
        """The policy by its name here, as an option for the command."""
        if "policy" not in asked:
            return []
        if not (path := self.named().get(asked["policy"])):
            raise Problem(404, "there is no such policy")
        return [f"--policy={path}"]

    def look(self, module: object, **given: object) -> dict:
        """The very command, without a process of its own: only for what reads files here and starts nothing."""
        said = []

        class Here(Desk):
            def answer(self, what: dict, words: str) -> None:
                said.append(what)

        try:
            module.run(argparse.Namespace(**given), Here(self.home, self.jobs, self.programs, self.key, Path(f"{self.key}.pub"), True, None))
        except (Refused, Desk.Wrong) as why:
            raise Problem(409, str(why)) from None
        return json.loads(json.dumps(said[0]))

    def now(self, *what: str, fine: tuple[int, ...] = (0,), given: str = "") -> dict:
        """One command to its end. What a person wrote goes in GIVEN or behind a `--name=`, so that it is never an option."""
        try:
            done = subprocess.run([*self.command, *what], capture_output=True, text=True, check=False, input=given, timeout=900, env=self.env())
        except subprocess.TimeoutExpired:
            raise Problem(504, "it took more than a quarter of an hour and was stopped") from None
        try:
            told = json.loads(done.stdout)
        except ValueError:
            raise Problem(502, "the command failed: " + (done.stderr.strip().splitlines() or ["it said nothing"])[-1][:300]) from None
        if done.returncode not in fine:
            raise Problem(400 if done.returncode == 2 else 409, told.get("why") or "it was not done")
        return told


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    right: str
    what: str
    do: Callable
    """Given the service, the names in the path, the body and the Idempotency-Key."""
    body: dict[str, str] = field(default_factory=dict)
    """The names of what the body may have, each with its JSON type. One that ends with a question mark may be left out."""
    raw: bool = False
    """Whether it answers a file instead of JSON."""

    @property
    def name(self) -> str:
        """As the SDKs call it: incidents, incident, add_incident, close_incident, remove_incident."""
        parts = [p for p in self.path.split("/")[2:] if not p.startswith("{")]
        one = parts[0]
        if one == "people":
            return {"GET": "people", "POST": "add_person", "PUT": "set_person", "DELETE": "remove_person"}[self.method]
        for many, single in (("ies", "y"), ("xes", "x"), ("s", "")):
            if one.endswith(many):
                one = one.removesuffix(many) + single
                break
        if len(parts) > 1:
            return f"{one}_{parts[1]}" if self.method == "GET" else f"{parts[1]}_{one}"
        if self.method == "GET":
            return one if self.path.endswith("}") else parts[0]
        return {"POST": "add", "PUT": "set", "DELETE": "remove"}[self.method] + "_" + one

    def met(self, path: str) -> list[str] | None:
        found = re.fullmatch(re.escape(self.path).replace(r"\{job\}", "([^/]+)").replace(r"\{name\}", f"({NAME.pattern})"), path)
        return None if found is None else list(found.groups())


ROUTES: list[Route] = [
    Route("GET", "/v1/me", "me", "Whose token this is, and what it may do", lambda s, m, b, k: (200, s.me())),
    Route("GET", "/v1/policies", "read", "The policies in the service's folder", lambda s, m, b, k: (200, {"policies": s.rules()})),
    Route("GET", "/v1/policies/{name}", "read", "One policy: its text, whether it can be used, and what it asks for", lambda s, m, b, k: (200, s.rule(*m))),
    Route("PUT", "/v1/policies/{name}", "admin", "Write a policy, when it is right. It can name only scripts that are in the folder already", lambda s, m, b, k: (200, s.now("policy", "write", *m, f"--folder={s.policies}", given=b["text"])), {"text": "string"}),
    Route("GET", "/v1/policies/{name}/compare/{name}", "read", "What is new and what is gone in the second", lambda s, m, b, k: (200, s.now("policy", "compare", *(str(s.named().get(n) or "none") for n in m)))),
    Route("POST", "/v1/policies/{name}/detect", "make", "Look through a throwaway copy of its source for personal data, secrets and logs that it does not list", lambda s, m, b, k: (200, s.now("detect", *s.policy_path({"policy": m[0]})))),
    Route("GET", "/v1/rules", "read", "The organisation's rules for every policy", lambda s, m, b, k: (200, s.look(policies, then="rules"))),
    Route("PUT", "/v1/rules/{name}", "admin", "Set a rule: on, off or a number", lambda s, m, b, k: (200, s.now("policy", "rule", m[0], b["value"])), {"value": "name"}),
    Route("GET", "/v1/environments", "read", "The machines that Nobody knows of", lambda s, m, b, k: (200, s.look(environments, then="list", words=[]))),
    Route("POST", "/v1/environments", "make", "Add one. The machine itself is not touched", lambda s, m, b, k: (201, s.now("env", "add", b["name"], *s.more(b, "source", "stage", "project", "owner", "notes"), *s.policy_path(b))), {"name": "name", "source?": "name", "stage?": "name", "project?": "name", "owner?": "name", "policy?": "name", "notes?": "string"}),
    Route("GET", "/v1/environments/{name}", "read", "How it is, how it was, and all that was made from it", lambda s, m, b, k: (200, s.environment(*m))),
    Route("PUT", "/v1/environments/{name}", "make", "Change what is known of it", lambda s, m, b, k: (200, s.now("env", "change", *m, *s.more(b, "source", "stage", "project", "owner", "notes"), *s.policy_path(b))), {"source?": "name", "stage?": "name", "project?": "name", "owner?": "name", "policy?": "name", "notes?": "string"}),
    Route("DELETE", "/v1/environments/{name}", "make", "Forget it. The machine itself is not touched", lambda s, m, b, k: (200, s.now("env", "remove", *m))),
    Route("POST", "/v1/environments/{name}/look", "make", "Ask the machine how it is now, and what runs in it", lambda s, m, b, k: (200, s.now("env", "look", *m))),
    Route("GET", "/v1/machines", "make", "What virtax runs here, known or not", lambda s, m, b, k: (200, s.now("env", "discover"))),
    Route("GET", "/v1/schedules", "read", "What is done by itself, and how it went", lambda s, m, b, k: (200, {"schedules": schedules.records(s.home).all(), "waiting": [{k: v for k, v in w.items() if k != "line"} for w in schedules.queue(s.home).all()], "running": s.runner.running()})),
    Route("POST", "/v1/schedules", "make", "Have something done by itself: " + ", ".join(schedules.WHAT), lambda s, m, b, k: (201, s.now("schedule", "add", b["name"], b["what"], b["when"], *s.more(b, "source", "retries", "priority"), *s.policy_path(b))), {"name": "name", "what": "name", "when": "string", "policy?": "name", "source?": "name", "retries?": "integer", "priority?": "integer"}),
    Route("DELETE", "/v1/schedules/{name}", "make", "Remove a schedule", lambda s, m, b, k: (200, s.now("schedule", "remove", *m))),
    *(Route("POST", f"/v1/schedules/{{name}}/{what}", "make", words, lambda s, m, b, k, what=what: (200, s.now("schedule", what, *m))) for what, words in (("pause", "Not until it is resumed"), ("resume", "Go on"), ("now", "Do it at the next moment"))),
    Route("GET", "/v1/jobs", "read", "Every job, newest first", lambda s, m, b, k: (200, {"jobs": s.list()})),
    Route("POST", "/v1/jobs", "make", "Start a job from a policy. With an Idempotency-Key header, asking again gives the same job", lambda s, m, b, k: s.make(b, k), {"policy": "string", "name?": "name", "capture?": "name", "incident?": "name", "wait?": "boolean", "priority?": "integer"}),
    Route("GET", "/v1/jobs/{job}", "read", "One job with its stages, while it runs too", lambda s, m, b, k: (200, s.journal(*m))),
    Route("DELETE", "/v1/jobs/{job}", "make", "Stop a running job and clear up after it", lambda s, m, b, k: (202, s.cancel(*m))),
    Route("GET", "/v1/jobs/{job}/verify", "read", "What nobody-proof says of the job's signed file", lambda s, m, b, k: (200, s.judged(*m)[1])),
    Route("GET", "/v1/jobs/{job}/proof", "read", "The signed file", lambda s, m, b, k: (200, s.judged(*m)[0].read_bytes()), raw=True),
    Route("GET", "/v1/jobs/{job}/report", "read", "A page made from the signed file", lambda s, m, b, k: (200, s.page(*m)), raw=True),
    Route("GET", "/v1/jobs/{job}/pdf", "read", "The same as a PDF", lambda s, m, b, k: (200, s.pdf(*m)), raw=True),
    Route("GET", "/v1/jobs/{job}/evidence", "read", "What the signed file says, and what nobody-proof says of it", lambda s, m, b, k: (200, s.evidence(*m))),
    Route("GET", "/v1/challenges", "read", "Attacks on Nobody's own defences, and whether they stood", lambda s, m, b, k: (200, {"challenges": sorted(challenge.records(s.home).all(), key=lambda r: -r["at"])})),
    Route("POST", "/v1/challenges", "make", "Attack the checker with invented values, and a job's signed file if one is named", lambda s, m, b, k: (201, s.now("challenge", "run", *([b["job"]] if "job" in b else []), fine=(0, 1))), {"job?": "name"}),
    Route("GET", "/v1/jobs/{job}/map", "read", "Its memory page by page, before and after: what holds anything, where values were, and whose pages they are", lambda s, m, b, k: (200, s.map(*m))),
    Route("POST", "/v1/jobs/{job}/open", "open", "Read the copy again and start a sealed machine from it", lambda s, m, b, k: (200, s.open(*m))),
    Route("POST", "/v1/jobs/{job}/close", "open", "Remove the machine that an open made", lambda s, m, b, k: (200, s.close(*m))),
    Route("POST", "/v1/jobs/{job}/approve", "approve", "Let the copy be opened, when its policy asks for another person's approval", lambda s, m, b, k: (200, s.approve(*m))),
    Route("GET", "/v1/records", "audit", "A page about the last 30 days: copies, approvals, security events, who may do what", lambda s, m, b, k: (200, s.records()), raw=True),
    Route("GET", "/v1/people", "audit", "Who may use this, as what, and which projects each sees", lambda s, m, b, k: (200, {"people": [people.shown(p) for p in s.people.all()]})),
    Route("POST", "/v1/people", "admin", "Invite somebody, which answers a code for them, or add a service, which answers its token. Either is shown once", lambda s, m, b, k: (201, s.invite(b)), {"name": "name", "role": "name", "projects?": "names", "days?": "integer", "email?": "string", "service?": "boolean"}),
    Route("PUT", "/v1/people/{name}", "admin", "Another role, other projects, or access for so many days from now", lambda s, m, b, k: (200, s.now("person", "change", *m, *s.more(b, "role", "days"), *(f"--project={p}" for p in b.get("projects", [])), *(["--all-projects"] if b.get("all_projects") else []))), {"role?": "name", "projects?": "names", "all_projects?": "boolean", "days?": "integer"}),
    Route("DELETE", "/v1/people/{name}", "admin", "Take somebody's access away, at once", lambda s, m, b, k: (200, s.now("person", "remove", *m))),
    Route("GET", "/v1/hooks", "audit", "Which programs are told what happens, by the host alone. Only the command adds one", lambda s, m, b, k: (200, {"hooks": [{"name": h.name, "host": h.host, "events": h.events, "sent": hooks.Hooks(s.home, s.jobs).sent(h.name)[-20:]} for h in hooks.Hooks(s.home, s.jobs).all()]})),
    Route("GET", "/v1/audit", "audit", "What was done, by whom, and whether the log is whole", lambda s, m, b, k: (200, s.audit.read())),
    Route("POST", "/v1/jobs/{job}/revoke", "revoke", "Let the copy never be opened again", lambda s, m, b, k: (200, s.revoke(*m))),
    Route("GET", "/v1/history", "read", "What every job found, oldest first", lambda s, m, b, k: (200, s.look(compare, do="history", source=None))),
    Route("GET", "/v1/regressions", "read", "The last job of each source against the verified one before it", lambda s, m, b, k: (200, s.look(compare, do="regress", source=None))),
    Route("GET", "/v1/jobs/{job}/compare/{job}", "read", "The second job against the first: what was checked less well, and what is new", lambda s, m, b, k: (200, s.compare(*m))),
    Route("GET", "/v1/copies", "read", "The library of verified copies, newest first", lambda s, m, b, k: (200, s.look(copies, then="list", words=[]))),
    Route("GET", "/v1/copies/{name}", "read", "One copy by its job, name or source, with where it comes from and what came from it", lambda s, m, b, k: (200, s.now("copy", "show", *m))),
    Route("PUT", "/v1/copies/{name}", "make", "Name a copy, or give it tags to find it by", lambda s, m, b, k: (200, s.label(m[0], b)), {"called?": "name", "tags?": "names"}),
    Route("DELETE", "/v1/copies/{name}", "make", "Archive a copy: it is removed, and its signed file stays", lambda s, m, b, k: (200, s.now("copy", "archive", *m))),
    Route("GET", "/v1/captures", "read", "Machines kept as they were, sealed, to be cleaned", lambda s, m, b, k: (200, {"captures": captures.records(s.home).all()})),
    Route("POST", "/v1/captures", "make", "Keep a machine as it is now. It holds customer data, and only a job can use it", lambda s, m, b, k: (201, s.now("capture", "new", b["name"], b["source"], f"--hours={b.get('hours', 24)}", *s.more(b, "incident"))), {"name": "name", "source": "name", "hours?": "integer", "incident?": "name"}),
    Route("POST", "/v1/captures/{name}/check", "make", "Ask virtax whether it still has it whole", lambda s, m, b, k: (200, s.now("capture", "check", *m))),
    Route("DELETE", "/v1/captures/{name}", "make", "Remove a capture", lambda s, m, b, k: (200, s.now("capture", "remove", *m))),
    Route("GET", "/v1/workspaces", "work", "One's own workspaces and those shared with one; an operator sees all", lambda s, m, b, k: (200, {"workspaces": s.own(workspaces.shown)})),
    Route("POST", "/v1/workspaces", "work", "A sealed machine of one's own from a verified copy, which is read again first", lambda s, m, b, k: (201, s.now("workspace", "new", b["name"], f"--from={b['copy']}", *([f"--for={b['owner']}"] if "owner" in b else []), *s.more(b, "hours", "cpus", "memory"), *(["--agent"] if b.get("agent") else []))), {"name": "name", "copy": "name", "owner?": "name", "agent?": "boolean", "hours?": "integer", "cpus?": "integer", "memory?": "integer"}),
    Route("GET", "/v1/workspaces/{name}", "work", "One workspace with what was done in it", lambda s, m, b, k: (200, s.workspace(*m))),
    Route("DELETE", "/v1/workspaces/{name}", "work", "Remove a workspace with all it saved", lambda s, m, b, k: (200, s.now("workspace", "remove", *m))),
    Route("POST", "/v1/workspaces/{name}/run", "work", "A line for its shell, which begins in the folder where the last one ended", lambda s, m, b, k: (200, s.now("workspace", "run", *m, "--script=-", *s.more(b, "seconds"), given=b["script"])), {"script": "string", "seconds?": "integer"}),
    Route("POST", "/v1/workspaces/{name}/write", "work", "Write a file in it", lambda s, m, b, k: (200, s.now("workspace", "put", *m, s.path(b), given=b["base64"])), {"path": "string", "base64": "string"}),
    Route("POST", "/v1/workspaces/{name}/read", "work", "Read a file from it", lambda s, m, b, k: (200, s.now("workspace", "get", *m, s.path(b))), {"path": "string"}),
    Route("POST", "/v1/workspaces/{name}/check", "work", "Whether the app works in it, and the bug is there", lambda s, m, b, k: (200, s.now("workspace", "check", *m))),
    Route("POST", "/v1/workspaces/{name}/sleep", "work", "Put its memory away", lambda s, m, b, k: (200, s.now("workspace", "sleep", *m))),
    Route("POST", "/v1/workspaces/{name}/wake", "work", "Wake it as it was", lambda s, m, b, k: (200, s.now("workspace", "wake", *m))),
    Route("POST", "/v1/workspaces/{name}/save", "work", "Keep it as it is now, under a label", lambda s, m, b, k: (200, s.now("workspace", "save", *m, b["label"])), {"label": "name"}),
    Route("POST", "/v1/workspaces/{name}/back", "work", "As it was when it was saved", lambda s, m, b, k: (200, s.now("workspace", "back", *m, b["label"])), {"label": "name"}),
    Route("POST", "/v1/workspaces/{name}/clone", "work", "A second one, as this one is now", lambda s, m, b, k: (201, s.now("workspace", "clone", *m, b["to"])), {"to": "name"}),
    Route("POST", "/v1/workspaces/{name}/share", "work", "Let somebody else use it", lambda s, m, b, k: (200, s.now("workspace", "share", *m, b["person"])), {"person": "name"}),
    Route("POST", "/v1/workspaces/{name}/unshare", "work", "Not any more", lambda s, m, b, k: (200, s.now("workspace", "unshare", *m, b["person"])), {"person": "name"}),
    Route("POST", "/v1/workspaces/{name}/size", "work", "More or fewer processors and MiB of memory, up to what its source had", lambda s, m, b, k: (200, s.now("workspace", "size", *m, *s.more(b, "cpus", "memory"))), {"cpus?": "integer", "memory?": "integer"}),
    Route("POST", "/v1/workspaces/{name}/standin", "work", "Programs of Nobody's in place of outside services, such as smtp.example.com:25=mail: they take all and send nothing on", lambda s, m, b, k: (200, s.now("workspace", "standin", *m, "--", *b["services"].split())), {"services": "string"}),
    Route("GET", "/v1/workspaces/{name}/traffic", "work", "What the app sent to the stand-ins, and what it tries to reach in vain", lambda s, m, b, k: (200, s.now("workspace", "traffic", *m))),
    Route("POST", "/v1/workspaces/{name}/online", "open", "Let it reach the outside, or seal it again. Operators only, and never an agent's", lambda s, m, b, k: (200, s.now("workspace", "online", *m, "on" if b["on"] else "off")), {"on": "boolean"}),
    Route("GET", "/v1/fixes", "work", "Proposed fixes and how each did; an agent sees its own", lambda s, m, b, k: (200, {"fixes": s.fixes()})),
    Route("POST", "/v1/fixes", "work", "Propose a fix: a script that changes the app in a machine", lambda s, m, b, k: (201, s.now("fix", "add", b["name"], *s.more(b, "copy", "workspace", "incident"), given=b["script"])), {"name": "name", "copy": "name", "script": "string", "workspace?": "name", "incident?": "name"}),
    Route("GET", "/v1/fixes/{name}", "work", "One fix with its script", lambda s, m, b, k: (200, s.now("fix", "show", *m))),
    Route("DELETE", "/v1/fixes/{name}", "work", "Remove a fix", lambda s, m, b, k: (200, s.now("fix", "remove", *m))),
    Route("POST", "/v1/fixes/{name}/try", "work", "Try it, beside others, each in a fresh machine that has the bug", lambda s, m, b, k: (200, s.now("fix", "try", *m, *b.get("others", []), fine=(0, 1))), {"others?": "names"}),
    Route("POST", "/v1/fixes/{name}/accept", "approve", "Accept a fix that was tried and works. Nothing is changed in production", lambda s, m, b, k: (200, s.now("fix", "accept", *m, *s.more(b, "why"))), {"why?": "string"}),
    Route("POST", "/v1/fixes/{name}/reject", "approve", "Reject a fix", lambda s, m, b, k: (200, s.now("fix", "reject", *m, *s.more(b, "why"))), {"why?": "string"}),
    Route("GET", "/v1/incidents", "incident", "Every incident", lambda s, m, b, k: (200, {"incidents": incidents.records(s.home).all()})),
    Route("POST", "/v1/incidents", "incident", "Open an incident", lambda s, m, b, k: (201, s.now("incident", "new", b["name"], *s.more(b, "title", "source", "issue"), *s.policy_path(b))), {"name": "name", "title": "string", "source?": "name", "policy?": "name", "issue?": "string"}),
    Route("GET", "/v1/incidents/{name}", "incident", "One incident with its copies, fixes, files and notes", lambda s, m, b, k: (200, s.incident(*m))),
    Route("POST", "/v1/incidents/{name}/note", "incident", "Add to its story", lambda s, m, b, k: (200, s.now("incident", "note", *m, "-", given=b["text"])), {"text": "string"}),
    Route("POST", "/v1/incidents/{name}/assign", "incident", "Who looks into it", lambda s, m, b, k: (200, s.now("incident", "assign", *m, b["person"])), {"person": "name"}),
    Route("POST", "/v1/incidents/{name}/copy", "incident", "A clean copy that shows it", lambda s, m, b, k: (200, s.now("incident", "copy", *m, b["job"])), {"job": "name"}),
    Route("POST", "/v1/incidents/{name}/state", "incident", "open, fixed or archived", lambda s, m, b, k: (200, s.now("incident", "state", *m, b["state"])), {"state": "name"}),
    Route("POST", "/v1/incidents/{name}/compare", "incident", "Try all its fixes side by side", lambda s, m, b, k: (200, s.now("incident", "compare", *m, fine=(0, 1)))),
    Route("POST", "/v1/incidents/{name}/attach", "incident", "A log or a trace. What looks personal in it is counted, and then only few may read it", lambda s, m, b, k: (200, s.now("incident", "attach", *m, b["file"], "--base64", given=b["base64"])), {"file": "name", "base64": "string"}),
    Route("POST", "/v1/incidents/{name}/read", "incident", "One of its files", lambda s, m, b, k: (200, s.now("incident", "read", *m, b["file"])), {"file": "name"}),
    Route("POST", "/v1/incidents/{name}/export", "incident", "A zip without anything that looks personal", lambda s, m, b, k: (200, s.pack(*m)), raw=True),
    Route("GET", "/v1/resources", "read", "What is used, and what may be", lambda s, m, b, k: (200, s.now("resources", "show"))),
    Route("PUT", "/v1/limits/{name}", "admin", "Change a limit", lambda s, m, b, k: (200, s.now("resources", "limit", m[0], str(b["most"]))), {"most": "integer"}),
]


def checked(route: Route, body: dict) -> None:
    sorts = {"string": str, "name": str, "integer": int, "boolean": bool, "names": list}
    known = {name.removesuffix("?"): sorts[kind] for name, kind in route.body.items()}
    wrong = set(body) - set(known) or {n for n in route.body if not n.endswith("?") and n not in body}
    wrong = wrong or {n for n, v in body.items() if not isinstance(v, known[n]) or (isinstance(v, bool) and known[n] is int)}
    # A name can be an argument of the command, so it may not begin like an option.
    named = {n.removesuffix("?") for n, kind in route.body.items() if kind in ("name", "names")} & set(body) - wrong
    wrong = wrong or {n for n in named if not all(isinstance(x, str) and NAME.fullmatch(x) for x in ([body[n]] if isinstance(body[n], str) else body[n]))}
    wrong = wrong or {n for n, v in body.items() if isinstance(v, int) and not isinstance(v, bool) and v < 0}
    if wrong:
        raise Problem(400, "the body is wrong at: " + ", ".join(sorted(wrong)) + ". It has " + (", ".join(f"{n} ({k})" for n, k in route.body.items()) or "nothing"))


def openapi() -> dict:
    paths: dict = {}
    for route in ROUTES:
        method, path, right, what = route.method, route.path, route.right, route.what
        one = {"operationId": route.name, "summary": what, "security": [{"token": []}], "responses": {"200": {"description": "Done"}, "default": {"description": 'What went wrong: {"error": "..."}'}}}
        one["description"] = "For the roles " + ", ".join(role for role, rights in people.ROLES.items() if right in rights)
        named = {"job": JOB.pattern, "name": NAME.pattern}
        # OpenAPI wants a name for each, and a path can have two jobs.
        shown, one["parameters"] = "", []
        for part in re.split(r"(\{\w+\})", path):
            if part.startswith("{"):
                name = part[1:-1] + ("2" if part in shown else "")
                one["parameters"].append({"name": name, "in": "path", "required": True, "schema": {"type": "string", "pattern": f"^{named[part[1:-1]]}$"}})
                part = f"{{{name}}}"
            shown += part
        if (method, path) == ("POST", "/v1/jobs"):
            one["parameters"].append({"name": "Idempotency-Key", "in": "header", "schema": {"type": "string"}})
        if route.body:
            word = {"type": "string", "pattern": f"^{NAME.pattern}$"}
            sorts = {"name": word, "names": {"type": "array", "items": word}, "integer": {"type": "integer", "minimum": 0}}
            body = {"type": "object", "additionalProperties": False, "required": [n for n in route.body if not n.endswith("?")]}
            body["properties"] = {n.removesuffix("?"): sorts.get(kind, {"type": kind}) for n, kind in route.body.items()}
            one["requestBody"] = {"required": True, "content": {"application/json": {"schema": body}}}
        path = shown
        paths.setdefault(path, {})[method.lower()] = one
    return {
        "openapi": "3.1.0",
        "info": {"title": "Nobody", "version": "1", "description": "Every action runs the `nobody` command."},
        "components": {"securitySchemes": {"token": {"type": "http", "scheme": "bearer"}}},
        "paths": paths,
    }


def handler(service: Service, port: Callable[[], int]) -> type[BaseHTTPRequestHandler]:
    web = {"/" if p.name == "index.html" else f"/{p.name}": (KINDS[p.suffix], p.read_bytes()) for p in Path(__file__).with_name("web").iterdir() if p.suffix in KINDS}
    # Styles may be inline for the report, which is shown in a frame that runs nothing. Scripts come from here and nowhere else.
    rules = "default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self'; connect-src 'self'; frame-src blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_: object) -> None:
            pass

        def answer(self, status: int, what: dict | str | bytes, **more: str) -> None:
            kind, body = ("application/json", json.dumps(what).encode()) if isinstance(what, dict) else ("text/html; charset=utf-8", what.encode()) if isinstance(what, str) else ("application/octet-stream", what)
            self.send_response(status)
            for name, value in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Content-Security-Policy": rules, **{k.replace("_", "-"): v for k, v in more.items()}}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def session(self) -> str:
            """The browser's, after a sign-in with the organisation's accounts. Another site can make a browser ask for something,
            but not with a header of its own, so that whatever does more than read needs one."""
            found = re.search(r"(?:^|;\s*)nobody_session=([A-Za-z0-9_-]{20,100})(?:;|$)", self.headers.get("Cookie") or "")
            return found[1] if found and (self.command == "GET" or self.headers.get("X-Nobody") == "1") else ""

        def doors(self, path: str, raw: bytes) -> bool:
            """Ways in, before anybody is known."""
            home = service.url or f"http://{self.headers.get('Host')}"
            cookie = "; Path=/; HttpOnly; SameSite=Strict" + ("; Secure" if service.url else "")
            try:
                if (self.command, path) == ("GET", "/v1/door"):
                    self.answer(200, {"sso": bool(service.door.set)})
                elif (self.command, path) == ("GET", "/sign-in"):
                    self.answer(302, "", Location=service.door.start(f"{home}/callback"))
                elif (self.command, path) == ("GET", "/callback"):
                    asked = urllib.parse.parse_qs(self.path.partition("?")[2])
                    person, token = service.door.finish(*(asked.get(k, [""])[0] for k in ("state", "code")))
                    service.audit.write(person.name, "sign in", "", "done")
                    # A page of its own and no redirect: a browser keeps back a strict cookie on a way that began elsewhere.
                    self.answer(200, '<!doctype html><meta http-equiv="refresh" content="0;url=/"><a href="/">Signed in. Go on</a>', Set_Cookie=f"nobody_session={token}{cookie}; Max-Age={sso.HOURS * 3600}")
                elif (self.command, path) == ("POST", "/sign-out") and self.headers.get("X-Nobody") == "1":
                    service.door.end(self.session())
                    self.answer(200, {"signed": "out"}, Set_Cookie=f"nobody_session={cookie}; Max-Age=0")
                elif (self.command, path) == ("POST", "/v1/join"):
                    try:
                        code = json.loads(raw)["code"]
                    except (ValueError, KeyError, TypeError):
                        raise Problem(400, "the body has a code") from None
                    person, token = service.people.join(str(code))
                    service.audit.write(person.name, "join", "", "done")
                    self.answer(200, {"name": person.name, "role": person.role, "token": token})
                else:
                    return False
            except Refused as why:
                raise Problem(403, str(why)) from None
            return True

        def act(self) -> None:
            path = self.path.partition("?")[0]
            length = self.headers.get("Content-Length") or "0"
            raw = self.rfile.read(int(length)) if length.isdigit() and int(length) <= (48 << 20 if path.endswith(("/write", "/attach")) else 1 << 20) else None
            if raw is None:
                self.close_connection = True
                raise Problem(413, "the body is too long")
            # A page elsewhere could give this computer's address a name of its own.
            if self.headers.get("Host") not in {f"{h}:{port()}" for h in ("127.0.0.1", "localhost")} | ({service.url.removeprefix("https://")} if service.url else set()):
                raise Problem(421, "this service answers to 127.0.0.1 and localhost only")
            if self.command == "GET" and path in web:
                kind, body = web[path]
                return self.answer(200, body, Content_Type=kind)
            if self.doors(path, raw):
                return None
            if self.command == "GET" and path == "/v1/openapi.json":
                return self.answer(200, openapi())
            for route in ROUTES:
                names = route.met(path) if route.method == self.command else None
                if names is None:
                    continue
                method, form, right, do = route.method, route.path, route.right, route.do
                kind, _, given = (self.headers.get("Authorization") or "").partition(" ")
                person = service.who(given) if kind == "Bearer" else service.door.who(self.session())
                if not person:
                    raise Problem(401, "a token is needed")
                service.asks.person = person
                if method == "GET" and person.may(right):
                    service.fence(route, names, {})
                    code, said = do(service, names, {}, None)
                    return self.answer(code, service.cut(said) if isinstance(said, dict) and not names and form != "/v1/me" else said)
                # As in "open jobs", "new incidents": what was done, and to which kind of thing when it is not a job.
                parts = [p for p in form.split("/")[2:] if not p.startswith("{")]
                did = {"DELETE": "cancel"}.get(method, "make") if form.startswith("/v1/jobs") and len(parts) == 1 else parts[1] if parts[0] == "jobs" else f"{parts[1] if len(parts) > 1 else 'remove' if method == 'DELETE' else 'add'} {parts[0]}"
                to, came = names[0] if names and (JOB.fullmatch(names[0]) or "{name}" in form) else "", "failed"
                try:
                    if not person.may(right):
                        raise Problem(403, f"the role {person.role} may not do this")
                    try:
                        body = json.loads(raw) if raw else {}
                    except ValueError:
                        raise Problem(400, "the body is not JSON") from None
                    if not isinstance(body, dict):
                        raise Problem(400, "the body is not an object")
                    checked(route, body)
                    service.fence(route, names, body)
                    code, said = do(service, names, body, self.headers.get("Idempotency-Key"))
                    to, came = to or (str(said.get("job") or said.get("name") or "") if isinstance(said, dict) else ""), "done"
                except Problem as why:
                    came = f"refused: {why}"[:200]
                    raise
                finally:
                    service.audit.write(person.name, did, to, came)
                return self.answer(code, said)
            raise Problem(404, "there is nothing here")

        def do_GET(self) -> None:
            try:
                self.act()
            except Problem as why:
                self.answer(why.status, {"error": str(why)})
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as why:  # noqa: BLE001
                self.answer(500, {"error": f"{type(why).__name__} in the service"})

        do_POST = do_PUT = do_DELETE = do_GET

    return Handler


def serve(service: Service, port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), None)  # type: ignore[arg-type]
    server.daemon_threads = True
    server.RequestHandlerClass = handler(service, lambda: server.server_address[1])
    return server
