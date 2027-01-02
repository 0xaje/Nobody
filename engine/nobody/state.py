"""What state a machine is in, as far as it can be told without a value: how many rows each table has, how much waits in the queues, which ports it listens
on, which programs run, and which files there are. Compared before and after cleaning, and before and after a fix."""

from __future__ import annotations

import hashlib
import json
from collections import Counter

from .adapters import open_database
from .adapters.redis import Redis
from .cluster import Guest
from .policy import Policy

LISTENING = "0A"
LOOK = "cat /proc/net/tcp /proc/net/tcp6 2>/dev/null; echo; for p in /proc/[0-9]*; do readlink \"$p/exe\"; done 2>/dev/null; true"
FILES = 'find "$@" -xdev -type f -exec stat -c "%a %U %s %n" {} +'


def take(guest: Guest, policy: Policy) -> dict:
    said = guest.must("looking at the state", ["bash", "-c", LOOK]).decode()
    sockets, _, programs = said.partition("\n\n")
    ports = {int(f[1].rpartition(":")[2], 16) for line in sockets.splitlines() if len(f := line.split()) > 3 and f[3] == LISTENING}
    files = guest.must("listing files", ["bash", "-c", FILES, "-", *policy.watch]).decode().splitlines() if policy.watch else []
    return {
        "tables": open_database(guest, policy).counts(),
        "queues": Redis(guest, policy.cache).queues() if policy.cache else {},
        "ports": sorted(ports),
        "programs": dict(Counter(p.removesuffix(" (deleted)") for p in programs.split("\n") if p and not p.endswith("/nobody-clean"))),
        # Mode, owner and size under the name, which has spaces at times.
        "files": {name: f"{mode} {owner} {size}" for mode, owner, size, name in (f.split(" ", 3) for f in files)},
    }


def changes(before: dict, after: dict, may: tuple[str, ...] = ()) -> list[dict]:
    """`lost` is what must worry: fewer rows, a port or a program that is gone, a file that is gone."""
    out = []

    def say(how: str, kind: str, name: str, was: object, now: object) -> None:
        if name not in may:
            out.append({"how": how, "what": f"{kind} {name}", "before": was, "after": now})

    for kind, each in (("tables", "table"), ("queues", "Redis"), ("programs", "program")):
        was, now = before.get(kind, {}), after.get(kind, {})
        for name in sorted({*was, *now}):
            a, b = was.get(name), now.get(name)
            if a != b:
                say("lost" if b is None or (a or 0) > b else "gained", each, name, a, b)
    for port in sorted(set(before["ports"]) ^ set(after["ports"])):
        say("lost" if port in before["ports"] else "gained", "port", str(port), port in before["ports"], port in after["ports"])
    for name in sorted({*before["files"], *after["files"]}):
        a, b = before["files"].get(name), after["files"].get(name)
        if a != b:
            say("lost" if b is None else "gained" if a is None else "changed", "file", name, a, b)
    return out


def brief(state: dict) -> dict:
    """For the evidence: a file's name can be a customer's, so files are a count and a digest."""
    listing = "\n".join(f"{k} {v}" for k, v in sorted(state["files"].items()))
    out = {k: state.get(k, {}) for k in ("tables", "queues", "ports", "programs")} | {"files": len(state["files"]), "files_digest": hashlib.sha256(listing.encode()).hexdigest()}
    # One number for all of it: two copies with the same one are in the same state, as far as is looked.
    return out | {"fingerprint": hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()}


def briefly(found: list[dict]) -> list[dict]:
    files = [c for c in found if c["what"].startswith("file ")]
    rest = [c for c in found if c not in files]
    return rest + [{"how": how, "what": "files", "before": None, "after": n} for how, n in sorted(Counter(c["how"] for c in files).items())]
