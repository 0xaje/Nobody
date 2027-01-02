"""Attacks on the checker and the signed file, the PDF, the policy's own checks, compressed files, and adapters of others."""

import gzip
import json
import os
import random
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from nobody import adapters, challenge, desk, detect, pdf, pipeline, policy, release
from nobody.errors import Refused

PROGRAMS = Path(os.environ.get("NOBODY_PROGRAMS", "/root/target/x86_64-unknown-linux-musl/release"))
TEXT = Path("examples/shop/privacy.yaml").read_text(encoding="utf-8")
built = pytest.mark.skipif(not os.access(PROGRAMS / "nobody-check", os.X_OK), reason="the programs are not built here")


class Here:
    """This computer in place of a machine, kept to one folder."""

    def __init__(self, folder):
        self.folder = folder

    def put(self, path, data):
        (self.folder / Path(path).name).write_bytes(data)

    def must(self, what, command, **more):
        command = [c.replace("find / -xdev", f"find {self.folder} -xdev").replace("/run/nobody-list", f"{self.folder}/nobody-list") for c in command]
        return subprocess.run(command, capture_output=True, check=True).stdout


def made(tmp_path, programs=PROGRAMS):
    return desk.Desk(tmp_path, tmp_path / "jobs", programs, tmp_path / "proof.key", tmp_path / "proof.key.pub", True, lambda *a, **b: None)


@built
def test_the_checker_and_a_signed_file_stand(tmp_path):
    (tmp_path / "jobs").mkdir()
    here = made(tmp_path)
    subprocess.run([here.judge, "key", here.key], check=True)
    body = json.dumps({"format": "nobody-evidence/1", "made_at": 1000, "expires_at": 2000, "result": "refused"}).encode()
    (tmp_path / "jobs/job-aaaaaaaaaa.proof").write_bytes(subprocess.run([here.judge, "sign", here.key], input=body, capture_output=True, check=True).stdout)
    one = challenge.all_of_it(here, "job-aaaaaaaaaa")
    assert one["stood"], [r for r in one["rows"] if r["stood"] is False]
    assert {r["of"] for r in one["rows"]} == {"checker", "signed file"} and sum(r["stood"] is None for r in one["rows"]) == 2
    assert challenge.records(tmp_path).all() == [one]


def test_a_checker_that_sees_nothing_falls(tmp_path):
    blind = tmp_path / "nobody-check"
    blind.write_text('#!/bin/sh\ncat >/dev/null\necho \'{"pages": 1, "pages_read": 1, "matches": 0, "splits_unresolved": 0}\'\n')
    blind.chmod(0o755)
    rows = challenge.checker(blind, random.Random(1))
    assert all(r["stood"] is False for r in rows if r["stood"] is not None)


def test_a_pdf_of_a_real_job_has_its_numbers_and_sound_places():
    told = release.signed(next(Path("results").rglob("*.proof")))
    paper = pdf.page(told, {"genuine": True, "release": True, "why": []})
    assert paper.startswith(b"%PDF-1.4") and told["job"].encode() in paper and b"this copy may be used" in paper
    at = int(paper.rpartition(b"startxref\n")[2].split()[0])
    places = [int(line[:10]) for line in paper[at:].split(b"\n")[3:] if line.endswith(b" n ")]
    assert all(paper[p:].startswith(f"{n} 0 obj".encode()) for n, p in enumerate(places, 1))
    refused = pdf.page(told | {"result": "refused", "why": "a (b) \\ c"}, {"genuine": True, "release": False, "why": []})
    assert b"may not be used" in refused and b"a \\(b\\) \\\\ c" in refused


def test_compressed_files_with_a_customer_are_found(tmp_path):
    (tmp_path / "old.log.gz").write_bytes(gzip.compress(b"x ADA@shop.test y\n"))
    (tmp_path / "other.gz").write_bytes(gzip.compress(b"nothing"))
    (tmp_path / "torn.gz").write_bytes(b"not gzip")
    said = detect.archives(Here(tmp_path), ["ada@shop.test", "abc"])
    assert {k: [Path(p).name for p in v] for k, v in said.items()} == {"holds": ["old.log.gz"], "clean": ["other.gz"], "closed": ["torn.gz"]}


def test_a_dropped_file_is_written_over_and_gone(tmp_path):
    (tmp_path / "a.gz").write_bytes(b"customer" * 20000)
    (tmp_path / "keep.txt").write_bytes(b"x")
    os.link(tmp_path / "a.gz", tmp_path / "other-name")
    said = subprocess.run(["sh", "-c", pipeline.DROP, "-", f"{tmp_path}/*.gz"], capture_output=True, check=True).stdout.decode().split()
    assert said == [f"{tmp_path}/a.gz"] and not (tmp_path / "a.gz").exists() and (tmp_path / "keep.txt").exists()
    assert set((tmp_path / "other-name").read_bytes()) == {0}


def test_own_checks_have_to_pass_and_to_say_the_same(tmp_path):
    asked = policy.parse(TEXT.replace("  bug: checks/bug.sh", "  bug: checks/bug.sh\n  also: [a.sh]\n  same: [b.sh]"))
    says = {"a.sh": "x", "b.sh": "42 orders"}
    job = SimpleNamespace(policy=asked, script=lambda guest, name, seconds: says[name])
    first = pipeline.Job.own_checks(job, None)
    assert set(first) == {"a.sh", "b.sh"} and "42" not in json.dumps(first)
    says["a.sh"] = "another word"
    assert pipeline.Job.own_checks(job, None, before={})["b.sh"]["passed"]
    says["b.sh"] = "41 orders"
    with pytest.raises(Refused, match="b.sh does not say the same"):
        pipeline.Job.own_checks(job, None, before={})


@pytest.mark.parametrize("wrong", ["drop: [relative.gz]", "drop: [/]", "drop: ['/*']", "drop: [/a/../../etc]", "drop: ['/var/log/$(x)']", "drop: [/var/log/a b]", "drop: /var/log/x"])
def test_what_to_drop_is_plain_paths(wrong):
    with pytest.raises(policy.BadPolicy):
        policy.parse(TEXT + "\n" + wrong)


def test_a_policy_cannot_take_checks_away_from_the_one_it_extends(tmp_path):
    (tmp_path / "base.yaml").write_text(TEXT.replace("  bug: checks/bug.sh", "  bug: checks/bug.sh\n  also: [a.sh]") + "\ndrop: [/var/log/x/*.gz]\n")
    (tmp_path / "own.yaml").write_text("extends: base.yaml\nchecks: {also: [b.sh], bug: other.sh}\n")
    both = policy.load(tmp_path / "own.yaml")
    assert both.also == ("a.sh", "b.sh") and both.bug == "other.sh" and both.drop == ("/var/log/x/*.gz",)


def test_an_adapter_of_others_is_taken_when_it_is_whole(monkeypatch):
    whole = type("Mine", (), {n: lambda self, *a: None for n in adapters.NEEDS} | {"KEYS": {"file"}, "needs_cleaner": False, "__init__": lambda self, guest, asked: None})
    torn = type("Torn", (), {"KEYS": set(), "needs_cleaner": False})
    entries = [SimpleNamespace(name=n, load=lambda c=c: c) for n, c in (("mine", whole), ("torn", torn), ("postgres", whole))]
    monkeypatch.setattr(adapters, "entry_points", lambda group: entries)
    assert adapters.plugins() == {"mine": whole} and "values" in adapters.lacks(torn)
    swapped = TEXT.replace(TEXT[TEXT.index("database:") : TEXT.index("\n", TEXT.index("database:"))], "database: {kind: mine, port: 9000, file: /x/y.db}").replace("role: listmonk", "login: checks/login-token.sh")
    asked = policy.parse(swapped)
    assert isinstance(adapters.open_database(None, asked), whole)
    with pytest.raises(policy.BadPolicy):
        policy.parse(swapped.replace("file: /x", "other: /x"))
    with pytest.raises(policy.BadPolicy):
        policy.parse(swapped.replace("kind: mine", "kind: torn"))
    # Postgres searches its columns itself, so detect asks it in its own way.
    beside = {"postgres": {"KEYS", "columns", "everything"}}
    for name, own in adapters.OWN.items():
        assert set(adapters.lacks(own)) <= beside.get(name, {"KEYS"})
