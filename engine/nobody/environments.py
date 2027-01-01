"""The machines that Nobody knows of: whose each is, what it is for, which policy goes with it, and how it has changed. Nothing here
writes into one of them: it is asked what it is and what runs in it."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import virtax
import yaml

from . import evidence, people, policy, report
from .cluster import Cluster, Guest
from .desk import Desk, parser
from .errors import Refused
from .pipeline import PROCESSES
from .store import Records

STAGES = ("production", "staging", "development", "test")
KNOWN = {"postgres": "Postgres", "mysqld": "MySQL", "mariadbd": "MariaDB", "redis-server": "Redis", "valkey-server": "Valkey", "mongod": "MongoDB", "memcached": "Memcached", "beam.smp": "RabbitMQ or another Erlang program", "java": "a Java program", "etcd": "etcd"}
DONE = ("Postgres", "MySQL", "Redis")
"""What the engine has an adapter for and can see by its program. SQLite is inside an app, so it is found by its file."""
OWN = ("job-", "nobody-")


def records(home: Path) -> Records:
    return Records(home / "environments", "environment")


def shape(placed: virtax.Placed) -> dict:
    """What virtax says that the machine is, without the values of its variables: those can be secrets."""
    devices = placed.shape.devices
    return {
        "cpus": placed.shape.cpus,
        "memory": placed.shape.memory >> 20,
        "disks": sorted(str(d.name) for d in devices if isinstance(d, virtax.BlockDevice)),
        "networks": sorted(str(d.network) for d in devices if isinstance(d, virtax.NetDevice)),
        "configuration": evidence.digest([placed.shape, placed.inside]),
    }


def looked(client: virtax.Client, machine: str) -> dict:
    """What runs in it, and whether the engine can clean that."""
    guest = Guest(client, machine)
    ran = guest.must("listing processes", ["bash", "-c", PROCESSES]).decode().splitlines()
    programs = sorted({line.split(" ", 2)[2].removesuffix(" (deleted)") for line in ran})
    there = sorted({KNOWN[name] for p in programs if (name := p.rsplit("/", 1)[-1]) in KNOWN})
    files = guest.run(["sh", "-c", "for p in /proc/[0-9]*; do readlink $p/fd/* 2>/dev/null; done | grep -E '\\.(db|sqlite3?)$' | sort -u | head -20"]).text.split()
    found = [*there, *(["SQLite"] if files else [])]
    return {"programs": programs, "stores": found, "files": files, "not_supported": [s for s in found if s not in (*DONE, "SQLite")]}


def health(client: virtax.Client, one: dict, machine: str) -> dict:
    """The policy's own health check, which only asks."""
    if not one.get("policy"):
        return {"health": None, "why": "it has no policy yet, which would say how to ask the app"}
    path = Path(one["policy"])
    began = time.monotonic()
    done = Guest(client, machine).run(["bash", "-s"], (path.parent / policy.load(path).health).read_bytes(), seconds=60)
    return {"health": done.text.strip()[:300] if done.code == 0 else "failed", "seconds": round(time.monotonic() - began, 2)}


def phase(placed: virtax.Placed) -> str:
    return str(getattr(placed.phase, "value", placed.phase)) if hasattr(placed, "phase") else "there"


def discover(client: virtax.Client, home: Path) -> list[dict]:
    known = {one["source"] for one in records(home).all()}
    out = []
    for placed in client.machine.list():
        if not (placed.name or "").startswith(OWN):
            out.append({"source": placed.name or placed.id, "machine": placed.id, "known": bool({placed.name, placed.id} & known)} | shape(placed))
    return out


def seen(one: dict, now: dict) -> bool:
    """Writes down how it is when that is new. The last 100 are kept."""
    if one["seen"] and {k: v for k, v in one["seen"][-1].items() if k != "at"} == now:
        return False
    one["seen"] = [*one["seen"], {"at": int(time.time())} | now][-100:]
    return True


def past(jobs: Path, home: Path, source: str) -> dict:
    """All that was made from it, oldest first."""
    from . import captures

    made = []
    for path in jobs.glob("job-*.json"):
        told = json.loads(path.read_text(encoding="utf-8"))
        if told.get("source") == source:
            made.append({k: told.get(k) for k in ("job", "what", "began", "result", "why", "released", "removed", "person", "name")})
    return {"jobs": sorted(made, key=lambda j: j["began"] or ""), "captures": [c for c in captures.records(home).all() if c["source"] == source]}


def one_from(given: dict) -> dict:
    """A record from what a person wrote."""
    unknown = set(given) - {"name", "source", "stage", "project", "owner", "policy", "notes"}
    if unknown or "name" not in given or given.get("stage", "production") not in STAGES:
        raise Refused("an environment has a name, and may have source, project, owner, policy, notes and a stage: " + ", ".join(STAGES))
    for key in ("project", "owner"):
        if given.get(key) and not people.NAME.fullmatch(given[key]):
            raise Refused(f"{key} is not a name")
    if given.get("policy"):
        policy.load(Path(given["policy"]))
        given = given | {"policy": str(Path(given["policy"]).resolve())}
    usual = {"source": given["name"], "stage": "production", "project": None, "owner": None, "policy": None, "notes": ""}
    return usual | {k: v for k, v in given.items() if v is not None}


def project_of(home: Path, source: str | None) -> str | None:
    return next((one["project"] for one in records(home).all() if source and source in (one["source"], one["name"])), None)


def commands(do: argparse._SubParsersAction) -> None:
    then = parser(do, "env", "the machines that Nobody knows of")
    then.add_parser("discover", help="what virtax runs here, known or not")
    one = then.add_parser("list", help="words narrow it")
    one.add_argument("words", nargs="*")
    for what in ("add", "change"):
        one = then.add_parser(what)
        one.add_argument("name")
        one.add_argument("--source", help="the machine's name or id; its own name unless given")
        one.add_argument("--stage", choices=STAGES)
        one.add_argument("--project")
        one.add_argument("--owner", help="who takes care of it")
        one.add_argument("--policy", type=Path)
        one.add_argument("--notes")
    then.add_parser("import", help="several at once, from a YAML list with the same keys").add_argument("file", type=Path)
    for what, words in (("show", "how it is, how it was, and all that was made from it"), ("look", "ask the machine now: its size, what runs in it, its health"), ("remove", "forget it: the machine itself is not touched")):
        then.add_parser(what, help=words).add_argument("name")


def run(given: argparse.Namespace, desk: Desk) -> int:
    what, kept = given.then, records(desk.home)
    if what == "discover":
        with virtax.Client() as client:
            there = discover(client, desk.home)
        desk.answer({"machines": there}, "\n".join(f"{m['source']:20} {m['cpus']} CPUs {m['memory']:>6} MiB  {'known' if m['known'] else 'NEW'}" for m in there) or "virtax runs no machines here")
        return 0
    if what == "list":
        there = [e for e in kept.all() if all(w.lower() in json.dumps(e).lower() for w in given.words)]
        there = [{k: v for k, v in e.items() if k != "seen"} | {"last": e["seen"][-1] if e["seen"] else None} for e in there]
        desk.answer({"environments": there}, "\n".join(f"{e['name']:20} {e['stage']:12} {e['project'] or '-':12} {e['owner'] or '-':12} {e['source']}" for e in there) or "no environments")
        return 0
    if what in ("add", "import"):
        asked = yaml.safe_load(given.file.read_text(encoding="utf-8")) if what == "import" else [{k: getattr(given, k) for k in ("name", "source", "stage", "project", "owner", "notes")} | {"policy": str(given.policy) if given.policy else None}]
        if not isinstance(asked, list) or not all(isinstance(a, dict) for a in asked):
            raise Refused("the file is not a list of environments")
        made = [one_from({k: v for k, v in a.items() if v is not None}) for a in asked]
        for one in made:
            kept.add(one | {"by": people.me(), "at": int(time.time()), "seen": [], "health": None})
            desk.note("add environment", one["name"])
        desk.answer({"added": [o["name"] for o in made], "name": made[0]["name"] if made else ""}, "\n".join(f"added: {o['name']}" for o in made))
        return 0
    one = kept.get(given.name)
    if what == "show":
        one |= past(desk.jobs, desk.home, one["source"])
        desk.answer(one, json.dumps(one, indent=2))
        return 0
    if what == "remove":
        kept.remove(given.name)
    elif what == "change":
        new = {k: getattr(given, k) for k in ("source", "stage", "project", "owner", "notes")} | {"policy": str(given.policy) if given.policy else None}
        fresh = one_from({"name": given.name} | {k: one[k] for k in new} | {k: v for k, v in new.items() if v is not None})
        one = kept.change(given.name, lambda r: r.update(fresh))
    else:
        with virtax.Client() as client:
            placed = Cluster(client).find(one["source"])
            now = shape(placed) | looked(client, placed.id)
            said = {"at": int(time.time()), "phase": phase(placed)} | health(client, one, placed.id)

        def how(r: dict) -> None:
            seen(r, now)
            r["health"] = said

        one = kept.change(given.name, how)
        words = [f"{one['name']}: {said['phase']}, the app says: {said['health'] or said.get('why')}", f"{now['cpus']} CPUs, {now['memory']} MiB, disks {', '.join(now['disks'])}", f"holds data in: {', '.join(now['stores']) or 'nothing that is known'}"]
        words += [f"NOT SUPPORTED: {', '.join(now['not_supported'])}"] if now["not_supported"] else []
        words += [f"changed {len(one['seen']) - 1} times, last {report.when(one['seen'][-1]['at'])}"]
        desk.answer(one, "\n".join(words))
        return 0
    desk.note(f"{what} environment", given.name)
    desk.answer({"name": given.name} if what == "remove" else one, f"{what}: {given.name}")
    return 0
