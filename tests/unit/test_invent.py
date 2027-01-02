import random

import pytest
from nobody.invent import CannotInvent, pairs

EMAILS = sorted({f"{a}.{b}{n:02d}@shop-mail.example" for n, (a, b) in enumerate(
    (random.Random(1).choice(["amara", "bashir", "efe"]), random.Random(n).choice(["eze", "sanusi"])) for n in range(90))})


def test_order_length_and_uniqueness_are_kept():
    made = pairs(EMAILS, "email", ordered=True, avoid=EMAILS)
    new = [made[old] for old in EMAILS]
    assert new == sorted(new)
    assert len(set(new)) == len(EMAILS)
    assert all(len(a) == len(b) for a, b in made.items())
    assert not set(new) & set(EMAILS)


def test_with_a_key_an_ordered_column_is_the_same_again():
    """Its rising code was once drawn anew in each job, key or no key."""
    key = bytes(range(32))
    first = pairs(EMAILS, "email", ordered=True, avoid=EMAILS, key=key)
    assert pairs(EMAILS, "email", ordered=True, avoid=EMAILS, key=key) == first
    assert list(first.values()) == sorted(first.values())
    assert pairs(EMAILS, "email", ordered=True, avoid=EMAILS, key=b"x" * 32) != first
    assert pairs(EMAILS, "email", ordered=True, avoid=EMAILS) != first


def test_an_invented_email_can_receive_nothing():
    assert all(new.endswith(".test") for new in pairs(EMAILS, "email", ordered=False, avoid=[]).values())


def test_the_shape_is_kept():
    new = pairs(["Ngozi Eze-Obi", "+15550001234"], "text", ordered=False, avoid=[])
    assert new["Ngozi Eze-Obi"][5] == " " and new["Ngozi Eze-Obi"][9] == "-" and new["Ngozi Eze-Obi"][0].isupper()
    assert new["+15550001234"][0] == "+" and new["+15550001234"][1:].isdigit()


@pytest.mark.parametrize("values,ordered", [(["Ngọzi"], False), (["1amara@example.test"], True), (["a", "a"], True)])
def test_what_cannot_be_kept_is_refused_without_the_value(values, ordered):
    with pytest.raises(CannotInvent) as said:
        pairs(values, "text", ordered=ordered, avoid=[])
    assert values[0] not in str(said.value) or values[0] == "a"
