"""What Nobody may use of the machine, and what it uses."""

from __future__ import annotations

import argparse
import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

import virtax

from .desk import Desk, parser
from .errors import Refused

LIMITS = {
    "workspaces": (20, "workspaces at the same time"),
    "workspaces_each": (4, "workspaces of one person"),
    "workspace_memory": (65536, "MiB of memory of all workspaces together"),
    "waiting": (20, "jobs that wait their turn in the service"),
    "free_disk": (5, "GiB that must be free before a job or a workspace is made"),
    "free_storage": (8, "GiB of virtax's storage that must be free for each copy of a job"),
    "free_memory": (2048, "MiB that must be free before a workspace is made"),
}


@dataclass(frozen=True)
class Limits:
    values: dict[str, int]

    def room(self, home: Path, client: virtax.Client, owner: str) -> None:
        """Refuses one more workspace for OWNER when there is no room."""
        from .workspaces import records

        there = records(home).all()
        if len(there) >= self.values["workspaces"]:
            raise Refused(f"there are {len(there)} workspaces, and no more are allowed")
        if sum(w["owner"] == owner for w in there) >= self.values["workspaces_each"]:
            raise Refused(f"{owner} has {self.values['workspaces_each']} workspaces, and no more are allowed")
        if sum(w["memory"] for w in there if not w["asleep"]) >= self.values["workspace_memory"]:
            raise Refused("the workspaces have all the memory that they may have together: let one sleep or remove it")
        totals = client.cluster.totals()
        if (totals.memory - totals.memory_used) >> 20 < self.values["free_memory"]:
            raise Refused("there is too little free memory on this machine")
        self.disk(home)

    def disk(self, home: Path) -> None:
        free = shutil.disk_usage(home if home.exists() else "/").free >> 30
        if free < self.values["free_disk"]:
            raise Refused(f"{free} GiB of disk are free, and at least {self.values['free_disk']} must be")

    def storage(self, client: virtax.Client, copies: int = 1) -> None:
        """When virtax's storage is full, a machine's write waits for room without end. So a job asks before it begins."""
        pool = client.cluster.pool()
        # What virtax keeps for new disks, points and memory is of no use to a disk that a job is writing to.
        free = (sum(volume.size - volume.used for volume in pool.volumes) - pool.reserve) >> 30
        if free < (least := self.values["free_storage"] * copies):
            raise Refused(f"{max(free, 0)} GiB of virtax's storage are free beside what it keeps back, and this needs {least}")


def limits(home: Path) -> Limits:
    path = home / "limits.json"
    own = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return Limits({name: own.get(name, usual) for name, (usual, _) in LIMITS.items()})


def use(home: Path, client: virtax.Client) -> dict:
    from .workspaces import records

    totals, disks = client.cluster.totals(), client.disk.list()
    sizes = sum(int(getattr(d, "size", 0) or 0) for d in disks)
    machines = client.machine.list()
    there = records(home).all()
    return {
        "processors": totals.cpus,
        "memory": totals.memory >> 20,
        "memory_used": totals.memory_used >> 20,
        "storage": totals.pool >> 30,
        "storage_used": round(totals.pool_used / (1 << 30), 1),
        "disks": len(disks),
        "disks_say": round(sizes / (1 << 30), 1),
        "machines": len(machines),
        "points": len(client.point.list()),
        "workspaces": len(there),
        "workspace_memory": sum(w["memory"] for w in there if not w["asleep"]),
        "limits": limits(home).values,
    }


def spent(jobs: Path, days: int = 30) -> dict:
    """Seconds of work by source, from the journals."""
    out: dict[str, dict] = {}
    for path in jobs.glob("job-*.json"):
        if path.stat().st_mtime < time.time() - days * 86400:
            continue
        told = json.loads(path.read_text(encoding="utf-8"))
        one = out.setdefault(told.get("source") or told["what"], {"jobs": 0, "seconds": 0.0})
        one["jobs"] += 1
        one["seconds"] = round(one["seconds"] + sum(s.get("seconds", 0) for s in told["stages"]), 1)
    return out


def commands(do: argparse._SubParsersAction) -> None:
    then = parser(do, "resources", "what is used, and what may be")
    then.add_parser("show")
    one = then.add_parser("limit", help="; ".join(f"{n}: {w}" for n, (_, w) in LIMITS.items()))
    one.add_argument("which", choices=list(LIMITS))
    one.add_argument("most", type=int)


def run(given: argparse.Namespace, desk: Desk) -> int:
    if given.then == "limit":
        if given.most < 0:
            raise Refused("a limit is 0 or more")
        desk.home.mkdir(parents=True, exist_ok=True)
        path = desk.home / "limits.json"
        own = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        path.write_text(json.dumps(own | {given.which: given.most}, indent=2) + "\n", encoding="utf-8")
        desk.note("limit", f"{given.which} {given.most}")
        desk.answer({"limits": limits(desk.home).values}, f"{given.which}: {given.most}")
        return 0
    with virtax.Client() as client:
        told = use(desk.home, client) | {"spent": spent(desk.jobs)}
    lines = [
        f"memory   {told['memory_used']:,} of {told['memory']:,} MiB in use, {told['processors']} processors",
        f"storage  {told['storage_used']:,} of {told['storage']:,} GiB in use, for {told['disks']} disks that hold {told['disks_say']:,} GiB as their machines see them",
        f"there are {told['machines']} machines, {told['points']} points and {told['workspaces']} workspaces",
        *(f"{source}: {one['jobs']} jobs, {one['seconds']:,.0f} s in 30 days" for source, one in told["spent"].items()),
    ]
    desk.answer(told, "\n".join(lines))
    return 0
