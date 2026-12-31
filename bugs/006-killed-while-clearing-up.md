# A job killed after its end, while it cleared up, was not recovered

**Where:** Nobody\
**Version:** Nobody, before the commit that adds this file; virtax 0.1.29\
**Server:** Boxd machine, 8 processors, 32 GiB, Ubuntu 24.04, kernel 6.18.0-boxd7, KVM (nested)\
**How serious:** minor: machines, disks and networks stay, all sealed. What was released was verified

**What we ran:** the same test. In its last stage the kill came just after the job had finished.

**What we expected:** `nobody recover` removes what the finished job no longer needs.

**What happened:** it said "nothing to recover", and 23 things were left.

**How often:** always, when a finished job is killed before it has cleared up. `nobody open` and `nobody detect` had no journal at all, so nothing they left could be found.

**Cause:** confirmed. recovery looked only at journals that said "running".

**Our fix:** the journal says whether the job has cleared up, and what must stay. All three commands write one before they make anything.

**Test that proves it is solved:** `tests/live/killed.py`, in the case "clearing up": the released copy stays, the rest goes. The same after killing `nobody open`.

**Status:** fixed, and its test on real virtax is running
