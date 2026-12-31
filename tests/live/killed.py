"""Kills a job at every one of its stages, the hard way. Whatever the moment: nothing is released, what is left of the job
has no way out, production is as it was, and `nobody recover` removes the rest.

Run where virtax runs, from the engine's folder:   PYTHONPATH=. python ../tests/live/killed.py POLICY [STAGE...]
It takes about a quarter of an hour, as each stage is reached by a job of its own. The last job is killed when it is done and
clears up: what it released must stay, and the rest must go. `nobody open` of that copy is then killed as well.
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import virtax

from nobody import evidence, policy
from nobody.cluster import Cluster, Guest
from nobody.release import LABEL

STAGES = (
    "capture", "inventory", "seal", "before cleaning", "clean", "test the app", "freeze", "separate memory", "separate disks",
    "start apart", "check the record", "check memory", "check disks", "test the bug", "take the artifact's digests",
    "look at the source again", "clearing up",
)  # fmt: skip
# Over in less time than the wait before the others are killed.
QUICK = ("check the record", "look at the source again")
# Without the random word that pg_dump puts around its output.
DUMP = "pg_dump -U {user} {name} | grep -v -e '^.restrict' -e '^.unrestrict' | sha256sum"


def main(client: virtax.Client, path: Path, stages: list[str]) -> bool:
    asked, cluster = policy.load(path), Cluster(client)
    source = cluster.find(asked.source)
    checker = Path(os.environ["NOBODY_PROGRAMS"]) / "nobody-check"

    def production() -> str:
        """Its configuration, its data and its processes. The digest is compared here and not shown."""
        guest, placed = Guest(client, source.id), client.machine.get(source.id)
        data = guest.must("reading the data", ["bash", "-o", "pipefail", "-c", DUMP.format(**asked.database)])
        began = guest.must("listing processes", ["sh", "-c", "for p in $(pidof listmonk) 1; do cut -d' ' -f1,22 /proc/$p/stat; done"])
        return hashlib.sha256(evidence.digest([placed.shape, placed.inside]).encode() + data + began).hexdigest()

    def everything() -> set[str]:
        return {t.id for kind in (client.machine, client.disk, client.point, client.network) for t in kind.list()}

    def regions() -> dict[str, str]:
        listed = json.loads(subprocess.run(["sudo", "-n", checker, "regions"], capture_output=True, check=True).stdout)
        return {r["name"]: r["own"] for r in listed}

    def recover(nobody: list[str]) -> str:
        for _ in range(20):
            done = subprocess.run([*nobody, "recover"], capture_output=True, text=True, check=False)
            if done.returncode == 0:
                break
            time.sleep(2)
        return done.stdout + done.stderr

    def more_regions() -> tuple[list[str], float]:
        """Ours must be gone at once. Virtax takes a moment to let go of those of a machine that was removed."""
        began = time.monotonic()
        while more := [own for name, own in regions().items() if name not in held]:
            if time.monotonic() - began > 10 or any(own.startswith("nobody-look") for own in more):
                break
            time.sleep(0.2)
        return more, time.monotonic() - began

    def kill(command: list[str], jobs: Path, now) -> bool:
        """Starts it, and kills it with all it started as soon as `now` says so of its journal. Whether it was in time."""
        with open(jobs / "said", "wb") as said:
            job = subprocess.Popen(command, stdout=said, stderr=said, start_new_session=True)
        while job.poll() is None:
            told = [json.loads(file.read_text()) for file in jobs.glob("job-*.json")]
            if any(t["by"]["pid"] == job.pid and now(t) for t in told):
                break
            time.sleep(0.002)
        hit = job.poll() is None
        if hit:
            os.killpg(job.pid, signal.SIGKILL)
        job.wait()
        return hit

    first, theirs, held, good = production(), everything(), set(regions()), True

    def judge(what: str, hit: bool, jobs: Path, nobody: list[str], keeps: set[str], released: int) -> None:
        nonlocal good
        left = [m for m in client.machine.list() if m.id not in theirs]
        nets = [d for m in left for d in m.shape.devices if isinstance(d, virtax.NetDevice)]
        sealed = all(d.egress is False for d in nets) and not {d.network for d in nets} & theirs
        out = [p for p in client.point.list() if p.labels.get(LABEL) and p.id not in theirs]
        said = recover(nobody)
        rest, (more, took) = everything() - theirs - keeps, more_regions()
        kept = keeps <= everything()
        same = production() == first
        met = hit and sealed and len(out) == released and not rest and kept and not more and same
        good &= met
        print(
            f"{'ok    ' if met else 'FAILED'} killed in: {what}; machines left {len(left)}, sealed {sealed}, released {len(out)}, after recovery"
            f" {len(rest)} things and {len(more)} regions left ({took:.1f} s), production the same {same}" + ("" if hit else ", NOT HIT"),
            flush=True,
        )
        if not met:
            print((jobs / "said").read_text()[-600:], said, rest, more, "kept", kept, flush=True)

    for stage in stages:
        jobs = Path(tempfile.mkdtemp())
        nobody = [sys.executable, "-m", "nobody", "--jobs", str(jobs)]
        make = [*nobody, "make", "--policy", str(path)]

        if stage != "clearing up":

            def now(told: dict, stage: str = stage) -> bool:
                at = told["stages"][-1:]
                there = bool(at) and at[0]["stage"] == stage and at[0]["state"] == "running"
                # Somewhere inside it, and not at its very start.
                time.sleep(0.3 if there and stage not in QUICK else 0)
                return there

            # A stage can be over before the kill comes. That job then did what it should, and says nothing about being killed:
            # what it gave out is removed, and the stage is tried again.
            for _ in range(4):
                if hit := kill(make, jobs, now):
                    break
                print(f"       {stage}: over before the kill, once more", flush=True)
                for file in jobs.glob("job-*.json"):
                    for keep in json.loads(file.read_text()).get("keeps", [])[:1]:
                        client.point.remove(keep)
                    file.unlink()
                for file in jobs.glob("*.proof"):
                    file.unlink()
            judge(stage, hit and not list(jobs.glob("*.proof")), jobs, nobody, set(), 0)
            continue

        hit = kill(make, jobs, lambda told: told["result"] == "verified" and told.get("keeps"))
        [file] = jobs.glob("*.proof")
        point = client.point.get(json.loads(file.with_suffix(".json").read_text())["keeps"][0])
        keeps = {point.id, *(d.disk for d in point.disks)}
        judge(stage, hit, jobs, nobody, keeps, 1)
        for seconds in (0.5, 2, 3.5):
            began = time.monotonic()
            hit = kill([*nobody, "open", str(file)], jobs, lambda told, s=seconds, b=began: told["what"] == "open" and time.monotonic() - b > s)
            judge(f"open, after {seconds} s", hit, jobs, nobody, keeps, 1)
        client.point.remove(point.id)
        gone = not everything() - theirs
        good &= gone
        print(f"{'ok    ' if gone else 'FAILED'} the copy was removed, and nothing is left", flush=True)
    return good


if __name__ == "__main__":
    with virtax.Client() as asking:
        passed = main(asking, Path(sys.argv[1]), sys.argv[2:] or list(STAGES))
    print("PASSED" if passed else "FAILED")
    sys.exit(0 if passed else 1)
