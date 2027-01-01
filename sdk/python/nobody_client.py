"""Nobody's HTTP API from Python 3.10 or newer. One file, no other packages.

    from nobody_client import Nobody
    api = Nobody(token=open("api.token").read().strip())
    job = api.wait(api.make("shop", key="monday")["job"], print)
    if job["released"]:
        machine = api.open(job["job"])
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping


class NobodyError(Exception):
    """The service said no. `status` is HTTP's."""

    def __init__(self, status: int, why: str) -> None:
        super().__init__(why)
        self.status = status


def webhook(secret: str, headers: Mapping[str, str], body: bytes, now: float | None = None) -> dict:
    """The message in a webhook, if Nobody signed it less than five minutes ago. Or ValueError. Remember the header webhook-id:
    the same message may come twice."""
    told = {name.lower(): value for name, value in headers.items()}
    name, at = told.get("webhook-id", ""), told.get("webhook-timestamp", "")
    if not re.fullmatch(r"[0-9]{1,12}", at) or abs((time.time() if now is None else now) - int(at)) > 300:
        raise ValueError("an old message, or none of Nobody's")
    key = base64.b64decode(secret.removeprefix("whsec_"))
    good = b"v1," + base64.b64encode(hmac.new(key, f"{name}.{at}.".encode() + body, hashlib.sha256).digest())
    if not any(hmac.compare_digest(one.encode(), good) for one in told.get("webhook-signature", "").split(" ")):
        raise ValueError("not signed with this secret")
    return json.loads(body)


class Nobody:
    def __init__(self, token: str, url: str = "http://127.0.0.1:8765", seconds: float = 320) -> None:
        self._token, self.url, self.seconds = token, url.rstrip("/"), seconds

    def _ask(self, method: str, path: str, body: dict | None = None, key: str | None = None) -> bytes:
        headers = {"Authorization": f"Bearer {self._token}"} | ({"Idempotency-Key": key} if key else {})
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.url + path, data, headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=self.seconds) as got:
                return got.read()
        except urllib.error.HTTPError as why:
            said = why.read()
            try:
                text = json.loads(said)["error"]
            except (ValueError, KeyError, TypeError):
                text = f"HTTP {why.code}"
            raise NobodyError(why.code, text) from None

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        """Any route of the API. What is None in BODY is left out."""
        return json.loads(self._ask(method, path, None if body is None else {k: v for k, v in body.items() if v is not None}))

    @staticmethod
    def _name(name: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}", name):
            raise ValueError("not a name")
        return name

    def _job(self, job: str, rest: str = "") -> str:
        if not re.fullmatch(r"job-[0-9a-f]{10}", job):
            raise ValueError("not the name of a job")
        return f"/v1/jobs/{job}{rest}"

    def me(self) -> dict:
        return json.loads(self._ask("GET", "/v1/me"))

    def policies(self) -> list[dict]:
        return json.loads(self._ask("GET", "/v1/policies"))["policies"]

    def jobs(self) -> list[dict]:
        return json.loads(self._ask("GET", "/v1/jobs"))["jobs"]

    def make(self, policy: str, *, key: str | None = None) -> dict:
        """Starts a job. The same KEY gives the same job, so it is safe to ask again."""
        return json.loads(self._ask("POST", "/v1/jobs", {"policy": policy}, key))

    def job(self, job: str) -> dict:
        return json.loads(self._ask("GET", self._job(job)))

    def wait(self, job: str, progress: Callable[[str], object] | None = None, *, seconds: float = 1800) -> dict:
        """Until the job has ended. PROGRESS is told of each stage once. A job that ended is not always one that was
        released: look at `released`."""
        until, told = time.monotonic() + seconds, 0
        while True:
            now = self.job(job)
            done = [s["stage"] for s in now["stages"] if s["state"] != "running"]
            for stage in done[told:] if progress else []:
                progress(stage)
            told = len(done)
            if now["result"] != "running":
                return now
            if time.monotonic() > until:
                raise TimeoutError(f"{job} still runs after {seconds:.0f} seconds")
            time.sleep(1)

    def cancel(self, job: str) -> dict:
        return json.loads(self._ask("DELETE", self._job(job)))

    def verify(self, job: str) -> dict:
        return json.loads(self._ask("GET", self._job(job, "/verify")))

    def proof(self, job: str) -> bytes:
        return self._ask("GET", self._job(job, "/proof"))

    def report(self, job: str) -> str:
        return self._ask("GET", self._job(job, "/report")).decode()

    def open(self, job: str) -> dict:
        """A sealed machine from the job's copy: {"opened": MACHINE, "job": JOB}. Close it with that second job."""
        return json.loads(self._ask("POST", self._job(job, "/open")))

    def close(self, job: str) -> dict:
        return json.loads(self._ask("POST", self._job(job, "/close")))

    def approve(self, job: str) -> dict:
        """By another person than who had the copy made."""
        return json.loads(self._ask("POST", self._job(job, "/approve")))

    def audit(self) -> dict:
        return json.loads(self._ask("GET", "/v1/audit"))

    def revoke(self, job: str) -> dict:
        return json.loads(self._ask("POST", self._job(job, "/revoke")))

    # generated by sdk/generate.py
    def history(self) -> dict:
        """What every job found, oldest first."""
        return self.call("GET", "/v1/history")

    def regressions(self) -> dict:
        """The last job of each source against the verified one before it."""
        return self.call("GET", "/v1/regressions")

    def job_compare(self, job: str, job2: str) -> dict:
        """The second job against the first: what was checked less well, and what is new."""
        return self.call("GET", f"/v1/jobs/{self._name(job)}/compare/{self._name(job2)}")
    # end
