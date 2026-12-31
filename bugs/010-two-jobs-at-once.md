# A job cut off another one that ran at the same time

**Where:** Nobody\
**Version:** Nobody, commit 20ae64f; virtax 0.1.29\
**Server:** Boxd machine, 8 processors, 32 GiB, Ubuntu 24.04, kernel 6.18.0-boxd7, KVM (nested)\
**How serious:** medium: nothing wrong was released, but a good job was lost

**What we ran:** two jobs side by side on one machine: `tests/live/planted.py` for the help desk with SQLite and for the one with MySQL.

**What we expected:** both end as they do alone.

**What happened:** the MySQL job ended inconclusive while it cleaned: "the machine's worker, or init in the machine, does not answer". It released nothing and cleared up.

**How often:** whenever one job separates its memory while another one asks virtax for something. Seen once.

**Cause:** confirmed in virtax's log. After it merges memory, a job restarts `virtax-worker`, which takes the new chain only when it starts. The worker got that signal at 18:26:56 from the SQLite job, and ended what the MySQL job was running in its machine. The service of `nobody serve` started one job at a time; two commands did not know of each other.

**Our fix:** one lock for the machine (`engine/nobody/turn.py`). A second command waits. The kernel gives the lock back when a program is killed.

**Test that proves it is solved:** `tests/unit/test_turn.py`, and `planted.py` for both again, started at the same time.

**Status:** fixed; being repeated
