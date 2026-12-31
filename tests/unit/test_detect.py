import re

import pytest

from nobody.detect import CARD, EMAIL, PHONE, luhn, named_like_a_person


@pytest.mark.parametrize("text", ["+234 803 555 0142", "call (212) 555-0142 now", "0803 555 0142", "+31-20-5550142", "tel:+15550100199"])
def test_phones_are_seen(text):
    assert re.search(PHONE, text)


@pytest.mark.parametrize("text", ["2026-12-31 14:07:12", "10.64.0.12:9000", "1798726155", "v6.2.0", "550e8400-e29b-41d4-a716-446655440000"])
def test_other_numbers_are_no_phones(text):
    assert not re.search(PHONE, text)


def test_cards_need_the_right_last_digit():
    assert re.search(CARD, "paid with 4242 4242 4242 4242.") and luhn("4242 4242 4242 4242")
    assert not luhn("4242 4242 4242 4241") and not luhn("0000000000000000") and not luhn("42")


def test_emails_and_names():
    assert re.search(EMAIL, "<ada.n@shop.example.test>") and not re.search(EMAIL, "user@localhost")
    assert named_like_a_person("subscribers", "name") and named_like_a_person("orders", "customer_name")
    assert not named_like_a_person("lists", "name") and not named_like_a_person("templates", "filename")
