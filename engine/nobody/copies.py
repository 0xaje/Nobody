"""The library of verified copies: names, versions, where each comes from, and putting old ones away."""

from __future__ import annotations

import argparse
import json
import time

from . import captures, library, people, report
from .cluster import Cluster
from .desk import Desk, parser
from .errors import Refused


def told(desk: Desk, one: library.Copy) -> dict:
    journal = json.loads((desk.jobs / f"{one.job}.json").read_text(encoding="utf-8"))
    return vars(one) | {"tags": journal.get("tags", []), "over": one.expires_at <= time.time(), "person": journal.get("person"), "project": journal.get("project")}


def every(desk: Desk) -> list[dict]:
    """Newest first. Of those that share a name or a source, each has its number, 1 for the oldest."""
    out, numbers = [], {}
    for one in library.copies(desk.jobs):
        numbers[one.source] = numbers.get(one.source, 0) + 1
        out.append(told(desk, one) | {"version": numbers[one.source]})
    return out[::-1]


def found(copies: list[dict], words: list[str]) -> list[dict]:
    """Those that have every word somewhere in what is shown of them."""
    return [c for c in copies if all(w.lower() in " ".join(str(v) for v in c.values()).lower() for w in words)]


def write(desk: Desk, job: str, **more: object) -> dict:
    path = desk.jobs / f"{job}.json"
    with people.alone(desk.jobs / "names"):
        one = json.loads(path.read_text(encoding="utf-8")) | more
        new = path.with_suffix(".new")
        new.write_text(json.dumps(one, indent=2) + "\n", encoding="utf-8")
        new.replace(path)
    return one


def one_of(desk: Desk, wanted: str) -> dict:
    # A name means the newest that can be used. One that was revoked is still found by its job.
    for one in every(desk):
        if wanted == one["job"] or wanted in (one["name"], one["source"]) and not one["revoked"]:
            return one
    raise Refused(f"there is no verified copy called {wanted}")


def commands(do: argparse._SubParsersAction) -> None:
    then = parser(do, "copy", "the library of verified copies")
    then.add_parser("list", help="newest first; words narrow it").add_argument("words", nargs="*")
    then.add_parser("show", help="one copy, where it comes from and what came from it").add_argument("copy")
    one = then.add_parser("name", help="several versions can have one name: it means the newest")
    one.add_argument("copy")
    one.add_argument("name")
    one = then.add_parser("tag", help="words to find it by; none takes them all away")
    one.add_argument("copy")
    one.add_argument("tags", nargs="*")
    then.add_parser("archive", help="remove the copy and keep its signed file and journal").add_argument("copy")


def run(given: argparse.Namespace, desk: Desk) -> int:
    what = given.then
    if what == "list":
        there = found(every(desk), given.words)
        desk.answer({"copies": there}, "\n".join(f"{c['job']}  {c['name'] or '-':20} {c['source']:16} v{c['version']}  until {report.when(c['expires_at'])}{'  REVOKED' if c['revoked'] else '  OVER' if c['over'] else ''}" for c in there) or "no copies")
        return 0
    one = one_of(desk, given.copy)
    if what == "show":
        one |= {"lineage": captures.lineage(desk.home, desk.jobs, one["job"])}
        desk.answer(one, json.dumps(one, indent=2))
        return 0
    if what == "name":
        if not people.NAME.fullmatch(given.name) or given.name.startswith("job-"):
            raise Refused("a name has letters, digits and . _ -, and does not look like a job's")
        write(desk, one["job"], name=given.name)
    elif what == "tag":
        if not all(people.NAME.fullmatch(t) for t in given.tags) or len(given.tags) > 20:
            raise Refused("a tag has letters, digits and . _ -")
        write(desk, one["job"], tags=sorted(set(given.tags)))
    else:
        if used := captures.lineage(desk.home, desk.jobs, one["job"])["workspaces"]:
            raise Refused("workspaces were made from it and are still there: " + ", ".join(used))
        with desk.virtax() as client:
            library.remove(Cluster(client), desk.jobs, next(c for c in library.copies(desk.jobs) if c.job == one["job"]), "archived")
    desk.note(f"{what} copy", one["job"])
    desk.answer({"job": one["job"], "name": getattr(given, "name", one["name"])}, f"{what}: {one['job']}")
    return 0
