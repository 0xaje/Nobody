"""A machine of one's own, for a person or a coding agent: made from a copy that was verified, and sealed like it. Each is
apart from every other, has a name, an owner and an end, and keeps a record of what was done in it.

An agent's workspace never gets a way out, and an agent can do nothing else through the API than work in its own."""

from __future__ import annotations

import argparse
import base64
import ipaddress
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import virtax

from . import evidence, library, people, recover, release, report
from .cluster import Cluster, Guest
from .desk import Desk, parser
from .errors import Inconclusive, Refused
from .policy import load
from .store import Records

MOST_OUT = 200_000
"""Bytes of a command's output that are given back."""


def records(home: Path) -> Records:
    return Records(home / "workspaces", "workspace")


def may_use(one: dict, person: str, role: str | None) -> bool:
    """ROLE is None for who runs the command on the machine itself, and is its administrator."""
    return role in (None, "admin", "operator") or person == one["owner"] or person in one["shared"]


def mine(desk: Desk, name: str) -> dict:
    one = records(desk.home).get(name)
    if not may_use(one, people.me(), people.role()):
        # As for one that does not exist, so that names cannot be tried out.
        raise Refused(f"there is no workspace called {name}")
    return one


def shown(home: Path, person: str, role: str | None) -> list[dict]:
    return [one | {"over": one["until"] <= time.time()} for one in records(home).all() if may_use(one, person, role)]


def log(home: Path, name: str) -> list[dict]:
    path = home / "workspaces" / f"{name}.log"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def note(desk: Desk, name: str, did: str, **more: object) -> None:
    with people.alone(desk.home / "workspaces" / "log"), (desk.home / "workspaces" / f"{name}.log").open("a", encoding="utf-8") as file:
        file.write(json.dumps({"at": int(time.time()), "person": people.me(), "did": did} | more) + "\n")


def open_copy(desk: Desk, client: virtax.Client, file: Path, trust: Path | None = None) -> tuple[Guest, str]:
    """Reads the whole copy again and starts a sealed machine from it. Returns the job that its things are named after."""
    said = people.held(evidence.verify(desk.judge, file, trust or desk.trust, desk.revoked), file, desk.jobs)
    # A job only for its way of making a sealed helper, and of removing it.
    helper = desk.new_job(client, None, Path(), id=None)
    helper.begin("open")
    keeps: list[str] = []
    try:
        guest = release.give(helper.cluster, helper.checker, helper.severer, lambda: helper.helper("release"), file, said, helper.id)
        keeps.append(f"{helper.id}-open")
    finally:
        for left in helper.settle(keeps, "opened" if keeps else "refused"):
            print(f"left behind: {left}", file=sys.stderr)
    return guest, helper.id


def copy_file(desk: Desk, wanted: str) -> Path:
    """The signed file of a job, or of the newest copy of a source."""
    if (file := desk.jobs / f"{wanted}.proof").exists():
        return file
    for one in reversed(library.copies(desk.jobs)):
        if wanted in (one.source, one.name) and not one.revoked:
            return desk.jobs / f"{one.job}.proof"
    raise desk.Wrong(f"there is no verified copy called {wanted}")


def size(client: virtax.Client, machine: str, cpus: int | None, memory: int | None) -> dict:
    shape = client.machine.get(machine).shape
    if (cpus and cpus != shape.cpus) or (memory and memory << 20 != shape.memory):
        try:
            shape = client.machine.resize(machine, cpus=cpus, memory=memory << 20 if memory else None).shape
        except virtax.VirtaxError as why:
            raise Refused(f"virtax does not give it this size: {why}") from None
    return {"cpus": shape.cpus, "memory": shape.memory >> 20}


def new(desk: Desk, client: virtax.Client, name: str, wanted: str, *, owner: str, agent: bool, hours: int, cpus: int | None, memory: int | None, incident: str | None = None) -> dict:
    records(desk.home).path(name)
    if (desk.home / "workspaces" / f"{name}.json").exists():
        raise Refused(f"there is already a workspace called {name}")
    if not 0 < hours <= 24 * 30:
        raise Refused("a workspace lasts from 1 hour to 30 days")
    from .resources import limits

    limits(desk.home).room(desk.home, client, owner)
    file = copy_file(desk, wanted)
    guest, job = open_copy(desk, client, file)
    try:
        got = size(client, guest.machine, cpus, memory)
    except Refused:
        recover.remove(Cluster(client), job)
        raise
    one = {"name": name, "owner": owner, "agent": agent, "copy": file.stem, "job": job, "machine": guest.machine, "asleep": False, "online": False, "shared": [], "saved": [], "cwd": "/"}
    one |= got | {"made_at": int(time.time()), "until": int(time.time()) + hours * 3600, "incident": incident}
    records(desk.home).add(one)
    note(desk, name, "new", copy=file.stem)
    return one


def run_in(desk: Desk, client: virtax.Client, one: dict, command: list[str], given: bytes = b"", *, seconds: int = 120, shell: bool = False) -> dict:
    """One command, written down with how it ended. In a shell, the folder it ends in is where the next begins."""
    awake(one)
    began = time.monotonic()
    # A folder that is gone by now must not make every later command fail.
    whole = ["bash", "-c", 'cd "$1" 2>/dev/null || cd /; eval "$2"; c=$?; printf "\\n\\0%s" "$PWD"; exit $c', "-", one["cwd"], command[0]] if shell else command
    try:
        done = Guest(client, one["machine"]).run(whole, given, seconds=seconds)
    except virtax.VirtaxError as why:
        note(desk, one["name"], "run", command=shlex.join(command)[:2000], code=None, came=type(why).__name__)
        raise Inconclusive(f"the command was cut off: {type(why).__name__}. Virtax's worker starts anew once in every job; look what the command did, and run it again") from None
    out = done.out
    if shell and b"\n\0" in out:
        out, _, cwd = out.rpartition(b"\n\0")
        records(desk.home).change(one["name"], lambda r: r.update(cwd=cwd.decode(errors="replace")))
    seconds_taken = round(time.monotonic() - began, 2)
    note(desk, one["name"], "run", command=(command[0] if shell else shlex.join(command))[:2000], code=done.code, seconds=seconds_taken)
    return {"name": one["name"], "code": done.code, "out": out[:MOST_OUT].decode(errors="replace"), "errors": done.errors[:MOST_OUT].decode(errors="replace"), "cut": len(out) > MOST_OUT or len(done.errors) > MOST_OUT, "seconds": seconds_taken}


def awake(one: dict) -> None:
    if one["until"] <= time.time():
        raise Refused(f"the time of {one['name']} is over: it is only there to be saved from by who runs Nobody, and goes at the next clearing up")
    if one["asleep"]:
        raise Refused(f"{one['name']} is asleep: wake it first")


def policy_of(desk: Desk, one: dict, given: Path | None):
    """The policy whose checks the copy was made with, and only if its scripts are still the very same."""
    told = json.loads((desk.jobs / f"{one['copy']}.json").read_text(encoding="utf-8"))
    path = given or (Path(told["policy_file"]) if told.get("policy_file") else None)
    if not path or not path.exists():
        raise Refused("it is not known where the copy's policy is: name it with --policy")
    asked = load(path, told.get("source"), Path(told["bug_file"]) if told.get("bug_file") and not given else None)
    signed = release.signed(desk.jobs / f"{one['copy']}.proof")["policy"]
    for what, script in (("bug", asked.bug), ("health", asked.health)):
        if evidence.file_digest(path.parent / script) != signed[f"{what}_check"]:
            raise Refused(f"{script} is not the script that this copy was checked with")
    return asked, path.parent


def check(client: virtax.Client, machine: str, asked, folder: Path) -> dict:
    """The copy's own two scripts, which say whether the app works and the bug is there."""
    guest, out = Guest(client, machine), {}
    for what, script in (("health", asked.health), ("bug", asked.bug)):
        began = time.monotonic()
        done = guest.run(["bash", "-s"], (folder / script).read_bytes(), seconds=120)
        said = done.text.strip()
        out[what] = said if done.code == 0 and (what == "health" or said in ("present", "absent")) else "failed"
        out[f"{what}_seconds"] = round(time.monotonic() - began, 2)
    return out


def save(desk: Desk, client: virtax.Client, one: dict, label: str) -> dict:
    awake(one)
    if not people.NAME.fullmatch(label) or any(s["label"] == label for s in one["saved"]):
        raise Refused("a label is a plain name that this workspace does not have yet")
    if len(one["saved"]) >= 10:
        raise Refused("a workspace keeps 10 saved states at most: remove it, or clone it")
    point = Cluster(client).capture(one["machine"], f"{one['job']}-save-{label}")
    return records(desk.home).change(one["name"], lambda r: r["saved"].append({"label": label, "point": point.id, "at": int(time.time())}))


def start(client: virtax.Client, point: str, job: str, what: str) -> str:
    """Another sealed machine from a saved state, with its things under the name of JOB."""
    cluster, disks = Cluster(client), []
    network = cluster.network(f"{job}-{what}")
    return cluster.fork(client.point.get(point), network, f"{job}-{what}", disks)


def back(desk: Desk, client: virtax.Client, one: dict, label: str) -> dict:
    """The machine as it was when it was saved, in its place. The saved state stays."""
    point = next((s["point"] for s in one["saved"] if s["label"] == label), None)
    if not point:
        raise Refused(f"{one['name']} has no saved state called {label}")
    fresh = start(client, point, one["job"], f"back{int(time.time())}")
    Cluster(client).remove(one["machine"])
    return records(desk.home).change(one["name"], lambda r: r.update(machine=fresh, asleep=False, online=False))


def clone(desk: Desk, client: virtax.Client, one: dict, name: str, owner: str) -> dict:
    awake(one)
    records(desk.home).path(name)
    if (desk.home / "workspaces" / f"{name}.json").exists():
        raise Refused(f"there is already a workspace called {name}")
    from .resources import limits

    limits(desk.home).room(desk.home, client, owner)
    helper = desk.new_job(client, None, Path(), id=None)
    helper.begin("open")
    point = helper.cluster.capture(one["machine"], f"{helper.id}-from")
    machine = start(client, point.id, helper.id, "open")
    helper.settle([f"{helper.id}-open", f"{helper.id}-from"], "opened")
    made = one | {"name": name, "owner": owner, "job": helper.id, "machine": machine, "shared": [], "saved": [], "online": False, "made_at": int(time.time())}
    records(desk.home).add(made)
    note(desk, name, "clone", of=one["name"])
    return made


def remove(desk: Desk, client: virtax.Client, one: dict) -> list[str]:
    left = recover.remove(Cluster(client), one["job"])
    if not left:
        path = desk.jobs / f"{one['job']}.json"
        path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8")) | {"result": "closed", "keeps": []}, indent=2) + "\n", encoding="utf-8")
        records(desk.home).remove(one["name"])
        gone = desk.home / "workspaces" / "gone"
        gone.mkdir(exist_ok=True)
        note(desk, one["name"], "remove")
        (desk.home / "workspaces" / f"{one['name']}.log").replace(gone / f"{one['name']}-{one['job']}.log")
    return left


def over(desk: Desk, client: virtax.Client) -> list[str]:
    """Removes those whose time is over, and those whose copy was revoked."""
    revoked = set(desk.revoked.read_text(encoding="utf-8").split()) if desk.revoked.exists() else set()
    return [one["name"] for one in records(desk.home).all() if (one["until"] <= time.time() or one["copy"] in revoked) and not remove(desk, client, one)]


def forward(client: virtax.Client, machine: str, port: int, here: int) -> Iterator[int]:
    """A port of this computer that leads to one in the machine, over virtax's own channel: the machine stays sealed."""
    server = socket.create_server(("127.0.0.1", here))
    yield server.getsockname()[1]

    def carry(came: socket.socket) -> None:
        with came, client.inside.tunnel(machine, port=port) as tunnel:

            def out() -> None:
                try:
                    while data := came.recv(1 << 16):
                        tunnel.send(virtax.Chunk(bytes=data))
                    tunnel.end()
                except (OSError, virtax.VirtaxError):
                    pass

            threading.Thread(target=out, daemon=True).start()
            try:
                for piece in tunnel:
                    came.sendall(piece.bytes)
            except (OSError, virtax.VirtaxError):
                pass

    while True:
        threading.Thread(target=carry, args=(server.accept()[0],), daemon=True).start()


def commands(do: argparse._SubParsersAction) -> None:
    then = parser(do, "workspace", "sealed machines of one's own, from a verified copy")
    then.add_parser("list")
    one = then.add_parser("new", help="an own machine from a copy: the whole copy is read again first")
    one.add_argument("name")
    one.add_argument("--from", dest="wanted", required=True, help="a job, a source or a copy's name")
    one.add_argument("--for", dest="owner", help="who it is for; you, unless given")
    one.add_argument("--agent", action="store_true", help="for a coding agent: it can never be given a way out")
    one.add_argument("--hours", type=int, default=24)
    one.add_argument("--cpus", type=int)
    one.add_argument("--memory", type=int, help="MiB")
    for what, words in (
        ("log", "what was done in it"), ("check", "whether the app works in it, and the bug is there"), ("sleep", "put its memory away, so that it uses no processor and no memory"),
        ("wake", None), ("shell", "a shell in it, with a terminal"), ("remove", "remove it with all it saved"),
    ):  # fmt: skip
        one = then.add_parser(what, help=words)
        one.add_argument("name")
        if what == "check":
            one.add_argument("--policy", type=Path)
    for what, more, words in (("save", "label", "keep it as it is now, under a label"), ("back", "label", "as it was when it was saved"), ("clone", "other", "a second one, as this one is now"), ("share", "person", "let somebody else use it"), ("unshare", "person", None)):
        one = then.add_parser(what, help=words)
        one.add_argument("name")
        one.add_argument(more)
    one = then.add_parser("size", help="give it more or fewer processors and memory, up to what its source had")
    one.add_argument("name")
    one.add_argument("--cpus", type=int)
    one.add_argument("--memory", type=int, help="MiB")
    one = then.add_parser("online", help="let it reach the outside, or seal it again")
    one.add_argument("name")
    one.add_argument("state", choices=["on", "off"])
    one = then.add_parser("standin", help="programs of ours in place of outside services that the app calls: they take all and send nothing on")
    one.add_argument("name")
    one.add_argument("services", nargs="+", help="such as smtp.example.com:25=mail or api.pay.example:80=web")
    then.add_parser("traffic", help="what the app sent to the stand-ins, and what it tries to reach in vain").add_argument("name")
    one = then.add_parser("run", help="one command in it")
    one.add_argument("name")
    one.add_argument("--seconds", type=int, default=120)
    one.add_argument("--script", help="a line for its shell, which begins in the folder where the last one ended; - reads it from standard input")
    one.add_argument("words", nargs="*")
    one = then.add_parser("put", help="a file of yours into it")
    one.add_argument("name")
    one.add_argument("path")
    one.add_argument("--file", type=Path, help="standard input, in base64, unless given")
    one = then.add_parser("get", help="a file from it")
    one.add_argument("name")
    one.add_argument("path")
    one = then.add_parser("forward", help="a port on this computer that leads to one in it")
    one.add_argument("name")
    one.add_argument("port", type=int)
    one.add_argument("--here", type=int, default=0)


def run(given: argparse.Namespace, desk: Desk) -> int:
    what = given.then
    if what == "list":
        there = shown(desk.home, people.me(), people.role())
        desk.answer({"workspaces": there}, "\n".join(f"{w['name']:20} {w['owner']:16} {w['cpus']} CPUs {w['memory']:>6} MiB  until {report.when(w['until'])}{'  OVER' if w['over'] else ''}" for w in there) or "no workspaces")
        return 0
    if what == "new":
        owner, role = given.owner or people.me(), people.role()
        if owner != people.me() and role not in (None, "admin", "operator"):
            raise Refused("only an operator makes a workspace for somebody else")
        with desk.virtax() as client:
            one = new(desk, client, given.name, given.wanted, owner=owner, agent=given.agent or role == "agent", hours=given.hours, cpus=given.cpus, memory=given.memory)
        desk.note("new workspace", given.name)
        desk.answer(one, f"{one['name']}: machine {one['machine']}, sealed, until {report.when(one['until'])}")
        return 0
    one = mine(desk, given.name)
    if what not in ("log", "remove", "unshare") and desk.revoked.exists() and one["copy"] in desk.revoked.read_text(encoding="utf-8").split():
        raise Refused(f"{one['copy']}, which {given.name} was made from, was revoked: only its log can still be read")
    if what == "log":
        lines = log(desk.home, given.name)
        desk.answer({"name": given.name, "log": lines}, "\n".join(f"{report.when(e['at'])}  {e['person']:16} {e['did']:8} {e.get('command', '')}" for e in lines))
        return 0
    if what in ("share", "unshare"):
        if one["owner"] != people.me() and people.role() not in (None, "admin", "operator"):
            raise Refused("only its owner shares a workspace")

        def set_(r: dict) -> None:
            r["shared"] = sorted({*r["shared"]} | {given.person}) if what == "share" else [p for p in r["shared"] if p != given.person]

        one = records(desk.home).change(given.name, set_)
        note(desk, given.name, what, with_=given.person)
        desk.answer(one, "shared with: " + (", ".join(one["shared"]) or "nobody"))
        return 0
    if what in ("save", "back", "clone", "remove"):
        # These make and remove machines, so they wait for their turn behind a job.
        with desk.virtax() as client:
            if what == "save":
                one = save(desk, client, one, given.label)
            elif what == "back":
                one = back(desk, client, one, given.label)
            elif what == "clone":
                one = clone(desk, client, one, given.other, people.me() if people.role() else one["owner"])
            else:
                left = remove(desk, client, one)
                desk.note("remove workspace", given.name)
                desk.answer({"removed": given.name, "name": given.name, "left": left, "why": ", ".join(left)}, "removed" if not left else "left: " + ", ".join(left))
                return 1 if left else 0
        note(desk, given.name, what, label=getattr(given, "label", given.__dict__.get("other")))
        desk.answer(one, f"{what}: done")
        return 0
    with virtax.Client() as client:
        if what == "check":
            awake(one)
            said = check(client, one["machine"], *policy_of(desk, one, given.policy))
            note(desk, given.name, "check", **said)
            desk.answer({"name": given.name} | said, f"the app: {said['health']}\nthe bug: {said['bug']}")
            return 0
        if what == "traffic":
            said = traffic(client, one)
            lines = [f"{report.when(s['at'])}  {s['to']}  {s.get('method', '')} {s.get('path', '')}  {s.get('bytes', 0)} bytes" for s in said["sent"]] + [f"trying in vain: {t}" for t in said["trying"]]
            desk.answer(said, "\n".join(lines) or "nothing yet")
            return 0
        if what == "standin":
            one = stand_in(desk, client, one, given.services)
        elif what == "size":
            awake(one)
            got = size(client, one["machine"], given.cpus, given.memory)
            one = records(desk.home).change(given.name, lambda r: r.update(got))
        elif what == "online":
            if given.state == "on" and (one["agent"] or people.role() not in (None, "admin", "operator")):
                raise Refused("an agent's workspace stays sealed" if one["agent"] else "only an operator lets a workspace out")
            awake(one)
            for device in client.machine.get(one["machine"]).shape.devices:
                if isinstance(device, virtax.NetDevice):
                    client.machine.egress(one["machine"], str(device.name), given.state == "on")
            one = records(desk.home).change(given.name, lambda r: r.update(online=given.state == "on"))
            desk.note(f"online {given.state} workspace", given.name)
        elif what in ("sleep", "wake"):
            if what == "sleep":
                awake(one)
            arrived = client.machine.hibernate(one["machine"], wait=True) if what == "sleep" else client.machine.wake(one["machine"], wait=True)
            Cluster.arrived(arrived, what)
            one = records(desk.home).change(given.name, lambda r: r.update(asleep=what == "sleep"))
        elif what == "run":
            if bool(given.script) == bool(given.words):
                raise desk.Wrong("give either --script or a command after --")
            line = sys.stdin.read() if given.script == "-" else given.script
            said = run_in(desk, client, one, [line] if line else given.words, seconds=min(max(given.seconds, 1), 900), shell=bool(line))
            if desk.json:
                desk.answer(said, "")
                return 0
            sys.stdout.write(said["out"])
            sys.stderr.write(said["errors"])
            return said["code"] if said["code"] >= 0 else 1
        elif what == "put":
            awake(one)
            data = given.file.read_bytes() if given.file else base64.b64decode(sys.stdin.read())
            done = Guest(client, one["machine"]).run(["sh", "-c", 'mkdir -p "$(dirname "$0")" && cat >"$0"', whole_path(given.path)], data)
            note(desk, given.name, "put", command=given.path, bytes=len(data), code=done.code)
            if done.code:
                raise Refused(f"{given.path} could not be written")
            desk.answer({"name": given.name, "path": given.path, "bytes": len(data)}, f"{len(data)} bytes in {given.path}")
            return 0
        elif what == "get":
            awake(one)
            done = Guest(client, one["machine"]).run(["cat", "--", whole_path(given.path)])
            note(desk, given.name, "get", command=given.path, bytes=len(done.out), code=done.code)
            if done.code:
                raise Refused(f"{given.path} could not be read")
            if desk.json:
                desk.answer({"name": given.name, "path": given.path, "base64": base64.b64encode(done.out).decode()}, "")
            else:
                sys.stdout.buffer.write(done.out)
            return 0
        elif what == "shell":
            awake(one)
            note(desk, given.name, "shell")
            return subprocess.run([os.environ.get("NOBODY_VX", "vx"), "machine", "exec", one["machine"], "--", "bash"], check=False).returncode
        elif what == "forward":
            awake(one)
            note(desk, given.name, "forward", command=str(given.port))
            for here in forward(client, one["machine"], given.port, given.here):
                print(f"http://127.0.0.1:{here}/ leads to port {given.port} of {given.name}, until you press Ctrl+C", flush=True)
            return 0
    note(desk, given.name, what, **{k: getattr(given, k) for k in ("cpus", "memory", "state") if getattr(given, k, None)})
    desk.answer(one, f"{what}: done")
    return 0


STAND_IN = """set -e
while read -r address host; do grep -q " $host$" /etc/hosts || echo "$address $host" >>/etc/hosts; done
nohup /run/nobody-standin /run/nobody-standin.log /run/nobody-standin.pem "$@" >/run/nobody-standin.said 2>&1 </dev/null &
for i in 1 2 3 4 5 6 7 8 9 10; do grep -q ready /run/nobody-standin.said 2>/dev/null && ready=1 && break; sleep 0.3; done
[ "$ready" ] || { cat /run/nobody-standin.said >&2; exit 1; }
# So that programs here believe the stand-ins' certificates. Debian's own way also makes the links that OpenSSL looks for.
if command -v update-ca-certificates >/dev/null; then
    mkdir -p /usr/local/share/ca-certificates
    cp /run/nobody-standin.pem /usr/local/share/ca-certificates/nobody-standin.crt
    update-ca-certificates >/dev/null 2>&1 && echo whole && exit 0
fi
for list in /etc/ssl/certs/ca-certificates.crt /etc/pki/tls/certs/ca-bundle.crt /etc/ssl/cert.pem; do
    [ -f "$list" ] && cat /run/nobody-standin.pem >>"$list" && echo whole && exit 0
done
echo none"""
TRUSTED = "/run/nobody-standin.pem"
SERVICE = re.compile(r"([a-z0-9]([a-z0-9.-]{0,200}[a-z0-9])?):(\d{1,5})=(mail|web)\Z")
TRYING = "cat /run/nobody-standin.log 2>/dev/null; echo; cat /proc/net/tcp /proc/net/tcp6 2>/dev/null; true"


def stand_in(desk: Desk, client: virtax.Client, one: dict, services: list[str]) -> dict:
    """Programs of ours in the place of the outside services that the app calls: no mail and no payment can get out, and the app
    goes on as if they had. Each service has an address of its own inside the machine, which its name there leads to."""
    awake(one)
    if one.get("stand_ins"):
        raise Refused("it has stand-ins already: " + ", ".join(one["stand_ins"]))
    found = [SERVICE.match(s) for s in services]
    if not services or len(services) > 20 or not all(f and 0 < int(f[3]) < 1 << 16 for f in found):
        raise Refused("a service is NAME:PORT=mail or NAME:PORT=web, such as smtp.example.com:25=mail")
    hosts = {h: f"127.0.1.{n}" for n, h in enumerate(dict.fromkeys(f[1] for f in found if f), 1)}
    guest = Guest(client, one["machine"])
    guest.put("/run/nobody-standin", (desk.programs / "nobody-standin").read_bytes())
    lines = "".join(f"{address} {host}\n" for host, address in hosts.items()).encode()
    said = guest.must("starting the stand-ins", ["sh", "-c", STAND_IN, "sh", *(f"{f[1]}:{f[3]}={hosts[f[1]]}:{f[3]}={f[4]}" for f in found if f)], lines)
    return records(desk.home).change(one["name"], lambda r: r.update(stand_ins=services, stand_ins_trusted=said.split()[-1:] == [b"whole"], stand_ins_certificate=TRUSTED))


def traffic(client: virtax.Client, one: dict) -> dict:
    """What the app sent to the stand-ins, and which addresses outside it is trying to reach at this moment, in vain."""
    awake(one)
    said, _, table = Guest(client, one["machine"]).must("looking at the network", ["sh", "-c", TRYING]).decode(errors="replace").partition("\n\n")
    sent = [json.loads(line) for line in said.splitlines() if line.startswith("{")]
    return {"name": one["name"], "sent": sent[-500:], "count": len(sent), "trying": trying(table)}


def trying(table: str) -> list[str]:
    """Connections that were asked for and not answered (state 02), from the kernel's own tables."""
    out = set()
    for line in table.splitlines():
        parts = line.split()
        if len(parts) > 3 and parts[3] == "02":
            address, port = parts[2].split(":")
            raw = b"".join(bytes.fromhex(address[n : n + 8])[::-1] for n in range(0, len(address), 8))
            out.add(f"{ipaddress.ip_address(raw)} port {int(port, 16)}")
    return sorted(out)


def whole_path(path: str) -> str:
    if not path.startswith("/") or "\0" in path:
        raise Refused("a whole path is needed, such as /app/main.py")
    return path


