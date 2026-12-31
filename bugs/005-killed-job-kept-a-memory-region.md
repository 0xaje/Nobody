# A job killed while it took digests left a memory region that recovery did not remove

**Where:** Nobody\
**Version:** Nobody, before the commit that adds this file; virtax 0.1.29\
**Server:** Boxd machine, 8 processors, 32 GiB, Ubuntu 24.04, kernel 6.18.0-boxd7, KVM (nested)\
**How serious:** minor: memory stays in use until virtax's worker restarts. Nothing was released

**What we ran:** `tests/live/killed.py`, which kills a job at each of its stages and then runs `nobody recover`.

**What we expected:** nothing of the job is left.

**What happened:** one region of virtax's host module was left, that `nobody-sever hold` had made to read the frozen memory. In a separate trial it was still there 40 seconds after its machine was removed.

**How often:** when the kill falls while the region is held.

**Cause:** confirmed. the region is ours and not a machine's, so virtax removes it with no machine. Recovery knew only machines, points, disks and networks.

**Our fix:** the job's id is part of the name of the region's own layer. Recovery finds such regions by it and lets go of them.

**Test that proves it is solved:** `tests/live/killed.py`, in the stage "take the artifact's digests", and killing `nobody open` at three moments; unit tests in `tests/unit/test_evidence.py`.

**Status:** fixed, and its test on real virtax is running
