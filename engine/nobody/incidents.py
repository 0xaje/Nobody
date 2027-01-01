"""Something went wrong in production. An incident holds its story: what was kept, the clean copies made from it, who looks into
it, and which fixes were tried. Who works on it gets a clean copy, and never the capture or a file that looks personal."""

from __future__ import annotations

import argparse
import base64
import io
import json
import re
import sys
import time
import zipfile
from collections import Counter
from pathlib import Path

from . import evidence, fixes, people, release, report, workspaces
from .desk import Desk, parser
from .detect import luhn
from .errors import Refused
from .forms import FORMS
from .store import Records

STATES = ("open", "fixed", "archived")
FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
CLEARED = (None, "admin", "operator", "security")
"""Roles that may read a file that looks personal."""


def records(home: Path) -> Records:
    return Records(home / "incidents", "incident")


def personal(data: bytes) -> dict[str, int]:
    """How often something in it looks like an email, a phone or a card. Never what."""
    text = data.decode("utf-8", errors="replace")
    found = Counter({kind: sum(1 for _ in form.finditer(text)) for kind, form in FORMS.items() if kind != "card"})
    found["card"] = sum(luhn(m[2]) for m in FORMS["card"].finditer(text))
    return {k: n for k, n in found.items() if n}


def folder(home: Path, name: str) -> Path:
    return home / "incidents" / "files" / name


def attach(desk: Desk, name: str, file: str, data: bytes) -> dict:
    if not FILE.match(file) or len(data) > 32 << 20:
        raise Refused("a file has a plain name and at most 32 MiB")
    records(desk.home).get(name)
    (at := folder(desk.home, name)).mkdir(parents=True, exist_ok=True, mode=0o700)
    (at / file).write_bytes(data)
    (at / file).chmod(0o600)
    one = {"file": file, "bytes": len(data), "looks_personal": personal(data), "by": people.me(), "at": int(time.time())}

    def how(r: dict) -> None:
        r["files"] = [f for f in r["files"] if f["file"] != file] + [one]

    records(desk.home).change(name, how)
    return one


def read(desk: Desk, name: str, file: str) -> bytes:
    one = next((f for f in records(desk.home).get(name)["files"] if f["file"] == file), None)
    if not one:
        raise Refused(f"{name} has no file called {file}")
    if one["looks_personal"] and people.role() not in CLEARED:
        raise Refused(f"{file} looks personal ({', '.join(one['looks_personal'])}), so only an operator or a security administrator reads it")
    return (folder(desk.home, name) / file).read_bytes()


def story(home: Path, one: dict) -> dict:
    """The incident with what became of everything it names."""
    fixed = [{k: v for k, v in f.items() if k != "script"} for f in fixes.records(home).all() if f["name"] in one["fixes"]]
    return one | {"fixes": fixed, "workspaces": [w["name"] for w in workspaces.records(home).all() if w.get("incident") == one["name"]]}


def export(desk: Desk, name: str) -> tuple[bytes, list[str]]:
    """Everything that may leave: signed files, pages, scripts, and files in which nothing looks personal."""
    one, left, out = records(desk.home).get(name), [], io.BytesIO()
    told = story(desk.home, one)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as pack:
        for job in one["copies"]:
            file = desk.jobs / f"{job}.proof"
            if file.exists():
                pack.writestr(f"{job}.proof", file.read_bytes())
                said = evidence.verify(desk.judge, file, desk.trust, desk.revoked)
                if said["genuine"]:
                    pack.writestr(f"{job}.html", report.page(release.signed(file), said))
        for fix in one["fixes"]:
            pack.writestr(f"fixes/{fix}.sh", fixes.records(desk.home).get(fix)["script"])
        for file in one["files"]:
            if file["looks_personal"]:
                left.append(file["file"])
            else:
                pack.writestr(f"files/{file['file']}", (folder(desk.home, name) / file["file"]).read_bytes())
        # People write into these too, so each line is looked at like a file.
        text = json.dumps(told | {"left_out": left}, indent=2)
        if found := personal(text.encode()):
            raise Refused(f"the incident's own words look personal ({', '.join(found)}): change its title, notes or fixes first")
        pack.writestr("incident.json", text)
    return out.getvalue(), left


def taken(given: argparse.Namespace) -> bytes:
    data = given.path.read_bytes() if given.path else sys.stdin.buffer.read()
    return base64.b64decode(data) if given.base64 else data


def commands(do: argparse._SubParsersAction) -> None:
    then = parser(do, "incident", "what went wrong, and all that was done about it")
    then.add_parser("list")
    one = then.add_parser("new", help="give it a source to keep that machine as it is now")
    one.add_argument("name")
    one.add_argument("--title", required=True)
    one.add_argument("--source", help="the machine it happens on")
    one.add_argument("--capture", action="store_true", help="also keep the source as it is now")
    one.add_argument("--policy", type=Path, help="the policy to make clean copies with")
    one.add_argument("--issue", help="the address of an issue elsewhere")
    for what, more, words in (("note", "text", "add to its story"), ("assign", "person", None), ("copy", "job", "a clean copy that shows it"), ("state", "state", ", ".join(STATES))):
        one = then.add_parser(what, help=words)
        one.add_argument("name")
        one.add_argument(more, **({"choices": STATES} if what == "state" else {}))
    for what in ("show", "compare"):
        then.add_parser(what, help="every fix of it, tried side by side" if what == "compare" else None).add_argument("name")
    one = then.add_parser("attach", help="a log or a trace: what looks personal in it is counted")
    one.add_argument("name")
    one.add_argument("file", help="its name")
    one.add_argument("--from", dest="path", type=Path, help="standard input unless given")
    one.add_argument("--base64", action="store_true", help="what comes in is in base64")
    one = then.add_parser("read", help="a file of it")
    one.add_argument("name")
    one.add_argument("file")
    one = then.add_parser("export", help="a zip without anything that looks personal")
    one.add_argument("name")
    one.add_argument("--out", type=Path, required=True)


def run(given: argparse.Namespace, desk: Desk) -> int:
    what, kept = given.then, records(desk.home)
    if what == "list":
        there = kept.all()
        desk.answer({"incidents": there}, "\n".join(f"{i['name']:20} {i['state']:9} {i['assigned'] or 'nobody':16} {i['title']}" for i in there) or "no incidents")
        return 0
    if what == "new":
        if given.capture and not given.source:
            raise desk.Wrong("--capture needs a --source")
        if given.issue and not re.match(r"https://[^\s\"'<>]+\Z", given.issue):
            raise Refused("an issue is an https:// address")
        one = {"name": given.name, "title": given.title, "state": "open", "source": given.source, "policy": str(given.policy.resolve()) if given.policy else None, "issue": given.issue}
        one = kept.add(one | {"by": people.me(), "at": int(time.time()), "assigned": None, "captures": [], "copies": [], "fixes": [], "notes": [], "files": []})
        if given.capture:
            from . import captures

            with desk.virtax() as client:
                captures.take(desk, client, given.name, given.source, 72, given.name)
            one = kept.change(given.name, lambda r: r["captures"].append(given.name))
        desk.note("new incident", given.name)
        desk.answer(one, f"opened: {given.name}" + (", and its machine is kept as it is now" if given.capture else ""))
        return 0
    if what == "note":
        one = kept.change(given.name, lambda r: r["notes"].append({"by": people.me(), "at": int(time.time()), "text": (sys.stdin.read() if given.text == "-" else given.text)[:10_000]}))
    elif what == "assign":
        one = kept.change(given.name, lambda r: r.update(assigned=given.person))
    elif what == "copy":
        if not (desk.jobs / f"{given.job}.proof").exists():
            raise Refused(f"there is no copy called {given.job}")
        one = kept.change(given.name, lambda r: r.update(copies=[*dict.fromkeys([*r["copies"], given.job])]))
    elif what == "state":
        if given.state == "fixed" and not any(f["state"] == "accepted" for f in story(desk.home, kept.get(given.name))["fixes"]):
            raise Refused("an incident is fixed when one of its fixes was tried, works and was accepted")
        one = kept.change(given.name, lambda r: r.update(state=given.state))
    elif what == "show":
        one = story(desk.home, kept.get(given.name))
        lines = [f"{one['title']}: {one['state']}, {one['assigned'] or 'nobody'} looks into it"]
        lines += [f"  {n['by']}, {report.when(n['at'])}: {n['text']}" for n in one["notes"]]
        lines += [f"  fix {f['name']}: {f['state']}" for f in one["fixes"]] + [f"  copy {j}" for j in one["copies"]]
        desk.answer(one, "\n".join(lines))
        return 0
    elif what == "compare":
        one = kept.get(given.name)
        if not one["fixes"]:
            raise Refused("nobody has proposed a fix for it yet")
        with desk.virtax() as client:
            told = fixes.try_all(desk, client, one["fixes"], Path(one["policy"]) if one["policy"] else None, one["copies"][-1] if one["copies"] else None)
        desk.answer(told, fixes.words(told))
        return 0
    elif what == "attach":
        one = attach(desk, given.name, given.file, taken(given))
        desk.answer(one, f"{one['bytes']} bytes" + (f", and it looks personal: {one['looks_personal']}" if one["looks_personal"] else ""))
        return 0
    elif what == "read":
        data = read(desk, given.name, given.file)
        if desk.json:
            desk.answer({"name": given.name, "file": given.file, "base64": base64.b64encode(data).decode()}, "")
        else:
            sys.stdout.buffer.write(data)
        return 0
    else:
        data, left = export(desk, given.name)
        given.out.write_bytes(data)
        desk.note("export incident", given.name)
        desk.answer({"name": given.name, "page": str(given.out), "left_out": left}, str(given.out) + (f"\nleft out, as they look personal: {', '.join(left)}" if left else ""))
        return 0
    desk.answer(one, f"{what}: {given.name}")
    return 0
