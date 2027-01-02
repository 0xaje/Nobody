# The signed file said "done" where it should say what the machine held

**Where:** Nobody\
**Version:** Nobody, commits after the 100 runs of 2 January up to 670dd2e; virtax 0.1.29\
**Server:** Boxd machine, 8 processors, 32 GiB, Ubuntu 24.04, KVM (nested)\
**How serious:** medium: the signed file lacked a result. No check was weaker, as the comparison and its refusals use the data itself

**What we ran:** `tests/live/group.py`, which reads how many messages waited in Redis.

**What we expected:** the numbers of rows, queues, files, programs and ports, before and after cleaning.

**What happened:** `"state": {"before": "done", "after": "done"}`.

**How often:** always.

**Cause:** a stage wrote this summary in its entry under the name `state`. That is also the name of the stage's own progress, which is set to "done" at its end.

**Our fix:** the summary is called `holds`. A stage that writes over its own name or progress now fails, so the same mistake cannot pass in silence.

**Test that proves it is solved:** `test_what_the_machine_held_is_in_the_evidence` in `tests/unit/test_evidence.py`, and `tests/live/group.py`.

**Status:** solved
