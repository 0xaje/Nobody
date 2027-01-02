"""What a job proved, in a form that is signed. It holds counts, digests and names of things, never a customer's value."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import platform
import subprocess
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

import virtax

from .errors import Inconclusive

FORMAT = "nobody-evidence/1"

NOT_CHECKED = (
    "Compressed and encrypted data is not opened.",
    "Listed values are looked for as UTF-8, UTF-16, base64, hexadecimal, URL-encoded and JSON-escaped text, and in no other form.",
    "Values too short to be told from chance are counted in values_too_short and not looked for.",
    "Part of a value by itself is not reported.",
    "Only values of the listed fields and credentials are looked for. Other personal data is not found by this check.",
    "The signature shows that this file was not changed. It does not prove that the checks were right.",
)


def plain(thing: object) -> object:
    """A record of virtax as plain data, always the same for the same record."""
    if dataclasses.is_dataclass(thing) and not isinstance(thing, type):
        return {"is": type(thing).__name__} | {f.name: plain(getattr(thing, f.name)) for f in dataclasses.fields(thing)}
    if isinstance(thing, Enum):
        return str(thing.value)
    if isinstance(thing, Mapping):
        return {str(k): plain(v) for k, v in thing.items()}
    if isinstance(thing, (set, frozenset)):
        return sorted(map(str, thing))
    if isinstance(thing, (list, tuple)):
        return [plain(one) for one in thing]
    return thing if thing is None or isinstance(thing, (str, int, bool)) else str(thing)


def digest(thing: object) -> str:
    return hashlib.sha256(json.dumps(plain(thing), sort_keys=True).encode()).hexdigest()


def configuration(point: virtax.Point) -> str:
    """Of all that decides what a machine made from the point is, apart from what its memory and disks hold."""
    return digest([point.id, point.of, point.shape, point.disks, point.needs, point.inside])


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def software(programs: Iterable[Path], client: virtax.Client, plugin: dict[str, str] | None = None) -> dict:
    build = client.cluster.version().build
    return {
        "programs": {p.name: file_digest(p) for p in programs},
        "engine": digest({p.relative_to(Path(__file__).parent).as_posix(): file_digest(p) for p in Path(__file__).parent.rglob("*.py")}),
        **({"adapter": plugin} if plugin else {}),
        "virtax": plain(build),
        "kernel": platform.release(),
        "processors": os.cpu_count(),
    }


def build(journal: dict, *, ends_after: float, policy: dict, software: dict, artifact: dict | None) -> dict:
    """From the journal of a job that has ended. What it does not have is missing here too, and what is missing is never
    taken for a pass."""
    stages = {s["stage"]: s for s in journal["stages"]}

    def of(stage: str, *names: str) -> dict:
        return {name: stages[stage][name] for name in names if name in stages.get(stage, {})}

    now = int(datetime.now(timezone.utc).timestamp())
    tried = stages.get("seal", {}).get("tried")
    checks = {
        "memory_before": stages.get("before cleaning", {}).get("memory"),
        "memory": stages.get("check memory", {}).get("memory"),
        "disks": stages.get("check disks", {}).get("disks"),
        "detection": of("inventory", "detected", "not_looked_into", "secrets_not_named", "archives"),
        "own_checks": {"source": stages.get("inventory", {}).get("own_checks"), "copy": stages.get("test the bug", {}).get("own_checks")},
        "state": {
            "before": stages.get("inventory", {}).get("holds"),
            "after": stages.get("clean", {}).get("holds"),
            "changes": stages.get("clean", {}).get("changes"),
            "health_seconds": [stages.get(s, {}).get("health_seconds") for s in ("inventory", "test the app")],
        },
        "shape": stages.get("inventory", {}).get("shape"),
        "values": stages.get("inventory", {}).get("values"),
        "record": of("check the record", "values_found"),
        # The seal's stage fails when any of them is reached, so there is a list only when none was.
        "network": {"tried": len(tried), "reached": 0} if tried and stages["seal"]["state"] == "done" else None,
        "app": of("test the app", "health", "indexes_checked", "same_processes"),
        "cache": of("clean", "redis").get("redis"),
        "together": of("test them together", "together"),
        "bug": {"before": stages.get("inventory", {}).get("bug"), "after": stages.get("test the bug", {}).get("bug")},
        "credentials": {
            "refused_by_source": stages.get("inventory", {}).get("copys_credentials_refused"),
            "accepted_by_copy": stages.get("test the bug", {}).get("own_credentials_accepted"),
        },
        "source": of("look at the source again", "unchanged", "compared"),
        "separation": of("start apart", "source_layers", "memory_layers", "disks_written_anew"),
    }
    return {
        "format": FORMAT,
        "job": journal["job"],
        "result": journal["result"],
        **({"why": journal["why"]} if "why" in journal else {}),
        "made_at": now,
        "expires_at": now + int(ends_after),
        **({"source_name": journal["source"]} if journal.get("source") else {}),
        **({"regression": journal["regression"]} if "regression" in journal else {}),
        "source": {"machine": stages.get("capture", {}).get("machine"), "point": stages.get("capture", {}).get("point")},
        "policy": policy,
        "software": software,
        "artifact": artifact,
        "checks": checks,
        "stages": [{k: s[k] for k in ("stage", "state", "seconds") if k in s} for s in journal["stages"]],
        "not_checked": list(NOT_CHECKED),
    }


@dataclass(frozen=True)
class Signer:
    """nobody-proof with a key that stays on the operator's machine, outside every copy."""

    program: Path
    key: Path

    def __post_init__(self) -> None:
        if not self.key.exists():
            self.key.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run([str(self.program), "key", str(self.key)], check=True)

    @property
    def public(self) -> Path:
        return self.key.with_name(self.key.name + ".pub")

    def sign(self, evidence: dict, never: Iterable[str]) -> bytes:
        text = json.dumps(evidence, indent=2, ensure_ascii=False)
        if any(len(value) > 5 and value in text for value in never):
            raise Inconclusive("the evidence would hold a listed value, so it is not written")
        done = subprocess.run([str(self.program), "sign", str(self.key)], input=text.encode(), capture_output=True, check=False)
        if done.returncode != 0:
            raise Inconclusive("the evidence could not be signed")
        return done.stdout


def verify(program: Path, proof: Path, trust: Path, revoked: Path, *more: str) -> dict:
    """The answer of nobody-proof, a program that takes nothing from this engine. Only its exit code 0 is a release."""
    also = ["--revoked", str(revoked)] if revoked.exists() else []
    done = subprocess.run([str(program), "verify", str(proof), "--trust", str(trust), *also, *more], capture_output=True, check=False)
    try:
        said = json.loads(done.stdout)
    except ValueError:
        return {"genuine": False, "release": False, "why": [done.stderr.decode(errors="replace").strip()[:300] or "no answer"]}
    return said if said.get("release") is (done.returncode == 0) else {**said, "release": False}
