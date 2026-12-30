"""Runs the outside checker, a program of its own that shares no search code with the cleaner. This module only carries
its answer: it never turns anything but the checker's own "clean" into a pass."""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass

import virtax

from .cluster import Cluster, Guest
from .errors import Inconclusive

WORDS = {0: "clean", 1: "found", 3: "inconclusive"}


@dataclass(frozen=True)
class Checker:
    program: str
    """The checker's file, on this host."""
    root: tuple[str, ...] = ("sudo", "-n")
    """How to run it as root, which virtax's control device needs."""

    def _answer(self, code: int, out: bytes, where: str) -> dict:
        try:
            said = json.loads(out)
        except ValueError:
            raise Inconclusive(f"the check of {where} gave no answer (exit code {code})") from None
        if said.get("result") != WORDS.get(code):
            raise Inconclusive(f"the check of {where} contradicts itself")
        return said

    def region(self, machine: str) -> str:
        listed = subprocess.run([*self.root, self.program, "regions"], capture_output=True, check=False)
        if listed.returncode != 0:
            raise Inconclusive("the machine's memory could not be listed on this worker")
        regions = [r["name"] for r in json.loads(listed.stdout) if r["memory"] == f"virtax-{machine}"]
        if len(regions) != 1:
            raise Inconclusive(f"{len(regions)} memory regions belong to the copy on this worker, not one")
        return regions[0]

    def occupied(self, machine: str) -> bytes:
        """One bit for each page of the machine's memory, set where it holds anything."""
        done = subprocess.run([*self.root, self.program, "occupied", self.region(machine)], capture_output=True, check=False)
        if done.returncode != 0:
            raise Inconclusive("the machine's memory could not be mapped")
        return done.stdout

    def memory(self, machine: str, values: bytes) -> dict:
        done = subprocess.run([*self.root, self.program, "memory", self.region(machine)], input=values, capture_output=True, check=False)
        return self._answer(done.returncode, done.stdout, "memory")

    def disks(self, cluster: Cluster, inspector: str, point: virtax.Point, values: bytes, made: list[str]) -> list[dict]:
        """Attaches a copy of each of the point's disks to the sealed inspector, unmounted, and reads every block."""
        guest, answers = Guest(cluster.client, inspector), []
        with open(self.program, "rb") as file:
            guest.put("/run/nobody-check", file.read())
        for disk in point.disks:
            copy = cluster.client.disk.copy(disk.disk, name="nobody-inspect", wait=True).id
            made.append(copy)
            before = _blocks(guest)
            cluster.client.machine.plug(inspector, virtax.BlockDevice(name="looked-at", disk=copy))
            new = _wait_for_new(guest, before)
            answers.append(self._answer(*_detached(guest, f"/dev/{new}", values), f"disk {disk.name}"))
            cluster.client.machine.unplug(inspector, "looked-at")
        return answers


START = """rm -f /run/code /run/answer; cat >/run/values || exit 1
nohup nice -n 19 sh -c '/run/nobody-check disk "$0" </run/values >/run/answer; echo $? >/run/code.new; mv /run/code.new /run/code' "$1" \
    >/dev/null 2>&1 </dev/null &"""


def _detached(guest: Guest, device: str, values: bytes, seconds: int = 900) -> tuple[int, bytes]:
    """Reading a disk takes minutes and all of the inspector's processor, and a connection was seen to break meanwhile. So
    the check runs by itself, and only asking for its answer is tried again."""
    guest.must("starting the disk check", ["sh", "-c", START, "sh", device], values)
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        time.sleep(2)
        try:
            done = guest.run(["sh", "-c", "cat /run/code && cat /run/answer"], seconds=30)
        except virtax.Unavailable:
            continue
        if done.code == 0:
            code, _, answer = done.out.partition(b"\n")
            return int(code), answer
    raise Inconclusive("the disk check did not end in time")


def _blocks(guest: Guest) -> set[str]:
    return set(guest.must("listing the inspector's disks", ["ls", "/sys/block"]).decode().split())


def _wait_for_new(guest: Guest, before: set[str]) -> str:
    for _ in range(50):
        new = _blocks(guest) - before
        if len(new) == 1:
            return new.pop()
        guest.run(["sleep", "0.2"])
    raise Inconclusive("the disk did not appear in the inspector")
