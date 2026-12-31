import base64
import json
import secrets
from pathlib import Path
from types import SimpleNamespace

import pytest

from nobody import policy
from nobody.adapters.mysql import MySQL, crypt, sha2
from nobody.errors import Inconclusive, Refused

DESK = Path("examples/desk/privacy-mysql.yaml").read_text(encoding="utf-8")


def test_sha_crypt_is_as_other_programs_make_it():
    # As `openssl passwd -5` and glibc give it. Their salt is shorter than MySQL's.
    assert crypt(b"Hello world!", b"saltstring", 5000) == "5B8vYYiY.CVt1RlTTf8KbXBH3hsxY/GNooZaBBGWEc5"


def test_a_password_is_kept_with_a_new_salt_and_the_same_length():
    word, salt = secrets.token_hex(16), "s" * 20
    kept = f"$A$005${salt}{crypt(word.encode(), salt.encode(), 5000)}"
    assert sha2(word, kept) == kept and sha2(word + "x", kept) != kept
    new = sha2(word, kept, new=True)
    assert new != kept and len(new) == len(kept) and sha2(word, new) == new
    with pytest.raises(Refused):
        sha2(word, "*" + "A" * 40)


def server(answers, scraps=(), out=b"", errors=b""):
    """ANSWERS are looked up by a word of the question."""

    def must(what, command, input=b"", **more):
        if command[0] == "/run/nobody-clean":
            return b"\n".join(base64.b64encode(s) for s in scraps)
        said = next((a for word, a in answers.items() if word in what or word in input.decode()), "[]")
        return (said if isinstance(said, str) else json.dumps(said)).encode()

    done = SimpleNamespace(code=0 if out else 1, out=out, errors=errors, text=out.decode())
    return MySQL(SimpleNamespace(must=must, run=lambda *a, **k: done), policy.parse(DESK))


def test_what_is_left_of_deleted_customers_is_found_and_what_is_known_is_not():
    held = {"listing columns": [["customers", "email"], ["settings", "sender"]], "customers.email": [["ada@shop.test"]], "settings.sender": [["from help@desk.test"]], "a column": [["varchar"]], "finding the server": "7", "@@datadir": "/d"}
    scraps = [b"ada@shop.testAda", b"da@shop.test", b"help@desk.test", b"gone@shop.testGone", b"+15550001111", b"root@localhost"]
    assert server(held, scraps).strangers({"ada@shop.test"}) == {"like an email or a phone": ["+15550001111", "gone@shop.testGone"]}
    assert server(held, scraps[:3]).strangers({"ada@shop.test"}) == {}


def test_only_one_server_is_not_a_guess():
    assert server({"finding the server": "7"}).pid() == "7"
    for said in ("", "7\n9"):
        with pytest.raises(Refused):
            server({"finding the server": said}).pid()


def test_tables_whose_values_could_lie_in_pieces_are_refused():
    plain = [["InnoDB", "Dynamic", ""]]
    server({"information_schema.tables": plain}).fits("t")
    for held in (
        {"information_schema.tables": [["MyISAM", "Dynamic", ""]]},
        {"information_schema.tables": [["InnoDB", "Compressed", ""]]},
        {"information_schema.tables": [["InnoDB", "Dynamic", "partitioned"]]},
        {"information_schema.tables": plain, "measuring": [[1]], "COLUMN_NAME, DATA_TYPE": [["a", "text"]]},
        {"information_schema.tables": plain, "index_type": [["words"]]},
        {"information_schema.tables": plain, "column_statistics": [["a"]]},
    ):
        with pytest.raises(Refused):
            server(held).fits("t")


def test_an_old_server_or_an_open_transaction_is_refused():
    for version in ("8.0.29", "5.7.44", "11.4.2-MariaDB"):
        with pytest.raises(Refused, match="8.0.30"):
            server({"VERSION()": version}).ready()
    held = {"VERSION()": "8.4.1", "asking for settings": [[16384, 1 << 27, 1, 0]], "finding the server": "7", "looking at the server": "7 (mysqld) S " + "1 " * 30, "innodb_trx": [[12, "2026-12-31"]]}
    with pytest.raises(Refused, match="transaction is open"):
        server(held).ready()


def test_signing_in_worked_or_was_refused_and_anything_else_is_neither():
    assert server({}, out=b"1\n").accepts("", "desk", "x")
    assert not server({}, errors=b"ERROR 1045 (28000): Access denied").accepts("", "desk", "x")
    with pytest.raises(Inconclusive):
        server({}, errors=b"ERROR 2003 (HY000): Can't connect").accepts("", "desk", "x")


def test_the_policy():
    asked = policy.parse(DESK)
    assert asked.port == 3306 and asked.database["secret"] == "/desk/mysql-root"
    for old, new in [(", secret: /desk/mysql-root", ""), ("secret: /desk/mysql-root", "secret: mysql-root"), ("name: desk,", "name: 'a b',")]:
        assert old in DESK
        with pytest.raises(policy.BadPolicy):
            policy.parse(DESK.replace(old, new))
