# Write an adapter for another database

An adapter tells Nobody how to ask a database for its values, and how to see that it is whole afterwards. It is a Python class in a
package of yours. The engine finds it by itself, and nothing in Nobody has to be changed.

```toml
# pyproject.toml of your package
[project.entry-points."nobody.adapters"]
firebird = "nobody_firebird:Firebird"
```

Install it beside Nobody, and a policy can say `database: {kind: firebird, port: 3050, file: /data/app.fdb}`. `KEYS` names the keys that
your kind takes beside `kind` and `port`. Any other key is refused, so that a typing mistake cannot pass.

```python
class Firebird:
    KEYS = frozenset({"file"})
    needs_cleaner = False          # True: you ask through a program that the cleaner brings along

    def __init__(self, guest, policy):
        self.guest, self.file = guest, policy.database["file"]
```

`guest.must(what, command, input=b"", seconds=60)` runs a command in the machine and returns its output. It refuses the job when the command
fails. Pass values on standard input, never as arguments: every program in the machine can read those.

| Method | Asked of | What it has to do |
| --- | --- | --- |
| `values(field)` | the fork that is thrown away | every value of `field.table`, `field.column`, **old versions of rows included** |
| `indexed(field)` | the fork | whether an index is ordered by it. Invented values then keep that order |
| `in_order(values)` | | the values as that index sorts them |
| `strangers(listed)` | the fork | emails and phones that are still there and no field has any more: `{"email": [...], "phone": [...]}` |
| `columns()`, `everything(table, column)` | the fork | for the search for personal data: all names, and all the values of one column |
| `counts()` | the fork and the copy | rows of each table. They are compared |
| `alive()` | both | what must be the very same after cleaning. Begin the line of a server with `server ` and its process's start |
| `ready()` | the copy, before | `raise Refused(...)` for anything that a replacement in place would break: checksums, compression, encryption |
| `settle()` | the copy, after | what the database has to do so that no old page is left |
| `whole(real)` | the copy | has the database check its own indexes and returns how many, or refuses |

Values are replaced by others **of the same length in bytes**, in the memory of all programs while they are held still, and in files.
So you never write to the database. You only have to know when that is not safe, and say so in `ready()`.

An adapter that lacks any of these is not loaded. The digest of its file goes into the signed record of every job that used it, as
`software.adapter`, so that whoever reads it can tell which one it was. It runs with the engine's rights: install only what you trust.

Look at [sqlite.py](../engine/nobody/adapters/sqlite.py) first. It is the shortest whole one. The independent check knows nothing of adapters:
a mistake in yours ends in a refused copy, as long as the value was listed. A value that `values()` forgets is never looked for, so
test that with rows that were changed and deleted.
