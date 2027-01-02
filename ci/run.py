#!/usr/bin/env python3
"""One check in a CI job, on a machine of yours where virtax runs: take a verified copy of production, open it as a sealed
machine, run your test against that, and always remove it.

    ci/run.py --policy privacy.yaml --test try-the-fix.sh [--fresh] [--wait MINUTES] [--out FOLDER]
    ci/run.py --policy privacy.yaml --test try-the-fix.sh --environment pr-12     a machine that stays, for a pull request
    ci/run.py --remove pr-12                                                      when the pull request is closed

The test is given the machine in NOBODY_MACHINE, and says by its exit code whether it passed. The newest copy that was made
under this very policy, and is still valid, is used again; without one, or with --fresh, a new one is made first. Where the
policy asks for another person's approval, --wait says how long to wait for it; without it, nothing is opened.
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


def opened(command: list[str], proof: Path, name: str | None, hours: int, until: float, say) -> tuple[int, dict, list[str]]:
    """A machine of the copy, and the command that removes it. The environment of that NAME is used again when it is there."""
    asked = False
    while True:
        if name:
            code, told = nobody(command, "workspace", "new", name, "--from", proof.stem, "--hours", str(hours))
            told = told | {"opened": told.get("machine")}
        else:
            code, told = nobody(command, "open", str(proof))
        if code == 0 or "approved" not in str(told.get("why")) or time.monotonic() > until:
            return code, told, ["workspace", "remove", name] if name else ["close", str(told.get("job"))]
        if not asked:
            say(f"waiting for somebody's approval: nobody approve {proof.stem}")
        asked = True
        time.sleep(min(15, max(0.1, until - time.monotonic())))


def there(command: list[str], name: str) -> dict | None:
    _, told = nobody(command, "workspace", "list")
    return next((w for w in told.get("workspaces", []) if w["name"] == name and not w["over"]), None)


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
    asked.add_argument("--policy", type=Path)
    asked.add_argument("--test", type=Path)
    asked.add_argument("--fresh", action="store_true", help="make a new copy even if a valid one exists")
    asked.add_argument("--out", type=Path, help="put the signed file and the report here")
    asked.add_argument("--jobs", type=Path, default=Path.home() / ".nobody/jobs")
    asked.add_argument("--nobody", default="nobody", help="the command, if it is not on the path")
    asked.add_argument("--environment", help="a machine of this name that stays after the test, and is used again")
    asked.add_argument("--hours", type=int, default=24, help="how long such a machine may stay")
    asked.add_argument("--remove", metavar="NAME", help="remove the environment of this name, and do nothing else")
    asked.add_argument("--wait", type=float, default=0, help="minutes to wait for an approval")
    given = asked.parse_args()
    if given.remove:
        command = [*given.nobody.split(), "--jobs", str(given.jobs)]
        code, told = nobody(command, "workspace", "list")
        if code:
            print("NOT REMOVED: the list of environments could not be read")
            return 1
        if not any(w["name"] == given.remove for w in told["workspaces"]):
            print(f"there is no environment {given.remove}")
            return 0
        code = nobody(command, "workspace", "remove", given.remove)[0]
        print(f"{given.remove}: " + ("removed" if code == 0 else "NOT REMOVED"))
        return 1 if code else 0
    if not given.policy or not given.test:
        asked.error("--policy and --test are needed")
    for path in (given.policy, given.test):
        if not path.is_file():
            asked.error(f"there is no file {path}")
    # A CI that cancels a job sends this. As an error it goes through `finally`, and the machine is removed.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(3))
    command = [*given.nobody.split(), "--jobs", str(given.jobs)]
    lines, began, code, machine, away = ["### Nobody", ""], time.monotonic(), 3, {}, []

    def say(line: str) -> None:
        print(line, flush=True)
        lines.append(f"- {line}")

    try:
        kept = there(command, given.environment) if given.environment else None
        if kept and given.fresh:
            nobody(command, "workspace", "remove", given.environment)
            kept = None
        proof = given.jobs / f"{kept['copy']}.proof" if kept else None if given.fresh else usable(command, given.jobs, given.policy)
        if kept:
            say(f"environment: {given.environment}, which was there already, from the copy {proof.stem}")
        elif proof:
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
        if kept:
            done, machine = nobody(command, "workspace", "wake", given.environment) if kept.get("asleep") else (0, {})
            machine = {"opened": kept["machine"]}
        else:
            done, machine, away = opened(command, proof, given.environment, given.hours, time.monotonic() + given.wait * 60, say)
        if done:
            why, machine = machine.get("why") or "the command failed", {}
            say(f"not opened: {why}")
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
        if machine.get("opened") and given.environment:
            say(f"the environment {given.environment} stays, for at most {given.hours} hours: nobody workspace shell {given.environment}")
        elif machine.get("opened"):
            left = nobody(command, *away)[0]
            say("the machine was removed" if left == 0 else "the machine is still there: run `nobody recover`")
        if out := os.environ.get("GITHUB_OUTPUT"):
            with open(out, "a", encoding="utf-8") as file:
                file.write(f"result={ {0: 'passed', 1: 'failed'}.get(code, 'untested')}\n")
        if page := os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(page, "a", encoding="utf-8") as file:
                file.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    sys.exit(main())
