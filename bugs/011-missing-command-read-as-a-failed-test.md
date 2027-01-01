# The CI step said "your test failed" when nothing was tested

**Where:** Nobody\
**Version:** Nobody, commit 317557c\
**Server:** Boxd machine, 8 processors, 32 GiB, Ubuntu 24.04, kernel 6.18.0-boxd7, KVM (nested)\
**How serious:** low: it never passes anything, but it sends people looking for a mistake in the wrong place

**What we ran:** the shell lines of `action.yml` with `nobody:` naming a program that is not there.

**What we expected:** exit code 3: there was no copy, so nothing was tested.

**What happened:** a Python traceback and exit code 1, which here means that the test ran and failed.

**How often:** each time the command is missing or cannot be started.

**Cause:** Python ends with 1 on any error that nobody catches, and `ci/run.py` gives 1 a meaning of its own.

**Our fix:** `ci/run.py` catches it, says why, and ends with 3.

**Test that proves it is solved:** `tests/unit/test_ci.py`, `test_without_the_command_nothing_was_tested`

**Status:** solved
