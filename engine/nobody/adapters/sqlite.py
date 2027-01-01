"""SQLite: a database in a file, which the app opens itself. There is no server, so what has to be the same afterwards is
the app. The cleaner has SQLite in it, as images seldom have its command.

Values are replaced in place, as with Postgres. The log has a checksum for each page in it, so it is emptied before, and
again after, for what the app wrote in between. Then SQLite's own integrity check compares every index with its table.
"""

from __future__ import annotations

import base64
import json
import re

from .. import forms
from ..cluster import Guest
from ..errors import Refused
from ..policy import Field, Policy

CLEANER = "/run/nobody-clean"
# In the unused part of a page there is no telling where a text ends, so a phone can follow a letter there.
LOOSE = re.compile(rf"{forms.EMAIL}|\+[1-9][0-9 ().-]{{6,16}}[0-9]")


class SQLite:
    needs_cleaner = True

    def __init__(self, guest: Guest, policy: Policy) -> None:
        self.guest, self.policy, self.file = guest, policy, policy.database["file"]
        self.orders: set[str] = set()
        self.older: list[dict] | None = None

    def ask(self, what: str, sql: str, *, seconds: int = 60) -> list[list]:
        """The rows of the last statement."""
        return json.loads(self.guest.must(what, [CLEANER, "sqlite", "ask", self.file], sql.encode(), seconds=seconds))

    def one(self, what: str, sql: str) -> object:
        return self.ask(what, sql)[0][0]

    def counts(self) -> dict[str, int]:
        names = sorted({table for table, _ in self.columns()})
        rows = self.ask("counting rows", " UNION ALL ".join(f"SELECT {n}, count(*) FROM {forms.quoted(name)}" for n, name in enumerate(names))) if names else []
        return {names[int(n)]: int(count) for n, count in sorted(rows, key=lambda r: int(r[0]))}

    # In the inventory fork, which is thrown away.

    def place(self, field: Field) -> int:
        """Which column of its table it is. Refuses what this adapter could not find or replace for sure."""
        said = self.ask(
            f"finding {field}",
            f"SELECT (SELECT cid FROM pragma_table_xinfo('{field.table}') WHERE name = '{field.column}' AND hidden = 0),"
            f" (SELECT wr FROM pragma_table_list WHERE schema = 'main' AND name = '{field.table}' AND type = 'table'),"
            f" (SELECT count(*) FROM pragma_table_xinfo('{field.table}') WHERE hidden > 0),"
            f" (SELECT count(*) FROM dbstat WHERE pagetype = 'overflow' AND name IN (SELECT name FROM sqlite_schema WHERE tbl_name = '{field.table}'))",
        )[0]
        if said[0] is None or said[1] is None:
            raise Refused(f"{field} is not a column of a table")
        if said[1] or said[2]:
            raise Refused(f"{field.table} is WITHOUT ROWID or has generated columns, which this adapter does not read yet")
        if said[3]:
            raise Refused(f"{field.table} has rows longer than a page, in which a value can be cut in two")
        return said[0]

    def old(self) -> list[dict]:
        """What lies in the log, in free pages and in unused parts of pages."""
        if self.older is None:
            said = self.guest.must("reading old pages", [CLEANER, "sqlite", "old", self.file], seconds=120)
            self.older = [json.loads(line) for line in said.splitlines()]
        return self.older

    def values(self, field: Field) -> list[str]:
        """Every value of the field: what a query shows, and what older versions of the table's pages have in the log."""
        at = self.place(field)
        found = self.shown(field)
        if not found:
            raise Refused(f"{field} holds no value, so nothing shows that the policy names the right field")
        pages = {row[0] for row in self.ask("listing pages", f"SELECT pageno FROM dbstat WHERE name = '{field.table}'")}
        for page in self.old():
            if page["page"] not in pages:
                continue
            if page["cut"]:
                raise Refused(f"{field.table} had rows longer than a page, in which a value can be cut in two")
            texts = (row[at] for row in page["rows"] if len(row) > at)
            found |= {t for text in texts if text for t in ([text] if not field.key else _at_key(text, field.key))}
        return sorted(found)

    def shown(self, field: Field) -> set[str]:
        column = f'"{field.column}"'
        if field.key:
            # json_extract would stop at the first text that is not JSON.
            column = f"CASE WHEN json_valid({column}) THEN json_extract({column}, '$.\"{field.key}\"') END"
        rows = self.ask(f"reading {field}", f'SELECT DISTINCT v FROM (SELECT {column} AS v FROM "{field.table}") WHERE v IS NOT NULL AND v <> \'\'')
        if any(not isinstance(v, str) for (v,) in rows):
            raise Refused(f"{field} holds values that are not text")
        return {v for (v,) in rows}

    def strangers(self, listed: set[str]) -> dict[str, list[str]]:
        """Emails and phones that only old pages have, such as those of a deleted customer. By kind. A piece that no one
        can tell the ends of is a reason to stop."""
        # The log also has pages of columns that are not listed. What those show now was looked at, or may stay.
        shown = {
            value
            for table, column in self.columns()
            for one in self.everything(table, column)
            if isinstance(one, str)
            for values in forms.strangers(one, set()).values()
            for value in values
        }
        known = sorted({v.lower() for v in listed | shown if len(v) >= 6}, key=len, reverse=True)
        out: dict[str, set[str]] = {}
        for page in self.old():
            for text in (t for row in page["rows"] for t in row if t):
                for kind, values in forms.strangers(text, set(known)).items():
                    out.setdefault(kind, set()).update(values)
        known = sorted({*known, *(v.lower() for values in out.values() for v in values)}, key=len, reverse=True)
        unclear = 0
        for left in (l for page in self.old() for l in page["left"]):
            text = base64.b64decode(left).decode("latin-1").lower()
            for value in known:
                text = text.replace(value, "\0")
            # A listed value of which only one end is left is none any more.
            unclear += sum(not any(v.endswith(m[0]) or v.startswith(m[0]) for v in known) for m in LOOSE.finditer(text))
        if unclear:
            raise Refused(f"unused parts of {self.file} hold {unclear} pieces of deleted rows that look like an email or a phone")
        return {kind: sorted(values) for kind, values in out.items()}

    def indexed(self, field: Field) -> bool:
        """Whether an index is ordered by the column, itself or in an expression, and remembers in which order."""
        rows = self.ask(
            f"looking for indexes of {field}",
            "SELECT x.name, x.coll, x.cid, coalesce(s.sql, '') FROM pragma_index_list('" + field.table + "') i, pragma_index_xinfo(i.name) x"
            " LEFT JOIN sqlite_schema s ON s.name = i.name WHERE x.key = 1",
        )
        word = re.compile(rf"\b{field.column}\b", re.I)
        orders = {order for name, order, cid, sql in rows if name == field.column or (cid == -2 and word.search(sql))}
        if orders and field.key:
            raise Refused(f"{field} is in an index over JSON, which this adapter cannot keep right")
        if orders - {"BINARY", "NOCASE"}:
            raise Refused(f"{field} is in an index with an order of the app's own")
        self.orders |= orders
        return bool(orders)

    def in_order(self, values: list[str]) -> list[str]:
        binary, folded = sorted(values, key=str.encode), sorted(values, key=lambda v: (_folded(v), v.encode()))
        if self.orders >= {"BINARY", "NOCASE"} and binary != folded:
            raise Refused("indexes have the same values in different orders")
        return folded if "NOCASE" in self.orders else binary

    def columns(self) -> list[tuple[str, str]]:
        return [tuple(row) for row in self.ask(
            "listing columns",
            "SELECT t.name, c.name FROM pragma_table_list t, pragma_table_xinfo(t.name) c WHERE t.schema = 'main' AND t.type = 'table' AND t.name NOT LIKE 'sqlite_%'",
        )]  # fmt: skip

    def everything(self, table: str, column: str) -> list[object]:
        place = f"{forms.quoted(column)} AS v FROM {forms.quoted(table)}"
        return [v for (v,) in self.ask(f"looking into {table}.{column}", f"SELECT v FROM (SELECT {place}) WHERE v IS NOT NULL")]

    # In the candidate.

    def alive(self) -> set[str]:
        """There is no server: the app's own processes are all there is."""
        return set()

    def ready(self) -> None:
        """Refuses what replacement in place would break, and empties the log, whose pages have checksums."""
        if self.one("asking for the encoding", "PRAGMA encoding") != "UTF-8":
            raise Refused("the database is in UTF-16")
        head = self.guest.must("reading the header", ["head", "-c", "21", self.file])
        if head[20:] != b"\0":
            raise Refused("the database's pages have checksums or are encrypted")
        if self.one("looking for virtual tables", "SELECT count(*) FROM pragma_table_list WHERE type = 'virtual' AND schema = 'main'"):
            raise Refused("the database has a virtual table, such as a full-text index, which holds values in pieces")
        self.empty_log()

    def empty_log(self) -> None:
        """Works only while no transaction is open, reading or writing, which it shows at the same time."""
        said = self.ask("emptying the log", "PRAGMA wal_checkpoint(TRUNCATE)")[0]
        if said[0] != 0:
            raise Refused("a transaction of the app is open, so SQLite's log cannot be emptied")
        self.ask("waiting for writers", "BEGIN IMMEDIATE; ROLLBACK")

    def settle(self) -> None:
        self.empty_log()

    def whole(self, real: set[str]) -> int:
        """Has SQLite compare every index with its table, and sees that no listed field has a value of REAL. Returns how
        many trees were checked."""
        said = self.ask("checking the database", "PRAGMA integrity_check(1)", seconds=120)
        if said != [["ok"]]:
            raise Refused("SQLite's integrity check does not pass after the replacing")
        for field in self.policy.fields:
            if self.shown(field) & real:
                raise Refused(f"{field} still has a value that should have been replaced")
        return int(self.one("counting", "SELECT count(*) FROM sqlite_schema WHERE rootpage > 0"))


def _folded(value: str) -> bytes:
    """As NOCASE does: only a to z."""
    return bytes(b + 32 if 65 <= b <= 90 else b for b in value.encode())


def _at_key(text: str, key: str) -> list[str]:
    try:
        held = json.loads(text)
    except ValueError:
        return []
    value = held.get(key) if isinstance(held, dict) else None
    return [value] if isinstance(value, str) and value else []
