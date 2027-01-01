"""Tells other programs what happened, as `nobody serve` sees it in the journals: also what the command did by itself, and what
happened while the service was down. Signed as on standardwebhooks.com.

Only who can run the command says where messages go, never the API. A message has names and results, and no customer value or
reason. It is sent until it is answered with 2xx, in order, with the same id each time: a receiver may get one twice.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import recover
from .errors import Refused
from .people import NAME, Audit, alone
from .store import Records

EVENTS = ("job.verified", "job.refused", "job.inconclusive", "job.interrupted", "copy.approved", "copy.revoked", "copy.opened", "copy.closed", "copy.removed", "schedule.failed", "person.refused")
TOLD = ("job", "what", "source", "group", "person", "began", "released", "approval")
WAITS = (5, 30, 120, 600, 3600, 6 * 3600, 12 * 3600)
"""Seconds after each failure. After the last one the message is given up, which is written down."""


@dataclass(frozen=True)
class Event:
    id: str
    type: str
    data: dict

    def body(self) -> bytes:
        return json.dumps({"type": self.type, "data": self.data}).encode()


@dataclass(frozen=True)
class Hook:
    name: str
    url: str
    secret: str = field(repr=False)
    events: list[str]

    @property
    def host(self) -> str:
        """All that is shown of the address: with some receivers the rest of it is a password."""
        return urllib.parse.urlsplit(self.url).netloc


def sign(secret: str, name: str, at: int, body: bytes) -> str:
    key = base64.b64decode(secret.removeprefix("whsec_"))
    return "v1," + base64.b64encode(hmac.new(key, f"{name}.{at}.".encode() + body, hashlib.sha256).digest()).decode()


def events(jobs: Path, home: Path | None = None) -> list[Event]:
    """All that ever happened, worked out again from the files each time, so that nothing is missed or told under two ids."""
    gone = (jobs / "revoked").read_text(encoding="utf-8").split() if (jobs / "revoked").exists() else []
    lines = (jobs / "approved").read_text(encoding="utf-8").splitlines() if (jobs / "approved").exists() else []
    approved = [json.loads(line) for line in lines]
    found = []
    for path in jobs.glob("job-*.json"):
        try:
            told = json.loads(path.read_text(encoding="utf-8"))
            result, what, began = told["result"], told["what"], told.get("began", "")
        except (OSError, ValueError, KeyError):
            continue
        here: list[tuple[str, str, dict]] = []
        alive = recover.running(told.get("by", {}))
        if what == "make":
            # Until the clearing up begins, another machine of a group can still take a release back.
            if not alive or (result != "running" and "keeps" in told):
                result = "interrupted" if result == "running" else result
                here.append((f"job.{result}", "ended", {}))
            here += [("copy.approved", f"approved {one['person']} {one['at']}", {"approved_by": one["person"]}) for one in approved if one["job"] == told["job"]]
            if told.get("released") and told["job"] in gone:
                here.append(("copy.revoked", "revoked", {}))
            if told.get("removed"):
                here.append(("copy.removed", "removed", {}))
        elif what == "open" and result in ("opened", "closed"):
            here.append(("copy.opened", "opened", {}))
            if result == "closed":
                here.append(("copy.closed", "closed", {}))
        data = {name: told[name] for name in TOLD if told.get(name) is not None}
        for kind, key, more in here:
            name = "msg_" + hashlib.sha256(f"{told['job']} {key}".encode()).hexdigest()[:24]
            found.append(((began, told["job"]), Event(name, kind, data | more)))
    for one in (Records(home / "schedules", "schedule").all() if home else []):
        for ran in one["runs"]:
            if ran["code"] != 0:
                name = "msg_" + hashlib.sha256(f"{one['name']} {ran['at']}".encode()).hexdigest()[:24]
                found.append(((stamp(ran["at"]), one["name"]), Event(name, "schedule.failed", {"schedule": one["name"], "what": one["what"], "code": ran["code"]})))
    for number, did in enumerate(Audit(home / "audit.log").read()["entries"] if home else []):
        if did.get("came", "").startswith("refused: the role"):
            name = "msg_" + hashlib.sha256(f"refused {number} {did['at']}".encode()).hexdigest()[:24]
            found.append(((stamp(did["at"]), str(number)), Event(name, "person.refused", {"person": did["person"], "what": did["did"]})))
    return [event for _, event in sorted(found, key=lambda one: one[0])]


def stamp(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds")


class _Stay(urllib.request.HTTPRedirectHandler):
    """A receiver cannot pass a message on to another address."""

    def redirect_request(self, *_: object) -> None:
        return None


def send(hook: Hook, event: Event, seconds: float = 10) -> str | None:
    """None when it arrived, or what went wrong, without the address."""
    at, body = int(time.time()), event.body()
    headers = {"Content-Type": "application/json", "User-Agent": "Nobody", "webhook-id": event.id, "webhook-timestamp": str(at), "webhook-signature": sign(hook.secret, event.id, at, body)}
    try:
        with urllib.request.build_opener(_Stay).open(urllib.request.Request(hook.url, body, headers), timeout=seconds):
            return None
    except urllib.error.HTTPError as why:
        why.close()
        return f"answered {why.code}"
    except Exception as why:  # noqa: BLE001
        return f"not reached: {type(getattr(why, 'reason', why)).__name__}"


class Hooks:
    def __init__(self, home: Path, jobs: Path) -> None:
        self.home, self.path, self.folder, self.jobs = home, home / "hooks.json", home / "hooks", jobs
        self.failed: dict[tuple[str, str], tuple[int, float]] = {}
        """How often sending a hook's first open message failed, and when it is its turn again."""

    def all(self) -> list[Hook]:
        return [Hook(**one) for one in json.loads(self.path.read_text(encoding="utf-8"))] if self.path.exists() else []

    def _write(self, every: list[Hook]) -> None:
        new = self.path.with_suffix(".new")
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
            json.dump([asdict(h) for h in every], file, indent=2)
        new.replace(self.path)

    def _log(self, name: str) -> Path:
        return self.folder / f"{name}.sent"

    def note(self, name: str, *what: tuple[str, str, str]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        with self._log(name).open("a", encoding="utf-8") as file:
            file.writelines(json.dumps({"id": i, "type": kind, "at": int(time.time()), "came": came}) + "\n" for i, kind, came in what)

    def sent(self, name: str) -> list[dict]:
        out = []
        for line in self._log(name).read_text(encoding="utf-8").splitlines() if self._log(name).exists() else []:
            try:
                out.append(json.loads(line))
            except ValueError:
                # Cut off by a crash: that one is sent again.
                continue
        return out

    def add(self, name: str, url: str, kinds: list[str]) -> str:
        """Returns the secret that messages are signed with."""
        try:
            to = urllib.parse.urlsplit(url)
            good = to.scheme == "https" or (to.scheme == "http" and to.hostname in ("127.0.0.1", "localhost", "::1"))
            good = good and bool(to.hostname) and to.username is None and (to.port or 1) > 0 and not re.search(r"[\s\x00-\x1f\x7f]", url)
        except ValueError:
            good = False
        if not good:
            raise Refused("the address has to start with https://, or be on this computer, and have no password before the @")
        if not NAME.fullmatch(name) or not set(kinds) <= set(EVENTS):
            raise Refused("a name has letters, digits and . _ -, and the events are " + ", ".join(EVENTS))
        secret = "whsec_" + base64.b64encode(secrets.token_bytes(32)).decode()
        with alone(self.path):
            every = self.all()
            if any(h.name == name for h in every):
                raise Refused(f"there is already a hook called {name}")
            # What happened before is not news.
            self._log(name).unlink(missing_ok=True)
            self.note(name, *((e.id, e.type, "before the hook") for e in events(self.jobs, self.home)))
            self._write([*every, Hook(name, url, secret, kinds or list(EVENTS))])
        return secret

    def remove(self, name: str) -> None:
        with alone(self.path):
            every = self.all()
            if all(h.name != name for h in every):
                raise Refused(f"there is no hook called {name}")
            self._write([h for h in every if h.name != name])
            self._log(name).unlink(missing_ok=True)

    def test(self, name: str) -> str | None:
        hook = next((h for h in self.all() if h.name == name), None)
        if not hook:
            raise Refused(f"there is no hook called {name}")
        return send(hook, Event("msg_" + secrets.token_hex(12), "hook.test", {}))

    def round(self, now: float | None = None) -> None:
        """Sends what is open. A receiver that does not answer holds up its own messages only."""
        now = time.time() if now is None else now
        every = self.all()
        known = events(self.jobs, self.home) if every else []
        for hook in every:
            done = {one["id"] for one in self.sent(hook.name)}
            for event in (e for e in known if e.type in hook.events and e.id not in done):
                key = (hook.name, event.id)
                tries, again = self.failed.get(key, (0, 0.0))
                if now < again:
                    break
                wrong = send(hook, event)
                if not wrong:
                    came = "arrived"
                elif tries == len(WAITS):
                    came = f"given up: {wrong}"
                else:
                    self.failed[key] = (tries + 1, now + WAITS[tries])
                    break
                self.failed.pop(key, None)
                self.note(hook.name, (event.id, event.type, came))

    def watch(self, every: float = 2) -> None:
        def run() -> None:
            while True:
                try:
                    self.round()
                except Exception as why:  # noqa: BLE001
                    print(f"webhooks: {type(why).__name__}", flush=True)
                time.sleep(every)

        threading.Thread(target=run, daemon=True).start()
