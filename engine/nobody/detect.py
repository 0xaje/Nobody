"""Looks through the whole database for columns that seem to hold personal data. It suggests: it can miss some, and a
person decides. It says how many rows of a column look like what, never one of them."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .adapters.postgres import SYSTEM, Postgres
from .forms import CARD, EMAIL, FORMS, PHONE, quoted
from .policy import Pattern

if TYPE_CHECKING:
    from .adapters import Database
    from .cluster import Guest
    from .policy import Policy

KINDS = ("email", "phone", "card", "name")
# A name has no form of its own, so its column's name has to say it.
NAMED = re.compile(r"(^|_)(full|first|last|sur|given|family|middle|maiden|customer|contact|holder)_?name$|^(name|surname|fullname|firstname|lastname)$", re.I)
PEOPLE = re.compile(r"(user|customer|client|person|people|member|subscriber|contact|employee|patient|account|profile)s?$", re.I)


@dataclass(frozen=True)
class Suspect:
    field: str
    kind: str
    rows: int
    of: int = 0
    """How many rows have anything in them."""

    @property
    def sure(self) -> str:
        """How likely the whole column is of this kind. A name is only known by what its column is called."""
        return "medium" if self.kind == "name" else "high" if self.rows * 2 > self.of else "medium" if self.rows * 20 > self.of else "low"


def luhn(number: str) -> bool:
    """The check that every payment card's number passes, and one other number in ten."""
    digits = [int(c) for c in number if c.isdigit()]
    total = sum(sum(divmod(2 * d, 10)) if n % 2 else d for n, d in enumerate(reversed(digits)))
    return 13 <= len(digits) <= 19 and len(set(digits)) > 1 and total % 10 == 0


def named_like_a_person(table: str, name: str) -> bool:
    match = NAMED.search(name)
    # Lists, products and files have a plain "name" too.
    return bool(match) and (name.lower() != "name" or bool(PEOPLE.search(table)))


def columns(database: Postgres) -> list[tuple[str, str, str, str]]:
    system = ", ".join(f"'{s}'" for s in SYSTEM)
    said = database.ask(
        "listing columns",
        "SELECT json_agg(json_build_array(n.nspname, c.relname, a.attname, a.atttypid::regtype::text)) FROM pg_attribute a"
        " JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace"
        f" WHERE c.relkind IN ('r', 'p', 'm') AND a.attnum > 0 AND NOT a.attisdropped AND n.nspname NOT IN ({system}) AND n.nspname NOT LIKE 'pg_temp%'",
    )
    return [tuple(row) for row in json.loads(said or "[]")]


def every_column(database: Database) -> list[str]:
    if isinstance(database, Postgres):
        return [f"{table}.{column}" if schema == "public" else f"{schema}.{table}.{column}" for schema, table, column, _ in columns(database)]
    return [f"{table}.{column}" for table, column in database.columns()]


def look(database: Database, wanted: tuple[str, ...], own: tuple[Pattern, ...] = ()) -> tuple[list[Suspect], list[str]]:
    """The suspects, and the columns of kinds that were not looked into."""
    if not isinstance(database, Postgres):
        return look_here(database, wanted, own)
    found, passed_over = [], []
    asks = "".join(f", count(*) FILTER (WHERE v ~ '{p.pattern.replace(chr(39), chr(39) * 2)}')" for p in own)
    for schema, table, column, kind in columns(database):
        place, name = f"{quoted(schema)}.{quoted(table)}", quoted(column)
        label = f"{table}.{column}" if schema == "public" else f"{schema}.{table}.{column}"
        if kind in ("json", "jsonb"):
            # Every text and number at any depth, under the key that it or the list it is in has.
            source = (
                f"WITH RECURSIVE t(key, v) AS (SELECT '' COLLATE \"C\", {name}::jsonb FROM {place} WHERE {name} IS NOT NULL"
                " UNION ALL SELECT x.key COLLATE \"C\", x.v FROM t CROSS JOIN LATERAL ("
                " SELECT e.key, e.value FROM jsonb_each(CASE jsonb_typeof(t.v) WHEN 'object' THEN t.v ELSE '{}' END) e"
                " UNION ALL SELECT t.key, l.value FROM jsonb_array_elements(CASE jsonb_typeof(t.v) WHEN 'array' THEN t.v ELSE '[]' END) l) AS x(key, v))"
                ", s(key, v) AS (SELECT key, v #>> '{}' FROM t WHERE jsonb_typeof(v) IN ('string', 'number'))"
            )
        elif kind.removesuffix("[]") in ("text", "character varying", "character", "citext", "bigint", "numeric", "name"):
            source = f"WITH s(key, v) AS (SELECT '', {name}::text FROM {place} WHERE {name} IS NOT NULL)"
        elif kind in ("bytea", "xml", "tsvector", "hstore") or kind.endswith("[]"):
            passed_over.append(f"{label} ({kind})")
            continue
        else:
            continue
        said = database.ask(
            f"looking into {label}",
            f"{source} SELECT json_agg(json_build_array(key, n, e, p, c, own)) FROM (SELECT key, count(*) FILTER (WHERE v <> '') AS n,"
            f" count(*) FILTER (WHERE v ~ '{EMAIL}') AS e, count(*) FILTER (WHERE v ~ '{PHONE}') AS p,"
            f" json_agg(substring(v FROM '[2-6][0-9 -]{{12,22}}')) FILTER (WHERE v ~ '{CARD}') AS c, json_build_array({asks.removeprefix(', ')}) AS own FROM s GROUP BY key) AS g",
        )
        for key, rows, emails, phones, cards, others in json.loads(said or "[]"):
            field = f"{label}.{key}" if key else label
            counts = {
                "email": emails,
                "phone": phones,
                "card": sum(luhn(c) for c in cards or []),
                "name": rows if named_like_a_person(table, key or column) else 0,
            }
            counts |= {p.name: n for p, n in zip(own, others)}
            found += [Suspect(field, what, counts[what], rows) for what in (*wanted, *(p.name for p in own)) if counts[what]]
    return found, passed_over


def look_here(database: Database, wanted: tuple[str, ...], own: tuple[Pattern, ...] = ()) -> tuple[list[Suspect], list[str]]:
    """The same for a database that cannot search by form itself: its columns are read whole, in the throwaway copy."""
    found, passed_over = [], []
    for table, column in database.columns():
        rows: dict[str, list[str]] = {}
        values = database.everything(table, column)
        if any(isinstance(v, dict) for v in values):
            passed_over.append(f"{table}.{column} (blob)")
        for value in values:
            for key, text in flat(value):
                rows.setdefault(key, []).append(text)
        for key, texts in rows.items():
            counts = {
                "email": sum(bool(FORMS["email"].search(t)) for t in texts),
                "phone": sum(bool(FORMS["phone"].search(t)) for t in texts),
                "card": sum(any(luhn(m[2]) for m in FORMS["card"].finditer(t)) for t in texts),
                "name": sum(bool(t) for t in texts) if named_like_a_person(table, key or column) else 0,
            }
            counts |= {p.name: sum(bool(re.search(p.pattern, t)) for t in texts) for p in own}
            label = ".".join(filter(None, (table, column, key)))
            found += [Suspect(label, what, counts[what], sum(bool(t) for t in texts)) for what in (*wanted, *(p.name for p in own)) if counts[what]]
    return found, passed_over


def flat(value: object, key: str = "", inside: bool = False) -> Iterator[tuple[str, str]]:
    """Each text and number of a value, with the key that it or the list it is in has. SQLite keeps JSON as text."""
    if isinstance(value, str) and not inside and value.lstrip()[:1] in ("{", "["):
        try:
            value = json.loads(value)
        except ValueError:
            pass
    if isinstance(value, str) or (isinstance(value, int) and not isinstance(value, bool)):
        yield key, str(value)
    elif isinstance(value, list):
        for one in value:
            yield from flat(one, key, True)
    elif isinstance(value, dict) and set(value) != {"bytes"}:
        for name, one in value.items():
            yield from flat(one, name, True)


def unlisted(found: list[Suspect], known: set[str]) -> list[Suspect]:
    return [one for one in found if one.field not in known]


SECRET = r"(SECRET|TOKEN|PASSWORD|PASSWD|APIKEY|API_KEY|PRIVATE_KEY|ACCESS_KEY|CREDENTIAL|_KEY|_PASS|_PWD)"
SECRETS = f"""
for p in /proc/[0-9]*; do
  tr '\\0' '\\n' <$p/environ | sed -n 's/^\\([A-Za-z_][A-Za-z0-9_]*\\)=..*/\\1/p' | grep -iE '{SECRET}' | sed 's/^/env /'
  tr '\\0' '\\n' <$p/cmdline | grep -oiE '^--?[a-z-]*(password|secret|token|api-?key)[a-z-]*=.' | sed 's/=.*//; s/^/argument /'
done 2>/dev/null
find / -xdev -type f -size -64k \\( -name 'id_rsa' -o -name 'id_ed25519' -o -name 'id_ecdsa' -o -name '*.pem' -o -name '*.key' -o -name '.env' -o -name '*.env' \\
  -o -name '.pgpass' -o -name '.my.cnf' -o -name '.netrc' -o -name '.npmrc' -o -name 'credentials' -o -name 'credentials.json' -o -path '*/secrets/*' -o -path '/run/secrets/*' \\) \\
  ! -path '/proc/*' ! -path '/sys/*' ! -path '/usr/share/*' ! -path '/usr/lib/*' ! -path '/etc/ssl/certs/*' 2>/dev/null | sed 's/^/file /'
find /run/secrets /run -maxdepth 2 -type f -name '*secret*' 2>/dev/null | sed 's/^/file /'
find /etc /root /home /opt /srv /app -xdev -type f -size -64k -exec grep -lE -- '-----BEGIN ([A-Z]+ )*PRIVATE KEY-----' {{}} + 2>/dev/null | sed 's/^/file /'
"""
LOGS = r"""find /var/log /tmp /app /data /srv -xdev -type f \( -name '*.log' -o -name '*.log.*' -o -name '*.txt' -o -name '*.csv' \) -size -65536k 2>/dev/null | head -200 |
while read -r f; do case "$f" in *.gz) n=$(zcat "$f" 2>/dev/null | grep -cE "$1");; *) n=$(grep -cE "$1" "$f" 2>/dev/null);; esac; [ "${n:-0}" -gt 0 ] && echo "$n $f"; done; true"""


ARCHIVES = r"""
find / -xdev -type f \( -name '*.gz' -o -name '*.tgz' -o -name '*.zip' -o -name '*.bz2' -o -name '*.xz' -o -name '*.zst' \) -size -262144k \
  ! -path '/proc/*' ! -path '/sys/*' ! -path '/usr/share/*' ! -path '/usr/lib/*' ! -path '/lib/*' 2>/dev/null | head -500 | while read -r f; do
  case "$f" in *.gz|*.tgz) o=zcat;; *.zip) o='unzip -p';; *.bz2) o=bzcat;; *.xz) o=xzcat;; *.zst) o='zstd -dc';; esac
  command -v ${o%% *} >/dev/null && $o "$f" >/dev/null 2>&1 || { echo "closed $f"; continue; }
  if $o "$f" 2>/dev/null | grep -aiqF -f /run/nobody-list; then echo "holds $f"; else echo "clean $f"; fi
done; true"""


def archives(guest: Guest, values: list[str]) -> dict[str, list[str]]:
    """Compressed files, where the outside check cannot see: those that hold a listed value, those with none, and those that could
    not be opened. In the throwaway copy only, as the list is written there."""
    long = [v for v in values if len(v) >= 6 and "\n" not in v]
    guest.put("/run/nobody-list", ("\n".join(long) + "\n").encode())
    said = guest.must("looking into compressed files", ["sh", "-c", ARCHIVES], seconds=300).decode(errors="replace")
    out: dict[str, list[str]] = {"holds": [], "clean": [], "closed": []}
    for how, _, path in (line.partition(" ") for line in said.splitlines()):
        if how in out:
            out[how].append(path)
    return out


def secrets_in(guest: Guest) -> list[str]:
    """Where the machine seems to keep secrets: variables, arguments and files by name, never what is in them. A throwaway copy
    only, as looking reads them."""
    return sorted(set(guest.must("looking for secrets", ["sh", "-c", SECRETS], seconds=120).decode(errors="replace").splitlines()))


def unnamed(found: list[str], policy: Policy) -> list[str]:
    """Those that the policy does not name. What a person has looked at stands in `reviewed`, as `env NAME` or `file PATH`."""
    known = {f"env {c.env}" for c in policy.credentials if c.env} | {f"file {c.file}" for c in policy.credentials if c.file} | set(policy.reviewed)
    if policy.database.get("secret"):
        known.add(f"file {policy.database['secret']}")
    if policy.cache and policy.cache.secret:
        known.add(f"file {policy.cache.secret}")
    if policy.identity:
        known |= {f for f in found if f.startswith("file /etc/ssh/ssh_host_")}
    return [f for f in found if f not in known]


def logs_in(guest: Guest) -> dict[str, int]:
    """Files of text with lines that look like an email: how many lines, by file."""
    said = guest.must("looking into logs", ["sh", "-c", LOGS, "sh", "[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+[.][A-Za-z]{2,}"], seconds=120)
    return {path: int(n) for n, _, path in (line.partition(" ") for line in said.decode(errors="replace").splitlines()) if n.isdigit()}
