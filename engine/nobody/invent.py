"""Invented values that take the place of real ones.

Each has the length in bytes and the kinds of character of the one it replaces. For a column with an ordered index the
invented values also sort as the real ones did, so that the index is still right after a replacement in place, which
matters when a lock keeps the index from being rebuilt.

The random source is the job's own. Neither it nor the pairs are written anywhere by this module.
"""

from __future__ import annotations

import hashlib
import hmac
import random
import re
import secrets
import string
from collections.abc import Collection, Iterable, Sequence

from .names import NAMES

LOWER, UPPER, DIGITS = string.ascii_lowercase, string.ascii_uppercase, string.digits
RESERVED = ".test"
"""A name under which no mail can be delivered (RFC 6761)."""


class CannotInvent(Exception):
    """Says which rule a column breaks, never a value of it."""


def like(value: str, pick: random.Random) -> str:
    """The same shape: letters for letters, digits for digits, everything else as it is."""
    out = []
    for char in value:
        kind = next((k for k in (LOWER, UPPER, DIGITS) if char in k), None)
        if kind is None and not char.isascii():
            raise CannotInvent("a value has letters outside ASCII, whose length in bytes this does not keep yet")
        out.append(pick.choice(kind) if kind else char)
    return "".join(out)


WORDS = re.compile(r"[A-Za-z]+")
NAME = re.compile(r"[A-Z][a-z]+([ '-]([A-Z][a-z]+|[a-z]{2,3}|[A-Z]\.?))*")
"""Words that begin with a capital: what a person's name looks like, and a city's."""


def speakable(length: int, pick: random.Random) -> str:
    sets = ("bdfgklmnprstvz", "aeiou")
    first = pick.randrange(2) if length > 2 else 0
    return "".join(pick.choice(sets[(n + first) % 2]) for n in range(length)).capitalize()


def person(value: str, pick: random.Random, locale: str) -> str:
    """Names of the locale, each as long as the word it replaces. What is not written as a name keeps its shape only."""
    if not NAME.fullmatch(value):
        return like(value, pick)

    def word(found: re.Match) -> str:
        real = found[0]
        if len(real) < 3 or not real[0].isupper():
            return like(real, pick)
        there = NAMES[locale].get(len(real), [])
        return pick.choice(there) if len(there) > 4 else speakable(len(real), pick)

    return WORDS.sub(word, value)


def email(value: str, pick: random.Random) -> str:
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


def pairs(values: Sequence[str], kind: str, *, ordered: bool, avoid: Collection[str], locale: str | None = None, key: bytes | None = None) -> dict[str, str]:
    """One invented value for each of VALUES.

    With `ordered`, VALUES are every value of the column in the database's own order, without repeats: their first
    letters then become a rising code. That decides the order in every collation that sorts a to z.
    AVOID is every real value of the job: an invented one equal to any of them, or holding one, is thrown away.
    With KEY the choice follows from the key and the value, so that the next job makes the same one; of an
    ordered column the first letters follow from all its values together. Who has the key can try
    whether an invented value is a guessed person's, so it stays with the controller, and no copy has it.
    """
    pick: random.Random = secrets.SystemRandom()
    if key:
        # The rising code can only be the same for the same values: one more between two others moves those after it.
        pick = random.Random(hmac.new(key, b"\0order" + b"\0".join(v.encode() for v in values), hashlib.sha256).digest())
    make = email if kind == "email" else like if ordered or not locale else lambda value, pick: person(value, pick, locale)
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
        if key:
            pick = random.Random(hmac.new(key, value.encode(), hashlib.sha256).digest())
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
