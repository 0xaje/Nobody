import hashlib
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from nobody import people, policy, serve
from nobody.errors import Refused


def test_a_token_is_kept_only_as_a_digest_and_ends(tmp_path, monkeypatch):
    everyone = people.People(tmp_path / "people.json")
    token = everyone.add("ada", "developer", 1)
    assert token not in (tmp_path / "people.json").read_text() and (tmp_path / "people.json").stat().st_mode & 0o77 == 0
    assert everyone.who(token).name == "ada" and everyone.who("x") is None and everyone.who("") is None
    for name, role in (("ada", "admin"), ("a b", "admin"), ("bob", "king"), ("../x", "admin")):
        with pytest.raises(Refused):
            everyone.add(name, role)
    now = time.time()
    monkeypatch.setattr(people.time, "time", lambda: now + 86401)
    assert everyone.who(token) is None
    monkeypatch.undo()
    everyone.remove("ada")
    assert everyone.who(token) is None


def copy(folder, job="job-0123456789", person="ada", approval=True):
    (folder / f"{job}.json").write_text(json.dumps({"job": job, "person": person}))
    proof = folder / f"{job}.proof"
    proof.write_text(json.dumps({"job": job, "policy": {"approval": approval}}) + "\nsigned\n")
    return proof


GOOD = {"genuine": True, "release": True, "why": []}


def test_a_copy_waits_for_another_person(tmp_path):
    proof, job = copy(tmp_path), "job-0123456789"
    assert not people.held(GOOD, proof, tmp_path)["release"]
    with pytest.raises(Refused, match="another person"):
        people.approve(tmp_path, job, GOOD, "ada")
    with pytest.raises(Refused, match="expired"):
        people.approve(tmp_path, job, GOOD | {"release": False, "why": ["expired"]}, "bob")
    assert people.approved_by(proof, tmp_path) == []
    people.approve(tmp_path, job, GOOD, "bob")
    assert people.held(GOOD, proof, tmp_path) == GOOD | {"approved_by": ["bob"]}
    # The approval is for that very file, and gives nothing that nobody-proof does not.
    proof.write_text(proof.read_text() + "x\n")
    assert not people.held(GOOD, copy(tmp_path, "job-aaaaaaaaaa", "eve"), tmp_path)["release"]
    assert not people.held(GOOD | {"release": False}, proof, tmp_path)["release"]


def test_without_the_rule_nothing_waits(tmp_path):
    assert people.held(GOOD, copy(tmp_path, approval=False), tmp_path) == GOOD


def test_the_policy_asks_for_it():
    text = Path("examples/desk/privacy.yaml").read_text()
    asked = text.replace("separate_from_source: true", "separate_from_source: true, approval: true")
    assert not policy.parse(text).approval and policy.parse(asked).approval
    with pytest.raises(policy.BadPolicy):
        policy.parse(asked.replace("approval: true", "approval: maybe"))


def test_the_log_shows_a_change(tmp_path):
    log = people.Audit(tmp_path / "audit.log")
    assert log.read()["whole"]
    many = [threading.Thread(target=log.write, args=("ada", "open", f"job-{n}", "done")) for n in range(20)]
    for one in many:
        one.start()
    for one in many:
        one.join()
    told = log.read()
    assert told["whole"] and len(told["entries"]) == 20
    lines = log.path.read_text().splitlines()
    for changed, at in ((lines[:5] + lines[6:], 6), ([*lines[:5], lines[5].replace("ada", "eve"), *lines[6:]], 7), ([*lines[:5], "not JSON", *lines[6:]], 6)):
        log.path.write_text("\n".join(changed) + "\n")
        assert (log.read()["whole"], log.read()["broken_at"]) == (False, at)


def test_each_role_can_do_its_own_and_no_more_and_it_is_logged(tmp_path):
    (jobs := tmp_path / "jobs").mkdir()
    service = serve.Service(jobs=jobs, policies=Path("examples/shop"), key=tmp_path / "k", programs=tmp_path, home=tmp_path / "home", command=["false"])
    server = serve.serve(service, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    tokens = {role: service.people.add(role, role) for role in people.ROLES}

    def code(method, path, role):
        request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}{path}", method=method, headers={"Authorization": f"Bearer {tokens[role]}"})
        try:
            with urllib.request.urlopen(request, timeout=10) as got:
                return got.status
        except urllib.error.HTTPError as why:
            return why.code

    try:
        asked = 0
        for route in serve.ROUTES:
            method, right, path = route.method, route.right, route.path.replace("{name}", "one")
            for role, rights in people.ROLES.items():
                got = code(method, path.replace("{job}", "job-0123456789"), role)
                assert (got == 403) == (right not in rights), (method, path, role)
                asked += right not in ("read", "audit") or got == 403
        told = service.audit.read()
        assert told["whole"] and len(told["entries"]) == asked
        assert {"person": "developer", "did": "approve", "to": "job-0123456789", "came": "refused: the role developer may not do this"}.items() <= next(e for e in told["entries"] if e["person"] == "developer" and e["did"] == "approve").items()
        service.people.remove("auditor")
        assert code("GET", "/v1/jobs", "auditor") == 401
        assert all(hashlib.sha256(t.encode()).hexdigest() not in service.audit.path.read_text() and t not in service.audit.path.read_text() for t in tokens.values())
    finally:
        server.shutdown()


def test_a_job_shows_whether_it_waits(tmp_path):
    (jobs := tmp_path / "jobs").mkdir()
    service = serve.Service(jobs=jobs, policies=Path("examples/shop"), key=tmp_path / "k", programs=tmp_path, home=tmp_path / "home", command=["false"])
    copy(jobs)
    copy(jobs, "job-aaaaaaaaaa", approval=False)
    for job, asks in (("job-0123456789", True), ("job-aaaaaaaaaa", False)):
        (jobs / f"{job}.json").write_text(json.dumps({"job": job, "person": "ada", "what": "make", "result": "verified", "released": True, "approval": asks}))
    assert service.journal("job-0123456789")["approved_by"] == [] and "approved_by" not in service.journal("job-aaaaaaaaaa")
    people.approve(jobs, "job-0123456789", GOOD, "bob")
    assert service.journal("job-0123456789")["approved_by"] == ["bob"]
    assert not service.journal("job-0123456789")["revoked"]
    (jobs / "revoked").write_text("job-0123456789\n")
    assert service.journal("job-0123456789")["revoked"] and not service.journal("job-aaaaaaaaaa")["revoked"]
