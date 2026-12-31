"""One whole job, and then the source is deleted with everything made from it. The copy must work and be clean without it.

IT DELETES THE POLICY'S SOURCE MACHINE. Only for a disposable lab, whose example shop lab/boxd.sh or examples/shop/up.sh
makes again. Run where virtax runs, from the engine's folder:
    NOBODY_DISPOSABLE=shop-prod PYTHONPATH=. python ../tests/live/source_gone.py POLICY
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import virtax

from nobody import inventory, policy, sever
from nobody.check import Checker
from nobody.cluster import Cluster
from nobody.evidence import Signer
from nobody.pipeline import Job, brief


def main(client: virtax.Client, path: Path) -> bool:
    asked = policy.load(path)
    if os.environ.get("NOBODY_DISPOSABLE") != asked.source or asked.source != "shop-prod":
        raise SystemExit("this deletes the source: name it in NOBODY_DISPOSABLE, on a disposable lab only")
    if [m.name for m in client.machine.list()] != [asked.source] or client.point.list():
        raise SystemExit("other machines or points are there: with them, nothing would show that the copy needs none")
    programs = Path(os.environ.get("NOBODY_PROGRAMS", "/usr/local/bin"))
    job = Job(
        policy=asked,
        cluster=Cluster(client),
        checker=Checker(str(programs / "nobody-check")),
        severer=sever.Severer(programs / "nobody-sever"),
        cleaner=programs / "nobody-clean",
        wiper=programs / "nobody_wipe.ko",
        checks=path.parent,
        inspector_image="docker.io/library/busybox:1.37-musl",
        folder=(folder := Path(tempfile.mkdtemp())),
        signer=Signer(programs / "nobody-proof", folder / "proof.key"),
    )
    journal = job.run()
    print("job:", journal["result"], journal.get("why", ""), flush=True)
    if journal["result"] != "verified":
        job.tidy()
        return False
    # The list is read while the source is still there to read it from.
    source = job.cluster.find(asked.source)
    first = client.point.get(job.points[0])
    values = inventory.decide([inventory.read(job.fork(first, "reader"), asked)])[0].for_checker()
    candidate = client.point.get(job.points[1])
    print("left behind:", job.tidy(keep=True))
    job.cluster.remove(source.id)
    boot = [d.disk if isinstance(d.disk, str) else d.disk.id for d in source.shape.devices if isinstance(d, virtax.BlockDevice)]
    for disk in boot:
        sever.let_go(lambda disk=disk: client.disk.remove(disk))
    machines, points = client.machine.list(), client.point.list()
    print("machines:", len(machines), "points:", len(points), flush=True)
    alone = not machines and [p.id for p in points] == [candidate.id]

    copy = job.fork(candidate, "after")
    health, bug = job.script(copy, asked.health), job.script(copy, asked.bug, 90)
    theirs = [layer for layer in job.severer.under(copy.machine) if layer.startswith(f"{source.id}.")]
    answers = [brief(job.checker.memory(copy.machine, values)), *map(brief, job.check_disks(candidate, values))]
    for answer in answers:
        print(answer["source"].split()[0], answer["result"], "matches", answer["matches"], "pages read", answer["pages_read"], "of", answer["pages"])
    print("health:", health, "| bug:", bug, "| the source's layers of memory:", len(theirs))
    job.points = [candidate.id]
    print("left behind:", job.tidy())
    return alone and bug == "present" and not theirs and all(a["result"] == "clean" for a in answers)


if __name__ == "__main__":
    with virtax.Client() as asking:
        passed = main(asking, Path(sys.argv[1]))
    print("PASSED" if passed else "FAILED")
    sys.exit(0 if passed else 1)
