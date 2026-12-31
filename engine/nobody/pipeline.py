"""One job, from a running machine to a copy that is either verified or refused. The order is the specification's.

The journal says what happened and how often, never a value. Nothing here can mark a copy as released unless the outside
check, the app, the bug and the network all passed for one frozen point."""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import virtax

from . import inventory, record, sever
from .adapters.postgres import Postgres
from .check import Checker
from .cluster import Cluster, Guest
from .errors import Inconclusive, Refused
from .policy import Policy
from .sever import Severer

PROCESSES = (
    'for p in /proc/[0-9]*; do exe=$(readlink "$p/exe") || continue; stat=$(cat "$p/stat") || continue;'
    ' set -- ${stat##*)}; echo "${p#/proc/} ${20} $exe"; done 2>/dev/null'
)
"""Process number, start time in ticks since the machine began, and program. After the name in brackets, /proc/PID/stat
goes on with field 3, so that the start time, field 22, is the 20th."""


@dataclass
class Job:
    policy: Policy
    cluster: Cluster
    checker: Checker
    cleaner: Path
    wiper: Path
    """The kernel module that clears freed memory, built for the guest's kernel."""
    severer: Severer
    checks: Path
    """The folder the policy's check scripts are named from."""
    inspector_image: str
    folder: Path
    say: Callable[[str], None] = print
    id: str = field(default_factory=lambda: "job-" + secrets.token_hex(5))
    journal: dict = field(default_factory=dict)
    machines: list[str] = field(default_factory=list)
    disks: list[str] = field(default_factory=list)
    points: list[str] = field(default_factory=list)
    networks: list[str] = field(default_factory=list)

    def write(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        new = self.folder / f"{self.id}.new"
        new.write_text(json.dumps(self.journal, indent=2) + "\n", encoding="utf-8")
        new.replace(self.folder / f"{self.id}.json")

    @contextmanager
    def stage(self, name: str) -> Iterator[dict]:
        entry: dict = {"stage": name, "state": "running"}
        self.journal["stages"].append(entry)
        self.write()
        began = time.monotonic()
        try:
            yield entry
        except BaseException:
            entry["state"] = "failed"
            raise
        else:
            entry["state"] = "done"
        finally:
            entry["seconds"] = round(time.monotonic() - began, 2)
            self.write()
            self.say(f"{entry['state']:>7}  {entry['seconds']:7.1f} s  {name}")

    def fork(self, point: virtax.Point, role: str, given: dict[str, str] | None = None) -> Guest:
        """Every fork is alone on a network of its own, so that copies cannot reach each other either."""
        network = self.cluster.network(f"{self.id}-{role}")
        self.networks.append(network)
        machine = self.cluster.fork(point, network, f"{self.id}-{role}", self.disks, given)
        self.machines.append(machine)
        return Guest(self.cluster.client, machine)

    def drop(self, guest: Guest) -> None:
        self.cluster.remove(guest.machine)
        self.machines.remove(guest.machine)

    def script(self, guest: Guest, name: str, seconds: int = 60) -> str:
        """Runs one of the policy's checks. What it prints on its error output is not kept."""
        done = guest.run(["bash", "-s"], (self.checks / name).read_bytes(), seconds=seconds)
        if done.code != 0:
            raise Refused(f"{name} failed in the copy, with exit code {done.code}")
        return done.text.strip()

    def alive(self, guest: Guest) -> set[str]:
        """The processes that must be the very same ones after cleaning, by number and start time."""
        said = guest.must("listing processes", ["bash", "-c", PROCESSES]).decode()
        rows = (line.split(" ", 2) for line in said.splitlines())
        app = {f"{pid} {began} {exe}" for pid, began, exe in rows if exe.removesuffix(" (deleted)") in self.policy.keep}
        if not app:
            raise Refused("none of the programs to keep runs in the copy")
        return app | Postgres(guest, self.policy).alive()

    def run(self) -> dict:
        self.journal = {
            "job": self.id,
            "policy": self.policy.digest,
            "source": self.policy.source,
            "began": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "result": "running",
            "stages": [],
        }
        try:
            self._run()
            self.journal["result"] = "verified"
        except Refused as why:
            self.journal["result"], self.journal["why"] = "refused", str(why)
        except Inconclusive as why:
            self.journal["result"], self.journal["why"] = "inconclusive", str(why)
        except virtax.VirtaxError as why:
            self.journal["result"], self.journal["why"] = "inconclusive", f"virtax: {type(why).__name__}: {why}"
        finally:
            if self.journal["result"] == "running":
                self.journal["result"] = "interrupted"
            self.write()
        return self.journal

    def _run(self) -> None:
        with self.stage("capture") as told:
            source = self.cluster.find(self.policy.source)
            point = self.cluster.capture(source.id, f"{self.id}-source")
            self.points.append(point.id)
            told["point"] = point.id

        with self.stage("inventory") as told:
            reader = self.fork(point, "reader")
            listed = inventory.take(reader, self.policy)
            told["values"] = listed.counts
            values = listed.for_checker()
            self.drop(reader)

        with self.stage("seal") as told:
            copy = self.fork(point, "copy")
            told["machine"] = copy.machine
            told["tried"] = self.prove_sealed(copy, source)

        with self.stage("before cleaning") as told:
            kept = self.alive(copy)
            told["processes_kept"] = len(kept)
            told["memory"] = brief(self.checker.memory(copy.machine, values))

        with self.stage("clean") as told:
            # First, as every command started in the copy is given the record's variables.
            told["variables_replaced"] = record.replace(self.cluster.client, copy.machine, listed.pairs)
            told.update(self.clean(copy, listed))

        with self.stage("test the app") as told:
            told["health"] = self.script(copy, self.policy.health)
            told["indexes_checked"] = Postgres(copy, self.policy).whole()
            if gone := kept - self.alive(copy):
                raise Refused(f"{len(gone)} processes or open transactions are not the same any more")
            told["same_processes"] = len(kept)

        with self.stage("freeze") as told:
            self.cluster.pause(copy.machine)
            candidate = self.cluster.capture(copy.machine, f"{self.id}-candidate")
            self.points.append(candidate.id)
            told["point"] = candidate.id

        if self.policy.separate:
            copy, candidate = self.separate(copy, candidate, values, kept)

        with self.stage("check the record") as told:
            # A point read anew, as the cluster keeps it.
            kept_by_virtax = [self.cluster.client.point.get(candidate.id), self.cluster.client.machine.get(copy.machine)]
            told["values_found"] = found = record.holds(kept_by_virtax, listed.pairs)
            if found:
                raise Refused(f"virtax's record of the copy holds {found} listed values")
        with self.stage("check memory") as told:
            told["memory"] = memory = brief(self.checker.memory(copy.machine, values))
        with self.stage("check disks") as told:
            told["disks"] = disks = [brief(d) for d in self.check_disks(candidate, values)]
        for answer in [memory, *disks]:
            if answer["result"] == "inconclusive":
                raise Inconclusive("; ".join(answer["why"]))
            if answer["result"] != "clean":
                raise Refused(f"the outside check found {answer['matches']} listed values in {answer['source']}")

        with self.stage("test the bug") as told:
            trial = self.fork(candidate, "trial")
            told["health"] = self.script(trial, self.policy.health)
            told["bug"] = self.script(trial, self.policy.bug, 90)
            self.drop(trial)
            if told["bug"] != "present":
                raise Refused("the bug is gone from the copy")

    def separate(self, copy: Guest, frozen: virtax.Point, values: bytes, kept: set[str]) -> tuple[Guest, virtax.Point]:
        """A machine like the frozen copy, with memory and disks of its own, and its frozen point. The checks that follow
        are made on these, so that what is released is what was checked."""
        client = self.cluster.client
        with self.stage("separate memory") as told:
            # The copy is paused and was just captured, so all it holds is in the layers that are merged.
            told["memory"] = merged = self.severer.memory(copy.machine)
            # A value under a newer page would stay in the merged layer, unseen from the machine above it. Read now, the
            # machine is that layer and nothing else.
            told["merged_layer"] = layer = brief(self.checker.memory(copy.machine, values))
            if layer["result"] == "inconclusive":
                raise Inconclusive("; ".join(layer["why"]))
            if layer["result"] != "clean":
                raise Refused(f"the outside check found {layer['matches']} listed values in the merged layer of memory")
            alone = self.cluster.capture(copy.machine, f"{self.id}-alone")
            self.points.append(alone.id)
            if self.severer.under(copy.machine)[0] != merged["merged"]:
                raise Inconclusive("virtax's worker did not take the merged layer")

        with self.stage("separate disks") as told:
            writer = self.helper("writer")
            for name, program in (("nobody-clean", self.cleaner), ("nobody-check", Path(self.checker.program))):
                writer.put(f"/run/{name}", program.read_bytes())
            disks, told["disks"] = sever.rewrite(client, writer, alone, f"{self.id}-separate", self.disks)
            self.drop(writer)

        with self.stage("start apart") as told:
            try:
                apart = self.fork(alone, "separate", disks)
            except virtax.Conflict as why:
                raise Refused(f"this virtax starts no machine over a disk written anew ({why}): patches/virtax is needed") from None
            told["machine"] = apart.machine
            told["health"] = self.script(apart, self.policy.health)
            if gone := kept - self.alive(apart):
                raise Refused(f"{len(gone)} processes or open transactions are not the same any more")
            # Nothing of the job may hold what lies between the source and the separate machine.
            self.drop(copy)
            for point in (alone, frozen):
                client.point.remove(point.id)
                self.points.remove(point.id)
            self.cluster.pause(apart.machine)
            candidate = self.cluster.capture(apart.machine, f"{self.id}-candidate")
            self.points.append(candidate.id)
            told["point"] = candidate.id
            told["memory_layers"] = len(under := self.severer.under(apart.machine))
            if theirs := sever.strangers(under, {copy.machine, apart.machine}):
                raise Refused(f"{len(theirs)} layers of memory are still the source's")
        return apart, candidate

    def prove_sealed(self, copy: Guest, source: virtax.Placed) -> list[str]:
        """Tries to get out; every way must fail."""
        addresses = [d.address for d in source.shape.devices if isinstance(d, virtax.NetDevice) and d.address]
        outside = ["1.1.1.1:443", "example.com:443", *(f"{a}:{self.policy.port}" for a in addresses)]
        # The same way of trying has to work where it should, or its failing would prove nothing.
        inside = f"127.0.0.1:{self.policy.port}"
        copy.put("/run/nobody-clean", self.cleaner.read_bytes())
        said = {a["to"]: a for a in json.loads(copy.must("trying the network", ["/run/nobody-clean", "reach", inside, *outside]))}
        if set(said) != {inside, *outside} or not said[inside]["opened"]:
            raise Inconclusive("the way the network is tried does not work in this machine")
        if reached := [to for to in outside if said[to]["opened"] or (to.startswith("example.com") and said[to]["named"])]:
            raise Refused(f"the sealed copy reached {', '.join(reached)}")
        return outside

    def clean(self, copy: Guest, listed: inventory.Inventory) -> dict:
        database = Postgres(copy, self.policy)
        database.ready()
        swapped = json.loads(copy.sealed("replacing values", ["/run/nobody-clean", "swap"], listed.for_cleaner(), seconds=180))
        database.settle()
        scrubbed = json.loads(copy.must("scrubbing", ["/run/nobody-clean", "scrub"], seconds=120))
        # The map is made after the replacing, so that a page freed later can only hold what was already replaced.
        copy.put("/run/nobody-wipe.ko", self.wiper.read_bytes())
        wipe = ["/run/nobody-clean", "wipe", "/run/nobody-wipe.ko", "/run/nobody-pages"]
        # Starting a command makes virtax's agent use pages that are not on the map, and the first time it still copies the
        # old variables into them. So there are rounds, each with a new map, until one finds nothing to replace.
        wiped = []
        for _ in range(5):
            copy.put("/run/nobody-pages", self.checker.occupied(copy.machine))
            wiped.append(json.loads(copy.sealed("clearing freed memory", [*wipe, "replace"], listed.for_cleaner(), seconds=120)))
            if not wiped[-1]["replaced"] and not wiped[-1]["cut"]:
                break
        # Once more without the list, as the cleaner that was given it has left traces of its own.
        copy.put("/run/nobody-pages", self.checker.occupied(copy.machine))
        wiped.append(json.loads(copy.must("clearing the cleaner's traces", wipe, seconds=120)))
        copy.must("removing the cleaner", ["rm", "/run/nobody-clean", "/run/nobody-wipe.ko", "/run/nobody-pages"])
        return {"replaced": swapped, "scrubbed": scrubbed, "wiped": wiped}

    def check_disks(self, point: virtax.Point, values: bytes) -> list[dict]:
        inspector = self.helper("inspector")
        answers = self.checker.disks(self.cluster, inspector.machine, point, values, self.disks)
        # It has read the values, and the trial that follows needs its room.
        self.drop(inspector)
        return answers

    def helper(self, role: str) -> Guest:
        """A small sealed machine that disks are attached to."""
        client = self.cluster.client
        network = self.cluster.network(f"{self.id}-{role}")
        self.networks.append(network)
        image = client.image.oci(self.inspector_image)
        self.disks.append(str(image.disk if isinstance(image.disk, str) else image.disk.id))
        device = virtax.NetDevice(name="eth0", network=network, egress=False)
        how = client.machine.create(image, command=["sleep"], args=["infinity"], cpus=2, memory=1 << 30, devices=[device], name=f"{self.id}-{role}", wait=True)
        machine = self.cluster.arrived(how, "start")
        self.machines.append(machine)
        return Guest(client, machine)

    def tidy(self, keep: bool = False) -> list[str]:
        """Removes what the job made. Returns what it could not remove, rather than hiding it."""
        left, client = [], self.cluster.client
        for things, remove in (
            (self.machines, self.cluster.remove),
            (self.points if not keep else self.points[:1], client.point.remove),
            (self.disks, client.disk.remove),
            (self.networks, client.network.remove),
        ):
            for thing in list(reversed(things)):
                try:
                    remove(thing)
                    things.remove(thing)
                except virtax.VirtaxError as why:
                    left.append(f"{thing}: {type(why).__name__}")
        return left


def brief(answer: dict) -> dict:
    """What goes in the journal: everything the checker said, and of single findings the first few places."""
    first = [{k: f[k] for k in ("kind", "form", "at")} for f in answer.get("findings", [])[:12]]
    return {k: v for k, v in answer.items() if k != "findings"} | ({"first": first} if first else {})
