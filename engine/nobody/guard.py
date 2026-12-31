"""Pauses machines for a moment, and sees to it that they run again whatever happens to the program that asked.

The guardian is a process of its own that waits at a pipe. When the pipe closes, because the work is done or because the
program was killed, it resumes every machine. It also does after some seconds, should the program hang.
"""

from __future__ import annotations

import os
import select
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager

import virtax

from .errors import Inconclusive


@contextmanager
def paused(client: virtax.Client, machines: list[str], seconds: int = 20) -> Iterator[None]:
    guardian = subprocess.Popen(
        [sys.executable, "-m", "nobody.guard", str(seconds), *machines], stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True
    )
    assert guardian.stdin and guardian.stdout
    try:
        # Nothing is paused before there is someone who will resume it.
        if guardian.stdout.readline() != b"ready\n":
            raise Inconclusive("the guardian of the paused machines did not start")
        for machine in machines:
            client.machine.pause(machine, wait=True)
        yield
    finally:
        guardian.stdin.close()
        if guardian.wait() != 0:
            raise Inconclusive("a paused machine was not seen to run again: look at the source machines now")


def main(seconds: float, machines: list[str]) -> int:
    with virtax.Client() as client:
        for machine in machines:
            client.machine.get(machine)
        print("ready", flush=True)
        select.select([sys.stdin], [], [], seconds)
        left, until = list(machines), time.monotonic() + 60
        while left and time.monotonic() < until:
            for machine in list(left):
                try:
                    if isinstance(client.machine.resume(machine, wait=True), virtax.Arrived):
                        left.remove(machine)
                except virtax.VirtaxError:
                    time.sleep(0.2)
        return 1 if left else 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    sys.exit(main(float(sys.argv[1]), sys.argv[2:]))
