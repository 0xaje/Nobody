# The disk check passed over values that a page header of Postgres's log cuts in two

**Where:** Nobody\
**Version:** Nobody before 06ba384; virtax 0.1.27\
**Server:** Boxd machine, 4 to 8 processors, 16 to 32 GiB, Ubuntu 24.04, kernel 6.18.0-boxd7, KVM (nested)\
**How serious:** wrong result: a copy could have been called clean

**What we ran:** a whole job, and then a closer look at one possible split on its disk.

**What we expected:** every listed value on the disk is found.

**What happened:** 5 values were on a disk that the check had called clean but for one possible split. 14 of 16 bytes of one of them were there, followed by 24 other bytes and then the last two.

**How often:** on each disk whose log had a record across the edge of a page.

**Cause:** confirmed. Postgres writes a header of 24 or 40 bytes at the start of each 8 KiB page of its log, also inside a record. The check joined pages, but not across those bytes.

**Our fix:** the checker and the cleaner each skip such a header, with code of their own (decision 10).

**Test that proves it is solved:** unit tests in `crates/check/src/scan.rs` and `crates/clean/src/swap.rs`; whole jobs since then.

**Status:** solved
