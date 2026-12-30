"""What virtax's control plane keeps about a machine, outside its memory and disks: its variables, command and labels. A
point carries it, and every command started later is given it."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import virtax

from .errors import Refused


def cleaned(env: Mapping[str, object], pairs: Mapping[str, str]) -> dict[str, str]:
    """The variables that hold a real value, with the invented one in its place."""
    out = {}
    for name, value in env.items():
        if not isinstance(value, str):
            raise Refused(f"the variable {name} comes from a secret store, and a copy would be given the real secret")
        new = value
        # The longest first, so that a value inside another does not break it up.
        for real in sorted(pairs, key=len, reverse=True):
            new = new.replace(real, pairs[real])
        if new != value:
            out[name] = new
    return out


def replace(client: virtax.Client, machine: str, pairs: Mapping[str, str]) -> list[str]:
    inside = client.machine.get(machine).inside
    if inside is None:
        return []
    if inside.env_from or inside.files:
        raise Refused("the machine is given secrets from a store, and a copy would be given the real ones")
    changed = cleaned(inside.env, pairs)
    for name, value in changed.items():
        client.machine.set_env(machine, name, value)
    return sorted(changed)


def holds(record: object, values: Iterable[str]) -> int:
    """How many of the values are anywhere in the record."""
    texts: list[str] = []

    def walk(thing: object) -> None:
        if isinstance(thing, str):
            texts.append(thing)
        elif isinstance(thing, Mapping):
            for key, value in thing.items():
                walk(key)
                walk(value)
        elif isinstance(thing, (list, tuple, set, frozenset)):
            for one in thing:
                walk(one)
        elif hasattr(thing, "__dataclass_fields__"):
            for name in thing.__dataclass_fields__:
                walk(getattr(thing, name))

    walk(record)
    return sum(any(value in text for text in texts) for value in values)
