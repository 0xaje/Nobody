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

if TYPE_CHECKING:
    from .adapters import Database

KINDS = ("email", "phone", "card", "name")
# A name has no form of its own, so its column's name has to say it.
NAMED = re.compile(r"(^|_)(full|first|last|sur|given|family|middle|maiden|customer|contact|holder)_?name$|^(name|surname|fullname|firstname|lastname)$", re.I)
PEOPLE = re.compile(r"(user|customer|client|person|people|member|subscriber|contact|employee|patient|account|profile)s?$", re.I)


@dataclass(frozen=True)
class Suspect:
    field: str
    kind: str
    rows: int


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


def look(database: Database, wanted: tuple[str, ...]) -> tuple[list[Suspect], list[str]]:
    """The suspects, and the columns of kinds that were not looked into."""
    if not isinstance(database, Postgres):
        return look_here(database, wanted)
    found, passed_over = [], []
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
            f"{source} SELECT json_agg(json_build_array(key, n, e, p, c)) FROM (SELECT key, count(*) FILTER (WHERE v <> '') AS n,"
            f" count(*) FILTER (WHERE v ~ '{EMAIL}') AS e, count(*) FILTER (WHERE v ~ '{PHONE}') AS p,"
            f" json_agg(substring(v FROM '[2-6][0-9 -]{{12,22}}')) FILTER (WHERE v ~ '{CARD}') AS c FROM s GROUP BY key) AS g",
        )
        for key, rows, emails, phones, cards in json.loads(said or "[]"):
            field = f"{label}.{key}" if key else label
            counts = {
                "email": emails,
                "phone": phones,
                "card": sum(luhn(c) for c in cards or []),
                "name": rows if named_like_a_person(table, key or column) else 0,
            }
            found += [Suspect(field, what, counts[what]) for what in wanted if counts[what]]
    return found, passed_over


def look_here(database: Database, wanted: tuple[str, ...]) -> tuple[list[Suspect], list[str]]:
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
            label = ".".join(filter(None, (table, column, key)))
            found += [Suspect(label, what, counts[what]) for what in wanted if counts[what]]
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
