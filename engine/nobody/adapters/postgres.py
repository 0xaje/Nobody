"""Postgres: reads what must go, prepares the database for replacement in place, and proves that it is still whole.

Values are only ever read in the inventory fork, which is thrown away. What runs in the candidate holds none.

Replacing in place needs a value of the same length. The database's own commands cannot do this work when, as in a hung
import, a transaction that has to live on holds a lock: rebuilding a table would wait for it for ever, and ending it would
end the bug. So the files and the shared memory are changed together while every process is held still, and Postgres's
own amcheck then judges the result.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import struct

from ..cluster import Guest
from ..errors import Inconclusive, Refused
from ..forms import quoted
from ..policy import Field, Policy

SYSTEM = ("pg_catalog", "information_schema", "pg_toast")


class Postgres:
    needs_cleaner = False

    def __init__(self, guest: Guest, policy: Policy) -> None:
        self.guest, self.policy = guest, policy

    def ask(self, what: str, sql: str, *, seconds: int = 60) -> str:
        """One answer in text. The SQL goes through standard input, not through an argument other processes can see."""
        command = ["psql", "-qXAt", "-v", "ON_ERROR_STOP=1", "-U", self.policy.database["user"], "-d", self.policy.database["name"]]
        return self.guest.must(what, command, sql.encode(), seconds=seconds).decode().strip()

    @property
    def tables(self) -> list[str]:
        columns = [*self.policy.fields, *(c.column for c in self.policy.credentials if c.column)]
        return sorted({f.table for f in columns})

    def counts(self) -> dict[str, int]:
        system = ", ".join(f"'{s}'" for s in SYSTEM)
        said = self.ask(
            "listing tables",
            "SELECT json_agg(json_build_array(n.nspname, c.relname)) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            f" WHERE c.relkind = 'r' AND n.nspname NOT IN ({system}) AND n.nspname NOT LIKE 'pg_temp%'",
        )
        names = {name if schema == "public" else f"{schema}.{name}": f"{quoted(schema)}.{quoted(name)}" for schema, name in json.loads(said or "[]")}
        if not names:
            return {}
        # By number, as a table's name can have any character.
        rows = self.ask("counting rows", " UNION ALL ".join(f"SELECT {n}, count(*) FROM {place}" for n, place in enumerate(names.values())), seconds=300)
        return dict(sorted((list(names)[int(n)], int(count)) for n, count in (row.split("|") for row in rows.splitlines())))

    # In the inventory fork, which is thrown away.

    def values(self, field: Field) -> list[str]:
        """Every value of the field in the table's pages: what a query shows, and what it does not, such as rows that an
        open transaction has written or old versions of changed ones."""
        number = self.ask(
            f"finding {field}",
            f"SELECT attnum FROM pg_attribute WHERE attrelid = '{field.table}'::regclass AND attname = '{field.column}' AND NOT attisdropped",
        )
        kind = self.ask(
            f"finding {field}",
            f"SELECT atttypid::regtype FROM pg_attribute WHERE attrelid = '{field.table}'::regclass AND attname = '{field.column}'",
        )
        if not number or kind not in ("text", "character varying", "jsonb") or (kind == "jsonb") != bool(field.key):
            raise Refused(f"{field} is not a text column or a key of a jsonb column")
        raw = self.ask(
            f"reading {field}",
            "CREATE EXTENSION IF NOT EXISTS pageinspect;\n"
            f"SELECT DISTINCT encode(i.t_attrs[{number}], 'hex')"
            f" FROM generate_series(0, pg_relation_size('{field.table}') / current_setting('block_size')::int - 1) AS b,"
            f" LATERAL heap_page_item_attrs(get_raw_page('{field.table}', b::int), '{field.table}'::regclass) AS i"
            f" WHERE i.t_attrs[{number}] IS NOT NULL",
        )
        found = set()
        for line in raw.split():
            data = unpack(bytes.fromhex(line), field)
            value = jsonb_text(data, field.key) if field.key else data.decode()
            if value:
                found.add(value)
        if not found:
            raise Refused(f"{field} holds no value, so nothing shows that the policy names the right field")
        return sorted(found)

    def indexed(self, field: Field) -> bool:
        """Whether an index is ordered by the column, itself or in an expression."""
        said = self.ask(
            f"looking for indexes of {field}",
            "SELECT count(*) FROM pg_depend d JOIN pg_index i ON i.indexrelid = d.objid JOIN pg_attribute a"
            " ON a.attrelid = d.refobjid AND a.attnum = d.refobjsubid"
            f" WHERE d.refobjid = '{field.table}'::regclass AND a.attname = '{field.column}'",
        )
        if said != "0" and field.key:
            raise Refused(f"{field} is in an index over JSON, which this adapter cannot keep right")
        return said != "0"

    def in_order(self, values: list[str]) -> list[str]:
        """As the database's own collation sorts them, folded first as an index on lower() has them."""
        listed = json.dumps(values).replace("'", "''")
        said = self.ask("sorting values", f"SELECT json_agg(v ORDER BY lower(v), v) FROM json_array_elements_text('{listed}') AS v")
        return json.loads(said)

    def role_secrets(self, role: str, real: str, made: str) -> dict[str, str]:
        """What the database keeps of a role's password, and what it is to keep of the new one."""
        kept = self.ask("reading a role", f"SELECT rolpassword FROM pg_authid WHERE rolname = '{role}'")
        return {kept: scram(made, kept)}

    def strangers(self, listed: set[str]) -> dict[str, list[str]]:
        """Nothing beside the fields: `values` already reads old versions of rows, with the column each is of."""
        return {}

    # In forks that are thrown away.

    def accepts(self, address: str, role: str, password: str) -> bool:
        """Signs in over the machine's own network address, as many a Postgres lets anyone in over the loopback one."""
        command = 'IFS= read -r PGPASSWORD; export PGPASSWORD; exec psql -wqXAt -h "$0" -p "$1" -U "$2" -d "$3" -c "SELECT 1"'
        given = [address, str(self.policy.port), role, self.policy.database["name"]]
        done = self.guest.run(["sh", "-c", command, *given], password.encode() + b"\n", seconds=30)
        if done.code == 0 and done.text.strip() == "1":
            return True
        if b"password authentication failed" in done.errors:
            return False
        raise Inconclusive(f"signing in to the database as {role} neither worked nor was refused")

    # In the candidate.

    def alive(self) -> set[str]:
        """What must still be the very same afterwards: the server, its own helpers, and each connection that holds a
        transaction open. Other connections come and go as the app likes."""
        said = self.ask(
            "listing the database's processes",
            "SELECT 'server ' || pg_postmaster_start_time() UNION ALL"
            " SELECT concat_ws(' ', pid, backend_type, backend_start, xact_start) FROM pg_stat_activity"
            " WHERE backend_type NOT IN ('client backend', 'parallel worker', 'autovacuum worker') OR state LIKE 'idle in transaction%'",
        )
        return set(said.splitlines())

    def ready(self) -> None:
        """Refuses what replacement in place would break, and removes statistics, which may hold values compressed."""
        if self.ask("asking about checksums", "SHOW data_checksums") != "off":
            raise Refused("the database keeps data checksums, which replacement in place would break")
        if self.ask("asking about compression", "SHOW wal_compression") != "off":
            raise Refused("the write-ahead log is compressed, so values in it could not be found")
        self.ask("removing statistics", "SET allow_system_table_mods = on; TRUNCATE pg_statistic, pg_statistic_ext_data; CHECKPOINT;")

    def settle(self) -> None:
        """After the replacement: new statistics, and a log that starts after it."""
        self.ask(
            "settling the database",
            "ANALYZE;\nCHECKPOINT;\nSELECT pg_switch_wal();\nCHECKPOINT;",
        )

    def whole(self, real: set[str]) -> int:
        """Has amcheck compare every ordered index of the tables with the rows' order. Returns how many there were."""
        names = ", ".join(f"'{t}'::regclass" for t in self.tables)
        said = self.ask(
            "checking the indexes",
            "CREATE EXTENSION IF NOT EXISTS amcheck;\n"
            "SELECT count(*) FROM (SELECT bt_index_check(i.indexrelid, true) FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid"
            f" JOIN pg_am a ON a.oid = c.relam WHERE a.amname = 'btree' AND i.indrelid IN ({names})) AS checked;\n"
            "DROP EXTENSION amcheck;",
        )
        if not said.isdigit() or int(said) == 0:
            raise Refused("no index was checked")
        return int(said)


def unpack(raw: bytes, field: Field) -> bytes:
    """The bytes of a stored value, without its length header."""
    head = raw[0]
    if head == 1:
        raise Refused(f"{field} has values stored apart from their rows, which this adapter does not read yet")
    if head & 1:
        return raw[1 : head >> 1]
    if head & 3 == 2:
        raise Refused(f"{field} has compressed values, which cannot be replaced in place")
    return raw[4 : struct.unpack_from("<I", raw)[0] >> 2]


def jsonb_text(data: bytes, key: str) -> str | None:
    """The text at KEY of a jsonb object, from its stored form (postgres/src/include/utils/jsonb.h)."""
    (header,) = struct.unpack_from("<I", data)
    if not header & 0x20000000:
        return None
    pairs = header & 0x0FFFFFFF
    entries = struct.unpack_from(f"<{2 * pairs}I", data, 4)
    start, at, places = 4 + 8 * pairs, 0, []
    for entry in entries:
        # An entry gives where it ends or, for most, how long it is.
        end = entry & 0x0FFFFFFF if entry & 0x80000000 else at + (entry & 0x0FFFFFFF)
        places.append((entry >> 28 & 7, at, end))
        at = end
    for number in range(pairs):
        _, begin, end = places[number]
        if data[start + begin : start + end] == key.encode():
            kind, begin, end = places[pairs + number]
            return data[start + begin : start + end].decode() if kind == 0 else None
    return None


SCRAM = re.compile(r"SCRAM-SHA-256\$(\d+):([^$]+)\$([^:]+):(.+)\Z")


def scram(password: str, like: str) -> str:
    """What Postgres would keep for PASSWORD, with a new salt and as many rounds as LIKE has."""
    old = SCRAM.match(like)
    if not old:
        raise Refused("a role's password is not kept as SCRAM-SHA-256")
    salt = secrets.token_bytes(len(base64.b64decode(old[2])))
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(old[1]))
    client = hmac.digest(salted, b"Client Key", "sha256")
    server = hmac.digest(salted, b"Server Key", "sha256")
    parts = (base64.b64encode(b).decode() for b in (salt, hashlib.sha256(client).digest(), server))
    return "SCRAM-SHA-256${}:{}${}:{}".format(old[1], *parts)
