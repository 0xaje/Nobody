"""Compares two signed files of the same source: whether a later copy was checked less well than an earlier one, and what is
new in the source that nobody may have looked at yet. All of it is read from the signed files alone."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import evidence
from .release import signed

WORSE, LOOK, TOLD = "worse", "look", "told"
"""Checked less well than before; new, so a person should look; only said."""


def differences(old: dict, new: dict) -> list[dict]:
    out: list[dict] = []

    def say(how: str, text: str) -> None:
        out.append({"how": how, "text": text})

    def fewer(what: str, before: object, after: object, how: str = WORSE) -> None:
        if isinstance(before, int) and isinstance(after, int) and after < before:
            say(how, f"{what}: {after:,}, before {before:,}")
        elif before is not None and after is None:
            say(how, f"{what}: not known, before {before}")

    was, now = old["checks"], new["checks"]
    if old["result"] == "verified" != new["result"]:
        say(WORSE, f"the later job is {new['result']}, the earlier one was verified")
    gone = set(old["policy"].get("fields", [])) - set(new["policy"].get("fields", []))
    if gone:
        say(WORSE, "no longer in the policy: " + ", ".join(sorted(gone)))
    fewer("credentials tried", old["policy"].get("credentials"), new["policy"].get("credentials"))
    for rule, words in (("separate", "a copy apart from the source"), ("approval", "another person's approval"), ("regression", "no step back")):
        if old["policy"].get(rule) and not new["policy"].get(rule):
            say(WORSE, f"the policy no longer asks for {words}")
    if (was.get("detection") or {}).get("detected") is not None and (now.get("detection") or {}).get("detected") is None:
        say(WORSE, "the database is no longer searched for columns that look personal")

    for place, before, after in scans(was, now):
        if before and not after:
            say(WORSE, f"{place} was not checked")
            continue
        if not before or not after:
            continue
        if after["pages_read"] < after["pages"]:
            say(WORSE, f"{place}: {after['pages'] - after['pages_read']:,} pages could not be read")
        if more := set(after.get("not_checked", [])) - set(before.get("not_checked", [])):
            say(WORSE, f"{place}: no longer looked into: " + ", ".join(sorted(more)))
        fewer(f"{place}: values looked for", before.get("values"), after.get("values"), TOLD)
        if after.get("values_too_short", 0) > before.get("values_too_short", 0):
            say(LOOK, f"{place}: {after['values_too_short']:,} values are too short to be looked for, before {before.get('values_too_short', 0):,}")
    fewer("disks", len(was.get("disks") or []), len(now.get("disks") or []), TOLD)
    fewer("indexes checked", (was.get("app") or {}).get("indexes_checked"), (now.get("app") or {}).get("indexes_checked"), LOOK)
    fewer("ways out that were tried", (was.get("network") or {}).get("tried"), (now.get("network") or {}).get("tried"))

    earlier, later = was.get("shape") or {}, now.get("shape") or {}
    for kind, words in (("columns", "new columns in the database"), ("programs", "new programs in the machine"), ("disks", "new disks")):
        if kind in earlier and kind in later and (more := set(later[kind]) - set(earlier[kind])):
            say(LOOK, f"{words}: " + ", ".join(sorted(more)))
    for path, digest in (later.get("versions") or {}).items():
        if (earlier.get("versions") or {}).get(path) not in (None, digest):
            say(TOLD, f"{path} is another version in the source")
    counted_before, counted_now = was.get("values") or {}, now.get("values") or {}
    for what, count in counted_before.items():
        if count and counted_now.get(what) == 0:
            say(LOOK, f"{what} has no values any more, before {count:,}")
    found_before, found_now = ((c.get("detection") or {}).get("detected") or {} for c in (was, now))
    if more := set(found_now) - set(found_before):
        say(LOOK, "columns that now look personal: " + ", ".join(sorted(more)))
    forms_before, forms_now = (set(((c.get("memory_before") or {}).get("matches_by_form") or {})) for c in (was, now))
    if more := forms_now - forms_before:
        say(TOLD, "listed values now also lie in memory as " + ", ".join(sorted(more)))
    for program, digest in new["software"]["programs"].items():
        if old["software"]["programs"].get(program) not in (None, digest):
            say(TOLD, f"{program} is another version")
    if old["policy"].get("bug_check") != new["policy"].get("bug_check"):
        say(TOLD, "another bug is kept, or its check was changed")
    return out


def scans(was: dict, now: dict) -> list[tuple[str, dict | None, dict | None]]:
    out = [("memory", was.get("memory"), now.get("memory"))]
    before, after = was.get("disks") or [], now.get("disks") or []
    return out + [(f"disk {n + 1}", before[n], after[n]) for n in range(min(len(before), len(after)))]


def worse(found: list[dict]) -> list[str]:
    return [one["text"] for one in found if one["how"] == WORSE]


def called(path: Path) -> str | None:
    """Older signed files name the machine by its number only; the journal beside it has the name."""
    beside = path.with_suffix(".json")
    return json.loads(beside.read_text(encoding="utf-8")).get("source") if beside.exists() else None


def history(jobs: Path, source: str | None = None) -> list[dict]:
    """A line for every job that has a signed file, oldest first."""
    out = []
    for path in jobs.glob("job-*.proof"):
        one = signed(path)
        name = one.get("source_name") or called(path) or one["source"]["machine"]
        if source in (None, name, one["source"]["machine"]):
            memory = one["checks"].get("memory") or {}
            row = {"job": one["job"], "source": name, "machine": one["source"]["machine"], "made_at": one["made_at"], "result": one["result"], "bug": one["policy"].get("bug_check")}
            row |= {"fields": len(one["policy"].get("fields", [])), "values": memory.get("values"), "before": (one["checks"].get("memory_before") or {}).get("matches"), "after": memory.get("matches")}
            out.append(row | {"seconds": round(sum(s.get("seconds", 0) for s in one["stages"]), 1)})
    return sorted(out, key=lambda r: (r["made_at"], r["job"]))


def earlier(jobs: Path, machine: str, bug: str, than: str | None = None) -> Path | None:
    """The signed file of the last verified job of the same machine and bug that came before job THAN."""
    rows = [r for r in history(jobs, machine) if r["bug"] == bug]
    if than:
        at = next((n for n, r in enumerate(rows) if r["job"] == than), len(rows))
        rows = rows[:at]
    good = [r for r in rows if r["result"] == "verified"]
    return jobs / f"{good[-1]['job']}.proof" if good else None


def words(found: list[dict]) -> str:
    said = {WORSE: "WORSE", LOOK: "look at", TOLD: "different"}
    return "\n".join(f"{said[one['how']]:9}  {one['text']}" for one in sorted(found, key=lambda o: [WORSE, LOOK, TOLD].index(o["how"]))) or "nothing is worse or new"


def commands(do: argparse._SubParsersAction) -> None:
    two = do.add_parser("compare", help="whether a later job was checked less well than an earlier one, and what is new")
    two.add_argument("old", help="a job, or a signed file")
    two.add_argument("new")
    last = do.add_parser("regress", help="compare the last job of every source with the verified one before it; fails when one is worse")
    last.add_argument("source", nargs="?")
    past = do.add_parser("history", help="what every job found, oldest first")
    past.add_argument("source", nargs="?")


def genuine(desk, name: str) -> dict:
    path = desk.jobs / f"{name}.proof" if not Path(name).is_file() else Path(name)
    if not path.exists():
        raise desk.Wrong(f"there is no signed file of {name}")
    said = evidence.verify(desk.judge, path, desk.trust, desk.revoked)
    if not said["genuine"]:
        raise desk.Wrong(f"the signed file of {name} is not genuine: " + "; ".join(said["why"]))
    return signed(path)


def run(given: argparse.Namespace, desk) -> int:
    if given.do == "history":
        rows = history(desk.jobs, given.source)
        desk.answer({"history": rows}, "\n".join(f"{r['job']}  {r['source']:16} {r['result']:12} {r['before'] or 0:>8,} found before, {r['after'] if r['after'] is not None else '?'} after, {r['seconds']:.0f} s" for r in rows) or "no jobs yet")
        return 0
    if given.do == "compare":
        found = differences(genuine(desk, given.old), genuine(desk, given.new))
        desk.answer({"old": given.old, "new": given.new, "found": found, "worse": bool(worse(found))}, words(found))
        return 1 if worse(found) else 0
    out, lines = [], []
    rows = history(desk.jobs, given.source)
    for key in dict.fromkeys((r["machine"], r["bug"]) for r in rows):
        new = [r for r in rows if (r["machine"], r["bug"]) == key][-1]
        old = earlier(desk.jobs, *key, than=new["job"])
        if old:
            found = differences(genuine(desk, old.stem), genuine(desk, new["job"]))
            out.append({"source": new["source"], "old": old.stem, "new": new["job"], "found": found, "worse": bool(worse(found))})
            lines += [f"{new['source']}: {new['job']} after {old.stem}", words(found)]
    desk.answer({"compared": out}, "\n".join(lines) or "no source has two jobs to compare")
    return 1 if any(one["worse"] for one in out) else 0
