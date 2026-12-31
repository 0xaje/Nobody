"""One adapter for each kind of database. A new one needs these methods, and nothing else in the engine names a database:

In the fork that is thrown away
    values(field)       every value of a listed field, old versions of rows included
    indexed(field)      whether an index is ordered by it, so that invented values must keep the order
    in_order(values)    the values as that index sorts them
    strangers(listed)   emails and phones that no field has any more and that are still there, by kind
    role_secrets(role, real, made), accepts(address, role, password)     when it has roles

In the copy
    alive()             what must be the very same afterwards; for a server, a line that begins with "server "
    ready()             refuses what replacement in place would break
    settle()            after the replacement
    whole(real)         has the database check itself, and returns how much was checked, or refuses

`needs_cleaner` says that it asks through the cleaner's program, as the database has no command of its own.
"""

from __future__ import annotations

from ..cluster import Guest
from ..policy import Policy
from .mysql import MySQL
from .postgres import Postgres
from .sqlite import SQLite

Database = Postgres | MySQL | SQLite


def open_database(guest: Guest, policy: Policy) -> Database:
    return {"postgres": Postgres, "mysql": MySQL, "sqlite": SQLite}[policy.database["kind"]](guest, policy)
