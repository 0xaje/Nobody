"""What an organisation needs of its records: a report for a period, one over several controllers, how long evidence is kept, and a
backup of all that the controller knows."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import tarfile
import time
from collections import Counter
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from . import evidence, library, people, policies, report
from .desk import Desk, parser
from .errors import Refused
from .release import signed

FORMAT = "nobody-records/1"
OPEN = ("*.token", "*.lock", "*.new", "proof.key", "invent.key", "sessions.json", "sso.json", "hooks.json")
"""What is left out of a backup unless it is asked for: whoever has these can sign, sign in or send as this controller."""


def about(path: Path, jobs: Path, gone: set[str]) -> dict:
    """One job for the records: names and counts, as its journal and its signed file have them."""
    told = json.loads(path.read_text(encoding="utf-8"))
    out = {k: told.get(k) for k in ("job", "what", "source", "began", "person", "result", "why", "released", "removed", "name", "incident", "capture", "policy")}
    out["revoked"] = told["job"] in gone
    proof = path.with_suffix(".proof")
    if proof.exists():
        try:
            one = signed(proof)
        except (ValueError, OSError):
            return out | {"evidence": "cannot be read"}
        checks = one["checks"]
        memory, disks = checks.get("memory") or {}, checks.get("disks") or []
        keys = checks.get("credentials") or {}
        out |= {
            "evidence": hashlib.sha256(proof.read_bytes()).hexdigest(),
            "approved_by": people.approved_by(proof, jobs),
            "pages": memory.get("pages"),
            "pages_read": memory.get("pages_read"),
            "disk_pages": sum(d.get("pages", 0) for d in disks),
            "disk_pages_read": sum(d.get("pages_read", 0) for d in disks),
            "found_before": (checks.get("memory_before") or {}).get("matches"),
            "found_after": memory.get("matches", 0) + sum(d.get("matches", 0) for d in disks) if memory else None,
            "credentials_changed": keys.get("accepted_by_copy"),
            "not_checked": one.get("not_checked"),
        }
    return out


def gather(desk: Desk, days: int, name: str) -> dict:
    since = time.time() - days * 86400
    gone = set(desk.revoked.read_text(encoding="utf-8").split()) if desk.revoked.exists() else set()
    log = desk.audit.read()
    done = [e for e in log["entries"] if e and e["at"] >= since]
    jobs = [about(p, desk.jobs, gone) for p in desk.jobs.glob("job-*.json")]
    start = datetime.fromtimestamp(since, timezone.utc).isoformat(timespec="seconds")
    jobs = sorted((j for j in jobs if (j["began"] or "") >= start), key=lambda j: j["began"])
    return {
        "format": FORMAT,
        "controller": name,
        "made_at": int(time.time()),
        "days": days,
        "log": {"whole": log["whole"], "broken_at": log["broken_at"], "last": log["last"], "lines": len(log["entries"])},
        "rules": policies.rules(desk.home),
        "people": [{"name": p.name, "role": p.role, "kind": p.kind, "projects": p.projects, "until": p.until} for p in people.People(desk.home / "people.json").all()],
        "jobs": jobs,
        "done": done,
    }


def events(one: dict) -> list[dict]:
    """What a security officer looks at first."""
    out = [{"at": e["at"], "what": f"{e['person']} was refused: {e['did']} {e['to']}".strip()} for e in one["done"] if "refused: the role" in e["came"]]
    out += [{"at": e["at"], "what": f"{e['person']}: {e['did']} {e['to']}"} for e in one["done"] if e["came"] == "done" and any(w in e["did"] for w in ("revoke", "online", "rule", "add person", "remove person", "invite"))]
    if not one["log"]["whole"]:
        out.append({"at": one["made_at"], "what": f"the audit log was changed at line {one['log']['broken_at']}"})
    return sorted(out, key=lambda e: e["at"])


def page(every: list[dict]) -> str:
    def day(at: int) -> str:
        return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%d %H:%M")

    parts = []
    for one in every:
        makes = [j for j in one["jobs"] if j["what"] == "make"]
        came = Counter(j["result"] for j in makes)
        read = [j for j in makes if j.get("pages")]
        facts = [
            ("Copies asked for", len(makes)), *((f"of them {k}", v) for k, v in sorted(came.items())),
            ("Released", sum(bool(j["released"]) for j in makes)), ("Revoked", sum(j["revoked"] for j in makes)),
            ("Approved by another person", sum(bool(j.get("approved_by")) for j in makes)),
            ("Listed values found before cleaning", sum(j.get("found_before") or 0 for j in read)),
            ("Found in what was released", sum(j.get("found_after") or 0 for j in read if j["released"])),
            ("Pages of memory read", f"{sum(j['pages_read'] for j in read):,} of {sum(j['pages'] for j in read):,}"),
            ("Credentials changed in copies", sum(j.get("credentials_changed") or 0 for j in read)),
            ("Lines in the audit log", one["log"]["lines"]), ("The log is whole", "yes" if one["log"]["whole"] else f"NO, changed at line {one['log']['broken_at']}"),
        ]
        rows = [(j["began"][:16].replace("T", " "), j["job"], j["source"] or "", j["person"] or "", j["result"], "released" if j["released"] else "", ", ".join(j.get("approved_by") or []), j.get("incident") or "") for j in makes]
        seen = [(day(e["at"]), e["what"]) for e in events(one)]
        parts.append(
            f'<h1>{escape(one["controller"])}</h1><p class="soft">The {one["days"]} days before {day(one["made_at"])} UTC.</p>{report.table(("", ""), facts)}'
            f'<h2>Copies</h2>{report.table(("Began, UTC", "Job", "Source", "Asked by", "Result", "", "Approved by", "Incident"), rows)}'
            f'<h2>Security events</h2>{report.table(("UTC", "What"), seen) if seen else "<p>None.</p>"}'
            f'<h2>Who may do what</h2>{report.table(("Name", "Role", "Kind", "Projects", "Until"), [(p["name"], p["role"], p["kind"], ", ".join(p["projects"]) if p["projects"] is not None else "all", day(p["until"]) if p["until"] else "") for p in one["people"]])}'
            f'<h2>Rules</h2>{report.table(("Rule", ""), [(policies.RULES[k][1], "on" if v is True else v) for k, v in one["rules"].items() if k in policies.RULES]) if one["rules"] else "<p>The organisation has set none.</p>"}'
        )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Nobody, audit report</title><style>{report.STYLE} h1{{margin-top:36px}} @media print{{main{{max-width:none;padding:0}}h1{{break-before:page}}h1:first-of-type{{break-before:auto}}}}</style></head><body><main>
<p class="mono soft">Nobody · audit report</p>{"".join(parts)}
<h2>What this is</h2><p>It is made from the journals, the signed files and the audit log of the controllers named here. It is no certificate, and no independent body has assessed it. Each signed file can be checked by itself with <code>nobody proof verify</code>.</p>
</main></body></html>
"""


def over(desk: Desk, now: float | None = None) -> list[str]:
    """Removes evidence that is older than the organisation keeps it, when its copy is gone. The audit log stays."""
    days = policies.rules(desk.home).get("keep_days")
    if not days:
        return []
    there, before, out = {c.job for c in library.copies(desk.jobs)}, (time.time() if now is None else now) - days * 86400, []
    for path in desk.jobs.glob("job-*.json"):
        told = json.loads(path.read_text(encoding="utf-8"))
        if path.stat().st_mtime < before and told["job"] not in there and told.get("cleared"):
            for end in ("proof", "map", "log", "json"):
                path.with_suffix(f".{end}").unlink(missing_ok=True)
            out.append(told["job"])
            desk.note("remove evidence", told["job"], f"older than {days} days")
    return out


def backup(desk: Desk, out: Path, secrets_too: bool) -> int:
    """All that the controller knows, in one file that only its owner reads. Copies and captures are in virtax, not here."""
    count = 0
    with os.fdopen(os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file, tarfile.open(fileobj=file, mode="w:gz") as tar:
        for root, name in ((desk.home, "home"), (desk.jobs, "jobs")):
            for path in sorted(root.rglob("*")):
                if not path.is_file() or path.is_symlink() or path == out or (name == "home" and path.is_relative_to(desk.jobs)):
                    continue
                if not secrets_too and any(path.match(p) for p in OPEN):
                    continue
                tar.add(path, f"{name}/{path.relative_to(root).as_posix()}")
                count += 1
        note = json.dumps({"format": "nobody-backup/1", "at": int(time.time()), "secrets": secrets_too, "files": count}).encode()
        about = tarfile.TarInfo("about.json")
        about.size = len(note)
        tar.addfile(about, io.BytesIO(note))
    return count


def restore(desk: Desk, file: Path) -> int:
    """Into an empty place only. What was running when the backup was made is over, as `nobody recover` then finds."""
    if any(desk.jobs.glob("job-*")) or (desk.home / "audit.log").exists():
        raise Refused(f"{desk.home} holds records already: a backup is restored into an empty place")
    count = 0
    with tarfile.open(file, "r:gz") as tar:
        names = tar.getnames()
        if "about.json" not in names:
            raise Refused("that is no backup of Nobody")
        for one in tar.getmembers():
            first, _, rest = one.name.partition("/")
            if one.name == "about.json":
                continue
            to = {"home": desk.home, "jobs": desk.jobs}.get(first)
            if not one.isreg() or to is None or not rest or ".." in Path(rest).parts or Path(rest).is_absolute():
                raise Refused(f"the backup holds something that does not belong there: {one.name}")
            path = to / rest
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            data = tar.extractfile(one)
            assert data
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
                out.write(data.read())
            count += 1
    return count


def whole(desk: Desk) -> dict:
    """After a restore, or at any time: whether the log is whole, and every signed file genuine."""
    wrong = [p.stem for p in sorted(desk.jobs.glob("job-*.proof")) if not evidence.verify(desk.judge, p, desk.trust, desk.revoked)["genuine"]]
    log = desk.audit.read()
    return {"log_whole": log["whole"], "files": len(list(desk.jobs.glob("job-*.proof"))), "not_genuine": wrong}


def commands(do: argparse._SubParsersAction) -> None:
    then = parser(do, "records", "reports over what was done, and a backup of it")
    one = then.add_parser("report", help="a page for a period: copies, approvals, security events, who may do what")
    one.add_argument("--days", type=int, default=30)
    one.add_argument("--name", default="Nobody", help="of this controller")
    one.add_argument("--out", type=Path, required=True, help="NAME.html, or NAME.json to be combined with others")
    one = then.add_parser("combine", help="one page over the reports of several controllers")
    one.add_argument("files", type=Path, nargs="+")
    one.add_argument("--out", type=Path, required=True)
    one = then.add_parser("backup", help="all that this controller knows, in one file")
    one.add_argument("--out", type=Path, required=True)
    one.add_argument("--with-secrets", action="store_true", help="also the signing key and the tokens: keep such a file as you keep those")
    then.add_parser("restore", help="into an empty place").add_argument("file", type=Path)
    then.add_parser("check", help="whether the log is whole and every signed file genuine")


def run(given: argparse.Namespace, desk: Desk) -> int:
    what = given.then
    if what in ("report", "combine"):
        if what == "report":
            every = [gather(desk, given.days, given.name)]
        else:
            every = [json.loads(f.read_text(encoding="utf-8")) for f in given.files]
            if any(one.get("format") != FORMAT for one in every):
                raise Refused("these are made with `nobody records report --out NAME.json`")
        text = json.dumps(every[0], indent=2) if given.out.suffix == ".json" and len(every) == 1 else page(every)
        given.out.write_text(text, encoding="utf-8")
        desk.answer({"wrote": str(given.out), "jobs": sum(len(o["jobs"]) for o in every)}, str(given.out))
        return 0
    if what == "backup":
        count = backup(desk, given.out, given.with_secrets)
        desk.note("backup", given.out.name)
        desk.answer({"wrote": str(given.out), "files": count}, f"{count} files in {given.out}")
        return 0
    if what == "restore":
        count = restore(desk, given.file)
        desk.answer({"files": count}, f"{count} files. Now run `nobody records check`")
        return 0
    said = whole(desk)
    good = said["log_whole"] and not said["not_genuine"]
    desk.answer(said, "the log is whole, and every signed file genuine" if good else f"log whole: {said['log_whole']}, not genuine: {', '.join(said['not_genuine']) or 'none'}")
    return 0 if good else 1
