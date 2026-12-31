"""A policy that asks for approval: the verified copy opens only after another person than its maker has approved it.

Run where virtax runs, from the engine's folder:   PYTHONPATH=. python ../tests/live/approval.py POLICY
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main(path: Path) -> bool:
    folder, passed = Path(tempfile.mkdtemp()), []
    text = path.read_text(encoding="utf-8")
    asked = path.with_name(f"approval-{os.getpid()}.yaml")
    assert "separate_from_source: true" in text
    asked.write_text(text.replace("separate_from_source: true", "separate_from_source: true, approval: true"), encoding="utf-8")

    def nobody(person: str, *what: str) -> tuple[int, dict]:
        env = os.environ | {"NOBODY_PERSON": person, "NOBODY_HOME": str(folder)}
        done = subprocess.run([sys.executable, "-m", "nobody", "--json", *what], capture_output=True, text=True, check=False, env=env)
        return done.returncode, json.loads(done.stdout or "{}")

    def expect(what: str, met: bool, told: object = "") -> None:
        passed.append(met)
        print("ok    " if met else "FAILED", what, "" if met else told, flush=True)

    try:
        code, made = nobody("ada", "make", "--policy", str(asked))
        expect("a copy is made and verified", code == 0, made)
        code, told = nobody("ada", "open", made["proof"])
        expect("it does not open without approval", code == 3 and "approved" in told["why"], told)
        code, told = nobody("ada", "approve", made["job"])
        expect("who had it made cannot approve it", code == 1, told)
        code, told = nobody("bob", "approve", made["job"])
        expect("somebody else can", code == 0 and told["person"] == "bob", told)
        code, told = nobody("ada", "open", made["proof"])
        expect("then it opens", code == 0 and told["opened"], told)
        expect("and closes", code == 0 and nobody("ada", "close", told["job"])[0] == 0)
        nobody("bob", "revoke", made["job"])
        expect("revoked: approved or not, it stays shut", nobody("ada", "open", made["proof"])[0] == 3)
    finally:
        asked.unlink(missing_ok=True)
    return all(passed)


if __name__ == "__main__":
    good = main(Path(sys.argv[1]))
    print("PASSED" if good else "FAILED")
    sys.exit(0 if good else 1)
