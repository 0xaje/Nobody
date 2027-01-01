"""The HTTP API and the web page. Neither can do anything the command cannot: each action starts the same `nobody` command,
and all that is shown is read from the journals and signed files that it writes.

It listens on this computer only. Policies are files in one folder: nobody can send a policy or a script, as a policy's
scripts run in copies. Two tokens, made at the first start: one for everything, and one that can only read. Each person can have
one of their own, with a role (people.py). What is asked for beside reading goes into the audit log, also when it is refused.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from dataclasses import dataclass, field
from pathlib import Path

from . import evidence, people, policy, recover, release, report

NAME = people.NAME
JOB = re.compile(r"job-[0-9a-f]{10}")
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
    def __init__(self, *, jobs: Path, policies: Path, key: Path, programs: Path, home: Path, command: list[str] | None = None) -> None:
        self.jobs, self.policies, self.key, self.programs = jobs, policies, key, programs
        self.command = command or [sys.executable, "-m", "nobody", "--json", "--programs", str(programs), "--key", str(key), "--jobs", str(jobs)]
        self.all, self.read = token(home / "api.token"), token(home / "api-read.token")
        self.people, self.audit = people.People(home / "people.json"), people.Audit(home / "audit.log")
        self.asks = threading.local()
        self.lock = threading.Lock()
        self.running: dict[str, subprocess.Popen] = {}

    def who(self, given: str) -> people.Person | None:
        for own, name, role in ((self.all, "api.token", "admin"), (self.read, "api-read.token", "auditor")):
            if hmac.compare_digest(given.encode(), own.encode()):
                return people.Person(name, role, "")
        return self.people.who(given)

    def env(self) -> dict[str, str]:
        """The command knows for whom it acts."""
        return os.environ | {"NOBODY_PERSON": self.asks.person.name}

    def me(self) -> dict:
        person = self.asks.person
        return {"name": person.name, "role": person.role, "until": person.until, "may": sorted(people.ROLES[person.role])}

    # What there is.

    def journal(self, job: str) -> dict:
        path = self.jobs / f"{job}.json"
        one = self.running.get(job)
        if one and not path.exists():
            # Started here, and it has not come to its first line yet, or never will.
            if one.poll() is None:
                return {"job": job, "what": "make", "result": "running", "released": False, "stages": [], "proof": False}
            last = (self.jobs / f"{job}.log").read_text(errors="replace").strip().splitlines() or ["it said nothing"]
            return {"job": job, "what": "make", "result": "interrupted", "why": last[-1][:300], "released": False, "stages": [], "proof": False}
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
        return [{k: v for k, v in one.items() if k != "stages"} for one in sorted(every, key=lambda j: j.get("began", ""), reverse=True)]

    def named(self) -> dict[str, Path]:
        return {path.stem: path for path in sorted(self.policies.glob("*.yaml"), key=lambda p: p.stem)}

    def rules(self) -> list[dict]:
        out = []
        for name, path in self.named().items():
            try:
                read = policy.load(path)
                out.append({"name": name, "source": read.source, "fields": [str(f) for f in read.fields], "credentials": len(read.credentials), "digest": read.digest})
            except policy.BadPolicy as why:
                out.append({"name": name, "wrong": str(why)})
        return out

    def judged(self, job: str) -> tuple[Path, dict]:
        self.journal(job)
        file = self.jobs / f"{job}.proof"
        if not file.exists():
            raise Problem(404, "this job has no signed file")
        said = evidence.verify(self.programs / "nobody-proof", file, self.key.with_name(self.key.name + ".pub"), self.jobs / "revoked")
        return file, people.held(said, file, self.jobs)

    def page(self, job: str) -> str:
        file, said = self.judged(job)
        if not said["genuine"]:
            raise Problem(409, "the signed file is not genuine: " + "; ".join(said["why"]))
        return report.page(release.signed(file), said)

    # What can be done.

    def start(self, *what: str, name: str) -> None:
        with (self.jobs / f"{name}.log").open("wb") as log:
            self.running[name] = subprocess.Popen([*self.command, *what], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, env=self.env())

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
            if job in self.running or (self.jobs / f"{job}.json").exists():
                return 200, {"job": job}
            if now := self.busy():
                raise Problem(409, f"{now} is running: one at a time")
            self.jobs.mkdir(parents=True, exist_ok=True)
            self.start("--id", job, "make", "--policy", str(path), name=job)
        return 202, {"job": job}

    def cancel(self, job: str) -> dict:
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

    def now(self, *what: str, fine: tuple[int, ...] = (0,)) -> dict:
        done = subprocess.run([*self.command, *what], capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL, timeout=300, env=self.env())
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

    @property
    def name(self) -> str:
        """As the SDKs call it: incidents, incident, add_incident, close_incident, remove_incident."""
        parts = [p for p in self.path.split("/")[2:] if not p.startswith("{")]
        one = parts[0].removesuffix("ies") + "y" if parts[0].endswith("ies") else parts[0].removesuffix("s")
        if len(parts) > 1:
            return f"{one}_{parts[1]}" if self.method == "GET" else f"{parts[1]}_{one}"
        if self.method == "GET":
            return one if self.path.endswith("}") else parts[0]
        return {"POST": "add", "PUT": "set", "DELETE": "remove"}[self.method] + "_" + one

    def met(self, path: str) -> list[str] | None:
        found = re.fullmatch(re.escape(self.path).replace(r"\{job\}", "([^/]+)").replace(r"\{name\}", f"({NAME.pattern})"), path)
        return None if found is None else list(found.groups())


ROUTES: list[Route] = [
    Route("GET", "/v1/me", "read", "Whose token this is, and what it may do", lambda s, m, b, k: (200, s.me())),
    Route("GET", "/v1/policies", "read", "The policies in the service's folder", lambda s, m, b, k: (200, {"policies": s.rules()})),
    Route("GET", "/v1/jobs", "read", "Every job, newest first", lambda s, m, b, k: (200, {"jobs": s.list()})),
    Route("POST", "/v1/jobs", "make", "Start a job from a policy. With an Idempotency-Key header, asking again gives the same job", lambda s, m, b, k: s.make(b, k), {"policy": "string"}),
    Route("GET", "/v1/jobs/{job}", "read", "One job with its stages, while it runs too", lambda s, m, b, k: (200, s.journal(*m))),
    Route("DELETE", "/v1/jobs/{job}", "make", "Stop a running job and clear up after it", lambda s, m, b, k: (202, s.cancel(*m))),
    Route("GET", "/v1/jobs/{job}/verify", "read", "What nobody-proof says of the job's signed file", lambda s, m, b, k: (200, s.judged(*m)[1])),
    Route("GET", "/v1/jobs/{job}/proof", "read", "The signed file", lambda s, m, b, k: (200, s.judged(*m)[0].read_bytes())),
    Route("GET", "/v1/jobs/{job}/report", "read", "A page made from the signed file", lambda s, m, b, k: (200, s.page(*m))),
    Route("POST", "/v1/jobs/{job}/open", "open", "Read the copy again and start a sealed machine from it", lambda s, m, b, k: (200, s.open(*m))),
    Route("POST", "/v1/jobs/{job}/close", "open", "Remove the machine that an open made", lambda s, m, b, k: (200, s.close(*m))),
    Route("POST", "/v1/jobs/{job}/approve", "approve", "Let the copy be opened, when its policy asks for another person's approval", lambda s, m, b, k: (200, s.approve(*m))),
    Route("GET", "/v1/audit", "audit", "What was done, by whom, and whether the log is whole", lambda s, m, b, k: (200, s.audit.read())),
    Route("POST", "/v1/jobs/{job}/revoke", "revoke", "Let the copy never be opened again", lambda s, m, b, k: (200, s.revoke(*m))),
    Route("GET", "/v1/history", "read", "What every job found, oldest first", lambda s, m, b, k: (200, s.now("history"))),
    Route("GET", "/v1/regressions", "read", "The last job of each source against the verified one before it", lambda s, m, b, k: (200, s.now("regress", fine=(0, 1)))),
    Route("GET", "/v1/jobs/{job}/compare/{job}", "read", "The second job against the first: what was checked less well, and what is new", lambda s, m, b, k: (200, s.compare(*m))),
]


def checked(route: Route, body: dict) -> None:
    sorts = {"string": str, "integer": int, "boolean": bool, "strings": list}
    known = {name.removesuffix("?"): sorts[kind] for name, kind in route.body.items()}
    wrong = set(body) - set(known) or {n for n in route.body if not n.endswith("?") and n not in body}
    wrong = wrong or {n for n, v in body.items() if not isinstance(v, known[n]) or (isinstance(v, bool) and known[n] is int) or (isinstance(v, list) and not all(isinstance(x, str) for x in v))}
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
            sorts = {"strings": {"type": "array", "items": {"type": "string"}}}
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
    web = Path(__file__).with_name("web.html").read_bytes()
    rules = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-src 'self' blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_: object) -> None:
            pass

        def answer(self, status: int, what: dict | str | bytes) -> None:
            kind, body = ("application/json", json.dumps(what).encode()) if isinstance(what, dict) else ("text/html; charset=utf-8", what.encode()) if isinstance(what, str) else ("application/octet-stream", what)
            self.send_response(status)
            for name, value in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Content-Security-Policy": rules}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def act(self) -> None:
            path = self.path.partition("?")[0]
            length = self.headers.get("Content-Length") or "0"
            raw = self.rfile.read(int(length)) if length.isdigit() and int(length) <= 65536 else None
            if raw is None:
                self.close_connection = True
                raise Problem(413, "the body is too long")
            # A page elsewhere could give this computer's address a name of its own.
            if self.headers.get("Host") not in {f"{h}:{port()}" for h in ("127.0.0.1", "localhost")}:
                raise Problem(421, "this service answers to 127.0.0.1 and localhost only")
            if self.command == "GET" and path == "/":
                return self.answer(200, web.decode())
            if self.command == "GET" and path == "/v1/openapi.json":
                return self.answer(200, openapi())
            for route in ROUTES:
                names = route.met(path) if route.method == self.command else None
                if names is None:
                    continue
                method, form, right, do = route.method, route.path, route.right, route.do
                kind, _, given = (self.headers.get("Authorization") or "").partition(" ")
                person = service.who(given) if kind == "Bearer" else None
                if not person:
                    raise Problem(401, "a token is needed")
                service.asks.person = person
                if right in ("read", "audit") and person.may(right):
                    return self.answer(*do(service, names, {}, None))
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
                    code, said = do(service, names, body, self.headers.get("Idempotency-Key"))
                    to, came = to or str(said.get("job") or said.get("name") or ""), "done"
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
