"""The list of values that must go and the invented ones that take their place. It lives in this process's memory only."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from dataclasses import dataclass, field

import bcrypt

from . import invent
from .adapters.postgres import Postgres, scram
from .adapters.redis import Redis
from .cluster import Guest
from .errors import Refused
from .policy import Credential, Policy


@dataclass
class Inventory:
    """`pairs` has each real value and its replacement; `kinds` says what each real value is, for the outside check."""

    pairs: dict[str, str] = field(default_factory=dict, repr=False)
    kinds: dict[str, str] = field(default_factory=dict, repr=False)
    counts: dict[str, int] = field(default_factory=dict)
    secrets: list[tuple[Credential, str, str]] = field(default_factory=list, repr=False)
    """Each credential as it is in the source, and as it is in the copy."""

    def add(self, what: str, kind: str, pairs: dict[str, str]) -> None:
        for real, made in pairs.items():
            # One value has one replacement wherever it is: a person's email in two tables stays the same person.
            self.pairs.setdefault(real, made)
            self.kinds.setdefault(real, kind)
        self.counts[what] = len(pairs)

    def for_cleaner(self) -> bytes:
        def encoded(text: str) -> str:
            return base64.b64encode(text.encode()).decode()

        return "".join(json.dumps({"from": encoded(a), "to": encoded(b)}) + "\n" for a, b in self.pairs.items()).encode()

    def for_checker(self) -> bytes:
        lines = (
            json.dumps({"id": f"v{n}", "kind": self.kinds[real], "value": base64.b64encode(real.encode()).decode()})
            for n, real in enumerate(self.pairs)
        )
        return ("\n".join(lines) + "\n").encode()


def take(guest: Guest, policy: Policy) -> Inventory:
    """Reads the inventory fork, which is then thrown away: reading leaves values where they were not before."""
    database, inventory = Postgres(guest, policy), Inventory()
    columns = [(f, database.values(f), database.indexed(f)) for f in policy.fields]
    everything = {value for _, values, _ in columns for value in values}
    cached = Redis(guest, policy.cache).strangers(everything) if policy.cache else {}
    # An invented value may be none of these either.
    everything.update(value for values in cached.values() for value in values)
    for column, values, ordered in columns:
        kind = "email" if all("@" in v for v in values) else "text"
        new = [v for v in values if v not in inventory.pairs]
        if ordered and len(new) != len(values):
            raise Refused(f"{column} is indexed and shares values with another field, whose order would clash")
        try:
            made = invent.pairs(database.in_order(new) if ordered else new, kind, ordered=ordered, avoid=everything)
        except invent.CannotInvent as why:
            raise Refused(f"{column}: {why}") from None
        inventory.add(str(column), kind, made)
    for kind, values in cached.items():
        try:
            made = invent.pairs(values, "email" if kind == "email" else "text", ordered=False, avoid=everything)
        except invent.CannotInvent as why:
            raise Refused(f"{kind} in Redis: {why}") from None
        inventory.add(f"only in Redis: {kind}", "email" if kind == "email" else "text", made)
    for credential in policy.credentials:
        found = credential_pairs(guest, database, credential)
        inventory.add(credential.name, "secret", found)
        real = next(iter(found))
        inventory.secrets.append((credential, real, inventory.pairs[real]))
    return inventory


def credential_pairs(guest: Guest, database: Postgres, wanted: Credential) -> dict[str, str]:
    source = ["cat", wanted.file] if wanted.file else ["printenv", wanted.env or ""]
    real = guest.must(f"reading {wanted.name}", source).decode().strip()
    if len(real) < 12 or not real.isascii():
        raise Refused(f"{wanted.name} is too short to be told apart from other text, or not ASCII")
    made = invent.like(real, secrets.SystemRandom())
    out = {real: made}
    if wanted.role:
        kept = database.role_secret(wanted.role)
        out[kept] = scram(made, kept)
    if wanted.cache:
        # Redis keeps the hash of a password and not the password, but for its configuration.
        out[hashlib.sha256(real.encode()).hexdigest()] = hashlib.sha256(made.encode()).hexdigest()
    if wanted.hash and wanted.column:
        held = set(database.values(wanted.column))
        if wanted.hash == "sha256":
            old, new = (hashlib.sha256(t.encode()).hexdigest() for t in (real, made))
        else:
            old = next((h for h in held if h.startswith("$2") and bcrypt.checkpw(real.encode(), h.encode())), "")
            new = bcrypt.hashpw(made.encode(), bcrypt.gensalt(int(old[4:6]), old[1:3].encode())).decode() if old else ""
        if old not in held:
            raise Refused(f"{wanted.name}: no row of {wanted.column} holds its {wanted.hash} hash")
        out[old] = new
    return out
