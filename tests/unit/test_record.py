from dataclasses import dataclass

import pytest

from nobody import record
from nobody.errors import Refused


@dataclass
class Inside:
    env: dict
    args: tuple = ()


def test_only_variables_that_hold_a_real_value_change():
    pairs = {"hunter2hunter2": "xkqwer7ytrewq9", "hunter2hunter2-longer": "abcdefghijklmnopqrstu"}
    env = {"PASSWORD": "hunter2hunter2", "URL": "pg://u:hunter2hunter2-longer@db", "PATH": "/bin"}
    assert record.cleaned(env, pairs) == {"PASSWORD": "xkqwer7ytrewq9", "URL": "pg://u:abcdefghijklmnopqrstu@db"}


def test_a_secret_from_a_store_is_refused():
    with pytest.raises(Refused):
        record.cleaned({"TOKEN": object()}, {})


def test_a_value_is_found_wherever_it_stands_in_a_record():
    values = ["hunter2hunter2", "amara.eze@example.test"]
    assert record.holds(Inside({"A": "x"}), values) == 0
    assert record.holds(Inside({"A": "x"}, ("--to=amara.eze@example.test",)), values) == 1
    assert record.holds([Inside({"A": "hunter2hunter2"}), "amara.eze@example.test"], values) == 2
