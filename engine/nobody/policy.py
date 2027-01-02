"""The policy file: what must not be in the copy, and how to tell that the copy still works."""

from __future__ import annotations

import dataclasses
import hashlib
import re
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import yaml

WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
DETECTS = ("email", "phone", "card", "name", "iban", "ssn", "address", "birth")
REQUIRE = ("approval", "no_step_back", "same_state", "separate_from_source", "secrets_listed")
JOINED = ("fields", "detect", "reviewed", "watch", "keep", "may_change", "drop")
SPAN = re.compile(r"(\d+)([mhd])\Z")


class BadPolicy(ValueError):
    pass


@dataclass(frozen=True)
class Field:
    """A column, or one key of a JSON column: TABLE.COLUMN or TABLE.COLUMN.KEY."""

    table: str
    column: str
    key: str | None

    def __str__(self) -> str:
        return ".".join(filter(None, (self.table, self.column, self.key)))


@dataclass(frozen=True)
class Credential:
    """A secret, where it is read (`env` of the machine or `file`), and what else is made from it."""

    name: str
    env: str | None
    file: str | None
    role: str | None
    """The database role whose password it is."""
    hash: str | None
    """sha256 or bcrypt: a column holds this hash of it."""
    column: Field | None
    login: str | None
    """A script that signs in with the secret on its standard input, and says accepted or refused. A role's password needs
    none, as the database's adapter tries it."""
    cache: bool = False
    """It is the password of the policy's cache, which keeps a hash of it and tries it itself."""
    elsewhere: bool = False
    """It opens another machine of the group, whose policy has it too and tries it."""


@dataclass(frozen=True)
class Cache:
    """Redis in the same machine."""

    port: int
    secret: str | None
    """The file with its password."""


@dataclass(frozen=True)
class Pattern:
    """A kind of personal data that only this organisation has, such as its customers' numbers."""

    name: str
    pattern: str


@dataclass(frozen=True)
class Policy:
    source: str
    database: dict[str, str]
    port: int
    """Where the database listens inside the machine, or for SQLite the app."""
    fields: tuple[Field, ...]
    credentials: tuple[Credential, ...]
    health: str
    bug: str
    keep: tuple[str, ...]
    """Programs whose processes must be the very same ones after cleaning."""
    expires_after: timedelta
    separate: bool
    digest: str
    detect: tuple[str, ...] = ()
    """Kinds of personal data that are looked for in every column of the database."""
    reviewed: tuple[str, ...] = ()
    """Columns that a person has looked at and that may stay as they are, though they look like personal data."""
    cache: Cache | None = None
    together: str | None = None
    """A script that says connected when the machine finds the others of its group."""
    approval: bool = False
    """Whether another person than who had it made has to approve a copy before it is opened."""
    watch: tuple[str, ...] = ()
    """Folders whose files are compared before and after cleaning, by name, mode, owner and size."""
    may_change: tuple[str, ...] = ()
    """Tables, programs, ports and files that may have less in them after cleaning, by name."""
    same_state: bool = False
    """Whether a copy that lost rows, files, programs or ports is refused."""
    regression: bool = False
    """Whether a copy is refused when it was checked less well than the last verified one of the same machine and bug."""
    patterns: tuple[Pattern, ...] = ()
    secrets_listed: bool = False
    """Whether a source with a secret that the policy does not name is refused."""
    locale: str | None = None
    """Whose names invented names are like. Without it they are letters of the same shape."""
    repeat: bool = False
    """Whether a real value gets the same invented one in every job, by a key that stays on the controller."""
    identity: bool = False
    """Whether the machine's own id and its SSH host keys are replaced too."""
    also: tuple[str, ...] = ()
    """More scripts that have to end well, in a fork of the source and in the finished copy."""
    same: tuple[str, ...] = ()
    """Scripts that have to say the very same in both, such as an answer of the app with no person in it."""
    drop: tuple[str, ...] = ()
    """Files that the copy does without, such as old logs: written over with zeros, then removed."""
    plugin: type | None = dataclasses.field(default=None, compare=False)
    """The adapter, when it is not one of Nobody's own."""


def plugins() -> dict[str, type]:
    from .adapters import plugins as there

    return there()


def _only(at: str, given: Any, known: set[str], needed: set[str]) -> dict[str, Any]:
    if not isinstance(given, dict):
        raise BadPolicy(f"{at} must be a mapping")
    if unknown := set(given) - known:
        # A misspelt rule must never pass for one that is met.
        raise BadPolicy(f"{at} has unknown keys: {', '.join(sorted(map(str, unknown)))}")
    if missing := needed - set(given):
        raise BadPolicy(f"{at} lacks {', '.join(sorted(missing))}")
    return given


def _field(at: str, text: Any) -> Field:
    parts = text.split(".") if isinstance(text, str) else []
    if len(parts) not in (2, 3) or not all(WORD.match(p) for p in parts):
        raise BadPolicy(f"{at} must be TABLE.COLUMN or TABLE.COLUMN.KEY")
    return Field(parts[0], parts[1], parts[2] if len(parts) == 3 else None)


def _credential(at: str, given: Any) -> Credential:
    one = _only(at, given, {"name", "env", "file", "role", "hash", "column", "login", "cache", "elsewhere"}, {"name"})
    if ("env" in one) == ("file" in one):
        raise BadPolicy(f"{at} must have either env or file")
    if ("hash" in one) != ("column" in one) or one.get("hash") not in (None, "sha256", "bcrypt"):
        raise BadPolicy(f"{at}: hash is sha256 or bcrypt, and goes with column")
    if one.get("role") is not None and not WORD.match(one["role"]):
        raise BadPolicy(f"{at}.role is not a role's name")
    for flag in ("cache", "elsewhere"):
        if one.get(flag, False) not in (True, False):
            raise BadPolicy(f"{at}.{flag} is true or false")
    if one.get("elsewhere") and any(k in one for k in ("role", "login", "cache", "hash")):
        raise BadPolicy(f"{at} is tried on the machine it opens, so it has no role, login, cache or hash here")
    if not one.get("elsewhere") and not one.get("role") and not one.get("login") and not one.get("cache"):
        raise BadPolicy(f"{at} needs role, login or cache, or nothing would show that the copy's secret fails on the source")
    column = _field(f"{at}.column", one["column"]) if "column" in one else None
    return Credential(one["name"], one.get("env"), one.get("file"), one.get("role"), one.get("hash"), column, one.get("login"), one.get("cache", False), one.get("elsewhere", False))


def _patterns(given: Any) -> tuple[Pattern, ...]:
    out = []
    for number, one in enumerate(given or []):
        at = f"patterns[{number}]"
        one = _only(at, one, {"name", "pattern", "words"}, {"name"})
        if not isinstance(one["name"], str) or not WORD.match(one["name"]) or one["name"] in DETECTS or ("pattern" in one) == ("words" in one):
            raise BadPolicy(f"{at} has a name of its own, and either a pattern or words")
        if "words" in one:
            if not isinstance(one["words"], list) or not one["words"] or not all(isinstance(w, str) and re.fullmatch(r"[\w @&/-]{3,60}", w) for w in one["words"]):
                raise BadPolicy(f"{at}.words lists words of 3 letters or more")
            pattern = "(^|[^A-Za-z0-9])(" + "|".join(one["words"]) + ")([^A-Za-z0-9]|$)"
        else:
            pattern = one["pattern"]
        # What Postgres and Python read alike: no lookaround, no backreference.
        if not isinstance(pattern, str) or len(pattern) > 4000 or "(?" in pattern or re.search(r"\\[^dws.+*()\[\]{}|^$?/-]", pattern):
            raise BadPolicy(f"{at}.pattern can use groups, classes, counts and \\d \\w \\s, and nothing more")
        try:
            if re.search(pattern, ""):
                raise BadPolicy(f"{at}.pattern fits an empty text")
        except re.error:
            raise BadPolicy(f"{at}.pattern is no pattern") from None
        out.append(Pattern(one["name"], pattern))
    return tuple(out)


def join(base: dict, own: dict) -> dict:
    """What a policy adds to the one it extends. It can make it stricter: a rule that the base asks for stays asked for."""
    out = dict(base)
    for key, value in own.items():
        old = base.get(key)
        if key in JOINED and isinstance(old, list) and isinstance(value, list):
            out[key] = [*old, *(v for v in value if v not in old)]
        elif key in ("credentials", "patterns") and isinstance(old, list) and isinstance(value, list):
            named = {v.get("name") for v in value if isinstance(v, dict)}
            out[key] = [*(o for o in old if not (isinstance(o, dict) and o.get("name") in named)), *value]
        elif key == "require" and isinstance(old, dict) and isinstance(value, dict):
            out[key] = old | {k: (old.get(k) or v) if isinstance(v, bool) else v for k, v in value.items()}
        elif key == "checks" and isinstance(old, dict) and isinstance(value, dict):
            more = {k: [*(old.get(k) or []), *(v for v in value.get(k) or [] if v not in (old.get(k) or []))] for k in ("also", "same") if k in old or k in value}
            out[key] = old | value | more
        elif key in ("database", "cache", "invent") and isinstance(old, dict) and isinstance(value, dict):
            out[key] = old | value
        elif key == "expires_after" and old is not None and SPAN.match(str(old)) and SPAN.match(str(value)):
            out[key] = min(old, value, key=_span)
        else:
            out[key] = value
    return out


def _span(text: Any) -> timedelta:
    span = SPAN.match(str(text))
    assert span
    return timedelta(**{{"m": "minutes", "h": "hours", "d": "days"}[span[2]]: int(span[1])})


def chain(path: Path) -> list[Path]:
    """The policy's own file and those it extends, nearest first. They are in one folder, as their scripts are."""
    out = [path]
    while True:
        try:
            top = yaml.safe_load(out[-1].read_text(encoding="utf-8"))
        except yaml.YAMLError:
            raise BadPolicy(f"{out[-1].name} is not YAML") from None
        name = top.get("extends") if isinstance(top, dict) else None
        if name is None:
            return out
        if not isinstance(name, str) or "/" in name or "\\" in name or not name.endswith(".yaml") or not (path.parent / name).exists():
            raise BadPolicy("extends names another policy in the same folder, such as base.yaml")
        if path.parent / name in out or len(out) > 5:
            raise BadPolicy("the policies extend one another in a circle, or more than five deep")
        out.append(path.parent / name)


def parse(text: str) -> Policy:
    try:
        return build(yaml.safe_load(text), hashlib.sha256(text.encode()).hexdigest())
    except yaml.YAMLError:
        raise BadPolicy("the policy is not YAML") from None


def build(given: Any, digest: str) -> Policy:
    top = _only(
        "the policy",
        given,
        {"version", "source", "database", "fields", "credentials", "checks", "keep", "require", "expires_after", "detect", "reviewed", "cache", "watch", "may_change", "patterns", "invent", "drop"},
        {"version", "source", "database", "fields", "checks", "keep", "expires_after"},
    )
    if top["version"] != 1:
        raise BadPolicy("version must be 1")
    plugin = None
    kind = top["database"].get("kind") if isinstance(top["database"], dict) else None
    if kind == "sqlite":
        # No server listens, so the policy names a port of the app: the way the network is tried has to work somewhere.
        database = _only("database", top["database"], {"kind", "file", "port"}, {"kind", "file", "port"})
        if not isinstance(database["file"], str) or not re.match(r"/[^\0\n?#]+\Z", database["file"]):
            raise BadPolicy("database.file must be a whole path")
    elif kind == "mysql":
        database = _only("database", top["database"], {"kind", "name", "user", "port", "secret"}, {"kind", "name", "user", "secret"})
        if not isinstance(database["secret"], str) or not re.match(r"/[^\0\n]+\Z", database["secret"]):
            raise BadPolicy("database.secret must be the whole path of the file with the user's password")
    elif kind == "postgres":
        database = _only("database", top["database"], {"kind", "name", "user", "port"}, {"kind", "name", "user"})
    elif isinstance(kind, str) and (plugin := plugins().get(kind)):
        database = _only("database", top["database"], {"kind", "port", *plugin.KEYS}, {"kind", "port"})
        if not all(isinstance(v, str) and re.match(r"[A-Za-z0-9_./-]{1,200}\Z", v) for k, v in database.items() if k != "port"):
            raise BadPolicy("database has an option that is not a plain word or path")
    else:
        raise BadPolicy("database.kind must be postgres, mysql or sqlite, or the name of an adapter that is installed")
    database = dict(database)
    port = database.pop("port", 3306 if kind == "mysql" else 5432)
    if not isinstance(port, int) or not 0 < port < 1 << 16:
        raise BadPolicy("database.port is not a port")
    if not plugin and not all(isinstance(v, str) and WORD.match(v) for k, v in database.items() if k not in ("file", "secret")):
        raise BadPolicy("database has a name that is not a plain word")
    if not isinstance(top["fields"], list) or not top["fields"]:
        raise BadPolicy("fields must list at least one field")
    checks = _only("checks", top["checks"], {"health", "bug", "together", "also", "same"}, {"health", "bug"})
    for which in ("also", "same"):
        if not isinstance(checks.get(which, []), list) or not all(isinstance(s, str) for s in checks.get(which, [])):
            raise BadPolicy(f"checks.{which} lists scripts")
    drop = top.get("drop") or []
    if not isinstance(drop, list) or not all(isinstance(d, str) and re.match(r"/[A-Za-z0-9_.@+/-]*[A-Za-z0-9_-][A-Za-z0-9_.*@+/-]*\Z", d) and "/../" not in d and d.count("/") > 1 for d in drop):
        raise BadPolicy("drop lists files by their whole path, such as /var/log/app/*.gz")
    # What the policy may ask for is only ever stricter: none of these can be turned off yet.
    require = _only("require", top.get("require") or {}, {"unread_pages", "matches", *REQUIRE}, set())
    if require.get("unread_pages", 0) != 0 or require.get("matches", 0) != 0:
        raise BadPolicy("require.unread_pages and require.matches can only be 0")
    for rule in REQUIRE:
        if not isinstance(require.get(rule, False), bool):
            raise BadPolicy(f"require.{rule} must be true or false")
    if not isinstance(top["keep"], list) or not top["keep"]:
        raise BadPolicy("keep must list at least one program")
    detect, reviewed = top.get("detect") or [], top.get("reviewed") or []
    if not isinstance(detect, list) or set(detect) - set(DETECTS):
        raise BadPolicy("detect can list " + ", ".join(DETECTS))
    if not isinstance(reviewed, list) or not all(isinstance(r, str) for r in reviewed) or (reviewed and not detect and not top.get("patterns")):
        raise BadPolicy("reviewed lists columns by name, and goes with detect")
    if kind == "sqlite" and any(isinstance(c, dict) and c.get("role") for c in top.get("credentials") or []):
        raise BadPolicy("SQLite has no roles, so a credential needs login")
    cache = None
    if "cache" in top:
        given = _only("cache", top["cache"], {"kind", "port", "secret"}, {"kind"})
        if given["kind"] != "redis" or not isinstance(given.get("port", 6379), int):
            raise BadPolicy("cache.kind must be redis, and cache.port a number")
        cache = Cache(given.get("port", 6379), given.get("secret"))
    if any(isinstance(c, dict) and c.get("cache") for c in top.get("credentials") or []) and not cache:
        raise BadPolicy("a credential is the cache's, and the policy has no cache")
    watch, may_change = top.get("watch") or [], top.get("may_change") or []
    if not isinstance(watch, list) or not all(isinstance(w, str) and re.match(r"/[^\0\n]*\Z", w) for w in watch):
        raise BadPolicy("watch lists folders by their whole path")
    if not isinstance(may_change, list) or not all(isinstance(m, str) for m in may_change):
        raise BadPolicy("may_change lists tables, programs, ports and files by name")
    made = _only("invent", top.get("invent") or {}, {"locale", "repeat", "identity"}, set())
    from .names import NAMES

    if made.get("locale") not in (None, *NAMES) or not all(isinstance(made.get(k, False), bool) for k in ("repeat", "identity")):
        raise BadPolicy("invent.locale is one of " + ", ".join(NAMES) + ", and invent.repeat and invent.identity are true or false")
    if not SPAN.match(str(top["expires_after"])):
        raise BadPolicy("expires_after must be a number and m, h or d, such as 24h")
    return Policy(
        source=str(top["source"]),
        database=database,
        port=port,
        fields=tuple(_field(f"fields[{n}]", f) for n, f in enumerate(top["fields"])),
        credentials=tuple(_credential(f"credentials[{n}]", c) for n, c in enumerate(top.get("credentials") or [])),
        health=str(checks["health"]),
        bug=str(checks["bug"]),
        keep=tuple(map(str, top["keep"])),
        expires_after=_span(top["expires_after"]),
        separate=bool(require.get("separate_from_source", True)),
        approval=require.get("approval", False),
        watch=tuple(watch),
        may_change=tuple(may_change),
        same_state=require.get("same_state", False),
        regression=require.get("no_step_back", False),
        digest=digest,
        patterns=_patterns(top.get("patterns")),
        secrets_listed=require.get("secrets_listed", False),
        locale=made.get("locale"),
        repeat=made.get("repeat", False),
        identity=made.get("identity", False),
        also=tuple(checks.get("also", [])),
        same=tuple(checks.get("same", [])),
        drop=tuple(drop),
        plugin=plugin,
        detect=tuple(detect),
        reviewed=tuple(reviewed),
        cache=cache,
        together=str(checks["together"]) if "together" in checks else None,
    )


def load(path: Path, source: str | None = None, bug: Path | None = None) -> Policy:
    """SOURCE and BUG are what the command line asks for instead of the file's own. The digest then covers them too."""
    files = chain(path)
    if len(files) == 1:
        policy = parse(path.read_text(encoding="utf-8"))
    else:
        texts = [file.read_text(encoding="utf-8") for file in reversed(files)]
        whole: dict = {}
        for text in texts:
            whole = join(whole, {k: v for k, v in yaml.safe_load(text).items() if k != "extends"})
        policy = build(whole, hashlib.sha256("\0".join(texts).encode()).hexdigest())
    if bug is not None:
        bug = bug.resolve()
        if bug == (path.parent / policy.bug).resolve():
            bug = None
    if source in (None, policy.source) and bug is None:
        return policy
    digest = hashlib.sha256(policy.digest.encode())
    digest.update(f"\0{source or policy.source}\0".encode() + (bug.read_bytes() if bug else b""))
    return dataclasses.replace(policy, source=source or policy.source, bug=str(bug or policy.bug), digest=digest.hexdigest())
