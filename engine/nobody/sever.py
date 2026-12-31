"""Separation: a machine like the frozen copy, on memory and disks that rest on none of the source's layers."""

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

import virtax

from .check import Checker, blocks, new_block
from .cluster import Guest
from .errors import Inconclusive, Refused

T = TypeVar("T")
SAME_AS = "virtax.same-as"
"""The label that a virtax with patches/virtax reads: this disk holds what the point's disk named in it holds."""


@dataclass(frozen=True)
class Severer:
    program: Path
    """nobody-sever, on the worker's host."""
    root: tuple[str, ...] = ("sudo", "-n")

    def _say(self, *what: str) -> dict:
        done = subprocess.run([*self.root, str(self.program), *what], capture_output=True, check=False)
        if done.returncode != 0:
            raise Inconclusive(f"separating memory: {done.stderr.decode(errors='replace').strip()[:300]}")
        return json.loads(done.stdout)

    def under(self, machine: str) -> list[str]:
        """The layers under a machine's memory, lowest first. Each is named after the machine that wrote it."""
        return self._say("chain", machine)["under"]

    def memory(self, machine: str) -> dict:
        """Merges them into one layer. The worker takes the new chain from its module when it starts, so it is restarted,
        which leaves every machine as it is."""
        told = self._say("memory", machine)
        if subprocess.run([*self.root, "systemctl", "restart", "virtax-worker"], capture_output=True, check=False).returncode != 0:
            raise Inconclusive("virtax's worker did not restart")
        return told

    def digest(self, checker: Checker, machine: str, job: str) -> str:
        """Of the memory in the point the machine was made from, or was last captured to: what is under the machine, without
        anything it wrote itself since."""
        held = self._say("hold", machine, job)
        try:
            return checker.digest(held["region"])
        finally:
            self._say("let-go", held["region"], held["own"])

    def sweep(self, checker: Checker, job: str, seconds: float = 30) -> list[str]:
        """Lets go of the regions that a killed job still held: nothing else ever would, and they keep memory in use. A
        program of the job's that still reads one keeps it for a moment. Returns those that could not be let go."""
        until = time.monotonic() + seconds
        while held := [r for r in checker.regions() if r["own"].startswith(f"nobody-look.{job}.")]:
            for region in held:
                try:
                    self._say("let-go", region["name"], region["own"])
                except Inconclusive:
                    if time.monotonic() > until:
                        return [r["name"] for r in held]
                    time.sleep(0.5)
        return []


def rewrite(client: virtax.Client, writer: Guest, point: virtax.Point, name: str, made: list[str]) -> tuple[dict[str, str], list[dict]]:
    """Writes what each of the point's disks holds to a new disk, and has the checker compare the two, byte for byte."""
    disks, told = {}, []
    for disk in point.disks:
        new = client.disk.create(client.disk.get(disk.disk).size, name=name, wait=True).id
        made.append(new)
        old = client.disk.copy(disk.disk, name=name, wait=True).id
        made.append(old)
        at = []
        for plug, one in (("old", old), ("new", new)):
            before = blocks(writer)
            client.machine.plug(writer.machine, virtax.BlockDevice(name=plug, disk=one))
            at.append(f"/dev/{new_block(writer, before)}")
        written = json.loads(writer.must("writing the new disk", ["/run/nobody-clean", "rewrite", *at], seconds=600))
        compared = json.loads(writer.must("comparing the new disk", ["/run/nobody-check", "same", *at], seconds=600))
        if compared["result"] != "same" or compared["bytes_compared"] != compared["bytes"]:
            raise Refused(f"the new disk {disk.name} does not hold what the clean one holds")
        for plug in ("old", "new"):
            client.machine.unplug(writer.machine, plug)
        # A copy, as a machine starts from a point only over disks that nothing was written to since.
        fresh = let_go(lambda: client.disk.copy(new, name=name, labels={SAME_AS: disk.disk}, wait=True)).id
        made.append(fresh)
        disks[disk.name] = fresh
        told.append({"disk": disk.name, **written, "compared": compared["result"]})
    return disks, told


def let_go(ask: Callable[[], T], seconds: float = 30) -> T:
    """A worker holds a disk for a moment after it was unplugged, and virtax refuses to copy or remove it meanwhile."""
    until = time.monotonic() + seconds
    while True:
        try:
            return ask()
        except virtax.Conflict:
            if time.monotonic() > until:
                raise
            time.sleep(0.5)


def strangers(under: list[str], ours: set[str]) -> list[str]:
    """The layers that none of our machines wrote."""
    return [layer for layer in under if layer.rpartition(".")[0] not in ours]

