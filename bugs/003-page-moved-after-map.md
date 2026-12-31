# An old password stayed in a page that moved after the map of used pages was made

**Where:** Nobody\
**Version:** Nobody before a8bdb9a; virtax 0.1.29\
**Server:** Boxd machine, 4 to 8 processors, 16 to 32 GiB, Ubuntu 24.04, kernel 6.18.0-boxd7, KVM (nested)\
**How serious:** data left in the copy. The outside check found it, and the copy was refused

**What we ran:** three whole jobs on virtax 0.1.29.

**What we expected:** 0 listed values in memory after cleaning.

**What happened:** one job was refused: virtax's agent in the guest held the old password in a page that was not on the map.

**How often:** 1 of 3 jobs.

**Cause:** confirmed. the map is made outside, before the command that uses it is started. Starting it makes the agent use new pages.

**Our fix:** rounds, each with a new map, until one finds nothing (decision 11), and the module also follows pages that moved.

**Test that proves it is solved:** 7 of 7 cleanings with 0 matches after it, and every job is checked from outside.

**Status:** solved
