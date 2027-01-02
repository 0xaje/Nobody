"""Policies as a whole: templates, one against another, what each was when it was used, and the rules that the organisation has
for all of them. A policy that breaks a rule makes no copy."""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
from datetime import timedelta
from pathlib import Path

from . import policy
from .desk import Desk, parser
from .errors import Refused

RULES: dict[str, tuple[type, str]] = {
    "approval": (bool, "another person approves each copy"),
    "no_step_back": (bool, "a copy that was checked less well than the last one is refused"),
    "same_state": (bool, "a copy that lost rows, files, programs or ports is refused"),
    "secrets_listed": (bool, "a source with a secret that the policy does not name is refused"),
    "separate": (bool, "a copy stands on no layer of its source"),
    "detect_all": (bool, "every kind of personal data is looked for"),
    "most_hours": (int, "a copy lives no longer than so many hours"),
    "keep_days": (int, "signed files and journals are removed after so many days, once their copy is gone"),
}
TEMPLATES = {
    "postgres": "  kind: postgres\n  name: app\n  user: app\n",
    "mysql": "  kind: mysql\n  name: app\n  user: app\n  secret: /run/secrets/database   # the file in the machine with the user's password\n",
    "sqlite": "  kind: sqlite\n  file: /data/app.db\n  port: 8080                       # where the app listens\n",
}
PROGRAM = {"postgres": "/usr/local/bin/postgres", "mysql": "/usr/sbin/mysqld", "sqlite": "/usr/local/bin/app"}


def template(kind: str, source: str) -> str:
    return f"""version: 1
source: {source}
database:
{TEMPLATES[kind]}fields:                            # every column that holds something of a customer
  - users.email
  - users.name
detect: [email, phone, card, name, iban, ssn, address, birth] # a column that looks like one and is not listed stops the job
credentials: []                    # secrets that the copy gets new ones for; see the README
checks:
  health: checks/health.sh         # exits 0 when the app works
  bug: checks/bug.sh               # prints present or absent
keep:                              # programs that must still be the same processes after cleaning
  - {PROGRAM[kind]}
require:
  separate_from_source: true
expires_after: 24h
"""


def rules(home: Path) -> dict:
    path = home / "organisation.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def rule(home: Path, name: str, value: str) -> dict:
    if name not in RULES:
        raise Refused("the rules are " + ", ".join(RULES))
    kind, every = RULES[name][0], rules(home)
    if value == "off":
        every.pop(name, None)
    elif kind is bool and value == "on":
        every[name] = True
    elif kind is int and value.isdigit() and int(value) > 0:
        every[name] = int(value)
    else:
        raise Refused(f"{name} is off or " + ("on" if kind is bool else "a number, 1 or more"))
    home.mkdir(parents=True, exist_ok=True)
    new = home / "organisation.new"
    new.write_text(json.dumps(every, indent=2), encoding="utf-8")
    new.replace(home / "organisation.json")
    return every


def broken(one: policy.Policy, asked: dict) -> list[str]:
    """What in the policy is less strict than the organisation's rules."""
    has = {"approval": one.approval, "no_step_back": one.regression, "same_state": one.same_state, "separate": one.separate, "secrets_listed": one.secrets_listed, "detect_all": set(policy.DETECTS) <= set(one.detect)}
    out = [RULES[name][1] for name, met in has.items() if asked.get(name) and not met]
    if "most_hours" in asked and one.expires_after > timedelta(hours=asked["most_hours"]):
        out.append(f"a copy lives no longer than {asked['most_hours']} hours")
    return out


def obey(home: Path, one: policy.Policy) -> None:
    if wrong := broken(one, rules(home)):
        raise Refused("the policy breaks the organisation's rules: " + "; ".join(wrong))


def keep(home: Path, path: Path, one: policy.Policy) -> None:
    """The text of a policy as it was used, under its digest, so that a proof can be traced to it years later."""
    folder = home / "policies"
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{one.digest}.yaml"
    if not file.exists():
        file.write_text("".join(f"# {p.name}\n{p.read_text(encoding='utf-8')}\n" for p in policy.chain(path)), encoding="utf-8")


def plain(one: policy.Policy) -> dict:
    out = {}
    for name, value in dataclasses.asdict(one).items():
        if name == "fields":
            value = [str(f) for f in one.fields]
        elif name in ("credentials", "patterns"):
            value = [c["name"] for c in value]
        elif name == "expires_after":
            value = f"{value.total_seconds() / 3600:g} h"
        out[name] = value
    return out


def differences(old: policy.Policy, new: policy.Policy) -> list[dict]:
    a, b, out = plain(old), plain(new), []
    for name in a:
        if name == "digest" or a[name] == b[name]:
            continue
        if isinstance(a[name], (list, tuple)) and isinstance(b[name], (list, tuple)):
            out.append({"what": name, "gone": [str(x) for x in a[name] if x not in b[name]], "new": [str(x) for x in b[name] if x not in a[name]]})
        else:
            out.append({"what": name, "was": a[name], "is": b[name]})
    return out


def looked(path: Path, home: Path) -> dict:
    """Whether a policy can be used, and if not, why."""
    try:
        one = policy.load(path)
        missing = [s for s in [one.health, one.bug, one.together, *one.also, *one.same, *(c.login for c in one.credentials)] if s and not (path.parent / s).exists()]
        wrong = [f"there is no script {s}" for s in missing] + broken(one, rules(home))
        return {"name": path.stem, "source": one.source, "digest": one.digest, "from": [p.name for p in policy.chain(path)[1:]], "wrong": wrong, "policy": plain(one)}
    except (policy.BadPolicy, OSError) as why:
        return {"name": path.stem, "wrong": [str(why) if isinstance(why, policy.BadPolicy) else f"{path.name} cannot be read"]}


def write(folder: Path, name: str, text: str, home: Path) -> dict:
    """A policy that came through the API. It can name only scripts that are in the folder already, so that it brings no program of
    its own, and its text is taken only when it is right."""
    from .people import NAME

    if not NAME.fullmatch(name):
        raise Refused("that is no name for a policy")
    path = folder / f"{name}.yaml"
    trial = folder / f".{name}.{os.getpid()}.trial"
    trial.write_text(text, encoding="utf-8", newline="\n")
    try:
        said = looked(trial, home)
        if said["wrong"]:
            raise Refused("; ".join(said["wrong"]))
        one = policy.load(trial)
        for script in filter(None, [one.health, one.bug, one.together, *one.also, *one.same, *(c.login for c in one.credentials)]):
            if not (folder / script).resolve().is_relative_to(folder.resolve()):
                raise Refused(f"{script} is outside the folder of the policies")
        trial.replace(path)
    finally:
        trial.unlink(missing_ok=True)
    return looked(path, home)


def comply(home: Path, jobs: Path) -> list[dict]:
    """Every policy that is in use: of an environment, a schedule, or a copy that is there."""
    from . import environments, library, schedules

    used: dict[str, list[str]] = {}
    for one in environments.records(home).all():
        if one["policy"]:
            used.setdefault(one["policy"], []).append(f"environment {one['name']}")
    for one in schedules.records(home).all():
        if one["policy"]:
            used.setdefault(one["policy"], []).append(f"schedule {one['name']}")
    for copy in library.copies(jobs):
        told = json.loads((jobs / f"{copy.job}.json").read_text(encoding="utf-8"))
        if told.get("policy_file"):
            used.setdefault(told["policy_file"], []).append(f"copy {copy.job}")
    return [looked(Path(path), home) | {"file": path, "used_by": by} for path, by in sorted(used.items())]


def commands(do: argparse._SubParsersAction) -> None:
    then = parser(do, "policy", "check, compare and write policies, and the organisation's rules for them")
    one = then.add_parser("new", help="write one to begin with")
    one.add_argument("kind", choices=list(TEMPLATES))
    one.add_argument("source")
    one.add_argument("--out", type=Path, required=True)
    then.add_parser("check", help="whether it can be used").add_argument("file", type=Path)
    one = then.add_parser("compare", help="what is new and what is gone in the second")
    one.add_argument("old", type=Path)
    one.add_argument("new", type=Path)
    one = then.add_parser("write", help="from standard input, into a folder of policies, when it is right")
    one.add_argument("name")
    one.add_argument("--folder", type=Path, required=True)
    then.add_parser("rules", help="; ".join(f"{k}: {v[1]}" for k, v in RULES.items()))
    one = then.add_parser("rule", help="set one: on, off or a number")
    one.add_argument("name", choices=list(RULES))
    one.add_argument("value")
    then.add_parser("comply", help="every policy in use against the rules")


def run(given: argparse.Namespace, desk: Desk) -> int:
    import sys

    what = given.then
    if what == "new":
        if given.out.exists():
            raise Refused(f"{given.out} is there already")
        given.out.write_text(template(given.kind, given.source), encoding="utf-8")
        desk.answer({"wrote": str(given.out)}, f"{given.out}: now list your fields and write the two checks")
        return 0
    if what == "check":
        said = looked(given.file, desk.home)
        desk.answer(said, "\n".join(said["wrong"]) or f"right, for {said['source']}: {len(said['policy']['fields'])} fields")
        return 1 if said["wrong"] else 0
    if what == "compare":
        try:
            found = differences(policy.load(given.old), policy.load(given.new))
        except (policy.BadPolicy, OSError) as why:
            raise Refused(str(why)) from None
        words = [f"{d['what']}: " + (f"{d['was']} is now {d['is']}" if "was" in d else ", ".join([f"- {x}" for x in d["gone"]] + [f"+ {x}" for x in d["new"]])) for d in found]
        desk.answer({"differences": found}, "\n".join(words) or "the same rules")
        return 0
    if what == "write":
        said = write(given.folder, given.name, sys.stdin.read(), desk.home)
        desk.note("write policy", given.name)
        desk.answer(said, f"wrote {given.name}")
        return 0
    if what == "comply":
        every = comply(desk.home, desk.jobs)
        bad = [e for e in every if e["wrong"]]
        desk.answer({"policies": every, "why": "; ".join(f"{e['name']}: {', '.join(e['wrong'])}" for e in bad) or None}, "\n".join(f"{e['file']}: {'; '.join(e['wrong']) or 'right'}" for e in every) or "no policy is in use")
        return 1 if bad else 0
    now = rule(desk.home, given.name, given.value) if what == "rule" else rules(desk.home)
    if what == "rule":
        desk.note("set rule", given.name, given.value)
    desk.answer({"rules": now, "known": {k: {"kind": v[0].__name__, "means": v[1]} for k, v in RULES.items()}}, "\n".join(f"{k}: {v}" for k, v in now.items()) or "no rules")
    return 0
