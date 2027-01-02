import json
from types import SimpleNamespace

from nobody import copies, library, workspaces


def put(folder, job, made_at, *, released=True, source="shop", bug="b1", ends=100):
    (folder / f"{job}.json").write_text(json.dumps({"job": job, "source": source, "released": released, "result": "verified" if released else "refused"}))
    told = {"job": job, "policy": {"bug_check": bug}, "artifact": {"point": f"p-{job}"}, "made_at": made_at, "expires_at": made_at + ends}
    (folder / f"{job}.proof").write_text(json.dumps(told) + "\nnobody-proof-1 ed25519 k s\n")


def test_only_a_newer_copy_that_passed_takes_an_older_ones_place(tmp_path):
    put(tmp_path, "job-old", 10)
    put(tmp_path, "job-other-bug", 11, bug="b2")
    put(tmp_path, "job-other-source", 12, source="bank")
    put(tmp_path, "job-refused", 13, released=False)
    assert library.replaced_by(tmp_path, "job-refused") == []
    put(tmp_path, "job-new", 20)
    assert [c.job for c in library.replaced_by(tmp_path, "job-new")] == ["job-old"]
    assert library.replaced_by(tmp_path, "job-old") == []


def test_what_is_over_is_removed_once_and_stays_on_record(tmp_path):
    put(tmp_path, "job-a", 10)
    put(tmp_path, "job-b", 50)
    over = library.expired(tmp_path, now=110)
    assert [c.job for c in over] == ["job-a"]
    gone = []
    cluster = SimpleNamespace(client=SimpleNamespace(point=SimpleNamespace(remove=gone.append)))
    library.remove(cluster, tmp_path, over[0], "expired")
    assert gone == ["p-job-a"] and [c.job for c in library.copies(tmp_path)] == ["job-b"]
    assert json.loads((tmp_path / "job-a.json").read_text())["removed"] == "expired" and (tmp_path / "job-a.proof").exists()


def test_a_revoked_copy_is_shown_as_such_and_a_name_does_not_mean_it(tmp_path):
    put(tmp_path, "job-a", 10, ends=10**10)
    put(tmp_path, "job-b", 50, ends=10**10)
    desk = SimpleNamespace(jobs=tmp_path)
    assert copies.one_of(desk, "shop")["job"] == "job-b"
    (tmp_path / "revoked").write_text("job-b\n")
    assert [(c["job"], c["revoked"]) for c in copies.every(desk)] == [("job-b", True), ("job-a", False)]
    assert copies.one_of(desk, "shop")["job"] == "job-a" and workspaces.copy_file(desk, "shop").stem == "job-a"
    # By its job it is still found: to archive it, or to be told that it is revoked.
    assert copies.one_of(desk, "job-b")["revoked"] and workspaces.copy_file(desk, "job-b").stem == "job-b"
