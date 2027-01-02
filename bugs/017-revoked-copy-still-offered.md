# A revoked copy was still offered as one that can be used

**Where:** Nobody, the library: `nobody copy list`, `nobody copies`, the web application\
**Version:** Nobody, commits up to 2 January\
**Server:** Boxd, 8 processors, 32 GB, virtax 0.1.29\
**How serious:** middle: it could not be opened, but was shown as if it could, and it stood in the way of an older good copy

**What we ran:** "Revoke" on the page of a verified job, and then the library and the overview.

**What we expected:** the copy is marked as revoked, and not counted among those that can be used.

**What happened:** the job's own page said "Revoked". The library offered the copy as one "that can be opened now", with "Work in it", and the overview counted it.

**How often:** always.

**Cause:** the list of copies was made from the journals and the signed files. What is revoked stands in a file of its own, which only the check before opening read. For the same reason a machine's or a copy's name meant the newest copy even when that one was revoked, and a schedule that renews copies would have renewed it.

No revoked copy was opened: every way in goes through the check of the signed file, which refuses it.

**Our fix:** the list itself says which are revoked. They are shown as such, not offered and not renewed, and a name means the newest one that is not revoked.

**Test that proves it is solved:** `test_a_revoked_copy_is_shown_as_such_and_a_name_does_not_mean_it` in `tests/unit/test_library.py`.
