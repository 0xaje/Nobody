import secrets
from dataclasses import dataclass

import pytest

from nobody import record
from nobody.errors import Refused


@dataclass
class Inside:
    env: dict
    args: tuple = ()


# Made up for each run. A password written here, even an invented one, looks like a leak to those who scan for them.
REAL, MADE = secrets.token_hex(8), secrets.token_hex(8)


def test_only_variables_that_hold_a_real_value_change():
    # One value begins with another, and must still be replaced as a whole.
    pairs = {REAL: MADE, REAL + "-longer": MADE[::-1] + "-shorter"}
    env = {"FIRST": REAL, "SECOND": f"at {REAL}-longer, port 1", "PATH": "/bin"}
    assert record.cleaned(env, pairs) == {"FIRST": MADE, "SECOND": f"at {MADE[::-1]}-shorter, port 1"}


def test_a_secret_from_a_store_is_refused():
    with pytest.raises(Refused):
        record.cleaned({"TOKEN": object()}, {})


def test_a_value_is_found_wherever_it_stands_in_a_record():
    values = [REAL, "amara.eze@example.test"]
    assert record.holds(Inside({"A": "x"}), values) == 0
    assert record.holds(Inside({"A": "x"}, ("--to=amara.eze@example.test",)), values) == 1
    assert record.holds([Inside({"A": REAL}), "amara.eze@example.test"], values) == 2
