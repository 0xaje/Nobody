"""What every command needs besides its own arguments: where things are kept, how to answer, and the way to virtax."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import virtax

from . import people
from .pipeline import Job
from .turn import turn


class Wrong(Exception):
    """What was asked for cannot be done as it was asked."""


@dataclass
class Desk:
    home: Path
    jobs: Path
    programs: Path
    key: Path
    trust: Path
    json: bool
    new_job: Callable[..., Job]
    Wrong = Wrong

    @property
    def judge(self) -> Path:
        return self.programs / "nobody-proof"

    @property
    def revoked(self) -> Path:
        return self.jobs / "revoked"

    @property
    def audit(self) -> people.Audit:
        return people.Audit(self.home / "audit.log")

    def answer(self, what: dict, words: str) -> None:
        print(json.dumps(what, indent=2) if self.json else words)

    def note(self, did: str, to: str, came: str = "done") -> None:
        """Into the audit log. What comes through the API is logged there, with how it ended."""
        if not people.through_api():
            self.audit.write(people.me(), did, to, came)

    @contextmanager
    def virtax(self) -> Iterator[virtax.Client]:
        with turn(), virtax.Client() as client:
            yield client


def parser(do: argparse._SubParsersAction, name: str, help: str) -> argparse._SubParsersAction:
    """A command that has commands of its own."""
    return do.add_parser(name, help=help).add_subparsers(dest="then", required=True)
