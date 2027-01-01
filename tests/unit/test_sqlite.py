import json
import sqlite3
from pathlib import Path

import pytest

from nobody import detect, inventory, invent, policy
from nobody.adapters.sqlite import SQLite
from nobody.errors import Refused

DESK = Path("examples/desk/privacy.yaml").read_text(encoding="utf-8")


class Machine:
    """Answers as the cleaner does, from a file here. What old pages hold is given, as the cleaner's own tests cover it."""

    def __init__(self, file, old=()):
        self.file, self.pages = file, old

    def must(self, what, command, input=b"", **more):
        if command[0] == "head":
            return Path(self.file).read_bytes()[:21]
        if command[2] == "old":
            return "\n".join(map(json.dumps, self.pages)).encode()
        out = []
        open_ = sqlite3.connect(self.file)
        for one in input.decode().split("; "):
            rows = open_.execute(one).fetchall()
            out = rows or out
        open_.close()
        return json.dumps([[{"bytes": len(v)} if isinstance(v, bytes) else v for v in row] for row in out]).encode()


def made(tmp_path, sql, fields=("people.email",), old=()):
    file = tmp_path / "a.db"
    open_ = sqlite3.connect(file)
    open_.executescript(sql)
    open_.close()
    asked = policy.parse(DESK.replace("/desk/desk.db", "/a.db"))
    asked = policy.dataclasses.replace(asked, database={"kind": "sqlite", "file": str(file)}, fields=tuple(policy._field("", f) for f in fields))
    return SQLite(Machine(file, old), asked), asked.fields


PEOPLE = "CREATE TABLE people(id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE, more TEXT);INSERT INTO people VALUES (1,'Ada Eze','ada@shop.test','{\"phone\":\"+15550001111\"}'),(2,'Bola Oni','Bola@shop.test','x');"


def has_dbstat():
    try:
        return bool(sqlite3.connect(":memory:").execute("SELECT count(*) FROM dbstat").fetchall())
    except sqlite3.OperationalError:
        return False


needs_dbstat = pytest.mark.skipif(not has_dbstat(), reason="this Python's SQLite cannot say which page is whose")


@needs_dbstat
def test_values_are_those_shown_and_those_in_old_pages_of_the_same_table(tmp_path):
    old = [
        {"page": 2, "from": "log", "rows": [[None, "Gone Man", "gone@shop.test", None]], "cut": 0, "left": []},
        {"page": 99, "from": "log", "rows": [[None, None, "other-table"]], "cut": 0, "left": []},
    ]
    database, (email, phone) = made(tmp_path, PEOPLE, ("people.email", "people.more.phone"), old)
    assert database.values(email) == ["Bola@shop.test", "ada@shop.test", "gone@shop.test"]
    assert database.values(phone) == ["+15550001111"]


@needs_dbstat
def test_what_it_cannot_read_for_sure_is_refused(tmp_path):
    for number, (sql, field) in enumerate([
        ("CREATE TABLE t(a TEXT PRIMARY KEY, b TEXT) WITHOUT ROWID;INSERT INTO t VALUES ('a','b')", "t.b"),
        ("CREATE TABLE t(a TEXT, b TEXT AS (upper(a)));INSERT INTO t(a) VALUES ('a')", "t.a"),
        ("CREATE TABLE t(a TEXT, b TEXT);INSERT INTO t VALUES ('a', hex(zeroblob(9000)))", "t.a"),
        ("CREATE TABLE t(a TEXT)", "t.a"),
        ("CREATE TABLE t(a TEXT);INSERT INTO t VALUES ('a')", "t.b"),
        ("CREATE TABLE t(a);INSERT INTO t VALUES (5)", "t.a"),
    ]):  # fmt: skip
        folder = tmp_path / str(number)
        folder.mkdir()
        database, (one,) = made(folder, sql, (field,))
        with pytest.raises(Refused):
            database.values(one)


def test_deleted_customers_are_found_and_unclear_pieces_stop_the_job(tmp_path):
    from base64 import b64encode

    page = {"page": 7, "from": "free", "rows": [["Gone Man", "gone@shop.test", "+15557770000"]], "cut": 0}
    left = lambda text: [page | {"left": [b64encode(text).decode()]}]  # noqa: E731
    listed = {"ada@shop.test", "Bola@shop.test"}
    # Listed values, one that the row beside gave, and a listed one's end: nothing unclear.
    database, _ = made(tmp_path, PEOPLE, old=left(b"\x01Ada Ezeada@shop.test\x00gone@shop.test\x00a@shop.test\x00"))
    assert database.strangers(listed) == {"email": ["gone@shop.test"], "phone": ["+15557770000"]}
    (tmp_path / "b").mkdir()
    database, _ = made(tmp_path / "b", PEOPLE, old=left(b"\x05Old Oneold.one@else.test+15551234567\x02"))
    with pytest.raises(Refused, match="pieces of deleted rows"):
        database.strangers(listed)


def test_a_column_that_a_person_looked_at_is_not_a_deleted_customer(tmp_path):
    sql = PEOPLE + "CREATE TABLE settings(v TEXT);INSERT INTO settings VALUES ('from help@desk.test')"
    old = [{"page": 5, "from": "log", "rows": [["from help@desk.test"]], "cut": 0, "left": []}]
    assert made(tmp_path, sql, old=old)[0].strangers(set()) == {}


def test_replaced_in_place_the_indexes_are_whole(tmp_path):
    rows = ",".join(f"({n},'N{n}','p{n % 7}x{n}@shop.test','')" for n in range(300))
    sql = f"CREATE TABLE people(id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE, more TEXT);CREATE INDEX f ON people(lower(email));CREATE INDEX n ON people(email COLLATE NOCASE);INSERT INTO people VALUES {rows}".replace("'p", "'pq")
    database, (email,) = made(tmp_path, sql)
    assert database.indexed(email) and database.orders == {"BINARY", "NOCASE"}
    real = sorted(database.shown(email))
    pairs = invent.pairs(database.in_order(real), "email", ordered=True, avoid=set(real))
    data = Path(database.file).read_bytes()
    for one in sorted(pairs, key=len, reverse=True):
        data = data.replace(one.encode(), pairs[one].encode())
    Path(database.file).write_bytes(data)
    assert database.whole(set(real)) == 4
    # And the check does see an order that is wrong, and a value that stayed.
    first, *_, last = sorted(pairs.values())
    Path(database.file).write_bytes(data.replace(first.encode(), b"zz" + first.encode()[2:]))
    with pytest.raises(Refused, match="integrity"):
        database.whole(set(real))
    Path(database.file).write_bytes(data)
    with pytest.raises(Refused, match="still has"):
        database.whole({last})


def test_two_indexes_that_disagree_are_refused(tmp_path):
    database, _ = made(tmp_path, PEOPLE)
    database.orders = {"BINARY", "NOCASE"}
    assert database.in_order(["b", "a"]) == ["a", "b"]
    with pytest.raises(Refused):
        database.in_order(["ada", "Bola"])


def test_ready_refuses_what_replacing_would_break(tmp_path):
    for number, (sql, why) in enumerate([("PRAGMA encoding = 'UTF-16le';CREATE TABLE t(a)", "UTF-16"), ("CREATE VIRTUAL TABLE t USING fts5(a)", "virtual")]):
        (tmp_path / str(number)).mkdir()
        with pytest.raises(Refused, match=why):
            made(tmp_path / str(number), sql)[0].ready()
    made(tmp_path, PEOPLE)[0].ready()


def test_personal_data_is_found_in_columns_and_in_json(tmp_path):
    sql = PEOPLE + "CREATE TABLE t(a, b);INSERT INTO t VALUES ('card 4111 1111 1111 1111', x'0102'), (15550001111, NULL)"
    found, passed = detect.look(made(tmp_path, sql)[0], detect.KINDS)
    assert {(s.field, s.kind, s.rows) for s in found} == {("people.email", "email", 2), ("people.name", "name", 2), ("people.more.phone", "phone", 1), ("t.a", "card", 1)}
    assert passed == ["t.b (blob)"]


def test_the_policy():
    asked = policy.parse(DESK)
    assert asked.database == {"kind": "sqlite", "file": "/desk/desk.db"} and asked.port == 8000
    for old, new in [("file: /desk/desk.db", "file: desk.db"), (", port: 8000", ""), ("login: checks/login-token.sh", "role: desk"), ("kind: sqlite", "kind: oracle")]:
        assert old in DESK
        with pytest.raises(policy.BadPolicy):
            policy.parse(DESK.replace(old, new))


def test_the_inventory_names_what_only_old_pages_have():
    from types import SimpleNamespace

    read = inventory.Read(None, SimpleNamespace(credentials=(), locale=None, repeat=False, identity=False), None, [], [("only in old pages", "email", ["gone@shop.test"])])
    [told] = inventory.decide([read])
    assert told.counts == {"only in old pages: email": 1} and told.kinds["gone@shop.test"] == "email"
