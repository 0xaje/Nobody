import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

# In place of the command: answers from a file, and writes down what it was asked.
NOBODY = """
import json, pathlib, sys
here = pathlib.Path(sys.argv[0]).parent
args = sys.argv[sys.argv.index("--json") + 1:]
with open(here / "asked", "a") as file: file.write(" ".join(args[:2]) + "\\n")
says = json.loads((here / "says.json").read_text())
code, said = says.get(" ".join(args[:2]), says.get(args[0], [0, {}]))
if said.get("then"): (here / "says.json").write_text(json.dumps(says | said.pop("then")))
print(json.dumps(said)); sys.exit(code)
"""


@pytest.fixture
def ci(tmp_path):
    (tmp_path / "nobody.py").write_text(NOBODY)
    (tmp_path / "policy.yaml").write_text("")
    (tmp_path / "old.proof").write_text("old")
    (tmp_path / "new.proof").write_text("new")
    test = tmp_path / "test.sh"

    def run(says, script="exit 0", *more, stop=False, asks=True):
        base = {"open": [0, {"opened": "mch_1", "job": "job-9"}], "make": [0, {"job": "new", "result": "verified", "proof": str(tmp_path / "new.proof")}]}
        (tmp_path / "says.json").write_text(json.dumps(base | says))
        test.write_text(f"#!/bin/sh\necho $NOBODY_MACHINE >{tmp_path}/tested\n{script}\n")
        test.chmod(0o755)
        for name in ("asked", "tested", "page", "output"):
            (tmp_path / name).unlink(missing_ok=True)
        command = [sys.executable, "ci/run.py", "--policy", str(tmp_path / "policy.yaml"), "--test", str(test), "--jobs", str(tmp_path), "--nobody", f"{sys.executable} {tmp_path / 'nobody.py'}", *more]
        one = subprocess.Popen(command, stdout=subprocess.PIPE, text=True, env=os.environ | {"GITHUB_STEP_SUMMARY": str(tmp_path / "page"), "GITHUB_OUTPUT": str(tmp_path / "output")})
        if stop:
            until = time.monotonic() + 10
            while not (tmp_path / "tested").exists() and time.monotonic() < until:
                time.sleep(0.05)
            one.send_signal(signal.SIGTERM)
        out = one.communicate(timeout=30)[0]
        return one.returncode, (tmp_path / "asked").read_text().split("\n")[:-1] if asks else [], out

    run.folder = tmp_path
    return run


OLD = {"copies": [0, {"copies": [{"job": "old"}]}]}


def test_a_valid_copy_is_used_again_and_the_machine_is_removed(ci):
    code, asked, _ = ci(OLD, "exit 0", "--out", str(ci.folder / "out"))
    assert code == 0 and (ci.folder / "tested").read_text() == "mch_1\n"
    assert not any(a.startswith("make") for a in asked) and asked[-1] == "close job-9"
    assert (ci.folder / "out/old.proof").read_text() == "old"
    assert "test: passed" in (ci.folder / "page").read_text()


def test_without_one_or_with_one_that_is_not_accepted_a_new_one_is_made(ci):
    for says, more in (({}, ()), (OLD | {"proof": [3, {}]}, ()), (OLD, ("--fresh",))):
        code, asked, _ = ci(says, "exit 0", *more)
        assert code == 0 and "make --policy" in asked


def test_a_failed_test_fails_and_the_machine_is_removed(ci):
    code, asked, out = ci(OLD, "exit 7")
    assert code == 1 and asked[-1] == "close job-9" and "FAILED with 7" in out


def test_no_copy_is_not_a_pass_and_nothing_is_tested(ci):
    for says in ({"make": [1, {"result": "refused", "why": "a value is left"}]}, OLD | {"open": [3, {"opened": None, "why": "expired"}]}):
        code, _, _ = ci(says)
        assert code == 3 and not (ci.folder / "tested").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="another way to stop")
def test_a_cancelled_run_removes_the_machine_too(ci):
    code, asked, _ = ci(OLD, "sleep 3", stop=True)
    assert code == 3 and asked[-1] == "close job-9"


def test_the_step_says_how_it_ended(ci):
    for says, script, code, word in ((OLD, "exit 0", 0, "passed"), (OLD, "exit 7", 1, "failed"), ({"make": [3, {"result": "inconclusive"}]}, "exit 0", 3, "untested")):
        assert ci(says, script)[0] == code and (ci.folder / "output").read_text() == f"result={word}\n"


def test_the_action_is_what_the_runner_can_read():
    yaml = pytest.importorskip("yaml")
    action = yaml.safe_load(Path("action.yml").read_text())
    [step] = action["runs"]["steps"]
    assert step["id"] == "run" and all("${{" not in line for line in step["run"].splitlines())
    run = yaml.safe_load(Path(".github/workflows/public-run.yml").read_text())
    for one in run["jobs"]["copy"]["steps"]:
        if one.get("uses") == "./":
            assert set(one["with"]) <= set(action["inputs"])


def test_without_the_command_nothing_was_tested(ci):
    code, _, out = ci(OLD, "exit 0", "--nobody", "/there/is/no/nobody", asks=False)
    assert code == 3 and "nothing was tested" in out and (ci.folder / "output").read_text() == "result=untested\n"


MADE = {"workspace list": [0, {"workspaces": []}], "workspace new": [0, {"name": "pr-7", "machine": "mch_7"}]}


def test_an_environment_stays_and_is_used_again(ci):
    code, asked, out = ci(OLD | MADE, "exit 1", "--environment", "pr-7")
    assert code == 1 and (ci.folder / "tested").read_text() == "mch_7\n" and "workspace new" in asked and "stays" in out
    assert not any(a in ("workspace remove", "close job-9") for a in asked)
    there = {"workspace list": [0, {"workspaces": [{"name": "pr-7", "over": False, "asleep": True, "copy": "old", "machine": "mch_8"}]}]}
    code, asked, _ = ci(OLD | there, "exit 0", "--environment", "pr-7")
    assert code == 0 and (ci.folder / "tested").read_text() == "mch_8\n" and "workspace wake" in asked and "workspace new" not in asked
    code, asked, _ = ci(OLD | MADE | there, "exit 0", "--environment", "pr-7", "--fresh")
    assert code == 0 and [a for a in asked if a.startswith(("workspace", "make"))][1:] == ["workspace remove", "make --policy", "workspace new"]


def test_an_environment_is_removed_when_it_is_there_and_it_is_said_when_that_fails(ci):
    there = {"workspace list": [0, {"workspaces": [{"name": "pr-7"}]}]}
    for says, code, removed in ((there, 0, True), (MADE, 0, False), (there | {"workspace remove": [1, {}]}, 1, True), ({"workspace list": [1, {}]}, 1, False)):
        got, asked, _ = ci(says, "exit 0", "--remove", "pr-7")
        assert got == code and ("workspace remove" in asked) == removed and not (ci.folder / "tested").exists()


def test_it_waits_for_an_approval_as_long_as_it_was_told(ci):
    waits = {"open": [3, {"opened": None, "why": "nobody has approved it yet, and its policy asks for that"}]}
    began = time.monotonic()
    code, asked, out = ci(OLD | waits, "exit 0", "--wait", "0.02")
    assert code == 3 and out.count("waiting for somebody") == 1 and asked.count("open " + str(ci.folder / "old.proof")) == 2 and time.monotonic() - began < 20
    code, _, out = ci(OLD | waits)
    assert code == 3 and "waiting" not in out and "approved" in out and not (ci.folder / "tested").exists()
    later = {"open": [3, waits["open"][1] | {"then": {"open": [0, {"opened": "mch_1", "job": "job-9"}]}}]}
    code, asked, _ = ci(OLD | later, "exit 0", "--wait", "0.02")
    assert code == 0 and asked[-1] == "close job-9"


def test_the_example_for_pull_requests_uses_what_the_action_takes():
    yaml = pytest.importorskip("yaml")
    inputs = set(yaml.safe_load(Path("action.yml").read_text())["inputs"])
    for one in yaml.safe_load(Path("ci/pull-request.yml").read_text())["jobs"]["environment"]["steps"]:
        assert set(one.get("with", {})) <= inputs
