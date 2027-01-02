import json
from dataclasses import replace

import pytest

from nobody import policy, state
from nobody.errors import Refused
from nobody.store import Records

SAID = """  sl  local_address rem_address   st
   0: 0100007F:1538 00000000:0000 0A 0
   1: 0100007F:1538 0100007F:9999 01 0

/usr/bin/app
/usr/bin/app
/usr/bin/worker (deleted)
/run/nobody-clean
"""


class Machine:
    def __init__(self, files):
        self.files = files

    def must(self, what, command, input=b"", **more):
        return self.files.encode() if what == "listing files" else SAID.encode()


def test_what_is_lost_is_told_from_what_is_new(monkeypatch):
    counts = {"users": 3, "sent": 5}
    monkeypatch.setattr(state, "open_database", lambda *_: type("D", (), {"counts": lambda self: dict(counts)})())
    asked = replace(policy.load(policy.Path("examples/shop/privacy.yaml")), watch=("/shop",))
    before = state.take(Machine("644 root 5 /shop/a file\n600 app 9 /shop/b\n"), asked)
    assert before["ports"] == [5432] and before["programs"] == {"/usr/bin/app": 2, "/usr/bin/worker": 1}
    assert before["files"] == {"/shop/a file": "644 root 5", "/shop/b": "600 app 9"}
    counts.update(users=2, sent=6)
    after = state.take(Machine("600 root 5 /shop/a file\n644 root 1 /shop/c\n"), asked)
    found = state.changes(before, after)
    assert {(c["how"], c["what"]) for c in found} == {("lost", "table users"), ("gained", "table sent"), ("changed", "file /shop/a file"), ("lost", "file /shop/b"), ("gained", "file /shop/c")}
    assert "table users" not in str(state.changes(before, after, ("users",)))
    kept = state.brief(after) | {"c": state.briefly(found)}
    assert "/shop" not in str(kept) and kept["files"] == 2


def test_records_have_plain_names_and_one_writer(tmp_path):
    kept = Records(tmp_path / "things", "thing")
    kept.add({"name": "one", "n": 1})
    kept.change("one", lambda r: r.update(n=2))
    assert kept.get("one")["n"] == 2 and [r["name"] for r in kept.all()] == ["one"]
    for wrong in ("../x", "", ".x", "a" * 41, "a/b"):
        with pytest.raises(Refused):
            kept.path(wrong)
    with pytest.raises(Refused, match="already"):
        kept.add({"name": "one"})
    kept.remove("one")
    with pytest.raises(Refused, match="no thing"):
        kept.get("one")


def test_what_waits_in_queues_is_compared(monkeypatch):
    monkeypatch.setattr(state, "open_database", lambda *_: type("D", (), {"counts": lambda self: {}})())
    asked = policy.load(policy.Path("examples/shop/privacy-cache.yaml"))
    waiting = {"lists": 2, "list_entries": 40, "streams": 1, "stream_entries": 9, "stream_groups": 1, "stream_pending": 3}

    class Cached(Machine):
        def must(self, what, command, input=b"", **more):
            return json.dumps(waiting).encode() if "queues" in command else super().must(what, command, input, **more)

    before = state.take(Cached(""), asked)
    assert before["queues"]["list entries"] == 40
    waiting.update(list_entries=39, stream_pending=4)
    after = state.take(Cached(""), asked)
    assert [(c["how"], c["what"]) for c in state.changes(before, after)] == [("lost", "Redis list entries"), ("gained", "Redis stream pending")]
    assert state.brief(before)["fingerprint"] != state.brief(after)["fingerprint"]
