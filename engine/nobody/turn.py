"""One command of Nobody at a time on a machine that runs virtax. Each job restarts virtax's worker once, and whatever asks
the worker for something at that moment fails (bugs/010). Others wait for their turn. The kernel ends a turn with its program."""

from __future__ import annotations

import fcntl
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

# The same for every user of the machine, and for every folder of jobs.
LOCK = Path(os.environ.get("NOBODY_LOCK", "/run/lock/nobody.lock"))


def _file(path: Path) -> int:
    try:
        # In a folder that everybody writes in, the kernel lets nobody open another's file with O_CREAT.
        return os.open(path, os.O_RDONLY | os.O_CLOEXEC)
    except FileNotFoundError:
        try:
            made = os.open(path, os.O_RDONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o644)
        except FileExistsError:
            return os.open(path, os.O_RDONLY | os.O_CLOEXEC)
        return made


@contextmanager
def turn(path: Path = LOCK) -> Iterator[None]:
    file = _file(path)
    try:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("waiting for another job on this machine", file=sys.stderr, flush=True)
            fcntl.flock(file, fcntl.LOCK_EX)
        yield
    finally:
        os.close(file)
