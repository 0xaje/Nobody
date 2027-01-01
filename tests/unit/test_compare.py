import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from nobody import compare, evidence, pipeline

SCAN = {"pages": 10, "pages_read": 10, "values": 5, "values_too_short": 0, "matches": 0, "not_checked": ["compressed data"]}


def proof(**more):
    checks = {
        "memory_before": {"matches_by_form": {"utf-8": 3}, "matches": 3},
        "memory": dict(SCAN),
        "disks": [dict(SCAN)],
        "detection": {"detected": {"users.email: email": 4}},
        "shape": {"columns": ["users.email"], "programs": ["/bin/app"], "disks": ["boot"], "versions": {"/bin/app": "a"}},
        "values": {"users.email": 5},
        "app": {"indexes_checked": 3},
        "network": {"tried": 3, "reached": 0},
    }
    return {
        "job": "job-0000000001", "result": "verified", "made_at": 1, "source_name": "shop", "source": {"machine": "mch_1"},
        "policy": {"fields": ["users.email", "users.name"], "credentials": 2, "separate": True, "bug_check": "b"},
        "software": {"programs": {"nobody-check": "1"}}, "checks": checks, "stages": [],
    } | more  # fmt: skip


def test_the_same_twice_is_no_difference():
    assert compare.differences(proof(), proof()) == []


@pytest.mark.parametrize(
    ("change", "how", "words"),
    [
        (lambda p: p["policy"].update(fields=["users.email"]), "worse", "users.name"),
        (lambda p: p["policy"].update(credentials=1), "worse", "credentials tried: 1, before 2"),
        (lambda p: p["policy"].update(separate=False), "worse", "apart from the source"),
        (lambda p: p["checks"]["memory"].update(pages_read=9), "worse", "1 pages could not be read"),
        (lambda p: p["checks"]["memory"].update(not_checked=["compressed data", "UTF-16"]), "worse", "UTF-16"),
        (lambda p: p["checks"].update(memory=None), "worse", "memory was not checked"),
        (lambda p: p["checks"].update(detection={}), "worse", "no longer searched"),
        (lambda p: p["checks"]["network"].update(tried=2), "worse", "ways out"),
        (lambda p: p.update(result="refused"), "worse", "refused"),
        (lambda p: p["checks"]["shape"]["columns"].append("users.phone"), "look", "users.phone"),
        (lambda p: p["checks"]["shape"]["programs"].append("/bin/worker"), "look", "/bin/worker"),
        (lambda p: p["checks"]["shape"]["disks"].append("data"), "look", "data"),
        (lambda p: p["checks"]["detection"]["detected"].update({"users.phone: phone": 4}), "look", "users.phone"),
        (lambda p: p["checks"]["memory_before"]["matches_by_form"].update({"base64": 1}), "told", "base64"),
        (lambda p: p["checks"]["shape"]["versions"].update({"/bin/app": "b"}), "told", "/bin/app"),
    ],
)
def test_each_step_back_and_each_new_thing_is_said(change, how, words):
    later = deepcopy(proof())
    change(later)
    assert [one["how"] for one in compare.differences(proof(), later) if words in one["text"]] == [how]


def put(folder, one):
    (folder / f"{one['job']}.proof").write_text(json.dumps(one) + "\nsignature\n")


def test_it_is_compared_with_the_last_verified_job_of_the_same_machine_and_bug(tmp_path):
    for number, more in enumerate([{}, {"result": "refused"}, {"source": {"machine": "mch_2"}}, {}], 1):
        put(tmp_path, proof(job=f"job-000000000{number}", made_at=number, **more))
    assert compare.earlier(tmp_path, "mch_1", "b").stem == "job-0000000004"
    assert compare.earlier(tmp_path, "mch_1", "b", "job-0000000004").stem == "job-0000000001"
    assert compare.earlier(tmp_path, "mch_1", "another") is None
    assert [r["job"][-1] for r in compare.history(tmp_path, "shop")] == ["1", "2", "3", "4"]


def test_a_policy_that_allows_no_step_back_refuses_the_copy(tmp_path, monkeypatch):
    put(tmp_path, proof())
    monkeypatch.setattr(evidence, "verify", lambda *_: {"genuine": True, "release": True, "why": []})
    job = SimpleNamespace(folder=tmp_path, signer=SimpleNamespace(program=None, public=None), journal={})
    worse = deepcopy(proof())
    worse["checks"]["network"]["tried"] = 1
    found, why = pipeline.Job.no_step_back(job, worse)
    assert "checked less well than job-0000000001" in why and job.journal["regression"]["with"] == "job-0000000001"
    assert pipeline.Job.no_step_back(job, proof()) == ([], None)
