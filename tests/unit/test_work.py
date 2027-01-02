"""Workspaces, fixes, incidents and captures, as far as they go without virtax."""

import argparse
import io
import json
import time
import zipfile
from types import SimpleNamespace

import pytest

from nobody import captures, desk, fixes, incidents, library, resources, serve, workspaces
from nobody.errors import Refused

JOB = "job-0123456789"


@pytest.fixture
def here(tmp_path, monkeypatch):
    for name in ("NOBODY_PERSON", "NOBODY_ROLE"):
        monkeypatch.delenv(name, raising=False)
    (jobs := tmp_path / "jobs").mkdir()
    (jobs / f"{JOB}.json").write_text(json.dumps({"job": JOB, "source": "shop", "released": True, "name": "friday"}))
    (jobs / f"{JOB}.proof").write_text(json.dumps({"policy": {"bug_check": "b"}, "artifact": {"point": "p"}, "made_at": 1, "expires_at": 2}) + "\nsigned\n")
    return desk.Desk(tmp_path, jobs, tmp_path, tmp_path / "k", tmp_path / "k.pub", True, lambda *a, **b: None)


def as_(monkeypatch, name, role):
    monkeypatch.setenv("NOBODY_PERSON", name)
    monkeypatch.setenv("NOBODY_ROLE", role)


def ask(here, module, line):
    """One command, as the program reads it."""
    asked = argparse.ArgumentParser()
    module.commands(asked.add_subparsers(dest="do"))
    return module.run(asked.parse_args(line), here)


def space(here, name, owner, **more):
    one = {"name": name, "owner": owner, "agent": False, "copy": JOB, "job": "job-aaaaaaaaaa", "machine": "m", "asleep": False, "online": False, "shared": [], "saved": [], "cwd": "/"}
    return workspaces.records(here.home).add(one | {"cpus": 2, "memory": 2048, "made_at": 1, "until": int(time.time()) + 3600, "incident": None} | more)


def test_a_workspace_is_seen_by_its_owner_and_who_it_is_shared_with(here, monkeypatch, capsys):
    space(here, "one", "ada")
    for name, role, may in (("ada", "developer", True), ("bot", "agent", False), ("bob", "developer", False), ("eve", "operator", True)):
        as_(monkeypatch, name, role)
        assert bool(workspaces.shown(here.home, name, role)) == may
        if not may:
            # As for one that is not there at all.
            with pytest.raises(Refused, match="there is no workspace called one"):
                ask(here, workspaces, ["workspace", "log", "one"])
    as_(monkeypatch, "ada", "developer")
    assert ask(here, workspaces, ["workspace", "share", "one", "bob"]) == 0
    as_(monkeypatch, "bob", "developer")
    assert workspaces.mine(here, "one")["shared"] == ["bob"]
    with pytest.raises(Refused, match="only its owner"):
        ask(here, workspaces, ["workspace", "share", "one", "eve"])


def test_an_agents_workspace_never_gets_out_and_one_that_is_over_is_not_used(here, monkeypatch):
    monkeypatch.setattr(workspaces.virtax, "Client", lambda: __import__("contextlib").nullcontext(None))
    space(here, "bot", "bot", agent=True)
    with pytest.raises(Refused, match="stays sealed"):
        ask(here, workspaces, ["workspace", "online", "bot", "on"])
    space(here, "old", "ada", until=1)
    space(here, "asleep", "ada", asleep=True)
    for name, why in (("old", "is over"), ("asleep", "is asleep")):
        with pytest.raises(Refused, match=why):
            ask(here, workspaces, ["workspace", "run", name, "--", "ls"])
    here.revoked.write_text(JOB + "\n")
    with pytest.raises(Refused, match="was revoked"):
        ask(here, workspaces, ["workspace", "run", "bot", "--", "ls"])
    as_(monkeypatch, "ada", "developer")
    here.revoked.unlink()
    with pytest.raises(Refused, match="only an operator"):
        ask(here, workspaces, ["workspace", "online", "asleep", "on"])


def test_a_copy_is_found_by_its_job_its_source_and_its_name(here):
    assert {workspaces.copy_file(here, wanted).stem for wanted in (JOB, "shop", "friday")} == {JOB}
    assert library.copies(here.jobs)[0].name == "friday"
    with pytest.raises(desk.Wrong):
        workspaces.copy_file(here, "../k")


def test_how_a_fix_did():
    good = {"health": "200 customers", "bug": "absent"}
    assert fixes.judged({}, good, 0) == "works"
    assert fixes.judged({}, good | {"bug": "present"}, 0) == "the bug is still there"
    assert fixes.judged({}, good | {"health": "failed"}, 0) == "broke the app"
    assert fixes.judged({}, good | {"bug": "failed"}, 0) == "the bug's check failed"
    assert fixes.judged({}, good, 1) == "did not run"


def test_a_fix_is_accepted_by_another_person_and_only_as_it_was_tried(here, monkeypatch):
    as_(monkeypatch, "bot", "agent")
    one = fixes.add(here, "fix-1", "shop", "echo fixed")
    kept = fixes.records(here.home)
    as_(monkeypatch, "eve", "reviewer")
    with pytest.raises(Refused, match="tried and works"):
        fixes.decide(here, "fix-1", True, "")
    kept.change("fix-1", lambda r: r["tries"].append({"result": "works", "digest": "another"}))
    with pytest.raises(Refused, match="tried and works"):
        fixes.decide(here, "fix-1", True, "")
    kept.change("fix-1", lambda r: r["tries"].append({"result": "works", "digest": one["digest"]}))
    as_(monkeypatch, "bot", "admin")
    with pytest.raises(Refused, match="another person"):
        fixes.decide(here, "fix-1", True, "")
    as_(monkeypatch, "eve", "reviewer")
    assert fixes.decide(here, "fix-1", True, "good")["state"] == "accepted"
    as_(monkeypatch, "other", "agent")
    assert fixes.shown(here.home, "other") == []
    for line in (["fix", "show", "fix-1"], ["fix", "remove", "fix-1"], ["fix", "try", "fix-1"]):
        with pytest.raises(Refused):
            ask(here, fixes, line)


def opened(here):
    incidents.records(here.home).add({"name": "hang", "title": "The import hangs", "state": "open", "source": "shop", "policy": None, "issue": None, "by": "ada", "at": 1, "assigned": None, "captures": [], "copies": [], "fixes": [], "notes": [], "files": []})


def test_a_file_that_looks_personal_is_read_by_few_and_never_exported(here, monkeypatch, capsys):
    opened(here)
    person = "real.person" + "@" + "mail.example"
    assert incidents.attach(here, "hang", "app.log", f"to {person}".encode())["looks_personal"] == {"email": 1}
    incidents.attach(here, "hang", "trace.txt", b"goroutine 1 [chan send]")
    for role, may in (("developer", False), ("reviewer", False), ("operator", True), ("security", True)):
        as_(monkeypatch, "ada", role)
        assert incidents.read(here, "hang", "trace.txt")
        if may:
            assert person.encode() in incidents.read(here, "hang", "app.log")
        else:
            with pytest.raises(Refused, match="looks personal"):
                incidents.read(here, "hang", "app.log")
    data, left = incidents.export(here, "hang")
    pack = zipfile.ZipFile(io.BytesIO(data))
    assert left == ["app.log"] and "files/trace.txt" in pack.namelist()
    assert all(person.encode() not in pack.read(name) for name in pack.namelist())
    incidents.records(here.home).change("hang", lambda r: r["notes"].append({"by": "ada", "at": 1, "text": f"ask {person}"}))
    with pytest.raises(Refused, match="own words look personal"):
        incidents.export(here, "hang")
    for bad in ("../x", ".hidden", "a/b", ""):
        with pytest.raises(Refused):
            incidents.attach(here, "hang", bad, b"x")


def test_an_incident_is_fixed_only_with_an_accepted_fix(here, capsys):
    opened(here)
    with pytest.raises(Refused, match="was accepted"):
        ask(here, incidents, ["incident", "state", "hang", "fixed"])
    fixes.add(here, "one", "shop", "x")
    fixes.records(here.home).change("one", lambda r: r.update(state="accepted"))
    incidents.records(here.home).change("hang", lambda r: r["fixes"].append("one"))
    assert ask(here, incidents, ["incident", "state", "hang", "fixed"]) == 0


def test_a_capture_that_is_not_whole_is_not_used():
    one = {"name": "c", "point": "p", "disks": 1, "until": time.time() + 60}

    def client(**more):
        point = SimpleNamespace(**{"failed": None, "doubtful": None, "ready": True, "disks": [1]} | more)
        return SimpleNamespace(point=SimpleNamespace(get=lambda _: point))

    assert captures.whole(client(), one)
    for more in ({"failed": "x"}, {"doubtful": "x"}, {"ready": False}, {"disks": []}):
        with pytest.raises(Refused, match="not whole"):
            captures.whole(client(**more), one)
    with pytest.raises(Refused, match="is over"):
        captures.whole(client(), one | {"until": 1})


def test_limits_hold(here, capsys):
    totals = SimpleNamespace(memory=32 << 30, memory_used=1 << 30)
    client = SimpleNamespace(cluster=SimpleNamespace(totals=lambda: totals))
    ask(here, resources, ["resources", "limit", "free_disk", "0"])
    ask(here, resources, ["resources", "limit", "workspaces_each", "1"])
    assert resources.limits(here.home).values["workspaces"] == 20
    resources.limits(here.home).room(here.home, client, "ada")
    space(here, "one", "ada")
    with pytest.raises(Refused, match="ada has 1"):
        resources.limits(here.home).room(here.home, client, "ada")
    resources.limits(here.home).room(here.home, client, "bob")
    ask(here, resources, ["resources", "limit", "workspace_memory", "2048"])
    with pytest.raises(Refused, match="all the memory"):
        resources.limits(here.home).room(here.home, client, "bob")
    totals.memory_used = 31 << 30
    workspaces.records(here.home).change("one", lambda r: r.update(asleep=True))
    with pytest.raises(Refused, match="too little free memory"):
        resources.limits(here.home).room(here.home, client, "bob")


def test_a_job_needs_room_in_the_storage(here):
    """Full storage does not fail a write: it waits for ever. So what virtax keeps back is not counted as free."""
    gib = 1 << 30
    volume = SimpleNamespace(size=40 * gib, used=14 * gib)
    client = SimpleNamespace(cluster=SimpleNamespace(pool=lambda: SimpleNamespace(volumes=(volume,), reserve=10 * gib)))
    limits = resources.limits(here.home)
    limits.storage(client)
    limits.storage(client, 2)
    with pytest.raises(Refused, match="16 GiB .* needs 24"):
        limits.storage(client, 3)
    volume.used = 26 * gib
    with pytest.raises(Refused, match="4 GiB .* needs 8"):
        limits.storage(client)
    volume.used = 35 * gib
    with pytest.raises(Refused, match="^0 GiB"):
        limits.storage(client)


def test_no_body_can_bring_an_option():
    route = next(r for r in serve.ROUTES if r.name == "try_fix")
    serve.checked(route, {"others": ["a", "b"]})
    for body in ({"others": ["--policy=/etc/x"]}, {"others": "a"}, {"others": [1]}, {"more": "x"}):
        with pytest.raises(serve.Problem):
            serve.checked(route, body)
    route = next(r for r in serve.ROUTES if r.name == "add_workspace")
    for body in ({"name": "-x", "copy": "shop"}, {"name": "x"}, {"name": "x", "copy": "shop", "hours": -1}, {"name": "x", "copy": "shop", "hours": True}):
        with pytest.raises(serve.Problem):
            serve.checked(route, body)
    assert len({r.name for r in serve.ROUTES}) == len(serve.ROUTES)


def test_what_tries_to_get_out_is_read_from_the_kernels_table():
    table = "  sl  local_address rem_address   st\n   0: 0100007F:1F40 00000000:0000 0A\n   1: 0200000A:9C40 01010101:01BB 02\n   2: 0200000A:9C41 08080808:0035 01\n"
    table += "   3: 00000000000000000000000000000000:9C42 B80D0120000000000000000001000000:0050 02\n"
    assert workspaces.trying(table) == ["1.1.1.1 port 443", "2001:db8::1 port 80"]


@pytest.mark.parametrize("service", ["smtp.example.com", "smtp:25=fax", "a b:25=mail", "x:99999=web", "-x:25=mail", "$(id):25=mail"])
def test_a_stand_in_has_a_plain_name(service):
    with pytest.raises(Refused, match="a service is"):
        workspaces.stand_in(None, None, {"name": "w", "until": 1 << 40, "asleep": False}, [service])
