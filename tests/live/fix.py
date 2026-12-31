"""What the copy is for: listmonk's own public fix for the bug, tried in copies of a verified copy.

Four forks, each thrown away. As it is, the copy has the bug. Restarted, it has not, so the bug is live state. Restarted and given
the broken file again, it has it again. With the fixed program and the same broken file, it has not.

Run where virtax runs, from the engine's folder. FIXED is what examples/shop/fixed.sh made:
    PYTHONPATH=. python ../tests/live/fix.py PROOF ../examples/shop/privacy.yaml FIXED
"""

from __future__ import annotations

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
from nobody.release import signed
from nobody.sever import Severer

BREAK = r"""cd /shop
row=$(mktemp); trap 'rm -f "$row"' EXIT
psql -qXAt -h 127.0.0.1 -U listmonk -c "COPY (SELECT email, name, attribs AS attributes FROM subscribers ORDER BY id) TO STDOUT (FORMAT csv, HEADER)" >"$row"
printf 'last@example.test,"Broken "quote" here",{}\n' >>"$row"
bash inside/import.sh "$row" 10"""


def main(client: virtax.Client, proof: Path, path: Path, fixed: bytes) -> bool:
    asked, programs = policy.load(path), Path(os.environ["NOBODY_PROGRAMS"])
    folder = Path(tempfile.mkdtemp())
    job = Job(
        policy=asked, cluster=Cluster(client), checker=Checker(str(programs / "nobody-check")), severer=Severer(programs / "nobody-sever"),
        cleaner=programs / "nobody-clean", wiper=programs / "nobody_wipe.ko", checks=path.parent, inspector_image="docker.io/library/busybox:1.37-musl",
        folder=folder, signer=Signer(programs / "nobody-proof", folder / "proof.key"),
    )  # fmt: skip
    point = client.point.get(signed(proof)["artifact"]["point"])
    restart = (path.parent / "checks/restart.sh").read_bytes()
    passed = True
    for what, program, restarts, breaks, expected in [
        ("the copy as it is", None, False, False, "present"),
        ("the copy, restarted", None, True, False, "absent"),
        ("restarted, and the broken file again", None, True, True, "present"),
        ("with the public fix, and the broken file again", fixed, True, True, "absent"),
    ]:
        guest = job.fork(point, "fix")
        if program:
            # Under a new name first: a program that runs cannot be written over.
            guest.put("/shop/listmonk.new", program)
            guest.must("putting in the fix", ["sh", "-c", "chmod 755 /shop/listmonk.new && mv /shop/listmonk.new /shop/listmonk"])
        if restarts:
            guest.must("restarting", ["bash", "-s"], restart)
        broken = guest.must("importing the broken file", ["bash", "-s"], BREAK.encode()).decode().strip() if breaks else ""
        bug, health = job.script(guest, asked.bug, 90), job.script(guest, asked.health)
        job.drop(guest)
        met = bug == expected and broken in ("", "failed")
        passed &= met
        print("ok    " if met else "FAILED", f"{what}: the bug is {bug}; {health}" + (f"; the broken file: {broken}" if broken else ""), flush=True)
    print("left behind:", job.tidy())
    return passed


if __name__ == "__main__":
    with virtax.Client() as asking:
        good = main(asking, Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]).read_bytes())
    print("PASSED" if good else "FAILED")
    sys.exit(0 if good else 1)
