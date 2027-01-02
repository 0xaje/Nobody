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

    def make(self, policy: str, *, key: str | None = None, name: str | None = None, capture: str | None = None, incident: str | None = None) -> dict:
        """Starts a job. The same KEY gives the same job, so it is safe to ask again."""
        more = {"name": name, "capture": capture, "incident": incident}
        return json.loads(self._ask("POST", "/v1/jobs", {"policy": policy} | {k: v for k, v in more.items() if v is not None}, key))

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
    def policy(self, name: str) -> dict:
        """One policy: its text, whether it can be used, and what it asks for."""
        return self.call("GET", f"/v1/policies/{self._name(name)}")

    def set_policy(self, name: str, *, text: str) -> dict:
        """Write a policy, when it is right. It can name only scripts that are in the folder already."""
        return self.call("PUT", f"/v1/policies/{self._name(name)}", {"text": text})

    def policy_compare(self, name: str, name2: str) -> dict:
        """What is new and what is gone in the second."""
        return self.call("GET", f"/v1/policies/{self._name(name)}/compare/{self._name(name2)}")

    def detect_policy(self, name: str) -> dict:
        """Look through a throwaway copy of its source for personal data, secrets and logs that it does not list."""
        return self.call("POST", f"/v1/policies/{self._name(name)}/detect")

    def rules(self) -> dict:
        """The organisation's rules for every policy."""
        return self.call("GET", "/v1/rules")

    def set_rule(self, name: str, *, value: str) -> dict:
        """Set a rule: on, off or a number."""
        return self.call("PUT", f"/v1/rules/{self._name(name)}", {"value": value})

    def environments(self) -> dict:
        """The machines that Nobody knows of."""
        return self.call("GET", "/v1/environments")

    def add_environment(self, *, name: str, source: str | None = None, stage: str | None = None, project: str | None = None, owner: str | None = None, policy: str | None = None, notes: str | None = None) -> dict:
        """Add one. The machine itself is not touched."""
        return self.call("POST", "/v1/environments", {"name": name, "source": source, "stage": stage, "project": project, "owner": owner, "policy": policy, "notes": notes})

    def environment(self, name: str) -> dict:
        """How it is, how it was, and all that was made from it."""
        return self.call("GET", f"/v1/environments/{self._name(name)}")

    def set_environment(self, name: str, *, source: str | None = None, stage: str | None = None, project: str | None = None, owner: str | None = None, policy: str | None = None, notes: str | None = None) -> dict:
        """Change what is known of it."""
        return self.call("PUT", f"/v1/environments/{self._name(name)}", {"source": source, "stage": stage, "project": project, "owner": owner, "policy": policy, "notes": notes})

    def remove_environment(self, name: str) -> dict:
        """Forget it. The machine itself is not touched."""
        return self.call("DELETE", f"/v1/environments/{self._name(name)}")

    def look_environment(self, name: str) -> dict:
        """Ask the machine how it is now, and what runs in it."""
        return self.call("POST", f"/v1/environments/{self._name(name)}/look")

    def machines(self) -> dict:
        """What virtax runs here, known or not."""
        return self.call("GET", "/v1/machines")

    def schedules(self) -> dict:
        """What is done by itself, and how it went."""
        return self.call("GET", "/v1/schedules")

    def add_schedule(self, *, name: str, what: str, when: str, policy: str | None = None, source: str | None = None, retries: int | None = None, priority: int | None = None) -> dict:
        """Have something done by itself: make, capture, regress, fixes, expire, recover, look, renew, comply."""
        return self.call("POST", "/v1/schedules", {"name": name, "what": what, "when": when, "policy": policy, "source": source, "retries": retries, "priority": priority})

    def remove_schedule(self, name: str) -> dict:
        """Remove a schedule."""
        return self.call("DELETE", f"/v1/schedules/{self._name(name)}")

    def pause_schedule(self, name: str) -> dict:
        """Not until it is resumed."""
        return self.call("POST", f"/v1/schedules/{self._name(name)}/pause")

    def resume_schedule(self, name: str) -> dict:
        """Go on."""
        return self.call("POST", f"/v1/schedules/{self._name(name)}/resume")

    def now_schedule(self, name: str) -> dict:
        """Do it at the next moment."""
        return self.call("POST", f"/v1/schedules/{self._name(name)}/now")

    def job_pdf(self, job: str) -> bytes:
        """The same as a PDF."""
        return self._ask("GET", f"/v1/jobs/{self._name(job)}/pdf")

    def job_evidence(self, job: str) -> dict:
        """What the signed file says, and what nobody-proof says of it."""
        return self.call("GET", f"/v1/jobs/{self._name(job)}/evidence")

    def challenges(self) -> dict:
        """Attacks on Nobody's own defences, and whether they stood."""
        return self.call("GET", "/v1/challenges")

    def add_challenge(self, *, job: str | None = None) -> dict:
        """Attack the checker with invented values, and a job's signed file if one is named."""
        return self.call("POST", "/v1/challenges", {"job": job})

    def job_map(self, job: str) -> dict:
        """Its memory page by page, before and after: what holds anything, where values were, and whose pages they are."""
        return self.call("GET", f"/v1/jobs/{self._name(job)}/map")

    def records(self) -> bytes:
        """A page about the last 30 days: copies, approvals, security events, who may do what."""
        return self._ask("GET", "/v1/records")

    def people(self) -> dict:
        """Who may use this, as what, and which projects each sees."""
        return self.call("GET", "/v1/people")

    def add_person(self, *, name: str, role: str, projects: list[str] | None = None, days: int | None = None, email: str | None = None, service: bool | None = None) -> dict:
        """Invite somebody, which answers a code for them, or add a service, which answers its token. Either is shown once."""
        return self.call("POST", "/v1/people", {"name": name, "role": role, "projects": projects, "days": days, "email": email, "service": service})

    def set_person(self, name: str, *, role: str | None = None, projects: list[str] | None = None, all_projects: bool | None = None, days: int | None = None) -> dict:
        """Another role, other projects, or access for so many days from now."""
        return self.call("PUT", f"/v1/people/{self._name(name)}", {"role": role, "projects": projects, "all_projects": all_projects, "days": days})

    def remove_person(self, name: str) -> dict:
        """Take somebody's access away, at once."""
        return self.call("DELETE", f"/v1/people/{self._name(name)}")

    def hooks(self) -> dict:
        """Which programs are told what happens, by the host alone. Only the command adds one."""
        return self.call("GET", "/v1/hooks")

    def history(self) -> dict:
        """What every job found, oldest first."""
        return self.call("GET", "/v1/history")

    def regressions(self) -> dict:
        """The last job of each source against the verified one before it."""
        return self.call("GET", "/v1/regressions")

    def job_compare(self, job: str, job2: str) -> dict:
        """The second job against the first: what was checked less well, and what is new."""
        return self.call("GET", f"/v1/jobs/{self._name(job)}/compare/{self._name(job2)}")

    def copies(self) -> dict:
        """The library of verified copies, newest first."""
        return self.call("GET", "/v1/copies")

    def copy(self, name: str) -> dict:
        """One copy by its job, name or source, with where it comes from and what came from it."""
        return self.call("GET", f"/v1/copies/{self._name(name)}")

    def set_copy(self, name: str, *, called: str | None = None, tags: list[str] | None = None) -> dict:
        """Name a copy, or give it tags to find it by."""
        return self.call("PUT", f"/v1/copies/{self._name(name)}", {"called": called, "tags": tags})

    def remove_copy(self, name: str) -> dict:
        """Archive a copy: it is removed, and its signed file stays."""
        return self.call("DELETE", f"/v1/copies/{self._name(name)}")

    def captures(self) -> dict:
        """Machines kept as they were, sealed, to be cleaned."""
        return self.call("GET", "/v1/captures")

    def add_capture(self, *, name: str, source: str, hours: int | None = None, incident: str | None = None) -> dict:
        """Keep a machine as it is now. It holds customer data, and only a job can use it."""
        return self.call("POST", "/v1/captures", {"name": name, "source": source, "hours": hours, "incident": incident})

    def check_capture(self, name: str) -> dict:
        """Ask virtax whether it still has it whole."""
        return self.call("POST", f"/v1/captures/{self._name(name)}/check")

    def remove_capture(self, name: str) -> dict:
        """Remove a capture."""
        return self.call("DELETE", f"/v1/captures/{self._name(name)}")

    def workspaces(self) -> dict:
        """One's own workspaces and those shared with one; an operator sees all."""
        return self.call("GET", "/v1/workspaces")

    def add_workspace(self, *, name: str, copy: str, owner: str | None = None, agent: bool | None = None, hours: int | None = None, cpus: int | None = None, memory: int | None = None) -> dict:
        """A sealed machine of one's own from a verified copy, which is read again first."""
        return self.call("POST", "/v1/workspaces", {"name": name, "copy": copy, "owner": owner, "agent": agent, "hours": hours, "cpus": cpus, "memory": memory})

    def workspace(self, name: str) -> dict:
        """One workspace with what was done in it."""
        return self.call("GET", f"/v1/workspaces/{self._name(name)}")

    def remove_workspace(self, name: str) -> dict:
        """Remove a workspace with all it saved."""
        return self.call("DELETE", f"/v1/workspaces/{self._name(name)}")

    def run_workspace(self, name: str, *, script: str, seconds: int | None = None) -> dict:
        """A line for its shell, which begins in the folder where the last one ended."""
        return self.call("POST", f"/v1/workspaces/{self._name(name)}/run", {"script": script, "seconds": seconds})

    def write_workspace(self, name: str, *, path: str, base64: str) -> dict:
        """Write a file in it."""
        return self.call("POST", f"/v1/workspaces/{self._name(name)}/write", {"path": path, "base64": base64})

    def read_workspace(self, name: str, *, path: str) -> dict:
        """Read a file from it."""
        return self.call("POST", f"/v1/workspaces/{self._name(name)}/read", {"path": path})

    def check_workspace(self, name: str) -> dict:
        """Whether the app works in it, and the bug is there."""
        return self.call("POST", f"/v1/workspaces/{self._name(name)}/check")

    def sleep_workspace(self, name: str) -> dict:
        """Put its memory away."""
        return self.call("POST", f"/v1/workspaces/{self._name(name)}/sleep")

    def wake_workspace(self, name: str) -> dict:
        """Wake it as it was."""
        return self.call("POST", f"/v1/workspaces/{self._name(name)}/wake")

    def save_workspace(self, name: str, *, label: str) -> dict:
        """Keep it as it is now, under a label."""
        return self.call("POST", f"/v1/workspaces/{self._name(name)}/save", {"label": label})

    def back_workspace(self, name: str, *, label: str) -> dict:
        """As it was when it was saved."""
        return self.call("POST", f"/v1/workspaces/{self._name(name)}/back", {"label": label})

    def clone_workspace(self, name: str, *, to: str) -> dict:
        """A second one, as this one is now."""
        return self.call("POST", f"/v1/workspaces/{self._name(name)}/clone", {"to": to})

    def share_workspace(self, name: str, *, person: str) -> dict:
        """Let somebody else use it."""
        return self.call("POST", f"/v1/workspaces/{self._name(name)}/share", {"person": person})

    def unshare_workspace(self, name: str, *, person: str) -> dict:
        """Not any more."""
        return self.call("POST", f"/v1/workspaces/{self._name(name)}/unshare", {"person": person})

    def size_workspace(self, name: str, *, cpus: int | None = None, memory: int | None = None) -> dict:
        """More or fewer processors and MiB of memory, up to what its source had."""
        return self.call("POST", f"/v1/workspaces/{self._name(name)}/size", {"cpus": cpus, "memory": memory})

    def standin_workspace(self, name: str, *, services: str) -> dict:
        """Programs of Nobody's in place of outside services, such as smtp.example.com:25=mail: they take all and send nothing on."""
        return self.call("POST", f"/v1/workspaces/{self._name(name)}/standin", {"services": services})

    def workspace_traffic(self, name: str) -> dict:
        """What the app sent to the stand-ins, and what it tries to reach in vain."""
        return self.call("GET", f"/v1/workspaces/{self._name(name)}/traffic")

    def online_workspace(self, name: str, *, on: bool) -> dict:
        """Let it reach the outside, or seal it again. Operators only, and never an agent's."""
        return self.call("POST", f"/v1/workspaces/{self._name(name)}/online", {"on": on})

    def fixes(self) -> dict:
        """Proposed fixes and how each did; an agent sees its own."""
        return self.call("GET", "/v1/fixes")

    def add_fix(self, *, name: str, copy: str, script: str, workspace: str | None = None, incident: str | None = None) -> dict:
        """Propose a fix: a script that changes the app in a machine."""
        return self.call("POST", "/v1/fixes", {"name": name, "copy": copy, "script": script, "workspace": workspace, "incident": incident})

    def fix(self, name: str) -> dict:
        """One fix with its script."""
        return self.call("GET", f"/v1/fixes/{self._name(name)}")

    def remove_fix(self, name: str) -> dict:
        """Remove a fix."""
        return self.call("DELETE", f"/v1/fixes/{self._name(name)}")

    def try_fix(self, name: str, *, others: list[str] | None = None) -> dict:
        """Try it, beside others, each in a fresh machine that has the bug."""
        return self.call("POST", f"/v1/fixes/{self._name(name)}/try", {"others": others})

    def accept_fix(self, name: str, *, why: str | None = None) -> dict:
        """Accept a fix that was tried and works. Nothing is changed in production."""
        return self.call("POST", f"/v1/fixes/{self._name(name)}/accept", {"why": why})

    def reject_fix(self, name: str, *, why: str | None = None) -> dict:
        """Reject a fix."""
        return self.call("POST", f"/v1/fixes/{self._name(name)}/reject", {"why": why})

    def incidents(self) -> dict:
        """Every incident."""
        return self.call("GET", "/v1/incidents")

    def add_incident(self, *, name: str, title: str, source: str | None = None, policy: str | None = None, issue: str | None = None) -> dict:
        """Open an incident."""
        return self.call("POST", "/v1/incidents", {"name": name, "title": title, "source": source, "policy": policy, "issue": issue})

    def incident(self, name: str) -> dict:
        """One incident with its copies, fixes, files and notes."""
        return self.call("GET", f"/v1/incidents/{self._name(name)}")

    def note_incident(self, name: str, *, text: str) -> dict:
        """Add to its story."""
        return self.call("POST", f"/v1/incidents/{self._name(name)}/note", {"text": text})

    def assign_incident(self, name: str, *, person: str) -> dict:
        """Who looks into it."""
        return self.call("POST", f"/v1/incidents/{self._name(name)}/assign", {"person": person})

    def copy_incident(self, name: str, *, job: str) -> dict:
        """A clean copy that shows it."""
        return self.call("POST", f"/v1/incidents/{self._name(name)}/copy", {"job": job})

    def state_incident(self, name: str, *, state: str) -> dict:
        """open, fixed or archived."""
        return self.call("POST", f"/v1/incidents/{self._name(name)}/state", {"state": state})

    def compare_incident(self, name: str) -> dict:
        """Try all its fixes side by side."""
        return self.call("POST", f"/v1/incidents/{self._name(name)}/compare")

    def attach_incident(self, name: str, *, file: str, base64: str) -> dict:
        """A log or a trace. What looks personal in it is counted, and then only few may read it."""
        return self.call("POST", f"/v1/incidents/{self._name(name)}/attach", {"file": file, "base64": base64})

    def read_incident(self, name: str, *, file: str) -> dict:
        """One of its files."""
        return self.call("POST", f"/v1/incidents/{self._name(name)}/read", {"file": file})

    def export_incident(self, name: str) -> bytes:
        """A zip without anything that looks personal."""
        return self._ask("POST", f"/v1/incidents/{self._name(name)}/export")

    def resources(self) -> dict:
        """What is used, and what may be."""
        return self.call("GET", "/v1/resources")

    def set_limit(self, name: str, *, most: int) -> dict:
        """Change a limit."""
        return self.call("PUT", f"/v1/limits/{self._name(name)}", {"most": most})
    # end
