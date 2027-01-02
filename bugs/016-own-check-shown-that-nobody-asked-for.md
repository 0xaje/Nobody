# The verification page said "Yes" to two own checks that nobody had asked for

**Where:** Nobody, the web application, Verification centre\
**Version:** Nobody, commits up to 2 January\
**Server:** Boxd, 8 processors, 32 GB, virtax 0.1.29\
**How serious:** high for what the page is for: with own checks in the policy, the page said "Yes" whatever had been recorded

**What we ran:** a copy of the help desk, made by the web application, and then its page in the Verification centre. The policy names no own checks.

**What we expected:** no line about own checks.

**What happened:** two lines, "Your own check: source" and "Your own check: copy", both "Yes", with `{}` as what was seen.

**How often:** always.

**Cause:** the signed file keeps these checks for the source and for the copy. The page took those two words for the names of checks, and "Yes" was written in the page and not read from the file.

No copy was released wrongly: the engine refuses one whose own check fails, and the signed file, the report and the command line were right.

**Our fix:** one line for each script, and "Yes" only when the file says that it passed in both machines.

**Test that proves it is solved:** `test_an_own_check_is_shown_as_it_ended` in `tests/unit/test_web.py`.
