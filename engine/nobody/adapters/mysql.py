"""MySQL 8.0.30 or newer, with InnoDB.

Before the replacing, its own commands remove what no query shows: tables are rebuilt without deleted rows, undo logs are
emptied, binary logs dropped, the redo log made anew, and the buffer pool filled with nothing of anyone's. Then values are
replaced in place, in the server's memory and files together, as with Postgres, and the cleaner gives each changed page of a
file its new checksum. At the end every page's checksum is checked, and MySQL checks every index.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import string
import time

from .. import forms
from ..cluster import Guest
from ..errors import Inconclusive, Refused
from ..policy import Field, Policy

CLEANER = "/run/nobody-clean"
LOOSE = re.compile(rf"{forms.EMAIL}|\+[1-9][0-9 ().-]{{6,16}}[0-9]")
TEXTS = ("varchar", "char", "text", "tinytext", "mediumtext", "longtext")
MOST_POOL = 1 << 30
# What is set for the cleaning, and set back after it.
FOR_CLEANING = {
    # It finds rows by a hash of their first bytes, which a replacement in place would not change.
    "innodb_adaptive_hash_index": "OFF",
    "innodb_max_dirty_pages_pct_lwm": "0",
    "innodb_max_dirty_pages_pct": "0",
    "innodb_purge_rseg_truncate_frequency": "1",
    "innodb_old_blocks_time": "0",
    "innodb_old_blocks_pct": "95",
    "innodb_log_buffer_size": str(1 << 20),
    "innodb_redo_log_capacity": str(8 << 20),
}


class MySQL:
    needs_cleaner = True

    def __init__(self, guest: Guest, policy: Policy) -> None:
        self.guest, self.policy, self.name = guest, policy, policy.database["name"]
        self.orders: set[str] = set()
        self.were: dict[str, str] = {}

    def ask(self, what: str, sql: str, *, seconds: int = 120) -> str:
        """One answer in text. The password comes from its file, and the SQL through standard input."""
        command = 'MYSQL_PWD=$(cat "$0") exec mysql --no-defaults --default-character-set=utf8mb4 -h 127.0.0.1 -P "$1" -u "$2" -NBr'
        given = [self.policy.database["secret"], str(self.policy.port), self.policy.database["user"]]
        return self.guest.must(what, ["sh", "-c", command, *given], sql.encode(), seconds=seconds).decode().strip()

    def rows(self, what: str, columns: str, rest: str) -> list[list]:
        """Rows as JSON, in which no text can be taken for the end of a line."""
        return json.loads(self.ask(what, f"SET SESSION group_concat_max_len = 1 << 30; SELECT COALESCE(JSON_ARRAYAGG(JSON_ARRAY({columns})), '[]') {rest}"))

    @property
    def tables(self) -> list[str]:
        columns = [*self.policy.fields, *(c.column for c in self.policy.credentials if c.column)]
        return sorted({f.table for f in columns})

    def counts(self) -> dict[str, int]:
        names = [n for (n,) in self.rows("listing tables", "TABLE_NAME", f"FROM information_schema.tables WHERE table_schema = '{self.name}' AND table_type = 'BASE TABLE'")]
        if not names:
            return {}
        said = self.ask("counting rows", " UNION ALL ".join(f"SELECT {n}, COUNT(*) FROM {ticked(self.name)}.{ticked(name)}" for n, name in enumerate(names)), seconds=300)
        return dict(sorted((names[int(n)], int(count)) for n, count in (row.split("\t") for row in said.splitlines())))

    # In the inventory fork, which is thrown away.

    def values(self, field: Field) -> list[str]:
        said = self.rows(
            f"finding {field}", "DATA_TYPE, CHARACTER_SET_NAME, EXTRA", f"FROM information_schema.columns WHERE table_schema = '{self.name}' AND table_name = '{field.table}' AND column_name = '{field.column}'"
        )
        if not said or not (said[0][0] == "json" if field.key else said[0][0] in TEXTS) or "GENERATED" in said[0][2]:
            raise Refused(f"{field} is not a text column or a key of a JSON column")
        if not field.key and said[0][1] not in ("utf8mb4", "utf8mb3", "ascii"):
            raise Refused(f"{field} is in the character set {said[0][1]}")
        self.fits(field.table)
        found = sorted(self.shown(field))
        if not found:
            raise Refused(f"{field} holds no value, so nothing shows that the policy names the right field")
        return found

    def fits(self, table: str) -> None:
        """Refuses a table in which a value could be cut in two, or could not be replaced in place."""
        about = self.rows(f"looking at {table}", "ENGINE, ROW_FORMAT, CREATE_OPTIONS", f"FROM information_schema.tables WHERE table_schema = '{self.name}' AND table_name = '{table}'")
        if not about or about[0][0] != "InnoDB" or about[0][1] not in ("Dynamic", "Compact") or about[0][2]:
            raise Refused(f"{table} is not a plain InnoDB table: a compressed, encrypted or partitioned one is not read yet")
        kinds = self.rows(f"looking at {table}", "COLUMN_NAME, DATA_TYPE", f"FROM information_schema.columns WHERE table_schema = '{self.name}' AND table_name = '{table}'")
        lengths = " + ".join(f"COALESCE(OCTET_LENGTH({ticked(name)}), 0)" for name, kind in kinds if kind in (*TEXTS, "json") or "blob" in kind)
        if lengths and self.rows(f"measuring {table}", "1", f"FROM (SELECT 1 FROM {ticked(self.name)}.{ticked(table)} WHERE {lengths} > 7000 LIMIT 1) AS long_ones"):
            raise Refused(f"{table} has rows longer than half a page, in which a value can be cut in two")
        if self.rows(f"looking at {table}", "INDEX_NAME", f"FROM information_schema.statistics WHERE table_schema = '{self.name}' AND table_name = '{table}' AND index_type <> 'BTREE'"):
            raise Refused(f"{table} has a full-text index, which holds values in pieces")
        if self.rows(f"looking at {table}", "COLUMN_NAME", f"FROM information_schema.column_statistics WHERE schema_name = '{self.name}' AND table_name = '{table}'"):
            raise Refused(f"{table} has histograms, which hold values in a form of their own")

    def shown(self, field: Field) -> set[str]:
        column = f"JSON_UNQUOTE(JSON_EXTRACT({ticked(field.column)}, '$.\"{field.key}\"'))" if field.key else ticked(field.column)
        rows = self.rows(f"reading {field}", "v", f"FROM (SELECT DISTINCT BINARY {column} AS b, CONVERT({column} USING utf8mb4) AS v FROM {ticked(self.name)}.{ticked(field.table)}) AS s WHERE v <> ''")
        return {v for (v,) in rows}

    def indexed(self, field: Field) -> bool:
        """Whether an index is ordered by the column, itself or in an expression, and remembers in which order."""
        rows = self.rows(
            f"looking for indexes of {field}",
            "s.COLUMN_NAME, s.EXPRESSION, c.COLLATION_NAME",
            "FROM information_schema.statistics s LEFT JOIN information_schema.columns c USING (table_schema, table_name, column_name)"
            f" WHERE s.table_schema = '{self.name}' AND s.table_name = '{field.table}'",
        )
        orders = {order for name, _, order in rows if name and name.lower() == field.column.lower()}
        made = [e for _, e, _ in rows if e and re.search(rf"\b{field.column}\b", e, re.I)]
        if made or (orders and field.key):
            raise Refused(f"{field} is in an index of an expression, which this adapter cannot keep right")
        self.orders |= orders
        return bool(orders)

    def in_order(self, values: list[str]) -> list[str]:
        """As the columns' own collations sort them."""
        listed = json.dumps(values).replace("\\", "\\\\").replace("'", "''")
        table = f"JSON_TABLE('{listed}', '$[*]' COLUMNS (v VARCHAR(700) CHARACTER SET utf8mb4 PATH '$')) AS t"
        out = []
        for order in sorted(self.orders):
            sort = f"CONVERT(v USING {order.partition('_')[0]}) COLLATE {order}"
            said = self.ask("sorting values", f"SELECT JSON_QUOTE(v) FROM {table} ORDER BY {sort}, CONVERT(v USING utf8mb4) COLLATE utf8mb4_bin")
            out.append([json.loads(line) for line in said.splitlines()])
        if any(one != out[0] for one in out):
            raise Refused("indexes have the same values in different orders")
        return out[0] if out else sorted(values)

    def columns(self) -> list[tuple[str, str]]:
        return [tuple(r) for r in self.rows("listing columns", "c.TABLE_NAME, c.COLUMN_NAME", f"FROM information_schema.columns c JOIN information_schema.tables t USING (table_schema, table_name) WHERE c.table_schema = '{self.name}' AND t.table_type = 'BASE TABLE'")]

    def everything(self, table: str, column: str) -> list[object]:
        [[kind]] = self.rows("looking at a column", "DATA_TYPE", f"FROM information_schema.columns WHERE table_schema = '{self.name}' AND table_name = '{table}' AND column_name = '{column}'")
        if "blob" in kind or "binary" in kind or kind in ("bit", "geometry"):
            return [{"bytes": 0}]
        return [v for (v,) in self.rows(f"looking into {table}.{column}", ticked(column), f"FROM {ticked(self.name)}.{ticked(table)} WHERE {ticked(column)} IS NOT NULL")]

    def strangers(self, listed: set[str]) -> dict[str, list[str]]:
        """What looks like an email or a phone in the server's memory and files and is in no column any more, such as a
        deleted customer's. Where the text beside it runs on, that is taken with it: this is how it lies there."""
        shown = {
            value
            for table, column in self.columns()
            for one in self.everything(table, column)
            if one is not None and not isinstance(one, dict)
            for values in forms.strangers(one if isinstance(one, str) else json.dumps(one, ensure_ascii=False), set()).values()
            for value in values
        }
        known = {v.lower() for v in listed | shown if len(v) >= 6}
        lengths, whole = sorted({len(v) for v in known}), "\0".join(known)
        out = set()
        for line in self.guest.must("reading what is left of old rows", [CLEANER, "scraps", self.pid(), self.folder()], seconds=120).split():
            for match in LOOSE.finditer(base64.b64decode(line).decode("ascii")):
                text = match[0].lower()
                # One that holds a listed value is replaced there, and a part of a listed value is none any more.
                if text not in whole and not any(text[n : n + size] in known for size in lengths for n in range(len(text) - size + 1)):
                    out.add(match[0])
        return {"like an email or a phone": sorted(out)} if out else {}

    def pid(self) -> str:
        """By its program, as the file that should have its number can be gone."""
        command = 'for p in /proc/[0-9]*; do case $(readlink "$p/exe") in */mysqld | */mysqld" (deleted)") echo "${p#/proc/}" ;; esac; done'
        found = self.guest.must("finding the server", ["sh", "-c", command + "; true"]).decode().split()
        if len(found) != 1:
            raise Refused(f"{len(found)} MySQL servers run in the machine, and this adapter needs one")
        return found[0]

    def folder(self) -> str:
        return self.ask("asking for the data folder", "SELECT @@datadir")

    def role_secrets(self, role: str, real: str, made: str) -> dict[str, str]:
        """One for each host that the user may come from, each with a salt of its own."""
        rows = self.rows("reading a role", "plugin, CONVERT(authentication_string USING utf8mb4)", f"FROM mysql.user WHERE user = '{role}'")
        if not rows or any(plugin != "caching_sha2_password" for plugin, _ in rows):
            raise Refused(f"{role} is no user whose password is kept with caching_sha2_password")
        out = {}
        for _, kept in rows:
            if not hmac.compare_digest(sha2(real, kept), kept):
                raise Refused(f"{role} has another password than the one that the policy names")
            out[kept] = sha2(made, kept, new=True)
        return out

    # In forks that are thrown away.

    def accepts(self, address: str, role: str, password: str) -> bool:
        """Signs in through the network, where no socket lets anyone in by who they are. Over the loopback one, as many a
        server listens nowhere else, and MySQL asks for the password there too."""
        command = 'IFS= read -r MYSQL_PWD; export MYSQL_PWD; exec mysql --no-defaults -h 127.0.0.1 -P "$0" -u "$1" -NBe "SELECT 1"'
        done = self.guest.run(["sh", "-c", command, str(self.policy.port), role], password.encode() + b"\n", seconds=30)
        if done.code == 0 and done.text.strip() == "1":
            return True
        if b"ERROR 1045" in done.errors:
            return False
        raise Inconclusive(f"signing in to the database as {role} neither worked nor was refused")

    # In the candidate.

    def alive(self) -> set[str]:
        """The server, and each transaction that is open."""
        pid = self.pid()
        began = self.guest.must("looking at the server", ["cat", f"/proc/{pid}/stat"]).decode().rpartition(")")[2].split()[19]
        opened = self.rows("listing transactions", "trx_mysql_thread_id, trx_started", "FROM information_schema.innodb_trx WHERE trx_mysql_thread_id > 0 AND trx_mysql_thread_id <> CONNECTION_ID()")
        return {f"server {pid} {began}", *(f"transaction {thread} {at}" for thread, at in opened)}

    def ready(self) -> None:
        version = self.ask("asking for the version", "SELECT VERSION()")
        numbers = tuple(int(n) for n in re.findall(r"\d+", version)[:3])
        if "maria" in version.lower() or numbers < (8, 0, 30):
            raise Refused(f"this adapter needs MySQL 8.0.30 or newer, and this is {version}")
        size, pool, bin_log, encrypted = self.rows("asking for settings", "@@innodb_page_size, @@innodb_buffer_pool_size, @@log_bin, @@innodb_redo_log_encrypt + @@innodb_undo_log_encrypt", "")[0]
        if size != 16384 or encrypted:
            raise Refused("the server's pages have another size than 16 KiB, or its logs are encrypted")
        if pool > MOST_POOL:
            raise Refused("the buffer pool is larger than 1 GiB, which this adapter does not clear yet")
        if any(line.startswith("transaction") for line in self.alive()):
            raise Refused("a transaction is open, which keeps old versions of rows alive")
        names = ", ".join(f"'{n}', @@GLOBAL.{n}" for n in FOR_CLEANING)
        self.were = {k: str(v) for k, v in json.loads(self.ask("asking for settings", f"SELECT JSON_OBJECT({names})")).items()}
        self.set(FOR_CLEANING)
        every = self.rows("listing tables", "TABLE_NAME", f"FROM information_schema.tables WHERE table_schema = '{self.name}' AND table_type = 'BASE TABLE' AND engine = 'InnoDB'")
        rebuild = "".join(f"ALTER TABLE {ticked(self.name)}.{ticked(t)} FORCE;" for (t,) in every)
        self.ask("rebuilding tables", f"SET SESSION sql_log_bin = 0, lock_wait_timeout = 10; {rebuild}", seconds=300)
        histories = ("events_statements_history", "events_statements_history_long", "events_statements_summary_by_digest", "events_statements_current")
        self.ask("removing old statements", "".join(f"TRUNCATE performance_schema.{t};" for t in histories))
        self.empty_undo()
        # Rows of nothing, more than the pool can hold, so that every page of an old row is written over.
        fill = "INSERT INTO nobody_fill VALUES (REPEAT('n', 1000000));" * (int(pool * 1.3) // 1000000 + 8)
        self.ask("filling the buffer pool", f"SET SESSION sql_log_bin = 0; USE {ticked(self.name)}; CREATE TABLE nobody_fill (a LONGBLOB); {fill} DROP TABLE nobody_fill;", seconds=300)
        self.fresh_logs(bool(bin_log))

    def set(self, wanted: dict[str, str]) -> None:
        self.ask("setting", "".join(f"SET GLOBAL {k} = {v};" for k, v in wanted.items()))

    def wait(self, what: str, sql: str, answer: str) -> None:
        until = time.monotonic() + 60
        while self.ask(what, sql) != answer:
            if time.monotonic() > until:
                raise Refused(f"{what} did not end within a minute")
            time.sleep(0.2)

    def empty_undo(self) -> None:
        """An undo log is emptied while others take its place, and two always have to be there."""
        own = [n for (n,) in self.rows("listing undo logs", "NAME", "FROM information_schema.innodb_tablespaces WHERE space_type = 'Undo'")]
        extra = ["nobody_a", "nobody_b"]
        self.ask("adding undo logs", "".join(f"CREATE UNDO TABLESPACE {n} ADD DATAFILE '{n}.ibu';" for n in extra))
        for names, then in ((own, "ALTER UNDO TABLESPACE {} SET ACTIVE;"), (extra, "DROP UNDO TABLESPACE {};")):
            self.ask("emptying undo logs", "".join(f"ALTER UNDO TABLESPACE {n} SET INACTIVE;" for n in names))
            listed = ", ".join(f"'{n}'" for n in names)
            self.wait("emptying undo logs", f"SELECT COUNT(*) FROM information_schema.innodb_tablespaces WHERE name IN ({listed}) AND state <> 'empty'", "0")
            self.ask("setting back undo logs", "".join(then.format(n) for n in names))

    def fresh_logs(self, bin_log: bool) -> None:
        """Both logs have checksums over what was replaced in them, so nothing may be read from them again."""
        if bin_log:
            self.ask("starting a new binary log", "FLUSH BINARY LOGS")
            last = self.ask("listing binary logs", "SHOW BINARY LOGS").splitlines()[-1].split()[0]
            self.ask("removing binary logs", f"PURGE BINARY LOGS TO '{last}'")
        self.wait("writing out changed pages", "SELECT variable_value FROM performance_schema.global_status WHERE variable_name = 'Innodb_buffer_pool_pages_dirty'", "0")
        self.wait("resizing the redo log", "SELECT variable_value FROM performance_schema.global_status WHERE variable_name = 'Innodb_redo_log_resize_status'", "OK")

    def settle(self) -> None:
        # The server remembers the passwords that it let in by a hash of its own, which only this makes it forget.
        self.ask("forgetting passwords", "FLUSH PRIVILEGES")
        self.set(self.were)
        self.fresh_logs(self.ask("asking for settings", "SELECT @@log_bin") == "1")

    def whole(self, real: set[str]) -> int:
        """Every page of every table has the right checksum, every index is whole, and no listed field has a value of
        REAL. Returns how many indexes were checked."""
        pages = json.loads(self.guest.must("checking pages", [CLEANER, "innodb", self.folder()], seconds=120))
        if pages["wrong"] or not pages["pages"]:
            raise Refused(f"{pages['wrong']} of {pages['pages']} pages have a wrong checksum")
        names = ", ".join(f"{ticked(self.name)}.{ticked(t)}" for t in self.tables)
        said = [line.split("\t") for line in self.ask("checking tables", f"CHECK TABLE {names} EXTENDED").splitlines()]
        if len(said) != len(self.tables) or any(line[-2:] != ["status", "OK"] for line in said):
            raise Refused("MySQL's own check of the tables does not pass after the replacing")
        for field in self.policy.fields:
            if self.shown(field) & real:
                raise Refused(f"{field} still has a value that should have been replaced")
        listed = ", ".join(f"'{t}'" for t in self.tables)
        return int(self.ask("counting", f"SELECT COUNT(DISTINCT table_name, index_name) FROM information_schema.statistics WHERE table_schema = '{self.name}' AND table_name IN ({listed})"))


def ticked(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"


ALPHABET = b"./" + (string.digits + string.ascii_uppercase + string.ascii_lowercase).encode()


def sha2(password: str, like: str, *, new: bool = False) -> str:
    """What MySQL keeps for PASSWORD: $A$, the rounds in thousands, 20 characters of salt, and SHA-crypt's own SHA-256
    (akkadia.org/drepper/SHA-crypt.txt), which other libraries cut to 16 characters of salt."""
    match = re.match(r"\$A\$([0-9A-F]{3})\$(.{20})([./0-9A-Za-z]{43})\Z", like, re.S)
    if not match:
        raise Refused("a user's password is kept in an unknown form")
    salt = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(20)) if new else match[2]
    return f"$A${match[1]}${salt}{crypt(password.encode(), salt.encode(), int(match[1], 16) * 1000)}"


def crypt(word: bytes, grains: bytes, rounds: int) -> str:
    other = hashlib.sha256(word + grains + word).digest()
    first = word + grains + (other * (len(word) // 32 + 1))[: len(word)]
    left = len(word)
    while left:
        first += other if left & 1 else word
        left >>= 1
    now = hashlib.sha256(first).digest()
    words = (hashlib.sha256(word * len(word)).digest() * (len(word) // 32 + 1))[: len(word)]
    salts = hashlib.sha256(grains * (16 + now[0])).digest()[: len(grains)]
    for n in range(rounds):
        now = hashlib.sha256((words if n & 1 else now) + (salts if n % 3 else b"") + (words if n % 7 else b"") + (now if n & 1 else words)).digest()
    out = bytearray()
    for a, b, c in ORDER:
        out += _letters(now[a] << 16 | now[b] << 8 | now[c], 4)
    out += _letters(now[31] << 8 | now[30], 3)
    return out.decode()


ORDER = [(0, 10, 20), (21, 1, 11), (12, 22, 2), (3, 13, 23), (24, 4, 14), (15, 25, 5), (6, 16, 26), (27, 7, 17), (18, 28, 8), (9, 19, 29)]


def _letters(value: int, count: int) -> bytes:
    return bytes(ALPHABET[value >> (6 * n) & 63] for n in range(count))
