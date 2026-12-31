"""Kills, the hard way, a program that has paused a machine: the machine must run again by itself. And a program that hangs.

Run where virtax runs, from the engine's folder:   PYTHONPATH=. python ../tests/live/guard.py MACHINE_NAME
"""

from __future__ import annotations

import signal
import subprocess
import sys
import time

import virtax

from nobody.cluster import Guest

HOLD = """
import sys, time, virtax
from nobody import guard
with virtax.Client() as client, guard.paused(client, [sys.argv[1]], seconds=int(sys.argv[2])):
    print("paused", flush=True)
    time.sleep(60)
"""


def main(client: virtax.Client, name: str) -> bool:
    machine, passed = next(m.id for m in client.machine.list() if m.name == name), True
    for what, limit, kill in (("killed", 30, True), ("hanging", 4, False)):
        holder = subprocess.Popen([sys.executable, "-c", HOLD, machine, str(limit)], stdout=subprocess.PIPE)
        said = holder.stdout.readline().strip()
        phase = str(client.machine.get(machine).phase)
        if kill:
            holder.send_signal(signal.SIGKILL)
        began = time.monotonic()
        while "running" not in str(client.machine.get(machine).phase).lower() and time.monotonic() - began < 30:
            time.sleep(0.1)
        took = time.monotonic() - began
        holder.kill()
        holder.wait()
        met = said == b"paused" and "paused" in phase.lower() and took < 30 and Guest(client, machine).run(["true"]).code == 0
        passed &= met
        print("ok    " if met else "FAILED", f"the program {what}: the machine was {phase}, and ran again after {took:.1f} s", flush=True)
    return passed


if __name__ == "__main__":
    with virtax.Client() as asking:
        good = main(asking, sys.argv[1])
    print("PASSED" if good else "FAILED")
    sys.exit(0 if good else 1)
