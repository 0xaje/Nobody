"""After a crash: a job whose program is gone is marked interrupted, and all it left on the cluster is removed. Nothing of
it was released, as only a finished job has a proof, and its machines have no way out while they wait for this. A job that
finished and was killed while it cleared up keeps its result and what it released, and the rest is removed."""

from __future__ import annotations

import json
from pathlib import Path

import virtax

from .check import Checker
from .cluster import Cluster
from .errors import Inconclusive
from .sever import Severer, let_go


def running(who: dict) -> bool:
    """Whether the very process that wrote the journal still runs: a number alone could be another program by now."""
    return who.get("pid") is not None and who == me(who["pid"])


def me(pid: int) -> dict:
    try:
        began = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[19]
    except OSError:
        began = None
    return {"pid": pid, "began": began}


def unfinished(folder: Path) -> list[Path]:
    out = []
    for path in sorted(folder.glob("job-*.json")):
        told = json.loads(path.read_text(encoding="utf-8"))
        if (told["result"] == "running" or not told.get("cleared", True)) and not running(told.get("by", {})):
            out.append(path)
    return out


def recover(cluster: Cluster, checker: Checker, severer: Severer, folder: Path) -> dict[str, list[str]]:
    """What could not be removed, for each job that was taken care of."""
    done = {}
    for path in unfinished(folder):
        told = json.loads(path.read_text(encoding="utf-8"))
        left = remove(cluster, told["job"], told.get("keeps", []))
        try:
            left += severer.sweep(checker, told["job"])
        except Inconclusive as why:
            left.append(f"memory regions: {why}")
        told["cleared"] = True
        if told["result"] == "running":
            told["result"] = "interrupted"
        for stage in told["stages"]:
            if stage["state"] == "running":
                stage["state"] = "interrupted"
        new = path.with_suffix(".new")
        new.write_text(json.dumps(told, indent=2) + "\n", encoding="utf-8")
        # Last: a recovery that is itself interrupted is taken up again.
        if not left:
            new.replace(path)
        done[told["job"]] = left
    return done


def remove(cluster: Cluster, job: str, keeps: list[str] = []) -> list[str]:  # noqa: B006
    """Everything of the job's, found by its name, as a crash can come before an id was written down. `keeps` has
    the ids or names of what was given out."""
    client, left = cluster.client, []
    if not job.startswith("job-") or len(job) < 10:
        raise ValueError("not a job's id")
    for listed, take_away in (
        (client.machine.list, cluster.remove),
        (client.point.list, client.point.remove),
        (client.disk.list, client.disk.remove),
        (client.network.list, client.network.remove),
    ):
        for thing in listed():
            if (thing.name or "").startswith(f"{job}-") and not {thing.id, thing.name} & set(keeps):
                try:
                    let_go(lambda one=thing.id: take_away(one))
                except virtax.VirtaxError as why:
                    left.append(f"{thing.id}: {type(why).__name__}")
    return left
