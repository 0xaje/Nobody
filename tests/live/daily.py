"""Daily copies: a second copy takes the place of the first only when it has passed, and is itself removed when its time is
over. Two whole jobs, in a folder of their own.

Run where virtax runs, from the engine's folder:   PYTHONPATH=. python ../tests/live/daily.py POLICY
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import virtax


def main(client: virtax.Client, path: Path) -> bool:
    folder, passed = Path(tempfile.mkdtemp()), True
    theirs = {p.id for p in client.point.list()}
    short = path.with_name(f"daily-{os.getpid()}.yaml")

    def nobody(*what: str) -> tuple[int, dict]:
        done = subprocess.run([sys.executable, "-m", "nobody", "--json", "--jobs", str(folder), *what], capture_output=True, text=True, check=False)
        return done.returncode, json.loads(done.stdout or "{}")

    def expect(what: str, met: bool, told: object = "") -> None:
        nonlocal passed
        passed &= met
        print("ok    " if met else "FAILED", what, "" if met else told, flush=True)

    def ours() -> set[str]:
        return {p.id for p in client.point.list()} - theirs

    def make(span: str, **changed: str) -> tuple[int, dict]:
        text = re.sub(r"^expires_after: .*$", f"expires_after: {span}", path.read_text(encoding="utf-8"), flags=re.M)
        for old, new in changed.items():
            text = text.replace(old, new)
        short.write_text(text, encoding="utf-8")
        return nobody("make", "--policy", str(short), "--replace")

    try:
        code, first = make("24h")
        expect("the first copy is released", code == 0 and len(ours()) == 1, first)
        [old] = ours()
        # A field that is not there: refused early, and the copy of yesterday stays.
        code, told = make("24h", **{"fields:\n": "fields:\n  - nothing.here\n"})
        expect("a job that is refused leaves the old copy", code == 1 and ours() == {old} and told["replaced"] == [], told)
        code, second = make("3m")
        expect("a new one that passes takes its place", code == 0 and second["replaced"] == [first["job"]] and len(ours()) == 1 and old not in ours(), second)
        expect("before its time is over, nothing expires", nobody("expire")[1]["removed"] == [] and len(ours()) == 1)
        proof = json.loads(Path(second["proof"]).read_bytes().rstrip(b"\n").rpartition(b"\n")[0])
        time.sleep(max(0, proof["expires_at"] - time.time() + 1))
        code, told = nobody("expire")
        expect("after it, the copy is removed", told["removed"] == [second["job"]] and not ours(), told)
        expect("and does not open any more", nobody("open", second["proof"])[0] == 3)
    finally:
        short.unlink(missing_ok=True)
    return passed


if __name__ == "__main__":
    with virtax.Client() as asking:
        good = main(asking, Path(sys.argv[1]))
    print("PASSED" if good else "FAILED")
    sys.exit(0 if good else 1)
