"""Policies that extend one another, the organisation's rules, environments, schedules and the queue, without virtax."""

import argparse
import json
import random
import secrets
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from nobody import desk, detect, environments, hooks, invent, inventory, people, policies, policy, schedules
from nobody.errors import Refused

DASHES = "-" * 5
SHOP = Path("examples/shop/privacy.yaml").resolve()


@pytest.fixture
def here(tmp_path, monkeypatch):
    for name in ("NOBODY_PERSON", "NOBODY_ROLE"):
        monkeypatch.delenv(name, raising=False)
    (jobs := tmp_path / "jobs").mkdir()
    return desk.Desk(tmp_path, jobs, tmp_path, tmp_path / "k", tmp_path / "k.pub", True, lambda *a, **b: None)


def ask(here, module, line):
    asked = argparse.ArgumentParser()
    module.commands(asked.add_subparsers(dest="do"))
    return module.run(asked.parse_args(line), here)


@pytest.fixture
def folder(tmp_path):
    made = tmp_path / "rules"
    (made / "checks").mkdir(parents=True)
    for script in SHOP.parent.joinpath("checks").glob("*.sh"):
        (made / "checks" / script.name).write_bytes(script.read_bytes())
    (made / "base.yaml").write_text(SHOP.read_text(encoding="utf-8"), encoding="utf-8")
    return made


def test_a_policy_adds_to_the_one_it_extends_and_cannot_loosen_it(folder):
    (folder / "own.yaml").write_text("extends: base.yaml\nsource: other\nfields: [lists.name]\nrequire: {approval: true, separate_from_source: false}\nexpires_after: 9d\n")
    base, own = policy.load(folder / "base.yaml"), policy.load(folder / "own.yaml")
    assert own.source == "other" and own.approval and own.separate and own.expires_after == base.expires_after
    assert set(own.fields) > set(base.fields) and own.credentials == base.credentials
    found = {d["what"]: d for d in policies.differences(base, own)}
    assert found["fields"]["new"] == ["lists.name"] and not found["fields"]["gone"] and "expires_after" not in found
    before = own.digest
    (folder / "base.yaml").write_text(SHOP.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    assert policy.load(folder / "own.yaml").digest != before


def test_a_policy_extends_only_its_neighbours_and_never_in_a_circle(folder):
    (folder / "a.yaml").write_text("extends: b.yaml\n")
    (folder / "b.yaml").write_text("extends: a.yaml\n")
    with pytest.raises(policy.BadPolicy, match="circle"):
        policy.load(folder / "a.yaml")
    for name in ("../base.yaml", "/etc/passwd", "none.yaml"):
        (folder / "a.yaml").write_text(f"extends: {name}\n")
        with pytest.raises(policy.BadPolicy, match="same folder"):
            policy.load(folder / "a.yaml")


def test_a_policy_that_breaks_the_rules_makes_no_copy(here):
    one = policy.load(SHOP)
    policies.obey(here.home, one)
    assert ask(here, policies, ["policy", "rule", "approval", "on"]) == 0
    assert ask(here, policies, ["policy", "rule", "most_hours", "12"]) == 0
    with pytest.raises(Refused, match="another person approves.*12 hours"):
        policies.obey(here.home, one)
    for name, value in (("approval", "5"), ("most_hours", "on"), ("most_hours", "0")):
        with pytest.raises(Refused):
            policies.rule(here.home, name, value)
    ask(here, policies, ["policy", "rule", "approval", "off"])
    assert policies.rules(here.home) == {"most_hours": 12}


@pytest.mark.parametrize("kind", list(policies.TEMPLATES))
def test_every_template_is_a_policy(here, tmp_path, kind):
    out = tmp_path / f"{kind}.yaml"
    assert ask(here, policies, ["policy", "new", kind, "shop", "--out", str(out)]) == 0
    assert policy.load(out).database["kind"] == kind
    assert policies.looked(out, here.home)["wrong"] == ["there is no script checks/health.sh", "there is no script checks/bug.sh"]


def test_a_written_policy_brings_no_script_of_its_own(here, folder):
    text = SHOP.read_text(encoding="utf-8")
    assert policies.write(folder, "new", text, here.home)["wrong"] == []
    (folder.parent / "evil.sh").write_text("echo present")
    for bad in (text.replace("checks/bug.sh", "../evil.sh"), text.replace("checks/bug.sh", "checks/none.sh"), text.replace("version: 1", "version: 9"), ": ["):
        assert bad != text
        with pytest.raises(Refused):
            policies.write(folder, "new", bad, here.home)
    assert (folder / "new.yaml").read_text(encoding="utf-8") == text
    assert sorted(p.name for p in folder.glob("*.yaml")) == ["base.yaml", "new.yaml"] and not list(folder.glob(".*"))


def test_own_kinds_of_personal_data(tmp_path):
    base = SHOP.read_text(encoding="utf-8")
    read = policy.parse(base + "\npatterns:\n  - {name: customer, pattern: 'CU-\\d{6}'}\n  - {name: client, words: [Acme Ltd, Globex]}\n")

    class Few:
        def columns(self):
            return [("notes", "text")]

        def everything(self, table, column):
            return ["order of CU-123456", "ask Globex.", "nothing", "Globexes"]

    found, _ = detect.look(Few(), (), read.patterns)
    assert {(s.kind, s.rows, s.of, s.sure) for s in found} == {("customer", 1, 4, "medium"), ("client", 1, 4, "medium")}
    for wrong in ("{name: email, pattern: a}", "{name: x}", "{name: x, pattern: '('}", "{name: x, pattern: 'a*'}", "{name: x, pattern: '(?=a)b'}", "{name: x, pattern: a, words: [abc]}"):
        with pytest.raises(policy.BadPolicy):
            policy.parse(base + f"\npatterns: [{wrong}]\n")


def test_secrets_are_found_by_name_and_never_shown(tmp_path):
    """The very script, in this machine: with a program that has a secret in its variables and its arguments."""
    hidden = [secrets.token_hex(12) for _ in range(3)]
    option, variable = "--db-password", "SHOP_API_TOKEN"
    child = subprocess.Popen(["sh", "-c", "sleep 20; true", "x", f"{option}={hidden[0]}"], env={"PATH": "/usr/bin:/bin", variable: hidden[1]})
    try:
        time.sleep(0.3)

        class Here:
            def must(self, what, command, **more):
                script = [command[0], command[1], command[2].replace("find / -xdev", f"find {tmp_path}").replace("/etc /root /home /opt /srv /app", str(tmp_path)), *command[3:]]
                return subprocess.run(script, capture_output=True, check=True).stdout

        (tmp_path / "app").mkdir()
        (tmp_path / "app" / "tls.key").write_text(hidden[2])
        (tmp_path / "app" / "other").write_text(DASHES + "BEGIN RSA PRIVATE KEY" + DASHES)
        found = detect.secrets_in(Here())
    finally:
        child.kill()
    assert {"env SHOP_API_TOKEN", "argument --db-password", f"file {tmp_path}/app/tls.key", f"file {tmp_path}/app/other"} <= set(found)
    assert not any(secret in " ".join(found) for secret in hidden)
    one = policy.parse(SHOP.read_text(encoding="utf-8").replace("fields:", "detect: [email]\nreviewed: [env SHOP_API_TOKEN]\nfields:", 1)) if "detect:" not in SHOP.read_text(encoding="utf-8") else None
    if one:
        assert "env SHOP_API_TOKEN" not in detect.unnamed(found, one)


def test_invented_names_are_names_of_the_same_length():
    real = ["Amara Nwosu", "Jean-Luc Picard", "MARY O'NEIL", "anna", "Bo Li", "Christopherson Wolfeschlegelstein"]
    made = invent.pairs(real, "text", ordered=False, avoid=real, locale="ng")
    for old, new in made.items():
        assert len(old) == len(new) and old != new and [c.isalpha() for c in old] == [c.isalpha() for c in new]
    assert made["Amara Nwosu"].istitle()


def test_with_a_key_the_next_job_invents_the_same():
    real, key = [f"person{n}@example.test" for n in range(50)], b"k" * 32
    first = invent.pairs(real, "email", ordered=False, avoid=real, key=key)
    assert invent.pairs(list(reversed(real)), "email", ordered=False, avoid=real, key=key) == first
    assert invent.pairs(real, "email", ordered=False, avoid=real, key=b"x" * 32) != first
    assert invent.pairs(real, "email", ordered=False, avoid=real) != first


def test_the_machines_own_identity_is_listed():
    answers = {"machine-id": "0123456789abcdef0123456789abcdef\n" * 2, "ssh_host": DASHES + "BEGIN OPENSSH PRIVATE KEY" + DASHES + "\nb3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtz\n" + "Q" * 70 + "\nshort==\n" + DASHES + "END OPENSSH PRIVATE KEY" + DASHES + "\n"}
    guest = SimpleNamespace(run=lambda command, **_: SimpleNamespace(text=next(v for k, v in answers.items() if k in command[2]), code=0))
    assert inventory.identity(guest) == {"machine id": ["0123456789abcdef0123456789abcdef"], "SSH host keys": ["Q" * 70]}


def test_environments_are_added_changed_and_imported(here, tmp_path, capsys):
    assert ask(here, environments, ["env", "add", "shop", "--source", "shop-prod", "--project", "web", "--policy", str(SHOP)]) == 0
    assert ask(here, environments, ["env", "change", "shop", "--owner", "ada"]) == 0
    one = environments.records(here.home).get("shop")
    assert (one["owner"], one["project"], one["stage"], one["policy"]) == ("ada", "web", "production", str(SHOP))
    (tmp_path / "many.yaml").write_text("- {name: a, stage: staging}\n- {name: b, secret: x}\n")
    with pytest.raises(Refused):
        ask(here, environments, ["env", "import", str(tmp_path / "many.yaml")])
    # All or none.
    assert [e["name"] for e in environments.records(here.home).all()] == ["shop"]
    capsys.readouterr()
    ask(here, environments, ["env", "list", "ADA", "web"])
    assert len(json.loads(capsys.readouterr().out)["environments"]) == 1
    assert environments.seen(one, {"cpus": 2}) and not environments.seen(one, {"cpus": 2}) and environments.seen(one, {"cpus": 4})


def test_when_a_schedule_is_due():
    noon = time.mktime((2027, 1, 2, 12, 0, 0, 0, 0, -1))
    assert schedules.after("6h", noon) == noon + 21600
    assert schedules.after("12:30", noon) == noon + 1800
    assert schedules.after("11:00", noon) == noon + 23 * 3600
    for wrong in ("0h", "25:00", "soon", "6h; rm"):
        with pytest.raises(Refused):
            schedules.after(wrong, noon)


class Started:
    def __init__(self, home, jobs, codes):
        self.lines, self.codes = [], codes
        self.runner = schedules.Runner(home, jobs, self.start, lambda: None)

    def start(self, one, log):
        self.lines.append(one["line"])
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text('{"why": "the reason"}' if self.codes[0] else "{}")
        code = self.codes.pop(0)
        return SimpleNamespace(poll=lambda: code, returncode=code)


def test_what_is_due_is_done_once_and_tried_again(here):
    schedules.add(here.home, "night", "make", "1h", policy=str(SHOP), retries=1)
    schedules.add(here.home, "then", "regress", "after:night")
    kept = schedules.records(here.home)
    ran = Started(here.home, here.jobs, [1, 0, 0])
    ran.runner.step()
    assert not ran.lines
    kept.change("night", lambda r: r.update(next=0))
    ran.runner.step()
    assert ran.lines == [["make", f"--policy={SHOP}", "--replace"]]
    ran.runner.step()
    one = kept.get("night")
    assert one["tries"] == 1 and one["runs"][-1]["said"] == "the reason" and one["next"] <= time.time() + 61
    assert kept.get("then")["next"] == schedules.NEVER
    kept.change("night", lambda r: r.update(next=0))
    ran.runner.step()
    ran.runner.step()
    assert kept.get("night")["tries"] == 0 and len(kept.get("night")["runs"]) == 2
    # What follows it is due now that it ended well, and is done.
    ran.runner.step()
    assert ran.lines[-1] == ["regress"]
    kinds = [e.type for e in hooks.events(here.jobs, here.home)]
    assert kinds == ["schedule.failed"]


def test_a_paused_schedule_is_not_done_and_the_queue_has_an_order(here):
    schedules.add(here.home, "night", "expire", "1h")
    schedules.records(here.home).change("night", lambda r: r.update(next=0, paused=True))
    ran = Started(here.home, here.jobs, [0, 0, 0])
    ran.runner.step()
    assert not ran.lines
    for name, priority in (("job-aaaaaaaaaa", 5), ("job-bbbbbbbbbb", 1), ("job-cccccccccc", 5)):
        schedules.put(here.home, name, [name], "ada", priority=priority)
    for _ in range(4):
        ran.runner.step()
    assert [line[0][4] for line in ran.lines] == ["b", "a", "c"]


def test_who_is_turned_away_is_told_to_a_hook(here):
    audit = people.Audit(here.home / "audit.log")
    audit.write("bob", "make", "", "refused: the role developer may not do this")
    audit.write("bob", "make", "", "refused: there is no such policy")
    assert [(e.type, e.data["person"]) for e in hooks.events(here.jobs, here.home)] == [("person.refused", "bob")]


def test_random_is_seeded_well():
    assert invent.speakable(6, random.Random(1)) == invent.speakable(6, random.Random(1))
    assert sys.version_info >= (3, 11)
