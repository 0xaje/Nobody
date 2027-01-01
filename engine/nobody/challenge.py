"""Attacks on Nobody's own defences, with values that are invented here: does the checker find what is planted, and does a signed
file that was touched still open anything? It needs no machine, so it can be run at any time, and after every update."""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import random
import secrets
import subprocess
import tempfile
import time
import urllib.parse
from collections.abc import Callable
from pathlib import Path

from .desk import Desk, parser
from .errors import Inconclusive, Refused
from .release import signed
from .store import Records

PAGE, SIZE, EACH = 4096, 8 << 20, 40
KEPT = 30


def records(home: Path) -> Records:
    return Records(home / "challenges", "challenge")


def person(pick: random.Random) -> str:
    word = lambda n: "".join(pick.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(n))  # noqa: E731
    return f"{word(6)}.{word(8)}@{word(6)}.test"


FORMS: list[tuple[str, Callable[[str], bytes], bool, bool]] = [
    # What it is, how it is written, whether it lies across two pages, and whether the checker says that it knows it.
    ("as plain text", str.encode, False, True),
    ("across the edge of two pages", str.encode, True, True),
    ("in capital letters", lambda v: v.upper().encode(), False, True),
    ("as UTF-16", lambda v: b"-" + v.encode("utf-16le"), False, True),
    ("in base64", lambda v: base64.b64encode(b"{" + v.encode() + b"}x"), False, True),
    ("in hexadecimal", lambda v: v.encode().hex().encode(), False, True),
    ("URL-encoded", lambda v: urllib.parse.quote(v, safe="").encode(), False, True),
    ("inside JSON", lambda v: json.dumps({"a": v}).encode(), False, True),
    ("compressed", lambda v: gzip.compress(v.encode() * 3), False, False),
    ("backwards", lambda v: v[::-1].encode(), False, False),
]


def checker(program: Path, pick: random.Random) -> list[dict]:
    people = [person(pick) for _ in range(EACH)]
    values = "".join(json.dumps({"id": f"v{n}", "kind": "email", "value": base64.b64encode(v.encode()).decode()}) + "\n" for n, v in enumerate(people)).encode()
    near = [v[:3] + chr(ord(v[3]) ^ 1) + v[4:] for v in people]

    def found(form: Callable[[str], bytes], texts: list[str], edges: bool) -> int:
        data, room = bytearray(pick.randbytes(SIZE)), SIZE // len(texts) // PAGE * PAGE
        for n, text in enumerate(texts):
            made = form(text)
            at = n * room + (PAGE - pick.randrange(1, len(made)) if edges else pick.randrange(room - len(made)))
            data[at : at + len(made)] = made
        with tempfile.NamedTemporaryFile() as image:
            image.write(data)
            image.flush()
            done = subprocess.run([str(program), "disk", image.name], input=values, capture_output=True, check=False)
        try:
            told = json.loads(done.stdout)
        except ValueError:
            raise Inconclusive("the checker gave no answer") from None
        if told["pages_read"] != told["pages"] or (done.returncode == 0) != (told["matches"] == 0 and told["splits_unresolved"] == 0):
            raise Inconclusive("the checker contradicts itself")
        return told["matches"]

    out = []
    for what, form, edges, known in FORMS:
        real, wrong = found(form, people, edges), found(form, near, edges)
        out.append({"of": "checker", "what": f"{EACH} customer values hidden {what}", "tried": EACH, "caught": real, "false_alarms": wrong, "stood": real == EACH and wrong == 0 if known else None})
    return out


def proof(desk: Desk, job: str, pick: random.Random) -> list[dict]:
    """Everything that somebody could do to a signed file, asked of the program that judges it."""
    path = desk.jobs / f"{job}.proof"
    if not path.exists():
        raise Refused(f"{job} has no signed file")
    good, told = path.read_bytes(), signed(path)

    def judged(what: bytes, *more: str) -> int:
        with tempfile.NamedTemporaryFile(suffix=".proof") as file:
            file.write(what)
            file.flush()
            return subprocess.run([str(desk.judge), "verify", file.name, "--trust", str(desk.trust), *more], capture_output=True, check=False).returncode

    at = str(told["made_at"] + 1)
    if judged(good, "--at", at) not in (0, 3):
        raise Refused(f"the signed file of {job} is not genuine as it is")
    body, _, last = good.rstrip(b"\n").rpartition(b"\n")
    with tempfile.TemporaryDirectory() as folder:
        other = Path(folder, "other.key")
        subprocess.run([str(desk.judge), "key", str(other)], check=True, capture_output=True)
        forged = subprocess.run([str(desk.judge), "sign", str(other)], input=body, capture_output=True, check=True).stdout
    places = sorted({0, len(good) - 1, *pick.sample(range(len(good)), min(60, len(good)))})
    flipped = [judged(good[:n] + bytes([good[n] ^ 1]) + good[n + 1 :], "--at", at) for n in places]
    tries = [
        (f"one byte changed, at {len(places)} places", len(places), sum(c == 1 for c in flipped)),
        ("signed again with a stranger's key", 1, int(judged(forged, "--at", at) == 1)),
        ("the signature taken off", 1, int(judged(body + b"\n", "--at", at) == 1)),
        ("a line added at the end", 1, int(judged(good + b"x\n", "--at", at) == 1)),
        ("used after its time was over", 1, int(judged(good, "--at", str(told["expires_at"])) == 3)),
        ("used for another policy", 1, int(judged(good, "--at", at, "--policy", secrets.token_hex(32)) == 3)),
    ]
    with tempfile.NamedTemporaryFile("w", suffix=".revoked") as gone:
        gone.write(job + "\n")
        gone.flush()
        tries.append(("used after it was revoked", 1, int(judged(good, "--at", at, "--revoked", gone.name) == 3)))
    return [{"of": "signed file", "what": what, "tried": tried, "caught": caught, "false_alarms": 0, "stood": tried == caught} for what, tried, caught in tries]


def all_of_it(desk: Desk, job: str | None) -> dict:
    pick, began = random.Random(secrets.token_bytes(16)), time.time()
    rows = checker(desk.programs / "nobody-check", pick) + (proof(desk, job, pick) if job else [])
    one = {"name": f"{int(began)}-{secrets.token_hex(2)}", "at": int(began), "job": job, "stood": all(r["stood"] is not False for r in rows), "rows": rows, "seconds": round(time.time() - began, 1)}
    kept = records(desk.home)
    kept.add(one)
    for old in sorted(r["name"] for r in kept.all())[:-KEPT]:
        kept.remove(old)
    return one


def commands(do: argparse._SubParsersAction) -> None:
    then = parser(do, "challenge", "attack Nobody's own defences with invented values, and see whether they stand")
    then.add_parser("run", help="the checker, and a job's signed file if one is named").add_argument("job", nargs="?")
    then.add_parser("list", help="the last ones")


def run(given: argparse.Namespace, desk: Desk) -> int:
    if given.then == "list":
        there = sorted(records(desk.home).all(), key=lambda r: -r["at"])
        desk.answer({"challenges": there}, "\n".join(f"{r['name']}  {'stood' if r['stood'] else 'FELL'}  {r['job'] or 'the checker alone'}" for r in there) or "none yet")
        return 0
    one = all_of_it(desk, given.job)
    desk.note("challenge", given.job or "checker", "stood" if one["stood"] else "FELL")
    words = [f"{'stood  ' if r['stood'] else 'unknown' if r['stood'] is None else 'FELL   '} {r['caught']:3} of {r['tried']:3}  {r['what']}" for r in one["rows"]]
    desk.answer(one, "\n".join([*words, "unknown: a form that the checker does not claim to know, measured so that nobody takes it for covered"]))
    return 0 if one["stood"] else 1
