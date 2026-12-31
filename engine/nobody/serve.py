"""The HTTP API and the web page. Neither can do anything the command cannot: each action starts the same `nobody` command,
and all that is shown is read from the journals and signed files that it writes.

It listens on this computer only. Policies are files in one folder: nobody can send a policy or a script, as a policy's
scripts run in copies. Two tokens, made at the first start: one for everything, and one that can only read.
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
from pathlib import Path

from . import evidence, policy, recover, release, report

JOB = re.compile(r"job-[0-9a-f]{10}")
SHOWN = ("job", "what", "source", "group", "began", "result", "why", "released", "removed", "cleared", "stages")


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
        self.lock = threading.Lock()
        self.running: dict[str, subprocess.Popen] = {}

    def may(self, given: str, change: bool) -> bool:
        ok = hmac.compare_digest(given.encode(), self.all.encode())
        return ok or (not change and hmac.compare_digest(given.encode(), self.read.encode()))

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
        out["proof"] = (self.jobs / f"{job}.proof").exists()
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
        return file, evidence.verify(self.programs / "nobody-proof", file, self.key.with_name(self.key.name + ".pub"), self.jobs / "revoked")

    def page(self, job: str) -> str:
        file, said = self.judged(job)
        if not said["genuine"]:
            raise Problem(409, "the signed file is not genuine: " + "; ".join(said["why"]))
        return report.page(release.signed(file), said)

    # What can be done.

    def start(self, *what: str, name: str) -> None:
        with (self.jobs / f"{name}.log").open("wb") as log:
            self.running[name] = subprocess.Popen([*self.command, *what], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)

    def busy(self) -> str | None:
        # poll() also lets go of a program that ended. One that never came to a journal is kept, to say why.
        self.running = {job: one for job, one in self.running.items() if one.poll() is None or (JOB.fullmatch(job) and not (self.jobs / f"{job}.json").exists())}
        return next((job for job, one in self.running.items() if one.poll() is None), None)

    def make(self, asked: dict, key: str | None) -> tuple[int, dict]:
        """The same key is the same job, also after this service was started again."""
        if set(asked) != {"policy"} or not isinstance(asked["policy"], str):
            raise Problem(400, 'the body is {"policy": NAME}')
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

    def now(self, *what: str) -> dict:
        done = subprocess.run([*self.command, *what], capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL, timeout=300)
        try:
            told = json.loads(done.stdout)
        except ValueError:
            raise Problem(502, "the command failed: " + (done.stderr.strip().splitlines() or ["it said nothing"])[-1][:300]) from None
        if done.returncode:
            raise Problem(409, told.get("why") or "it was not done")
        return told


ROUTES: list[tuple[str, str, bool, str, Callable]] = [
    ("GET", "/v1/policies", False, "The policies in the service's folder", lambda s, m, b, k: (200, {"policies": s.rules()})),
    ("GET", "/v1/jobs", False, "Every job, newest first", lambda s, m, b, k: (200, {"jobs": s.list()})),
    ("POST", "/v1/jobs", True, "Start a job from a policy. With an Idempotency-Key header, asking again gives the same job", lambda s, m, b, k: s.make(b, k)),
    ("GET", "/v1/jobs/{job}", False, "One job with its stages, while it runs too", lambda s, m, b, k: (200, s.journal(m))),
    ("DELETE", "/v1/jobs/{job}", True, "Stop a running job and clear up after it", lambda s, m, b, k: (202, s.cancel(m))),
    ("GET", "/v1/jobs/{job}/verify", False, "What nobody-proof says of the job's signed file", lambda s, m, b, k: (200, s.judged(m)[1])),
    ("GET", "/v1/jobs/{job}/proof", False, "The signed file", lambda s, m, b, k: (200, s.judged(m)[0].read_bytes())),
    ("GET", "/v1/jobs/{job}/report", False, "A page made from the signed file", lambda s, m, b, k: (200, s.page(m))),
    ("POST", "/v1/jobs/{job}/open", True, "Read the copy again and start a sealed machine from it", lambda s, m, b, k: (200, s.open(m))),
    ("POST", "/v1/jobs/{job}/close", True, "Remove the machine that an open made", lambda s, m, b, k: (200, s.close(m))),
    ("POST", "/v1/jobs/{job}/revoke", True, "Let the copy never be opened again", lambda s, m, b, k: (200, s.revoke(m))),
]


def openapi() -> dict:
    paths: dict = {}
    for method, path, change, what, _ in ROUTES:
        one = {"summary": what, "security": [{"token": []}], "responses": {"200": {"description": "Done"}, "default": {"description": 'What went wrong: {"error": "..."}'}}}
        one["description"] = "Needs the full token" if change else "The reading token is enough"
        if "{job}" in path:
            one["parameters"] = [{"name": "job", "in": "path", "required": True, "schema": {"type": "string", "pattern": f"^{JOB.pattern}$"}}]
        if (method, path) == ("POST", "/v1/jobs"):
            one["parameters"] = [{"name": "Idempotency-Key", "in": "header", "schema": {"type": "string"}}]
            body = {"type": "object", "required": ["policy"], "additionalProperties": False, "properties": {"policy": {"type": "string"}}}
            one["requestBody"] = {"required": True, "content": {"application/json": {"schema": body}}}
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
            for method, form, change, _, do in ROUTES:
                met = re.fullmatch(re.escape(form).replace(r"\{job\}", "([^/]+)"), path)
                if not met or method != self.command:
                    continue
                kind, _, given = (self.headers.get("Authorization") or "").partition(" ")
                if kind != "Bearer" or not service.may(given, False):
                    raise Problem(401, "a token is needed")
                if not service.may(given, change):
                    raise Problem(403, "this token can only read")
                try:
                    body = json.loads(raw) if raw else {}
                except ValueError:
                    raise Problem(400, "the body is not JSON") from None
                if not isinstance(body, dict):
                    raise Problem(400, "the body is not an object")
                return self.answer(*do(service, met[1] if met.groups() else "", body, self.headers.get("Idempotency-Key")))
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

        do_POST = do_DELETE = do_GET

    return Handler


def serve(service: Service, port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), None)  # type: ignore[arg-type]
    server.daemon_threads = True
    server.RequestHandlerClass = handler(service, lambda: server.server_address[1])
    return server
