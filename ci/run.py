#!/usr/bin/env python3
"""One check in a CI job, on a machine of yours where virtax runs: take a verified copy of production, open it as a sealed
machine, run your test against that, and always remove it.

    ci/run.py --policy privacy.yaml --test try-the-fix.sh [--fresh] [--out FOLDER]

The test is given the machine in NOBODY_MACHINE, and says by its exit code whether it passed. The newest copy that was made
under this very policy, and is still valid, is used again; without one, or with --fresh, a new one is made first.
Exit codes: 0 the test passed; 1 it failed; 2 used wrongly; 3 there is no copy that may be used, so nothing was tested.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def nobody(command: list[str], *what: str) -> tuple[int, dict]:
    done = subprocess.run([*command, "--json", *what], stdout=subprocess.PIPE, text=True, check=False)
    try:
        return done.returncode, json.loads(done.stdout)
    except ValueError:
        return done.returncode or 3, {}


def usable(command: list[str], jobs: Path, policy: Path) -> Path | None:
    """The newest signed file that the independent program accepts for this very policy."""
    _, told = nobody(command, "copies")
    for copy in reversed(told.get("copies", [])):
        file = jobs / f"{copy['job']}.proof"
        if nobody(command, "proof", "verify", str(file), "--policy", str(policy))[0] == 0:
            return file
    return None


def main() -> int:
    asked = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    asked.add_argument("--policy", type=Path, required=True)
    asked.add_argument("--test", type=Path, required=True)
    asked.add_argument("--fresh", action="store_true", help="make a new copy even if a valid one exists")
    asked.add_argument("--out", type=Path, help="put the signed file and the report here")
    asked.add_argument("--jobs", type=Path, default=Path.home() / ".nobody/jobs")
    asked.add_argument("--nobody", default="nobody", help="the command, if it is not on the path")
    given = asked.parse_args()
    for path in (given.policy, given.test):
        if not path.is_file():
            asked.error(f"there is no file {path}")
    # A CI that cancels a job sends this. As an error it goes through `finally`, and the machine is removed.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(3))
    command = [*given.nobody.split(), "--jobs", str(given.jobs)]
    lines, began, code, machine = ["### Nobody", ""], time.monotonic(), 3, {}

    def say(line: str) -> None:
        print(line, flush=True)
        lines.append(f"- {line}")

    try:
        proof = None if given.fresh else usable(command, given.jobs, given.policy)
        if proof:
            say(f"copy: {proof.stem}, made earlier under this policy")
        else:
            done, told = nobody(command, "make", "--policy", str(given.policy), "--replace")
            for one in (told.get("regression") or {}).get("found", []):
                if one["how"] != "told":
                    say(f"{'worse' if one['how'] == 'worse' else 'new, look at it'}: {one['text']}")
            if done:
                say(f"no copy: {told.get('result', 'the command failed')}: {told.get('why', 'see the log')}")
                return code
            proof = Path(told["proof"])
            say(f"copy: {told['job']}, made now and verified")
        done, machine = nobody(command, "open", str(proof))
        if done:
            say(f"not opened: {machine.get('why', 'the command failed')}")
            return code
        say(f"opened after {time.monotonic() - began:.0f} s, sealed")
        test = subprocess.run([str(given.test.resolve())], env=os.environ | {"NOBODY_MACHINE": machine["opened"]}, check=False)
        code = 0 if test.returncode == 0 else 1
        say(f"test: {'passed' if code == 0 else f'FAILED with {test.returncode}'}")
        if given.out:
            given.out.mkdir(parents=True, exist_ok=True)
            (given.out / proof.name).write_bytes(proof.read_bytes())
            nobody(command, "report", str(proof), "--out", str(given.out / f"{proof.stem}.html"))
        return code
    except OSError as why:
        # Python would end with 1, which here says that the test failed.
        say(f"nothing was tested: {why}")
        return 3
    finally:
        if machine.get("opened"):
            left = nobody(command, "close", machine["job"])[0]
            say("the machine was removed" if left == 0 else "the machine is still there: run `nobody recover`")
        if out := os.environ.get("GITHUB_OUTPUT"):
            with open(out, "a", encoding="utf-8") as file:
                file.write(f"result={ {0: 'passed', 1: 'failed'}.get(code, 'untested')}\n")
        if page := os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(page, "a", encoding="utf-8") as file:
                file.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    sys.exit(main())
