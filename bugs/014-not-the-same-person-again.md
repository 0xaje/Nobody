# With `repeat: true`, a customer's invented email was another one in the next copy

**Where:** Nobody\
**Version:** Nobody, commits up to 2 January; virtax 0.1.29\
**Server:** Boxd machine, 8 processors, 32 GiB, Ubuntu 24.04, KVM (nested)\
**How serious:** low: no real value was left, but the option did not do what it says

**What we ran:** `tests/live/options.py`: two copies of the help desk, one after the other, with `invent: {repeat: true}`.

**What we expected:** the same 200 invented people in both.

**What happened:** other emails in the second copy.

**How often:** in every column with an ordered index. Others were right, and the unit test tried only such a one.

**Cause:** in a column with an index, the first letters are a rising code, so that the invented values sort as the real ones did. That code was drawn at random even with the key.

**Our fix:** the code follows from the key and the column's values. What this cannot do is in `LIMITS.md`: when a customer is added or removed, those first letters change.

**Test that proves it is solved:** `test_with_a_key_an_ordered_column_is_the_same_again` in `tests/unit/test_invent.py`, and `tests/live/options.py`.

**Status:** solved
