import json
import os
from types import SimpleNamespace

import pytest

from nobody import evidence, pipeline, recover, release
from nobody.errors import Inconclusive, Refused
from nobody.sever import Severer


def journal(**more):
    return {"job": "job-0123456789", "result": "verified", "stages": []} | more


def built(told):
    return evidence.build(told, ends_after=60, policy={}, software={}, artifact=None)


def test_what_a_job_did_not_do_is_missing_and_never_a_pass():
    checks = built(journal())["checks"]
    assert checks["memory"] is None and checks["network"] is None and checks["source"] == {}
    failed = built(journal(stages=[{"stage": "seal", "state": "failed", "tried": ["a"]}]))["checks"]
    assert failed["network"] is None


def test_what_the_machine_held_is_in_the_evidence():
    """A stage's own progress was once written over it, and the signed file said only "done"."""
    job = object.__new__(pipeline.Job)
    job.journal, job.write, job.say = {"stages": []}, lambda: None, lambda line: None
    for name, rows in (("inventory", 5), ("clean", 4)):
        with job.stage(name) as told:
            told["holds"] = {"tables": {"people": rows}}
    told = built(journal(stages=job.journal["stages"]))["checks"]["state"]
    assert (told["before"]["tables"], told["after"]["tables"]) == ({"people": 5}, {"people": 4})
    with pytest.raises(AssertionError, match="over its own"), job.stage("clean") as told:
        told["state"] = {}
    assert job.journal["stages"][-1]["state"] == "failed"


def test_evidence_that_would_hold_a_value_is_not_signed(tmp_path):
    (tmp_path / "key").write_text("no key is needed to refuse")
    signer = evidence.Signer(tmp_path / "missing-program", tmp_path / "key")
    with pytest.raises(Inconclusive, match="listed value"):
        signer.sign({"why": "failed for someone@example.test"}, ["someone@example.test"])


def test_the_configuration_digest_sees_every_change():
    point = SimpleNamespace(id="p", of="m", shape={"cpus": 2}, disks=("d",), needs=None, inside={"env": {"A": "1"}})
    before = evidence.configuration(point)
    assert evidence.configuration(point) == before
    point.inside = {"env": {"A": "2"}}
    assert evidence.configuration(point) != before


def test_a_proof_without_a_release_opens_nothing(tmp_path):
    for genuine, error in ((True, Inconclusive), (False, Refused)):
        with pytest.raises(error, match="for a reason"):
            release.give(None, None, None, None, tmp_path / "x", {"genuine": genuine, "release": False, "why": ["for a reason"]}, "job-0123456789")


def test_only_jobs_whose_program_is_gone_are_recovered(tmp_path):
    def put(name, **what):
        (tmp_path / f"{name}.json").write_text(json.dumps({"job": name, "stages": [], **what}))

    put("job-1111111111", result="running", by=recover.me(os.getpid()) | {"began": "of another program"})
    put("job-2222222222", result="verified", by={"pid": None, "began": None})
    put("job-3333333333", result="running")
    assert [p.stem for p in recover.unfinished(tmp_path)] == ["job-1111111111", "job-3333333333"]
    put("job-4444444444", result="verified", cleared=False)
    put("job-5555555555", result="verified", cleared=True)
    assert [p.stem for p in recover.unfinished(tmp_path)][2:] == ["job-4444444444"]


class Regions:
    """Stands for the checker, which lists regions, and for nobody-sever, which lets go of them."""

    def __init__(self, *own, busy=0):
        self.held, self.busy = [{"name": f"region-{n}", "own": o} for n, o in enumerate(own)], busy

    def regions(self):
        return self.held

    def _say(self, what, name, own):
        assert what == "let-go" and {"name": name, "own": own} in self.held
        if self.busy:
            self.busy -= 1
            raise Inconclusive("busy")
        self.held = [r for r in self.held if r["name"] != name]


def sweep(regions, job, seconds):
    return Severer.sweep(regions, regions, job, seconds)


def test_only_the_jobs_own_regions_are_let_go_also_when_one_is_read_for_a_while():
    regions = Regions("mch_1.5", "nobody-look.job-1.77", "nobody-look.job-11.78", busy=1)
    assert sweep(regions, "job-1", 5) == []
    assert [r["own"] for r in regions.held] == ["mch_1.5", "nobody-look.job-11.78"]
    assert sweep(Regions("nobody-look.job-1.77", busy=99), "job-1", 0) == ["region-0"]


def test_a_finished_job_that_was_killed_while_it_cleared_up_keeps_what_it_released(tmp_path):
    gone = []
    points = [SimpleNamespace(id="p-1", name="job-1111111111-source"), SimpleNamespace(id="p-2", name="job-1111111111-candidate")]
    kind = lambda listed: SimpleNamespace(list=lambda: listed, remove=gone.append)  # noqa: E731
    cluster = SimpleNamespace(client=SimpleNamespace(machine=kind([]), point=kind(points), disk=kind([]), network=kind([])), remove=gone.append)
    told = {"job": "job-1111111111", "result": "verified", "released": True, "cleared": False, "keeps": ["p-2"], "stages": []}
    (tmp_path / "job-1111111111.json").write_text(json.dumps(told))
    severer = SimpleNamespace(sweep=lambda checker, job: [])
    assert recover.recover(cluster, None, severer, tmp_path) == {"job-1111111111": []} and gone == ["p-1"]
    assert json.loads((tmp_path / "job-1111111111.json").read_text()) == told | {"cleared": True}


def test_recovery_removes_only_the_jobs_own_things(tmp_path):
    gone = []

    def things(kind, *names):
        listed = [SimpleNamespace(id=f"{kind}-{n}", name=n) for n in names]
        return SimpleNamespace(list=lambda: listed, remove=gone.append)

    ours, other = "job-1111111111-copy", "job-11111111112-copy"
    client = SimpleNamespace(
        machine=things("m", ours, other, "shop-prod"), point=things("p", None, ours), disk=things("d", other), network=things("n", ours)
    )
    cluster = SimpleNamespace(client=client, remove=gone.append)
    (tmp_path / "job-1111111111.json").write_text(json.dumps({"job": "job-1111111111", "result": "running", "stages": [{"stage": "clean", "state": "running"}]}))
    severer = SimpleNamespace(sweep=lambda checker, job: [])
    assert recover.recover(cluster, None, severer, tmp_path) == {"job-1111111111": []}
    assert gone == [f"m-{ours}", f"p-{ours}", f"n-{ours}"]
    told = json.loads((tmp_path / "job-1111111111.json").read_text())
    assert told["result"] == "interrupted" and told["stages"][0]["state"] == "interrupted"
    assert recover.recover(cluster, None, severer, tmp_path) == {}
    with pytest.raises(ValueError):
        recover.remove(cluster, "job-")
