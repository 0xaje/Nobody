"""python -m nobody make POLICY: runs one job and says how it ended. Exit code 0 only when the copy was verified."""

import argparse
import json
import os
import sys
from pathlib import Path

import virtax

from . import policy
from .check import Checker
from .cluster import Cluster
from .pipeline import Job
from .sever import Severer


def main() -> int:
    asked = argparse.ArgumentParser(prog="nobody")
    make = asked.add_subparsers(required=True).add_parser("make")
    make.add_argument("policy", type=Path)
    make.add_argument("--programs", type=Path, default=Path(os.environ.get("NOBODY_PROGRAMS", "/usr/local/bin")))
    make.add_argument("--jobs", type=Path, default=Path.home() / ".nobody" / "jobs")
    make.add_argument("--inspector-image", default="docker.io/library/busybox:1.37-musl")
    make.add_argument("--leave", action="store_true", help="keep the job's machines, to look at a failure")
    given = asked.parse_args()
    with virtax.Client() as client:
        job = Job(
            policy=policy.load(given.policy),
            cluster=Cluster(client),
            checker=Checker(str(given.programs / "nobody-check")),
            cleaner=given.programs / "nobody-clean",
            wiper=given.programs / "nobody_wipe.ko",
            severer=Severer(given.programs / "nobody-sever"),
            checks=given.policy.parent,
            inspector_image=given.inspector_image,
            folder=given.jobs,
        )
        ended = job.run()
        print(json.dumps(ended, indent=2))
        if not given.leave:
            for left in job.tidy(keep=ended["result"] == "verified"):
                print(f"left behind: {left}", file=sys.stderr)
    return 0 if ended["result"] == "verified" else 1


sys.exit(main())
