"""A machine kept as it is at one moment, to be cleaned later: so that the state of an incident is not lost while somebody writes
a policy. It is as full of customer data as its source. So nothing opens it, it has an end, and only `make` takes it."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import virtax

from . import people, report
from .cluster import Cluster
from .desk import Desk, parser
from .errors import Refused
from .store import Records


def records(home: Path) -> Records:
    return Records(home / "captures", "capture")


def take(desk: Desk, client: virtax.Client, name: str, source: str, hours: int, incident: str | None = None) -> dict:
    from .resources import limits

    if not 0 < hours <= 24 * 7:
        raise Refused("a capture is kept from 1 hour to 7 days: it holds customer data")
    limits(desk.home).disk(desk.home)
    records(desk.home).path(name)
    if any(one["name"] == name for one in records(desk.home).all()):
        raise Refused(f"there is already a capture called {name}")
    cluster, began = Cluster(client), time.monotonic()
    machine = cluster.find(source)
    point = cluster.capture(machine.id, f"nobody-capture-{name}")
    sizes = {str(d.name): str(d.disk) for d in point.disks}
    one = {"name": name, "source": source, "machine": machine.id, "point": point.id, "disks": len(sizes), "memory": point.shape.memory >> 20, "by": people.me(), "at": int(time.time())}
    return records(desk.home).add(one | {"until": int(time.time()) + hours * 3600, "seconds": round(time.monotonic() - began, 2), "incident": incident, "jobs": []})


def whole(client: virtax.Client, one: dict) -> virtax.Point:
    """Refuses one that virtax does not vouch for."""
    try:
        point = client.point.get(one["point"])
    except virtax.Missing:
        raise Refused(f"the capture {one['name']} is not there any more") from None
    if point.failed or point.doubtful or not point.ready or len(point.disks) != one["disks"]:
        raise Refused(f"the capture {one['name']} is not whole: {point.failed or point.doubtful or 'something of it is missing'}")
    if one["until"] <= time.time():
        raise Refused(f"the time of the capture {one['name']} is over")
    return point


def remove(desk: Desk, client: virtax.Client, one: dict) -> None:
    try:
        client.point.remove(one["point"])
    except virtax.Missing:
        pass
    records(desk.home).remove(one["name"])


def over(desk: Desk, client: virtax.Client) -> list[str]:
    done = []
    for one in records(desk.home).all():
        if one["until"] <= time.time():
            remove(desk, client, one)
            done.append(one["name"])
    return done


def commands(do: argparse._SubParsersAction) -> None:
    then = parser(do, "capture", "keep a machine as it is now, sealed, to be cleaned by make --capture")
    one = then.add_parser("new", help="holds customer data: nothing but make can use it")
    one.add_argument("name")
    one.add_argument("source")
    one.add_argument("--hours", type=int, default=24)
    one.add_argument("--incident")
    then.add_parser("list")
    for what, words in (("check", "whether virtax still has it whole"), ("remove", None)):
        then.add_parser(what, help=words).add_argument("name")


def run(given: argparse.Namespace, desk: Desk) -> int:
    kept = records(desk.home)
    if given.then == "list":
        there = kept.all()
        desk.answer({"captures": there}, "\n".join(f"{c['name']:20} {c['source']:16} {report.when(c['at'])}, kept until {report.when(c['until'])}" for c in there) or "no captures")
        return 0
    with desk.virtax() as client:
        if given.then == "new":
            one = take(desk, client, given.name, given.source, given.hours, given.incident)
            if given.incident:
                from . import incidents

                incidents.records(desk.home).change(given.incident, lambda r: r["captures"].append(given.name))
            words = f"{given.name}: {one['seconds']} s, kept until {report.when(one['until'])}. It holds customer data."
        else:
            one = kept.get(given.name)
            if given.then == "check":
                whole(client, one)
                words = "whole"
            else:
                remove(desk, client, one)
                one, words = {"removed": given.name, "name": given.name}, f"removed: {given.name}"
    if given.then != "check":
        desk.note(f"{given.then} capture", given.name)
    desk.answer(one, words)
    return 0


def used(home: Path, name: str, job: str) -> None:
    records(home).change(name, lambda r: r["jobs"].append(job))


def lineage(home: Path, jobs: Path, job: str) -> dict:
    """Where a copy comes from, and what came from it."""
    from . import fixes, workspaces

    told = json.loads((jobs / f"{job}.json").read_text(encoding="utf-8"))
    return {
        "job": job,
        "source": told.get("source"),
        "capture": told.get("capture"),
        "workspaces": [w["name"] for w in workspaces.records(home).all() if w["copy"] == job],
        "fixes": [f["name"] for f in fixes.records(home).all() if f["copy"] == job],
    }
