# A password stayed in memory inside a base64 sign-in header

**Where:** Nobody\
**Version:** Nobody before a8bdb9a; virtax 0.1.29\
**Server:** Boxd machine, 4 to 8 processors, 16 to 32 GiB, Ubuntu 24.04, kernel 6.18.0-boxd7, KVM (nested)\
**How serious:** data left in the copy. The outside check found it, and the copy was refused

**What we ran:** three whole jobs on virtax 0.1.29.

**What we expected:** 0 listed values in memory after cleaning.

**What happened:** one job was refused: the API token was in memory inside the base64 text of an HTTP Basic header.

**How often:** 1 of 3 jobs.

**Cause:** confirmed. the cleaner replaced a value only as plain text. In base64 it is mixed with the name before it, and has three forms.

**Our fix:** the cleaner replaces the encoded forms too.

**Test that proves it is solved:** unit tests in `crates/clean/src/swap.rs`; 7 of 7 cleanings with 0 matches after it.

**Status:** solved
