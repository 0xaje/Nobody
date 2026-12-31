"""Whole jobs in which a real value is put back after cleaning. Each must end refused, by the check that should see it.

Run where virtax runs, from the engine's folder:   PYTHONPATH=. python ../tests/live/planted.py POLICY [memory] [disk]
"""

from __future__ import annotations

import dataclasses
import os
import sys
import tempfile
from pathlib import Path

import virtax

from nobody import policy
from nobody.check import Checker
from nobody.cluster import Cluster
from nobody.evidence import Signer
from nobody.pipeline import Job
from nobody.sever import Severer
from nobody.turn import turn

PLANTS = {
    # A program that has the value among its variables, and never does anything with it.
    "memory": 'read -r value; HELD="$value" setsid nohup sleep 900 >/dev/null 2>&1 </dev/null &',
    # A file nobody opens again.
    "disk": "cat >/var/tmp/planted; sync",
}


def refused(client: virtax.Client, path: Path, where: str) -> bool:
    programs = Path(os.environ.get("NOBODY_PROGRAMS", "/usr/local/bin"))
    job = Job(
        # A planted file is in the file cache too. A copy that is to be separated is refused for that before its disk is
        # read, so the disk's check is tried on one that is not.
        policy=dataclasses.replace(policy.load(path), separate=where != "disk"),
        cluster=Cluster(client),
        checker=Checker(str(programs / "nobody-check")),
        cleaner=programs / "nobody-clean",
        wiper=programs / "nobody_wipe.ko",
        severer=Severer(programs / "nobody-sever"),
        checks=path.parent,
        inspector_image="docker.io/library/busybox:1.37-musl",
        folder=(folder := Path(tempfile.mkdtemp())),
        signer=Signer(programs / "nobody-proof", folder / "proof.key"),
    )
    clean = job.clean

    def clean_then_plant(copy, listed):
        told = clean(copy, listed)
        value = next(real for real, kind in listed.kinds.items() if kind == "email")
        copy.must("planting a value", ["bash", "-c", PLANTS[where]], value.encode() + b"\n")
        return told

    job.clean = clean_then_plant
    journal = job.run()
    for left in job.tidy(keep=False):
        print(f"left behind: {left}", file=sys.stderr)
    stages = {s["stage"]: s for s in journal["stages"]}
    # When the copy is separated, its memory is read first as the merged layer, and the job ends there.
    memory = [s[key] for s, key in ((stages.get("separate memory", {}), "merged_layer"), (stages.get("check memory", {}), "memory")) if key in s]
    seen = memory if where == "memory" else stages.get("check disks", {}).get("disks", [])
    matches = sum(s["matches"] for s in seen)
    print(f"{where}: {journal['result']}, the {where} check found {matches}: {journal.get('why')}", flush=True)
    return journal["result"] == "refused" and matches > 0


if __name__ == "__main__":
    with virtax.Client() as client:
        results = []
        for where in sys.argv[2:] or PLANTS:
            with turn():
                results.append(refused(client, Path(sys.argv[1]), where))
    sys.exit(0 if all(results) else 1)
