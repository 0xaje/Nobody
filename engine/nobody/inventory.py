"""The list of values that must go and the invented ones that take their place. It lives in this process's memory only."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
from collections import Counter
from dataclasses import dataclass, field

import bcrypt

from . import invent
from .adapters import Database, open_database
from .adapters.redis import Redis
from .cluster import Guest
from .errors import Refused
from .policy import Credential, Field, Policy


@dataclass
class Inventory:
    """`pairs` has each real value and its replacement; `kinds` says what each real value is, for the outside check."""

    pairs: dict[str, str] = field(default_factory=dict, repr=False)
    kinds: dict[str, str] = field(default_factory=dict, repr=False)
    counts: dict[str, int] = field(default_factory=dict)
    secrets: list[tuple[Credential, str, str]] = field(default_factory=list, repr=False)
    """Each credential as it is in the source, and as it is in the copy."""
    fields: set[str] = field(default_factory=set, repr=False)
    """The values of this machine's own listed fields."""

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


@dataclass(frozen=True)
class Read:
    """What one machine's database and cache hold of the fields its policy lists."""

    guest: Guest
    policy: Policy
    database: Database
    columns: list[tuple[Field, list[str], bool]] = field(repr=False)
    """Each field with its values, and whether an index is in their order."""
    beside: list[tuple[str, str, list[str]]] = field(repr=False)
    """What no field has: where it was, its kind, and the values."""


def read(guest: Guest, policy: Policy) -> Read:
    """Reads the inventory fork, which is then thrown away: reading leaves values where they were not before."""
    database = open_database(guest, policy)
    columns = [(f, database.values(f), database.indexed(f)) for f in policy.fields]
    known = {value for _, values, _ in columns for value in values}
    beside = [("only in old pages", kind, values) for kind, values in database.strangers(known).items()]
    if policy.cache:
        beside += [("only in Redis", kind, values) for kind, values in Redis(guest, policy.cache).strangers(known).items()]
    return Read(guest, policy, database, columns, beside)


def decide(reads: list[Read], key: bytes | None = None) -> list[Inventory]:
    """One list for all the machines, as each can hold what is the others': an inventory for each, with its own secrets."""
    out = [Inventory() for _ in reads]
    for one in out[1:]:
        one.pairs, one.kinds = out[0].pairs, out[0].kinds
    columns = [(read.database, str(f), values, ordered, told) for read, told in zip(reads, out) for f, values, ordered in read.columns]
    beside = [(where, kind, values, told) for read, told in zip(reads, out) for where, kind, values in read.beside]
    # An invented value may be none of these, wherever it is.
    real = {v for _, _, values, _, _ in columns for v in values} | {v for _, _, values, _ in beside for v in values}

    def make(what: str, kind: str, values: list[str], ordered: bool) -> dict[str, str]:
        try:
            return invent.pairs(values, kind, ordered=ordered, avoid=real, locale=reads[0].policy.locale, key=key if reads[0].policy.repeat else None)
        except invent.CannotInvent as why:
            raise Refused(f"{what}: {why}") from None

    # Ordered ones first, as their invented values must keep an order. Columns that share values, such as the email in two
    # databases, are put in order together.
    left = [c for c in columns if c[3]]
    while left:
        group, values = [left.pop(0)], set()
        values.update(group[0][2])
        while near := next((c for c in left if values & set(c[2])), None):
            left.remove(near)
            group.append(near)
            values.update(near[2])
        names, kinds = " and ".join(name for _, name, _, _, _ in group), {_kind(c[2]) for c in group}
        if len(kinds) > 1:
            raise Refused(f"{names} share values and are of different kinds")
        orders = [database.in_order(sorted(values)) for database in {id(c[0]): c[0] for c in group}.values()]
        if any(order != orders[0] for order in orders):
            raise Refused(f"{names} share values that their databases put in different orders")
        made = make(names, kinds.pop(), orders[0], True)
        for _, name, own, _, told in group:
            told.add(name, _kind(own), {v: made[v] for v in own})
    for what, kind, values, told in [
        *((name, _kind(values), values, told) for _, name, values, ordered, told in columns if not ordered),
        *((f"{where}: {kind}", "email" if kind == "email" else "text", values, told) for where, kind, values, told in beside),
    ]:
        made = make(what, kind, [v for v in values if v not in told.pairs], False)
        told.add(what, kind, {v: told.pairs.get(v) or made[v] for v in values})
    for read, told in zip(reads, out):
        if read.policy.identity:
            for what, found in identity(read.guest).items():
                told.add(what, "secret", {v: told.pairs.get(v) or invent.like(v, secrets.SystemRandom()) for v in found})
    borrowed = []
    for read, told in zip(reads, out):
        for credential in read.policy.credentials:
            found = credential_pairs(read.guest, read.database, credential, told.pairs)
            told.add(credential.name, "secret", found)
            secret = next(iter(found))
            if credential.elsewhere:
                borrowed.append((credential, secret))
            else:
                told.secrets.append((credential, secret, told.pairs[secret]))
    for credential, secret in borrowed:
        if not any(secret == own for told in out for _, own, _ in told.secrets):
            raise Refused(f"{credential.name} is said to open another machine of the group, and none has it")
    for told in out:
        told.fields = {v for c in columns if c[4] is told for v in c[2]}
    return out


KEYS = "/etc/ssh/ssh_host_*_key"


def identity(guest: Guest) -> dict[str, list[str]]:
    """What tells this machine from every other: its id, and each line of its private SSH host keys. Their places are then given
    new ones by `renew`, as a key with other letters in it is no key."""
    ids = guest.run(["sh", "-c", "cat /etc/machine-id /var/lib/dbus/machine-id 2>/dev/null"]).text.split()
    lines = guest.run(["sh", "-c", f"cat {KEYS} 2>/dev/null"]).text.split("\n")
    # The first line of an OpenSSH key and those of its public half say little: only long ones are told from other text.
    keys = [line for line in lines if len(line) >= 40 and re.fullmatch(r"[A-Za-z0-9+/=]+", line) and not line.startswith("b3BlbnNzaC1rZXktdjE")]
    return {name: found for name, found in (("machine id", sorted({i for i in ids if re.fullmatch(r"[0-9a-f]{32}", i)})), ("SSH host keys", sorted(set(keys)))) if found}


def renew(guest: Guest) -> bool:
    """New SSH host keys, when it had some. False when it had none."""
    done = guest.run(["sh", "-c", f"ls {KEYS} >/dev/null 2>&1 || exit 9; rm -f /etc/ssh/ssh_host_*; command -v ssh-keygen >/dev/null || exit 8; ssh-keygen -A >/dev/null"], seconds=60)
    if done.code not in (0, 9):
        raise Refused("the copy's SSH host keys could not be made anew")
    return done.code == 0


def _kind(values: list[str]) -> str:
    return "email" if all("@" in v for v in values) else "text"


def shared(inventories: list[Inventory]) -> int:
    """How many values of the listed fields are in more than one of the machines."""
    count = Counter(value for one in inventories for value in one.fields)
    return sum(n > 1 for n in count.values())


def credential_pairs(guest: Guest, database: Database, wanted: Credential, known: dict[str, str]) -> dict[str, str]:
    source = ["cat", wanted.file] if wanted.file else ["printenv", wanted.env or ""]
    real = guest.must(f"reading {wanted.name}", source).decode().strip()
    if len(real) < 12 or not real.isascii():
        raise Refused(f"{wanted.name} is too short to be told apart from other text, or not ASCII")
    # Another machine of the group may have had it first; what is made from it here has to fit.
    made = known.get(real) or invent.like(real, secrets.SystemRandom())
    out = {real: made}
    if wanted.role:
        out |= database.role_secrets(wanted.role, real, made)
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
