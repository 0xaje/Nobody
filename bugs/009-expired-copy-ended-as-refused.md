# Opening an expired copy ended with 1, where our own description says 3

**Where:** Nobody, `nobody open`\
**Version:** Nobody, commit 720fcab; virtax 0.1.29\
**Server:** Boxd machine, 8 processors, 32 GiB, Ubuntu 24.04, kernel 6.18.0-boxd7, KVM (nested)\
**How serious:** minor: the copy was not opened, as it should be; only the exit code was wrong

**What we ran:** `tests/live/daily.py`: a copy valid for 3 minutes, and `nobody open` on its signed file after that.

**What we expected:** exit code 3, "inconclusive, expired or revoked", as `nobody proof verify` gives for the same file.

**What happened:** exit code 1, "refused, or a proof that was changed".

**How often:** always.

**Cause:** confirmed. `release.give` raised the same error for a changed file and for a genuine one that allows no release.

**Our fix:** a genuine file that allows no release is inconclusive, a changed one is refused.

**Test that proves it is solved:** `tests/unit/test_evidence.py`, and `tests/live/daily.py`.

**Status:** fixed; being repeated
