# A refused `nobody open` left a disk behind and did not say so

**Where:** Nobody\
**Version:** Nobody, before the commit that adds this file; virtax 0.1.29\
**Server:** Boxd machine, 4 to 8 processors, 16 to 32 GiB, Ubuntu 24.04, kernel 6.18.0-boxd7, KVM (nested)\
**How serious:** minor: room is used up, and it was silent

**What we ran:** `tests/live/proof.py`, which opens copies whose signed digests are wrong.

**What we expected:** nothing is left on the cluster after a refusal.

**What happened:** one disk named `job-...-release` was still there.

**How often:** 1 of 3 refused opens.

**Cause:** confirmed. virtax holds a disk for a moment after it was unplugged, and refuses to remove it meanwhile. The command tried once, and dropped the list of what it could not remove.

**Our fix:** removal is tried again for up to 30 s, and what is still left is printed.

**Test that proves it is solved:** `tests/live/proof.py` now compares all machines, disks, points and networks before and after.

**Status:** solved
