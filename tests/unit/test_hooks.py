import http.server
import json
import os
import shutil
import subprocess
import sys
import threading

import pytest

from nobody import hooks, recover
from nobody.errors import Refused

sys.path.insert(0, "sdk/python")
from nobody_client import webhook  # noqa: E402


@pytest.fixture
def receiver():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            self.server.got.append(({k.lower(): v for k, v in self.headers.items()}, body))
            code = self.server.codes.pop(0) if self.server.codes else 204
            self.send_response(code)
            if code == 302:
                self.send_header("Location", "/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = do_POST

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.got, server.codes = [], []
    server.url = f"http://127.0.0.1:{server.server_address[1]}/in?key=private"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


def journal(jobs, job, **more):
    told = {"job": job, "what": "make", "source": "shop", "person": "ada", "began": "2027", "result": "verified", "released": True, "approval": False, "keeps": [], "why": "private"}
    (jobs / f"{job}.json").write_text(json.dumps(told | more))


@pytest.fixture
def made(tmp_path, receiver):
    (jobs := tmp_path / "jobs").mkdir()
    journal(jobs, "job-0000000000")
    made = hooks.Hooks(tmp_path / "home", jobs)
    made.secret = made.add("chat", receiver.url, [])
    return made


def types(receiver):
    return [json.loads(body)["type"] for _, body in receiver.got]


def test_only_news_is_sent_once_and_signed(made, receiver):
    made.round()
    assert receiver.got == []
    journal(made.jobs, "job-1111111111", result="refused", released=False)
    made.round()
    made.round()
    hooks.Hooks(made.path.parent, made.jobs).round()
    [(headers, body)] = receiver.got
    told = webhook(made.secret, headers, body)
    assert told == {"type": "job.refused", "data": {"job": "job-1111111111", "what": "make", "source": "shop", "person": "ada", "began": "2027", "released": False, "approval": False}}
    at = int(headers["webhook-timestamp"])
    for wrong in ((made.secret, headers, body + b" ", at), (made.secret, headers, body, at + 301), ("whsec_AAAA", headers, body, at), (made.secret, {}, body, at)):
        with pytest.raises(ValueError):
            webhook(*wrong)


def test_it_waits_for_the_end_of_a_job(made, receiver):
    me = recover.me(os.getpid())
    journal(made.jobs, "job-1111111111", result="running", released=False, by=me)
    made.round()
    # Written, but another machine of its group can still take it back.
    told = {"job": "job-1111111111", "what": "make", "result": "verified", "released": True, "by": me}
    (made.jobs / "job-1111111111.json").write_text(json.dumps(told))
    made.round()
    assert receiver.got == []
    (made.jobs / "job-1111111111.json").write_text(json.dumps(told | {"keeps": []}))
    journal(made.jobs, "job-2222222222", result="running", released=False, by={"pid": 2**22 + 1, "began": "never"})
    made.round()
    assert sorted(types(receiver)) == ["job.interrupted", "job.verified"]


def test_what_happens_to_a_copy(made, receiver):
    (made.jobs / "approved").write_text(json.dumps({"job": "job-0000000000", "proof": "x", "person": "bob", "at": 1}) + "\n")
    (made.jobs / "revoked").write_text("job-0000000000\njob-9999999999\n")
    journal(made.jobs, "job-0000000000", removed="expired")
    journal(made.jobs, "job-3333333333", what="open", result="closed", released=False)
    journal(made.jobs, "job-4444444444", what="detect", result="looked", released=False)
    (made.jobs / "job-5555555555.json").write_text("{")
    made.round()
    assert types(receiver) == ["copy.approved", "copy.revoked", "copy.removed", "copy.opened", "copy.closed"]


def test_it_tries_again_in_order_and_gives_up_in_the_end(made, receiver):
    journal(made.jobs, "job-1111111111", began="1")
    journal(made.jobs, "job-2222222222", began="2")
    receiver.codes[:] = [500, 302]
    made.round(0)
    made.round(4)
    assert len(receiver.got) == 1
    made.round(5)
    # Not followed to another address.
    assert len(receiver.got) == 2
    made.round(40)
    assert [json.loads(b)["data"]["job"] for _, b in receiver.got] == ["job-1111111111"] * 3 + ["job-2222222222"]
    assert len({h["webhook-id"] for h, _ in receiver.got}) == 2
    journal(made.jobs, "job-3333333333", began="3")
    receiver.codes[:] = [500] * 50
    now = 0
    for wait in (0, *hooks.WAITS, 10**6):
        now += wait
        made.round(now)
    assert len(receiver.got) == 4 + len(hooks.WAITS) + 1
    assert made.sent("chat")[-1]["came"] == "given up: answered 500"


def test_one_that_is_down_does_not_hold_up_another(made, receiver):
    made.add("down", "http://127.0.0.1:1/", [])
    made.add("some", receiver.url, ["copy.opened"])
    journal(made.jobs, "job-1111111111")
    made.round()
    assert types(receiver) == ["job.verified"]
    assert made.test("down").startswith("not reached") and made.test("chat") is None


def test_where_to_and_what_is_kept(made):
    for url in ("http://example.com/", "ftp://example.com", "https://", "https://me:pw@example.com/", "file:///etc/passwd", "https://a b/", "https://x:99999/", "http://localhost.example.com/", "https://x/\r\nA: b"):
        with pytest.raises(Refused):
            made.add("x", url, [])
    for name, kinds in (("chat", []), ("../x", []), ("x", ["job.all"])):
        with pytest.raises(Refused):
            made.add(name, "https://example.com/", kinds)
    [hook] = made.all()
    assert made.path.stat().st_mode & 0o77 == 0 and made.secret not in repr(hook) and "private" not in hook.host
    made.remove("chat")
    assert made.all() == [] and made.sent("chat") == []


def test_the_command(tmp_path, receiver):
    env = os.environ | {"PYTHONPATH": "engine", "NOBODY_HOME": str(tmp_path)}

    def nobody(*what, to=None):
        return subprocess.run([sys.executable, "-m", "nobody", "--json", *what], env=env, input=to, capture_output=True, text=True, check=False)

    secret = json.loads(nobody("hook", "add", "chat", "-", to=receiver.url + "\n").stdout)["secret"]
    assert json.loads(nobody("hook", "test", "chat").stdout) == {"arrived": True, "why": None}
    assert webhook(secret, *receiver.got[0])["type"] == "hook.test"
    shown = nobody("hook", "list").stdout
    assert json.loads(shown)["hooks"][0]["name"] == "chat" and "private" not in shown and secret not in shown
    assert nobody("hook", "add", "chat", receiver.url).returncode == 1
    receiver.codes[:] = [404]
    assert nobody("hook", "test", "chat").returncode == 1
    assert nobody("hook", "remove", "chat").returncode == 0
    assert [e["did"] for e in json.loads(nobody("audit").stdout)["entries"]] == ["add hook", "remove hook"]


@pytest.mark.skipif(not shutil.which("node"), reason="no Node here")
def test_typescript(made, receiver):
    journal(made.jobs, "job-1111111111")
    made.round()
    headers, body = receiver.got[0]
    code = """
import { webhook } from "./sdk/typescript/nobody.ts";
const { secret, headers, body } = JSON.parse(process.env.GIVEN!);
const no = (f: () => unknown) => { try { f(); return false; } catch { return true; } };
console.log(JSON.stringify([webhook(secret, headers, body).type, no(() => webhook(secret, headers, body + " ")), no(() => webhook(secret, headers, body, 1))]));
"""
    given = json.dumps({"secret": made.secret, "headers": headers, "body": body.decode()})
    done = subprocess.run(["node", "--input-type=module-typescript", "-e", code], env=os.environ | {"GIVEN": given}, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == ["job.verified", True, True]
