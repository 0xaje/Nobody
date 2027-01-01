"""Who may do what through the API, which copies a second person has approved, and a log of what was done.

The roles hold for the API. Whoever can run the command on the machine, or change its files, is not held by them: that is
the administrator of the machine, as THREAT-MODEL.md says.
"""

from __future__ import annotations

import fcntl
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .errors import Refused
from .release import signed

ROLES: dict[str, frozenset[str]] = {
    "auditor": frozenset({"me", "read", "audit"}),
    "developer": frozenset({"me", "read", "open", "work", "incident"}),
    "operator": frozenset({"me", "read", "open", "work", "incident", "make"}),
    "reviewer": frozenset({"me", "read", "approve", "revoke", "incident"}),
    "security": frozenset({"me", "read", "audit", "revoke", "incident"}),
    "agent": frozenset({"me", "work"}),
    "admin": frozenset({"me", "read", "audit", "open", "work", "incident", "make", "approve", "revoke", "admin"}),
}
"""An agent is a program that writes code: it works in workspaces of its own, and can see and do nothing else."""
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")


@dataclass(frozen=True)
class Person:
    name: str
    role: str
    digest: str
    """Of the token, which is shown once and kept nowhere."""
    until: int | None = None
    projects: list[str] | None = None
    """The projects whose environments, copies and jobs the person sees. None is all of them."""
    kind: str = "person"
    """A service is a program with a token of its own."""
    email: str | None = None
    """For single sign-on."""
    invited: bool = False
    """The digest is of an invitation, which only gives a token and opens nothing by itself."""

    def may(self, right: str) -> bool:
        return right in ROLES[self.role]


@contextmanager
def alone(path: Path) -> Iterator[None]:
    """One writer at a time, also between programs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(path.with_name(path.name + ".lock"), os.O_RDWR | os.O_CREAT, 0o600), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def me() -> str:
    """The person the API acts for, or the user who runs the command."""
    return os.environ.get("NOBODY_PERSON") or getpass.getuser()


def through_api() -> bool:
    return "NOBODY_PERSON" in os.environ


def role() -> str | None:
    """Of the person the API acts for. None is who runs the command on the machine, and may do everything."""
    return os.environ.get("NOBODY_ROLE", "auditor") if through_api() else None


def shown(one: Person) -> dict:
    return {k: v for k, v in asdict(one).items() if k != "digest"}


class People:
    def __init__(self, path: Path) -> None:
        self.path = path

    def all(self) -> list[Person]:
        return [Person(**one) for one in json.loads(self.path.read_text(encoding="utf-8"))] if self.path.exists() else []

    def _write(self, everyone: list[Person]) -> None:
        new = self.path.with_suffix(".new")
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
            json.dump([asdict(p) for p in everyone], file, indent=2)
        new.replace(self.path)

    def add(self, name: str, role: str, days: int | None = None, projects: list[str] | None = None, kind: str = "person", email: str | None = None, invited: bool = False) -> str:
        """Returns the token, or the code of an invitation. This is the only time that it is anywhere."""
        if (projects is not None and not all(NAME.fullmatch(p) for p in projects)) or kind not in ("person", "service"):
            raise Refused("a project's name has letters, digits and . _ -")
        if projects is not None and role == "admin":
            raise Refused("an administrator sees every project")
        if email is not None and not re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,190}", email):
            raise Refused("that is no address")
        if not NAME.fullmatch(name) or role not in ROLES or (days is not None and days < 1):
            raise Refused("a name has letters, digits and . _ -, a role is one of " + ", ".join(ROLES) + ", and days are 1 or more")
        given = secrets.token_urlsafe(32)
        with alone(self.path):
            everyone = self.all()
            if any(p.name == name for p in everyone):
                raise Refused(f"there is already somebody called {name}")
            if email and any(p.email == email.lower() for p in everyone):
                raise Refused("somebody here has that address already")
            until = int(time.time()) + days * 86400 if days else None
            self._write([*everyone, Person(name, role, hashlib.sha256(given.encode()).hexdigest(), until, projects, kind, email.lower() if email else None, invited)])
        return given

    def join(self, code: str) -> tuple[Person, str]:
        """An invitation is used once: its code gives way to a token."""
        digest, token = hashlib.sha256(code.encode()).hexdigest(), secrets.token_urlsafe(32)
        with alone(self.path):
            everyone = self.all()
            one = next((p for p in everyone if p.invited and hmac.compare_digest(p.digest, digest) and (p.until is None or time.time() < p.until)), None)
            if not one:
                raise Refused("this invitation was used, has ended, or never was")
            new = replace(one, digest=hashlib.sha256(token.encode()).hexdigest(), invited=False)
            self._write([new if p.name == one.name else p for p in everyone])
        return new, token

    def change(self, name: str, role: str | None, projects: list[str] | None, every: bool, days: int | None) -> Person:
        with alone(self.path):
            everyone = self.all()
            one = next((p for p in everyone if p.name == name), None)
            if not one or (role is not None and role not in ROLES) or not all(NAME.fullmatch(p) for p in projects or []) or (days is not None and days < 1):
                raise Refused(f"there is nobody called {name}, or the role or a project is none")
            if (role or one.role) == "admin" and not every and (projects or one.projects) is not None:
                raise Refused("an administrator sees every project")
            new = replace(one, role=role or one.role, projects=None if every else one.projects if projects is None else projects, until=int(time.time()) + days * 86400 if days else one.until)
            self._write([new if p.name == name else p for p in everyone])
        return new

    def remove(self, name: str) -> None:
        with alone(self.path):
            everyone = self.all()
            if all(p.name != name for p in everyone):
                raise Refused(f"there is nobody called {name}")
            self._write([p for p in everyone if p.name != name])

    def who(self, token: str) -> Person | None:
        """Read again each time, so that who was removed is out at once."""
        digest = hashlib.sha256(token.encode()).hexdigest()
        return next((p for p in self.all() if not p.invited and hmac.compare_digest(p.digest, digest) and (p.until is None or time.time() < p.until)), None)


def approve(jobs: Path, job: str, said: dict, person: str) -> dict:
    """For this very signed file. Not by who had the copy made."""
    proof = jobs / f"{job}.proof"
    if not said["release"]:
        raise Refused("there is nothing to approve: " + "; ".join(said["why"]))
    maker = json.loads((jobs / f"{job}.json").read_text(encoding="utf-8")).get("person")
    if not maker or maker == person:
        raise Refused(f"another person has to approve this: {person} had it made" if maker else "it is not known who had this copy made")
    one = {"job": job, "proof": hashlib.sha256(proof.read_bytes()).hexdigest(), "person": person, "at": int(time.time())}
    with alone(jobs / "approved"), (jobs / "approved").open("a", encoding="utf-8") as file:
        file.write(json.dumps(one) + "\n")
    return one


def approved_by(proof: Path, jobs: Path) -> list[str]:
    digest, path = hashlib.sha256(proof.read_bytes()).hexdigest(), jobs / "approved"
    given = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    return [one["person"] for one in given if one["proof"] == digest]


def held(said: dict, proof: Path, jobs: Path) -> dict:
    """The answer of nobody-proof, and no release while a policy that asks for an approval has none."""
    if not said["release"] or not signed(proof)["policy"].get("approval"):
        return said
    if by := approved_by(proof, jobs):
        return said | {"approved_by": by}
    return said | {"release": False, "why": [*said["why"], "nobody has approved it yet, and its policy asks for that"]}


class Audit:
    """One line for each thing done, with the digest of the line before, so that a line changed or taken out shows. Lines cut
    off at the end do not show by themselves: compare the last digest with one that was noted elsewhere."""

    START = "0" * 64

    def __init__(self, path: Path) -> None:
        self.path = path

    def write(self, person: str, did: str, to: str, came: str) -> None:
        with alone(self.path):
            lines = self.path.read_bytes().splitlines() if self.path.exists() else []
            before = hashlib.sha256(lines[-1]).hexdigest() if lines else self.START
            line = json.dumps({"at": int(time.time()), "person": person, "did": did, "to": to, "came": came, "before": before})
            with os.fdopen(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "w", encoding="utf-8") as file:
                file.write(line + "\n")

    def read(self) -> dict:
        lines = self.path.read_bytes().splitlines() if self.path.exists() else []
        out, before, broken = [], self.START, None
        for number, line in enumerate(lines, 1):
            try:
                one = json.loads(line)
                good = one.pop("before") == before
            except (ValueError, KeyError, AttributeError, TypeError):
                one, good = {}, False
            broken = broken or (None if good else number)
            out.append(one)
            before = hashlib.sha256(line).hexdigest()
        return {"whole": broken is None, "broken_at": broken, "last": before, "entries": out}
