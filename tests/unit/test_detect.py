import re

import pytest

from types import SimpleNamespace

from nobody.detect import CARD, EMAIL, PHONE, iban, look, luhn, named_like_a_person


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


def found(table, column, values, wanted=("email", "phone", "card", "name", "iban", "ssn", "address", "birth")):
    database = SimpleNamespace(columns=lambda: [(table, column)], everything=lambda t, c: values)
    return {s.kind: (s.rows, s.sure) for s in look(database, wanted)[0]}


def test_accounts_and_social_security_numbers():
    assert iban("GB82 WEST 1234 5698 7654 32") and not iban("GB82 WEST 1234 5698 7654 33") and not iban("GB82")
    assert found("t", "x", ["to GB82 WEST 1234 5698 7654 32, thanks"])["iban"] == (1, "high")
    assert found("t", "x", ["078-05-1120"]) == {"ssn": (1, "high")} and found("t", "x", ["2026-12-31"]) == {}


@pytest.mark.parametrize("text", ["12 Baker Street, London", "Hauptstraße 5", "7 rue Cler", "Calle Mayor 12", "221B Abbey Rd"])
def test_addresses(text):
    assert found("t", "x", [text]) == {"address": (1, "high")}


@pytest.mark.parametrize("text", ["3 Large Lamps", "on the way 5", "Page 12 of 30", "Platz"])
def test_what_is_no_address(text):
    assert found("t", "x", [text]) == {}


def test_names_by_their_values_need_most_of_the_column():
    people = ["Emma Stone", "Paul Obi", "Lisa van Dam", "Mr. Mark Hall", "Obi, Adam"]
    assert found("t", "x", people) == {"name": (5, "medium")}
    assert found("t", "x", people[:4]) == {} and found("t", "x", people + ["Blue Lamp"] * 6) == {}


def test_a_column_called_birth_or_address_is_told_by_its_name_alone():
    assert found("users", "dateOfBirth", ["1970-01-01"] * 30) == {"birth": (30, "medium")}
    assert found("users", "postal_code", ["10115"]) == {"address": (1, "medium")}
    assert found("users", "email_address", ["x"]) == {"email": (1, "medium")} and found("t", "birthday_offers", ["x"]) == {}


def test_only_the_kinds_that_are_wanted():
    assert found("users", "dob", ["078-05-1120"], ("email",)) == {}


def test_a_column_called_phone_is_one_in_any_form():
    assert found("users", "mobile", ["08035550142"]) == {"phone": (1, "medium")} and found("t", "x", ["08035550142"]) == {}
    assert found("users", "nationalId", ["12345678901"]) == {"ssn": (1, "medium")} and found("t", "pan_size", ["1"]) == {}
    assert found("t", "x", ["212-555-0142"]) == {"phone": (1, "high")}
