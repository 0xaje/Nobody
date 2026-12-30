"""Invented values that take the place of real ones.

Each has the length in bytes and the kinds of character of the one it replaces. For a column with an ordered index the
invented values also sort as the real ones did, so that the index is still right after a replacement in place, which
matters when a lock keeps the index from being rebuilt.

The random source is the job's own. Neither it nor the pairs are written anywhere by this module.
"""

from __future__ import annotations

import secrets
import string
from collections.abc import Collection, Iterable, Sequence

LOWER, UPPER, DIGITS = string.ascii_lowercase, string.ascii_uppercase, string.digits
RESERVED = ".test"
"""A name under which no mail can be delivered (RFC 6761)."""


class CannotInvent(Exception):
    """Says which rule a column breaks, never a value of it."""


def like(value: str, pick: secrets.SystemRandom) -> str:
    """The same shape: letters for letters, digits for digits, everything else as it is."""
    out = []
    for char in value:
        kind = next((k for k in (LOWER, UPPER, DIGITS) if char in k), None)
        if kind is None and not char.isascii():
            raise CannotInvent("a value has letters outside ASCII, whose length in bytes this does not keep yet")
        out.append(pick.choice(kind) if kind else char)
    return "".join(out)


def email(value: str, pick: secrets.SystemRandom) -> str:
    """The same shape before the @, and after it a domain of the same length that can receive nothing."""
    local, at, domain = value.rpartition("@")
    if not at or not local or len(domain) <= len(RESERVED):
        raise CannotInvent("an email is not NAME@DOMAIN, or its domain is too short for a reserved one")
    host = "".join(pick.choice(LOWER) for _ in range(len(domain) - len(RESERVED)))
    return f"{like(local, pick)}@{host}{RESERVED}"


def _leading(rank: int, width: int) -> str:
    letters = []
    for _ in range(width):
        rank, letter = divmod(rank, 26)
        letters.append(LOWER[letter])
    return "".join(reversed(letters))


def pairs(values: Sequence[str], kind: str, *, ordered: bool, avoid: Collection[str]) -> dict[str, str]:
    """One invented value for each of VALUES.

    With `ordered`, VALUES are every value of the column in the database's own order, without repeats: their first
    letters then become a rising code. That decides the order in every collation that sorts a to z.
    AVOID is every real value of the job: an invented one equal to any of them, or holding one, is thrown away.
    """
    pick = secrets.SystemRandom()
    make = email if kind == "email" else like
    if ordered and len(set(values)) != len(values):
        raise CannotInvent("an ordered column was given with repeats")
    width = 1
    while 26**width < len(values) * 2:
        width += 1
    ranks = sorted(pick.sample(range(26**width), len(values))) if ordered else []
    real = [v.lower() for v in avoid if len(v) >= 6]
    out: dict[str, str] = {}
    used: set[str] = set()
    for number, value in enumerate(dict.fromkeys(values)):
        if ordered and not (value[:width].isascii() and value[:width].isalpha() and value[:width].islower()):
            raise CannotInvent(f"a value of an ordered column does not begin with {width} small letters")
        for _ in range(200):
            made = make(value, pick)
            if ordered:
                made = _leading(ranks[number], width) + made[width:]
            if made != value and made not in used and not _holds(made, real):
                break
        else:
            raise CannotInvent("no unused value of the same shape was found")
        if len(made.encode()) != len(value.encode()):
            raise CannotInvent("an invented value changed length")
        used.add(made)
        out[value] = made
    return out


def _holds(made: str, real: Iterable[str]) -> bool:
    folded = made.lower()
    return any(value in folded for value in real)
