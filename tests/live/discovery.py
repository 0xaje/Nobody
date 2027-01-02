"""What `nobody detect` finds and what it misses: columns of invented personal data, written in many ways, beside columns that only
look like it. The values are made here and share no code with the detector, apart from the list of given names, so names are made
of others too.

    PYTHONPATH=engine python tests/live/discovery.py [CONTAINER] > results/discovery.md

Needs no virtax. With the name of a docker container that runs Postgres, with a user and a database "postgres", the columns are
put there and Postgres searches them itself. Without one they are read and searched in Python, as for SQLite and MySQL.
"""

from __future__ import annotations

import json
import random
import string
import subprocess
import sys
from collections import defaultdict
from types import SimpleNamespace

from nobody import detect
from nobody.adapters.postgres import Postgres
from nobody.names import NAMES

ROWS = 200
PICK = random.Random(20270102)


def digits(count: int) -> str:
    return "".join(PICK.choice(string.digits) for _ in range(count))


def word(least: int = 4, most: int = 9) -> str:
    return "".join(PICK.choice(string.ascii_lowercase) for _ in range(PICK.randint(least, most)))


def card(groups: str = " ") -> str:
    body = PICK.choice("45") + digits(14)
    last = next(d for d in string.digits if (sum(sum(map(int, str(int(c) * 2))) if n % 2 == 0 else int(c) for n, c in enumerate(body)) + int(d)) % 10 == 0)
    whole = body + last
    return groups.join(whole[n : n + 4] for n in range(0, 16, 4))


def account(spaces: bool) -> str:
    country, size = PICK.choice((("DE", 18), ("NL", 0), ("FR", 23), ("GB", 1)))
    body = "ABNA" + digits(10) if country == "NL" else "NWBK" + digits(14) if country == "GB" else digits(size)
    check = 98 - int("".join(str(int(c, 36)) for c in body + country + "00")) % 97
    whole = f"{country}{check:02d}{body}"
    return " ".join(whole[n : n + 4] for n in range(0, len(whole), 4)) if spaces else whole


known = sorted({n for there in NAMES.values() for names in there.values() for n in names})
# Common given names of places whose names the detector does not have.
OTHER = "Hiroshi Yuki Wei Jing Priya Arjun Sanjay Olga Dmitri Svetlana Mehmet Aylin Fatih Linh Nguyen Somchai Kwame Akosua Tendai Chipo Lars Ingrid Bjorn Aino Zoltan Agnieszka Piotr Katarzyna".split()

FULL = {
    "email": {
        "users.a": lambda: f"{word()}.{word()}@{word()}.example",
        "log.b": lambda: f"mail to <{word()}+tag@{word()}.co.example> failed",
        "raw.c": lambda: json.dumps({"who": {"address": f"{word()}_{digits(2)}@{word()}.example"}}),
        "users.local_only": lambda: f"{word()}@localhost",
        "users.hidden": lambda: f"{word()} at {word()} dot com",
    },
    "phone": {
        "a.plus": lambda: f"+{PICK.choice(('234', '44', '49', '1'))} {digits(3)} {digits(3)} {digits(4)}",
        "a.plus_joined": lambda: f"+{PICK.choice(('234', '44', '49'))}{digits(10)}",
        "a.brackets": lambda: f"({digits(3)}) {digits(3)}-{digits(4)}",
        "a.home": lambda: f"0{digits(3)} {digits(3)} {digits(4)}",
        "a.home_joined": lambda: f"0{digits(10)}",
        "users.mobile": lambda: f"0{digits(10)}",
        "a.us_dashes": lambda: f"{PICK.randint(200, 999)}-{PICK.randint(200, 999)}-{digits(4)}",
    },
    "card": {"a.groups": lambda: card(), "a.joined": lambda: card(""), "a.dashes": lambda: card("-"), "a.in_text": lambda: f"paid with {card()}."},
    "iban": {"a.groups": lambda: account(True), "a.joined": lambda: account(False), "a.in_text": lambda: f"to {account(True)}, thanks"},
    "ssn": {"a.dashes": lambda: f"{PICK.randint(100, 799)}-{PICK.randint(10, 99)}-{PICK.randint(1000, 9999)}", "users.national_id": lambda: digits(11), "a.joined": lambda: str(PICK.randint(100000000, 799999999))},
    "name": {
        "orders.customer_name": lambda: f"{word().title()} {word().title()}",
        "users.lastName": lambda: word().title(),
        "a.display": lambda: f"{PICK.choice(known)} {word().title()}",
        "a.turned": lambda: f"{word().title()}, {PICK.choice(known)}",
        "a.elsewhere": lambda: f"{PICK.choice(OTHER)} {word().title()}",
        "a.given_alone": lambda: PICK.choice(known),
        "a.in_text": lambda: f"spoke with {PICK.choice(known)} {word().title()} today",
    },
    "address": {
        "a.english": lambda: f"{PICK.randint(1, 400)} {word().title()} {PICK.choice(('Street', 'Road', 'Avenue', 'Close', 'Way'))}, {word().title()}",
        "a.german": lambda: f"{word().title()}{PICK.choice(('straße', 'strasse', 'weg', 'platz'))} {PICK.randint(1, 200)}",
        "a.french": lambda: f"{PICK.randint(1, 200)} rue {word().title()}",
        "a.spanish": lambda: f"Calle {word().title()} {PICK.randint(1, 200)}",
        "users.postal_code": lambda: digits(5),
        "a.postcodes": lambda: digits(5),
        "a.japanese": lambda: f"{PICK.randint(1, 9)}-{PICK.randint(1, 30)}-{PICK.randint(1, 30)} {word().title()}-ku",
    },
    "birth": {"users.dateOfBirth": lambda: f"19{PICK.randint(40, 99)}-0{PICK.randint(1, 9)}-1{PICK.randint(0, 9)}", "users.dob": lambda: f"1{PICK.randint(0, 9)}/0{PICK.randint(1, 9)}/19{PICK.randint(40, 99)}", "a.day": lambda: f"19{PICK.randint(40, 99)}-0{PICK.randint(1, 9)}-1{PICK.randint(0, 9)}"},
}
INNOCENT = {
    "t.uuid": lambda: f"{PICK.getrandbits(128):032x}", "t.uuid_dashes": lambda: f"{digits(8)}-{digits(4)}-4{digits(3)}-a{digits(3)}-{digits(12)}",
    "t.time": lambda: f"2026-{PICK.randint(10, 12)}-{PICK.randint(10, 28)} {PICK.randint(10, 23)}:{PICK.randint(10, 59)}:{PICK.randint(10, 59)}", "t.epoch": lambda: str(PICK.randint(1_600_000_000, 1_900_000_000)),
    "t.epoch_ms": lambda: str(PICK.randint(1_600_000_000_000, 1_900_000_000_000)), "t.ip": lambda: ".".join(str(PICK.randint(1, 254)) for _ in range(4)),
    "t.version": lambda: f"{PICK.randint(0, 20)}.{PICK.randint(0, 20)}.{PICK.randint(0, 20)}", "t.price": lambda: f"{PICK.randint(1, 9999)}.{digits(2)}", "t.order": lambda: f"ORD-{digits(4)}-{digits(6)}",
    "t.sku": lambda: f"{word(3, 3).upper()}-{digits(4)}-{word(2, 2).upper()}", "t.hash": lambda: f"{PICK.getrandbits(256):064x}", "t.url": lambda: f"https://{word()}.example/{word()}/{digits(4)}",
    "products.name": lambda: f"{word().title()} {PICK.choice(('Lamp', 'Chair', 'Table', 'Bag'))}", "t.title": lambda: " ".join(word() for _ in range(5)).capitalize(), "t.point": lambda: f"{PICK.uniform(-90, 90):.5f}, {PICK.uniform(-180, 180):.5f}",
    "t.handle": lambda: f"@{word()}", "files.filename": lambda: f"{word()}.{PICK.choice(('pdf', 'png'))}", "t.barcode": lambda: digits(13), "t.long_number": lambda: digits(16),
}


class Container:
    """What the adapter needs of a machine: to run a command in it."""

    def __init__(self, name: str) -> None:
        self.name = name

    def must(self, what: str, command: list[str], given: bytes = b"", *, seconds: int = 60) -> bytes:
        return subprocess.run(["docker", "exec", "-i", self.name, *command], input=given, stdout=subprocess.PIPE, timeout=seconds, check=True).stdout


def table(columns: dict) -> tuple[object, dict]:
    made = {place: [make() for _ in range(ROWS)] for place, make in columns.items()}
    if sys.argv[1:]:
        database = Postgres(Container(sys.argv[1]), SimpleNamespace(database={"user": "postgres", "name": "postgres"}))
        sql = "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
        tables: dict[str, dict[str, list[str]]] = defaultdict(dict)
        for place, values in made.items():
            name, column = place.split(".")
            tables[name][column] = values
        for name, there in tables.items():
            kinds = ", ".join(f'"{c}" {"jsonb" if v[0].startswith("{") else "text"}' for c, v in there.items())
            rows = ", ".join("(" + ", ".join("'" + v.replace("'", "''") + "'" for v in row) + ")" for row in zip(*there.values()))
            sql += f'CREATE TABLE "{name}" ({kinds}); INSERT INTO "{name}" VALUES {rows};'
        database.ask("filling", sql)
        return database, made
    return SimpleNamespace(columns=lambda: [tuple(p.split(".")) for p in made], everything=lambda t, c: made[f"{t}.{c}"]), made


def main() -> None:
    print(f"""# What `nobody detect` finds

Columns of {ROWS} invented values each, looked through as `nobody detect` does, {"by Postgres" if sys.argv[1:] else "in Python"}. "Rows" is how many of them it counted. Made by
`tests/live/discovery.py`. Every kind has columns that it misses, and they are in the table: a person has to read the list
of columns, and `detect` only helps.

| Kind | How it is written | Column seen | Rows | One of them |
| --- | --- | --- | ---: | --- |""")
    seen, whole = 0, 0
    for kind, columns in FULL.items():
        database, made = table(columns)
        rows: dict[str, int] = defaultdict(int)
        for one in detect.look(database, detect.KINDS)[0]:
            if one.kind == kind:
                rows[".".join(one.field.split(".")[:2])] += one.rows
        for place, values in made.items():
            whole, seen = whole + 1, seen + bool(rows[place])
            print(f"| {kind} | {place} | {'yes' if rows[place] else '**no**'} | {rows[place]} | `{values[0]}` |")
    database, made = table(INNOCENT)
    wrong: dict[str, list[str]] = defaultdict(list)
    for one in detect.look(database, detect.KINDS)[0]:
        wrong[one.field].append(f"{one.kind}: {one.rows}")
    print(f"\n{seen} of {whole} columns were seen.\n\n## Columns with nobody in them\n\n{len(wrong)} of {len(made)} were suspected wrongly. A person clears such a column with `reviewed`.\n\n| Column | Suspected as | One of them |\n| --- | --- | --- |")
    for place, values in made.items():
        print(f"| {place} | {', '.join(wrong[place]) if place in wrong else ''} | `{values[0]}` |")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    main()
