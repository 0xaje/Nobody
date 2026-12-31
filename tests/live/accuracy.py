"""How often nobody-check is right: listed values put at random places in random data, in every form it says it knows, beside
as many lookalikes that are not listed, and then forms it says it does not know. Shares no code with the checker.

    python tests/live/accuracy.py PATH/TO/nobody-check > results/accuracy.md
"""

from __future__ import annotations

import base64
import codecs
import gzip
import json
import random
import subprocess
import sys
import tempfile
import urllib.parse
from collections.abc import Callable

PAGE, SIZE, EACH = 4096, 32 << 20, 400


def person(pick: random.Random) -> list[tuple[str, str]]:
    word = lambda n: "".join(pick.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(n))  # noqa: E731
    first, last = word(6), word(8)
    return [("email", f"{first}.{last}@{word(6)}.test"), ("text", f"{first.title()} {last.title()}"), ("text", "+1555" + "".join(pick.choice("0123456789") for _ in range(7)))]


def joined(pick: random.Random, form: Callable[[bytes], bytes]) -> Callable[[str], bytes]:
    """With other text around it, so that a form that works on groups of bytes meets the value at any of their places."""
    return lambda v: form(pick.randbytes(pick.randrange(1, 9)) + v.encode() + pick.randbytes(pick.randrange(1, 9)))


def main(program: str) -> bool:
    pick = random.Random(20261231)
    listed = [v for _ in range(EACH) for v in person(pick)]
    values = "".join(json.dumps({"id": f"v{n}", "kind": k, "value": base64.b64encode(v.encode()).decode()}) + "\n" for n, (k, v) in enumerate(listed)).encode()
    near = lambda v: v[:-6] + chr(ord(v[-6]) ^ 1) + v[-5:]  # noqa: E731

    def found(form: Callable[[str], bytes], texts: list[str], *, edges: bool = False) -> int:
        data = bytearray(pick.randbytes(SIZE))
        # Each in a stretch of its own, so that none covers another.
        room = SIZE // len(texts) // PAGE * PAGE
        for n, text in enumerate(texts):
            made = form(text)
            assert len(made) < room
            at = n * room + (PAGE - pick.randrange(1, len(made)) if edges else pick.randrange(room - len(made)))
            data[at : at + len(made)] = made
        with tempfile.NamedTemporaryFile() as image:
            image.write(data)
            image.flush()
            done = subprocess.run([program, "disk", image.name], input=values, capture_output=True, check=False)
        told = json.loads(done.stdout)
        assert told["pages_read"] == told["pages"] == SIZE // PAGE
        # Exit code and count have to say the same.
        assert (done.returncode == 0) == (told["matches"] == 0 and told["splits_unresolved"] == 0)
        return told["matches"]

    # UTF-16 with a zero byte beside it can be read with either end first, and then counts twice. So there is none beside it.
    known: list[tuple[str, Callable[[str], bytes], bool]] = [
        ("UTF-8", str.encode, False),
        ("UTF-8, across the edge of two pages", str.encode, True),
        ("UTF-16, little end first", lambda v: b"-" + v.encode("utf-16le"), False),
        ("UTF-16, big end first", lambda v: v.encode("utf-16be") + b"-", False),
        ("Base64, at any place in a longer text", joined(pick, base64.b64encode), False),
        ("Base64 for addresses", joined(pick, base64.urlsafe_b64encode), False),
        ("Hexadecimal, small letters", lambda v: v.encode().hex().encode(), False),
        ("Hexadecimal, capital letters", lambda v: v.encode().hex().upper().encode(), False),
        ("URL-encoded", lambda v: urllib.parse.quote(v, safe="").encode(), False),
        ("In JSON", lambda v: json.dumps({"a": v}).encode(), False),
    ]
    unknown: list[tuple[str, Callable[[str], bytes]]] = [
        ("Compressed (gzip)", lambda v: gzip.compress(v.encode() * 3)),
        ("Encrypted (here: XOR with a random key)", lambda v: bytes(a ^ b for a, b in zip(v.encode(), pick.randbytes(len(v))))),
        ("ROT13 (leaves the digits of phones as they are)", lambda v: codecs.encode(v, "rot13").encode()),
        ("Backwards", lambda v: v[::-1].encode()),
        ("Base32", lambda v: base64.b32encode(v.encode())),
        ("Base64 of base64", lambda v: base64.b64encode(base64.b64encode(v.encode()))),
    ]
    texts, count = [v for _, v in listed], len(listed)
    print("# Accuracy of nobody-check\n")
    print(f"{count:,} invented values (emails, names, phones) at random places in {SIZE >> 20} MiB of random data, for each form. The lookalikes are the")
    print("same values with one character changed: none may count. Made by `tests/live/accuracy.py`, which shares no code with the checker.\n")
    print("| Form | Put in | Found | Missed | Lookalikes put in | Wrongly counted |\n| --- | ---: | ---: | ---: | ---: | ---: |")
    good = True
    for name, form, edges in known:
        real, wrong = found(form, texts, edges=edges), found(form, [near(v) for v in texts], edges=edges)
        good &= real == count and wrong == 0
        print(f"| {name} | {count:,} | {real:,} | {count - real:,} | {count:,} | {wrong:,} |", flush=True)
    capital = [v.upper() for k, v in listed if k == "email"]
    real = found(str.encode, capital)
    good &= real == len(capital)
    print(f"| Emails in capital letters | {len(capital)} | {real} | {len(capital) - real} | | |")
    print("\n## Forms it does not know\n\nSaid in [LIMITS.md](../LIMITS.md). Measured, so that nobody takes them for covered.\n\n| Form | Put in | Found |\n| --- | ---: | ---: |")
    for name, form in unknown:
        print(f"| {name} | {count:,} | {found(form, texts):,} |", flush=True)
    return good


if __name__ == "__main__":
    sys.exit(0 if main(sys.argv[1]) else 1)
