"""The verified copies that exist, as the journals of this machine's jobs know them. An old one goes only when a newer one
of the same source has passed, or when its own time is over."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

import virtax

from .cluster import Cluster
from .release import signed


@dataclass(frozen=True)
class Copy:
    job: str
    source: str
    bug: str
    """The digest of its check: a copy made to show another bug is another copy."""
    point: str
    made_at: int
    expires_at: int
    name: str | None = None
    """Given by a person. Several versions of a copy can have the same one, and it then means the newest."""
    revoked: bool = False
    """It is still there until its time is over, and nothing opens it."""


def copies(folder: Path) -> list[Copy]:
    """Those that were released and not removed since, oldest first."""
    out, gone = [], set((folder / "revoked").read_text(encoding="utf-8").split()) if (folder / "revoked").exists() else set()
    for path in folder.glob("job-*.json"):
        told = json.loads(path.read_text(encoding="utf-8"))
        if not told.get("released") or told.get("removed"):
            continue
        if not path.with_suffix(".proof").exists():
            continue
        proof = signed(path.with_suffix(".proof"))
        bug = proof["policy"].get("bug_check", "")
        out.append(Copy(told["job"], told["source"], bug, proof["artifact"]["point"], proof["made_at"], proof["expires_at"], told.get("name"), told["job"] in gone))
    return sorted(out, key=lambda c: (c.made_at, c.job))


def remove(cluster: Cluster, folder: Path, copy: Copy, why: str) -> None:
    """The journal and the signed file stay, as a record."""
    try:
        cluster.client.point.remove(copy.point)
    except virtax.Missing:
        pass
    path = folder / f"{copy.job}.json"
    told = json.loads(path.read_text(encoding="utf-8")) | {"removed": why}
    new = path.with_suffix(".new")
    new.write_text(json.dumps(told, indent=2) + "\n", encoding="utf-8")
    new.replace(path)


def replaced_by(folder: Path, job: str) -> list[Copy]:
    """The older copies that a new one takes the place of. None, if the new one was not released."""
    all_of_them = copies(folder)
    new = next((c for c in all_of_them if c.job == job), None)
    if not new:
        return []
    return [c for c in all_of_them if c != new and (c.source, c.bug) == (new.source, new.bug) and c.made_at <= new.made_at]


def expired(folder: Path, now: float | None = None) -> list[Copy]:
    now = time.time() if now is None else now
    return [c for c in copies(folder) if c.expires_at <= now]
