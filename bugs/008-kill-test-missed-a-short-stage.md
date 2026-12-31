# The kill test failed because it missed a stage that is over in 0.04 seconds

**Where:** Nobody's test, not the program\
**Version:** Nobody, commit d2b62c0; virtax 0.1.29\
**Server:** Boxd machine, 8 processors, 32 GiB, Ubuntu 24.04, kernel 6.18.0-boxd7, KVM (nested)\
**How serious:** minor: a false alarm

**What we ran:** `tests/live/killed.py`, all stages.

**What we expected:** the job is killed in "check the record", releases nothing and leaves nothing.

**What happened:** `FAILED killed in: check the record ... released 1 ... NOT HIT`. The job had finished, and had released a verified copy as it should. That copy stayed, so every later stage was counted as leaving the same 2 things.

**How often:** always, since that stage became so short.

**Cause:** confirmed. The test waited 0.3 seconds into each stage before it killed. This stage takes 0.04.

**Our fix:** no wait in the two shortest stages. A kill that still comes too late is not judged: what that job gave out is removed, and the stage is tried again.

**Test that proves it is solved:** `tests/live/killed.py` itself.

**Status:** fixed; being repeated
