"""One adapter for each kind of database. A new one needs these methods (docs/ADAPTERS.md), and nothing else in the engine names one:

In the fork that is thrown away
    values(field)       every value of a listed field, old versions of rows included
    indexed(field)      whether an index is ordered by it, so that invented values must keep the order
    in_order(values)    the values as that index sorts them
    strangers(listed)   emails and phones that no field has any more and that are still there, by kind
    columns(), everything(table, column)    for the search for personal data: names, and all the values of a column
    counts()            how many rows each table has
    role_secrets(role, real, made), accepts(address, role, password)     when it has roles

In the copy
    alive()             what must be the very same afterwards; for a server, a line that begins with "server "
    ready()             refuses what replacement in place would break
    settle()            after the replacement
    whole(real)         has the database check itself, and returns how much was checked, or refuses

`needs_cleaner` says that it asks through the cleaner's program, as the database has no command of its own.
"""

from __future__ import annotations

import hashlib
import inspect
from importlib.metadata import entry_points
from pathlib import Path

from ..cluster import Guest
from ..policy import Policy
from .mysql import MySQL
from .postgres import Postgres
from .sqlite import SQLite

Database = Postgres | MySQL | SQLite
OWN = {"postgres": Postgres, "mysql": MySQL, "sqlite": SQLite}
NEEDS = ("values", "indexed", "in_order", "strangers", "columns", "everything", "counts", "alive", "ready", "settle", "whole")


def lacks(adapter: object) -> list[str]:
    """What a class would need to be an adapter."""
    missing = [name for name in NEEDS if not callable(getattr(adapter, name, None))]
    missing += ["needs_cleaner"] if not isinstance(getattr(adapter, "needs_cleaner", None), bool) else []
    return missing + (["KEYS"] if not isinstance(getattr(adapter, "KEYS", None), (set, frozenset)) else [])


def plugins() -> dict[str, type]:
    """Adapters of others, which a package names under `nobody.adapters`. One that lacks something is not there."""
    found = {}
    for entry in entry_points(group="nobody.adapters"):
        if entry.name not in OWN:
            adapter = entry.load()
            if not lacks(adapter):
                found[entry.name] = adapter
    return found


def digest(adapter: type) -> str:
    """Of the file it comes from, for the signed record."""
    return hashlib.sha256(Path(inspect.getfile(adapter)).read_bytes()).hexdigest()


def open_database(guest: Guest, policy: Policy) -> Database:
    return (getattr(policy, "plugin", None) or OWN[policy.database["kind"]])(guest, policy)
