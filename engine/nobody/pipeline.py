"""One job, from a running machine to a copy that is either verified or refused. The order is the specification's.

The journal says what happened and how often, never a value. Nothing here can mark a copy as released unless the outside
check, the app, the bug and the network all passed for one frozen point."""

from __future__ import annotations

import fnmatch
import json
import os
import secrets
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import virtax

from . import compare, detect, evidence, inventory, record, people, recover, sever, state
from .adapters import digest as adapter_digest
from .adapters import open_database
from .adapters.redis import Redis
from .check import Checker
from .cluster import Cluster, Guest
from .errors import Inconclusive, Refused
from .policy import Credential, Policy
from .release import LABEL, signed
from .sever import Severer

PROCESSES = (
    'for p in /proc/[0-9]*; do exe=$(readlink "$p/exe") || continue; stat=$(cat "$p/stat") || continue;'
    ' set -- ${stat##*)}; echo "${p#/proc/} ${20} $exe"; done 2>/dev/null'
)
"""Process number, start time in ticks since the machine began, and program. After the name in brackets, /proc/PID/stat
goes on with field 3, so that the start time, field 22, is the 20th."""


DROP = """for f in $1; do
  [ -f "$f" ] && [ ! -L "$f" ] || continue
  dd if=/dev/zero of="$f" bs=65536 count=$(( ($(wc -c <"$f") + 65535) / 65536 )) conv=notrunc,fsync 2>/dev/null && rm -f "$f" && echo "$f" || exit 1
done"""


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
    signer: evidence.Signer
    say: Callable[[str], None] = print
    id: str = field(default_factory=lambda: "job-" + secrets.token_hex(5))
    journal: dict = field(default_factory=dict)
    machines: list[str] = field(default_factory=list)
    disks: list[str] = field(default_factory=list)
    points: list[str] = field(default_factory=list)
    networks: list[str] = field(default_factory=list)
    artifact: dict | None = None
    never: list[str] = field(default_factory=list, repr=False)
    """The real values, to make sure that the evidence holds none."""
    group: dict | None = None
    """When it is one of several connected machines: their names, and how many."""
    secrets: list[str] = field(default_factory=list)
    logs: dict[str, int] = field(default_factory=dict)
    """What `detect` saw beside the database, by name."""
    about: dict = field(default_factory=dict)
    """For the journal only: the copy's name, where its policy is, the capture it was made from."""
    kept: virtax.Point | None = None
    """A capture that was made before, to start from instead of a new one. It is not this job's to remove."""

    @property
    def proof(self) -> Path:
        return self.folder / f"{self.id}.proof"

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
            if entry["state"] != "running" or entry["stage"] != name:
                entry |= {"stage": name, "state": "failed"}
                raise AssertionError(f"the stage {name} wrote a result over its own name or progress")
            entry["state"] = "done"
        finally:
            entry["seconds"] = round(time.monotonic() - began, 2)
            self.write()
            self.say(f"{entry['state']:>7}  {entry['seconds']:7.1f} s  {name}")

    def fork(self, point: virtax.Point, role: str, given: dict[str, str] | None = None, network: str | None = None) -> Guest:
        """Every fork is alone on a network of its own, so that copies cannot reach each other either, unless they are of
        one group and are tried together."""
        if network is None:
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

    def own_checks(self, guest: Guest, before: dict | None = None) -> dict:
        """The policy's further scripts. What those of `same` say is only compared, as it could name somebody."""
        out, self.said = {}, {} if before is None else self.said
        for name in self.policy.also:
            began = time.monotonic()
            self.script(guest, name, 120)
            out[name] = {"passed": True, "seconds": round(time.monotonic() - began, 3)}
        for name in self.policy.same:
            began = time.monotonic()
            said = self.script(guest, name, 120)
            out[name] = {"passed": True, "seconds": round(time.monotonic() - began, 3)}
            if before is None:
                self.said[name] = said
            elif said != self.said[name]:
                raise Refused(f"{name} does not say the same in the copy as in the source")
        return out

    def accepts(self, guest: Guest, credential: Credential, secret: str) -> bool:
        if credential.cache and self.policy.cache:
            return Redis(guest, self.policy.cache).accepts(secret)
        if credential.role:
            devices = self.cluster.client.machine.get(guest.machine).shape.devices
            address = next(d.address for d in devices if isinstance(d, virtax.NetDevice) and d.address)
            return open_database(guest, self.policy).accepts(str(address), credential.role, secret)
        program = (self.checks / credential.login).read_text(encoding="utf-8")
        done = guest.run(["bash", "-c", program], secret.encode() + b"\n", seconds=30)
        if done.code != 0 or done.text.strip() not in ("accepted", "refused"):
            raise Inconclusive(f"{credential.login} neither signed in nor was refused")
        return done.text.strip() == "accepted"

    def keys_fit(self, guest: Guest, listed: inventory.Inventory, *, copy: bool) -> int:
        """Tries every credential both ways, in a machine that is thrown away: its own must open it, and the other
        machine's must not. That the right one works shows that the way of trying does."""
        for credential, real, made in listed.secrets:
            own, other = (made, real) if copy else (real, made)
            if not self.accepts(guest, credential, own):
                raise Refused(f"{credential.name} does not work any more in the copy" if copy else f"{credential.name} does not open the source")
            if self.accepts(guest, credential, other):
                raise Refused(f"{credential.name} of the {'source opens the copy' if copy else 'copy opens the source'}")
        return len(listed.secrets)

    def programs(self, guest: Guest) -> set[str]:
        """The app's processes, by number and start time."""
        said = guest.must("listing processes", ["bash", "-c", PROCESSES]).decode()
        rows = (line.split(" ", 2) for line in said.splitlines())
        app = {f"{pid} {began} {exe}" for pid, began, exe in rows if exe.removesuffix(" (deleted)") in self.policy.keep}
        if missing := set(self.policy.keep) - {line.split(" ", 2)[2].removesuffix(" (deleted)") for line in app}:
            raise Refused(f"these programs to keep do not run in the machine: {', '.join(sorted(missing))}")
        return app

    def alive(self, guest: Guest) -> set[str]:
        """The processes that must be the very same ones after cleaning."""
        return self.programs(guest) | open_database(guest, self.policy).alive()

    def look(self, source: str) -> dict[str, object]:
        """The source as it is now, by asking only. Its data and connections go on changing, as it is in use."""
        guest = Guest(self.cluster.client, source)
        placed = self.cluster.client.machine.get(source)
        server = {line for line in open_database(guest, self.policy).alive() if line.startswith("server ")}
        return {
            "configuration": evidence.digest([placed.shape, placed.inside, placed.labels]),
            "processes": sorted(self.programs(guest) | server),
            "health": self.script(guest, self.policy.health),
        }

    def begin(self, what: str) -> None:
        """Written before anything is made, so that whatever a crash leaves can be found."""
        self.journal = {
            "job": self.id,
            "what": what,
            "policy": self.policy.digest if self.policy else None,
            "source": self.policy.source if self.policy else None,
            "began": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "by": recover.me(os.getpid()),
            "person": people.me(),
            "approval": bool(self.policy and self.policy.approval),
            "result": "running",
            "released": False,
            "cleared": False,
            "stages": [],
        } | self.about
        self.write()

    def settle(self, keeps: list[str], result: str | None = None) -> list[str]:
        """Clears up all but what is given out, which is written down first. Returns what could not be removed; `nobody
        recover` tries that again."""
        self.journal |= {"keeps": keeps} | ({"result": result} if result else {})
        self.write()
        left = self.tidy(keep=self.journal["released"])
        self.journal["cleared"] = not left
        self.write()
        return left

    def run(self) -> dict:
        self.begin("make")
        result, why = "interrupted", None
        try:
            result, why = self.attempt(self._run)
        finally:
            self.end(result, why)
        return self.journal

    def attempt(self, step: Callable[[], None]) -> tuple[str, str | None]:
        try:
            step()
        except Refused as said:
            return "refused", str(said)
        except Inconclusive as said:
            return "inconclusive", str(said)
        except virtax.VirtaxError as said:
            return "inconclusive", f"virtax: {type(said).__name__}: {said}"
        return "verified", None

    def end(self, result: str, why: str | None) -> None:
        """Signs what happened, however the job ended. The copy is released only when nobody-proof, reading the signed file
        alone, finds in it all that a release needs. Until then the journal says "running", which releases nothing."""
        ended = self.journal | {"result": result} | ({"why": why} if why else {})
        def build() -> dict:
            return evidence.build(ended, ends_after=self.policy.expires_after.total_seconds(), policy=rules, software=software, artifact=self.artifact)

        try:
            rules, software = self.rules(), self.software()
            told = build()
            if result == "verified":
                back = self.no_step_back(told)[1]
                ended |= {"regression": self.journal["regression"]} if "regression" in self.journal else {}
                if back and self.policy.regression:
                    result, why = "refused", back
                    ended |= {"result": result, "why": why}
                told = build()
            new = self.proof.with_suffix(".unread")
            new.write_bytes(self.signer.sign(told, self.never))
            new.replace(self.proof)
            said = evidence.verify(self.signer.program, self.proof, self.signer.public, self.folder / "revoked")
            if result == "verified" and not said["release"]:
                ended |= {"result": "inconclusive", "why": "the proof allows no release: " + "; ".join(said["why"])}
            if said["release"] and self.artifact:
                self.cluster.client.point.update(self.artifact["point"], labels={LABEL: self.id})
                ended["released"] = True
        except (Inconclusive, OSError, virtax.VirtaxError) as said:
            ended |= {"result": "inconclusive" if result == "verified" else result, "why": why or f"no proof: {said}"}
        self.journal = ended
        self.write()

    def revoke(self, why: str) -> None:
        with (self.folder / "revoked").open("a", encoding="utf-8") as file:
            file.write(self.id + "\n")
        self.journal |= {"released": False, "result": "inconclusive", "why": why}
        self.write()

    def rules(self) -> dict:
        return {
            "digest": self.policy.digest,
            "separate": self.policy.separate,
            "fields": [str(f) for f in self.policy.fields],
            "credentials": sum(not c.elsewhere for c in self.policy.credentials),
            "cache": self.policy.cache is not None,
            "group": self.group,
            "approval": self.policy.approval,
            "regression": self.policy.regression,
            "health_check": evidence.file_digest(self.checks / self.policy.health),
            "bug_check": evidence.file_digest(self.checks / self.policy.bug),
            "own_checks": {name: evidence.file_digest(self.checks / name) for name in (*self.policy.also, *self.policy.same)},
        }

    def software(self) -> dict:
        programs = [self.cleaner, self.wiper, Path(self.checker.program), self.severer.program, self.signer.program]
        return evidence.software(programs, self.cluster.client, {self.policy.database["kind"]: adapter_digest(self.policy.plugin)} if self.policy.plugin else None)

    def detect(self) -> tuple[list[detect.Suspect], list[str]]:
        """The search for personal data by itself, in a throwaway copy."""
        point = self.cluster.capture(self.cluster.find(self.policy.source).id, f"{self.id}-source")
        self.points.append(point.id)
        reader = self.fork(point, "reader")
        self.equip(reader)
        self.secrets, self.logs = detect.secrets_in(reader), detect.logs_in(reader)
        return detect.look(open_database(reader, self.policy), self.policy.detect or detect.KINDS, self.policy.patterns)

    def find(self) -> None:
        self.source = self.cluster.find(self.policy.source)
        self.before = self.look(self.source.id)

    def capture(self, told: dict) -> None:
        began = time.monotonic()
        told["machine"] = self.source.id
        if self.kept:
            self.point, told["kept_before"] = self.kept, True
        else:
            self.point = self.cluster.capture(self.source.id, f"{self.id}-source")
            self.points.append(self.point.id)
        told["point"] = self.point.id
        told["capture_seconds"] = round(time.monotonic() - began, 2)

    def equip(self, guest: Guest) -> None:
        """Puts the cleaner into a machine that is thrown away, where the database or the cache is read with it."""
        if self.policy.cache or open_database(guest, self.policy).needs_cleaner:
            guest.put("/run/nobody-clean", self.cleaner.read_bytes())

    def read(self) -> inventory.Read:
        self.reader = self.fork(self.point, "reader")
        self.equip(self.reader)
        return inventory.read(self.reader, self.policy)

    def invent_key(self) -> bytes | None:
        """Kept beside the key that signs, outside every copy."""
        path = self.signer.key.with_name("invent.key")
        if not self.policy.repeat:
            return None
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
                file.write(secrets.token_bytes(32))
        return path.read_bytes()

    def judge(self, told: dict) -> None:
        """Whether the policy is enough for what the source holds, and whether there is anything to show with a copy."""
        reader, told["values"] = self.reader, self.listed.counts
        self.never = list(self.listed.pairs)
        if self.policy.detect or self.policy.patterns:
            known = {*map(str, self.policy.fields), *(str(c.column) for c in self.policy.credentials), *self.policy.reviewed}
            found, told["not_looked_into"] = detect.look(open_database(reader, self.policy), self.policy.detect, self.policy.patterns)
            told["detected"] = {f"{s.field}: {s.kind}": s.rows for s in found}
            if missed := detect.unlisted(found, known):
                raise Refused("columns look like personal data and are not in the policy: " + ", ".join(f"{s.field} ({s.kind}, {s.rows} rows)" for s in missed))
        told["secrets"] = seen = detect.secrets_in(reader)
        told["secrets_not_named"] = detect.unnamed(seen, self.policy)
        if self.policy.secrets_listed and told["secrets_not_named"]:
            raise Refused("the source keeps secrets that the policy does not name: " + ", ".join(told["secrets_not_named"][:12]))
        packed = detect.archives(reader, self.never)
        told["archives"] = {how: len(paths) for how, paths in packed.items()}
        if kept := [p for p in packed["holds"] if not any(fnmatch.fnmatch(p, d) for d in self.policy.drop)]:
            raise Refused("compressed files hold listed values, and the policy does not drop them: " + ", ".join(kept[:12]))
        told["shape"] = self.shape(reader)
        self.state = state.take(reader, self.policy)
        told["holds"] = state.brief(self.state)
        began = time.monotonic()
        self.script(reader, self.policy.health)
        told["health_seconds"] = round(time.monotonic() - began, 3)
        # The reader is thrown away, so the bug can be tried in it. Without it here, keeping it would prove nothing.
        told["bug"] = self.script(reader, self.policy.bug, 90)
        told["own_checks"] = self.own_checks(reader)
        told["copys_credentials_refused"] = self.keys_fit(reader, self.listed, copy=False)
        self.drop(reader)
        if told["bug"] != "present":
            raise Refused("the source does not show the bug")

    def shape(self, guest: Guest) -> dict:
        """What the source is made of, by name, so that a later job can tell what is new in it."""
        ran = guest.must("listing processes", ["bash", "-c", PROCESSES]).decode().splitlines()
        kept = guest.must("reading the programs to keep", ["sha256sum", "--", *self.policy.keep]).decode().splitlines()
        return {
            "columns": sorted(detect.every_column(open_database(guest, self.policy))),
            "programs": sorted({line.split(" ", 2)[2].removesuffix(" (deleted)") for line in ran if not line.endswith("/nobody-clean")}),
            "disks": sorted(str(d.name) for d in self.source.shape.devices if isinstance(d, virtax.BlockDevice)),
            "versions": {path: digest for digest, path in (line.split(None, 1) for line in kept)},
        }

    def no_step_back(self, told: dict) -> tuple[list[dict], str | None]:
        """How this job compares with the last verified one. Returns also why it must not be released, if it must not."""
        last = compare.earlier(self.folder, told["source"]["machine"], told["policy"]["bug_check"])
        if not last:
            return [], None
        said = evidence.verify(self.signer.program, last, self.signer.public, self.folder / "revoked")
        if not said["genuine"]:
            raise Inconclusive(f"{last.stem}, which this job is to be compared with, is not genuine")
        found = compare.differences(signed(last), told)
        self.journal["regression"] = {"with": last.stem, "found": found}
        return found, f"checked less well than {last.stem}: " + "; ".join(compare.worse(found)) if compare.worse(found) else None

    def _run(self) -> None:
        with self.stage("capture") as told:
            self.find()
            self.capture(told)
        with self.stage("inventory") as told:
            [self.listed] = inventory.decide([self.read()], self.invent_key())
            self.judge(told)
        self.make()

    def make(self) -> None:
        """From the captured source and the list of what must go, to a copy that every check has passed."""
        source, before, point, listed = self.source, self.before, self.point, self.listed
        values = listed.for_checker()
        with self.stage("seal") as told:
            copy = self.fork(point, "copy")
            told["machine"] = copy.machine
            told["tried"] = self.prove_sealed(copy, source)

        with self.stage("before cleaning") as told:
            kept = self.alive(copy)
            told["processes_kept"] = len(kept)
            places = self.places(copy)
            told["memory"] = brief(said := self.checker.memory(copy.machine, values))
            self.keep_map("before", said, places)

        with self.stage("clean") as told:
            # First, as every command started in the copy is given the record's variables.
            told["variables_replaced"] = record.replace(self.cluster.client, copy.machine, listed.pairs)
            told.update(self.clean(copy, listed))
            told["holds"], told["changes"] = state.brief(self.after), state.briefly(changed := state.changes(self.state, self.after, (*self.policy.may_change, *self.dropped)))
            if self.policy.same_state and (lost := [c["what"] for c in changed if c["how"] == "lost"]):
                raise Refused("the copy lost more than its values: " + ", ".join(lost[:12]))
            checked = told["indexes_checked"]

        with self.stage("test the app") as told:
            began = time.monotonic()
            told["health"] = self.script(copy, self.policy.health)
            told["health_seconds"] = round(time.monotonic() - began, 3)
            # One that is asked through the cleaner was checked before the cleaner was removed.
            told["indexes_checked"] = checked or open_database(copy, self.policy).whole(set(listed.pairs))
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
            told["memory"] = memory = brief(said := self.checker.memory(copy.machine, values))
            self.keep_map("after", said)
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
            told["own_checks"] = self.own_checks(trial, before={})
            told["own_credentials_accepted"] = self.keys_fit(trial, listed, copy=True)
            self.drop(trial)
            if told["bug"] != "present":
                raise Refused("the bug is gone from the copy")

        with self.stage("take the artifact's digests") as told:
            # Read from the point itself, after every check, and compared by nobody-proof with what the checks searched.
            inspector = self.helper("digests")
            self.artifact = {
                "point": candidate.id,
                "config": evidence.configuration(self.cluster.client.point.get(candidate.id)),
                "memory": {"digest": self.severer.digest(self.checker, copy.machine, self.id)},
                "disks": self.checker.digests(self.cluster, inspector.machine, candidate, self.disks),
            }
            self.drop(inspector)

        with self.stage("look at the source again") as told:
            after = self.look(source.id)
            told["compared"] = sorted(before)
            told["unchanged"] = after == before
            if changed := [name for name in before if after[name] != before[name]]:
                raise Refused(f"the source is not as it was: {', '.join(changed)}")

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
            told["disks_written_anew"] = True
            theirs = sever.strangers(under, {copy.machine, apart.machine})
            told["source_layers"] = len(theirs)
            if theirs:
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

    def places(self, copy: Guest) -> dict | None:
        """Which program each page belongs to, as the machine's kernel says. For the picture only: no check relies on it."""
        done = copy.run(["/run/nobody-clean", "places"])
        return json.loads(done.out) if done.code == 0 else None

    def keep_map(self, when: str, said: dict, places: dict | None = None) -> None:
        """Beside the journal: numbers of pages, too many for the signed file, which has the same picture in 512 parts."""
        path = self.folder / f"{self.id}.map"
        kept = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        kept[when] = {k: said.get(k) for k in ("digest", "pages", "pages_zero", "pages_failed", "pages_matched", "pages_used", "matches", "address_spaces")} | {"places": places}
        path.write_text(json.dumps(kept, separators=(",", ":")), encoding="utf-8")

    def clean(self, copy: Guest, listed: inventory.Inventory) -> dict:
        database = open_database(copy, self.policy)
        database.ready()
        cache = Redis(copy, self.policy.cache) if self.policy.cache else None
        renamed = cache.rename(listed.for_cleaner()) if cache else None
        swapped = json.loads(copy.sealed("replacing values", ["/run/nobody-clean", "swap"], listed.for_cleaner(), seconds=180))
        database.settle()
        renewed = inventory.renew(copy) if self.policy.identity else None
        self.dropped = [f for d in self.policy.drop for f in copy.must(f"dropping {d}", ["sh", "-c", DROP, "-", d], seconds=300).decode(errors="replace").splitlines()]
        # So that nobody takes its people for real ones. A machine without /etc goes without.
        copy.run(["sh", "-c", "cat >/etc/nobody-copy"], f"Made by Nobody, {self.id}. Every customer in this machine is invented.\n".encode())
        # Now, as what follows clears away what the reading of every row leaves.
        checked = database.whole(set(listed.pairs)) if database.needs_cleaner else None
        looked_up = cache.whole() if cache else None
        # While the cleaner is there to ask through, and before its traces are wiped.
        self.after = state.take(copy, self.policy)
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
        told = {"indexes_checked": checked, "host_keys_new": renewed, "files_dropped": len(self.dropped), "replaced": swapped, "scrubbed": scrubbed, "wiped": wiped}
        return told | ({"redis": {"renamed": renamed, "looked_up": looked_up}} if cache else {})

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
        image = client.image.oci(self.inspector_image, name=f"{self.id}-{role}")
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
            ([p for p in self.points if not (keep and self.artifact and p == self.artifact["point"])], client.point.remove),
            (self.disks, client.disk.remove),
            (self.networks, client.network.remove),
        ):
            for thing in list(reversed(things)):
                try:
                    sever.let_go(lambda one=thing: remove(one))
                    for known in (things, self.points):
                        if thing in known:
                            known.remove(thing)
                except virtax.VirtaxError as why:
                    left.append(f"{thing}: {type(why).__name__}")
        return left


def brief(answer: dict) -> dict:
    """What goes in the journal: everything the checker said, and of single findings the first few places."""
    first = [{k: f[k] for k in ("kind", "form", "at")} for f in answer.get("findings", [])[:12]]
    return {k: v for k, v in answer.items() if k not in ("findings", "pages_matched", "pages_used")} | ({"first": first} if first else {})
