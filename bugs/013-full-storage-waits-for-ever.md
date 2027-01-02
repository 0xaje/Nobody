# A job stood still when virtax's storage was full

**Where:** Nobody, which did not ask for room first\
**Version:** Nobody, commit 670dd2e; virtax 0.1.29\
**Server:** Boxd machine, 8 processors, 32 GiB, Ubuntu 24.04, KVM (nested); a pool of 40 GiB\
**How serious:** medium: nothing was released, but the job stood still for minutes with no word why

**What we ran:** `nobody together` for two shops of 2 GiB, beside two other machines.

**What we expected:** both copies, or a refusal that says what is missing.

**What happened:** the second job stood still while it wrote its new disk, until we stopped it.

**How often:** seen once, with 30 of 40 GiB used.

**Cause:** confirmed in virtax's log. virtax keeps part of its pool for new disks, points and memory, here 10 GiB. A disk that exists gets no more room beyond that, and the write in the machine waits for room instead of failing. This is how virtax means it to work, and not a mistake in virtax.

**Our fix:** a job first asks how much is free beside what virtax keeps, and is refused when that is less than the limit `free_storage` for each copy.

**Test that proves it is solved:** `test_a_job_needs_room_in_the_storage` in `tests/unit/test_work.py`.

**Status:** solved
