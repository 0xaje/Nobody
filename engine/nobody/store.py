"""Small records that belong to the controller, each a file of its own. None holds a customer's value."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path

from .errors import Refused
from .people import NAME, alone


class Records:
    def __init__(self, folder: Path, what: str) -> None:
        self.folder, self.what = folder, what

    def path(self, name: str) -> Path:
        if not NAME.fullmatch(name):
            raise Refused("a name has letters, digits and . _ -, at most 40, and begins with a letter or digit")
        return self.folder / f"{name}.json"

    def all(self) -> list[dict]:
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(self.folder.glob("*.json"))]

    def get(self, name: str) -> dict:
        path = self.path(name)
        if not path.exists():
            raise Refused(f"there is no {self.what} called {name}")
        return json.loads(path.read_text(encoding="utf-8"))

    def _write(self, path: Path, one: dict) -> None:
        new = path.with_suffix(".new")
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
            json.dump(one, file, indent=2)
        new.replace(path)

    def add(self, one: dict) -> dict:
        path = self.path(one["name"])
        with alone(self.folder / "records"):
            if path.exists():
                raise Refused(f"there is already a {self.what} called {one['name']}")
            self._write(path, one)
        return one

    def change(self, name: str, how: Callable[[dict], None]) -> dict:
        """HOW changes the record as it is now, with no other writer in between."""
        path = self.path(name)
        with alone(self.folder / "records"):
            one = self.get(name)
            how(one)
            self._write(path, one)
        return one

    def remove(self, name: str) -> None:
        self.get(name)
        self.path(name).unlink()
