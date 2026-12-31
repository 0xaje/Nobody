"""The few things Nobody asks of virtax, through virtax's own SDK."""

from __future__ import annotations

import base64
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta

import nacl.public
import virtax

from .errors import Refused


@dataclass(frozen=True)
class Done:
    code: int
    out: bytes
    errors: bytes

    @property
    def text(self) -> str:
        return self.out.decode()


class Guest:
    """Commands inside one machine."""

    def __init__(self, client: virtax.Client, machine: str) -> None:
        self.client, self.machine = client, machine

    def run(self, command: Sequence[str], input: bytes = b"", *, seconds: int = 60, answer: Callable[[bytes], bytes] | None = None) -> Done:
        """With `answer`, the command's first line decides what it is sent."""
        out, errors, code = bytearray(), bytearray(), None
        with self.client.inside.exec(self.machine, list(command), timeout=timedelta(seconds=seconds)) as running:
            if answer is None:
                for at in range(0, len(input), 1 << 16):
                    running.send(virtax.Chunk(bytes=input[at : at + (1 << 16)]))
                running.end()
            for written in running:
                match written:
                    case virtax.Output(bytes=data):
                        out += data
                        if answer is not None and b"\n" in out:
                            line, _, rest = bytes(out).partition(b"\n")
                            out = bytearray(rest)
                            running.send(virtax.Chunk(bytes=answer(line)))
                            running.end()
                            answer = None
                    case virtax.Errors(bytes=data):
                        errors += data
                    case virtax.Exited(code=ended):
                        code = ended
                    case virtax.Signalled():
                        code = -1
        return Done(-1 if code is None else code, bytes(out), bytes(errors))

    def must(self, what: str, command: Sequence[str], input: bytes = b"", **more) -> bytes:
        """Runs a command that has to succeed. Its own words are not repeated, as they could quote a value, except those
        of Nobody's own programs, which are written never to."""
        done = self.run(command, input, **more)
        if done.code != 0 and command[0].startswith("/run/nobody-"):
            raise Refused(f"{what} failed in the copy: {done.errors.decode(errors='replace').strip()[:300]}")
        if done.code != 0:
            raise Refused(f"{what} failed in the copy, with exit code {done.code}")
        return done.out

    def put(self, path: str, data: bytes) -> None:
        self.must(f"placing {path}", ["sh", "-c", 'cat >"$0" && chmod 700 "$0"', path], data)

    def sealed(self, what: str, command: Sequence[str], secret: bytes, *, seconds: int) -> bytes:
        """Sends SECRET so that only the command itself can open it: it first says a public key made for this run."""

        def answer(line: bytes) -> bytes:
            return nacl.public.SealedBox(nacl.public.PublicKey(base64.b64decode(line))).encrypt(secret)

        return self.must(what, command, answer=answer, seconds=seconds)


class Cluster:
    def __init__(self, client: virtax.Client) -> None:
        self.client = client

    def find(self, name: str) -> virtax.Placed:
        found = [m for m in self.client.machine.list() if name in (m.id, m.name)]
        if len(found) != 1:
            raise Refused(f"{len(found)} machines are called {name}")
        return found[0]

    def network(self, name: str) -> str:
        return self.client.network.create(name=name).id

    def capture(self, machine: str, name: str) -> virtax.Point:
        point = self.client.machine.capture(machine, name=name, wait=True)
        if not point.ready:
            raise Refused("virtax could not keep the point")
        return point

    def fork(self, point: virtax.Point, network: str, name: str, disks: list[str], given: dict[str, str] | None = None) -> str:
        """A machine that carries on from POINT on another network, and may send nothing to the outside. Its new disks
        are added to DISKS at once, so that they are cleaned up whatever happens next. GIVEN names disks to use instead."""
        devices, boot = [], None
        # The shape names the source's own disks, which go on changing. The point's frozen ones are listed apart.
        frozen = {disk.name: disk.disk for disk in point.disks}
        for device in point.shape.devices:
            match device:
                case virtax.BlockDevice():
                    if given is None:
                        disk = self.client.disk.copy(frozen[device.name], name=name, wait=True).id
                        disks.append(disk)
                    else:
                        disk = given[device.name]
                    if boot is None:
                        boot = disk
                    else:
                        devices.append(virtax.BlockDevice(name=device.name, disk=disk))
                case virtax.NetDevice():
                    devices.append(virtax.NetDevice(name=device.name, network=network, egress=False, names=device.names))
        if boot is None:
            raise Refused("the point has no boot disk")
        start = virtax.FromPoint(point=point.id, disk=boot)
        return self.arrived(self.client.machine.create(start, devices=devices, name=name, wait=True), "start")

    @staticmethod
    def arrived(how: virtax.Arrival, what: str) -> str:
        if not isinstance(how, virtax.Arrived):
            raise Refused(f"the copy did not {what}: virtax called it off")
        return how.machine.id

    def pause(self, machine: str) -> None:
        self.arrived(self.client.machine.pause(machine, wait=True), "pause")

    def remove(self, machine: str) -> None:
        self.client.machine.stop(machine, force=True, wait=True)
        self.client.machine.remove(machine)
