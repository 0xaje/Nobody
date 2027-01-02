import json
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from nobody import serve

# In place of the engine: writes a journal as it does, and then waits to be stopped.
ENGINE = """
import json, sys, time, pathlib, os
from nobody import recover, serve
folder, args = pathlib.Path(sys.argv[1]), sys.argv[2:]
# As the command does: a name that is not a job's is refused.
if "--id" in args and not serve.JOB.fullmatch(args[args.index("--id") + 1]):
    raise SystemExit(2)
if "recover" in args or args[-2:-1] == ["revoke"]:
    print(json.dumps({"did": args[-1]})); raise SystemExit
job = args[args.index("--id") + 1]
(folder / f"{job}.json").write_text(json.dumps({"job": job, "what": "make", "source": "shop", "began": "2026", "by": recover.me(os.getpid()), "result": "running", "released": False, "stages": [], "never": "secret"}))
time.sleep(30)
"""


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(Path("engine").resolve()))
    (tmp_path / "engine.py").write_text(ENGINE)
    (jobs := tmp_path / "jobs").mkdir()
    made = serve.Service(jobs=jobs, policies=Path("examples/shop"), key=tmp_path / "k", programs=tmp_path, home=tmp_path / "home", command=[sys.executable, str(tmp_path / "engine.py"), str(jobs)])
    server = serve.serve(made, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    made.port = server.server_address[1]
    yield made
    server.shutdown()
    for one in made.running.values():
        one.kill()


def ask(service, method, path, body=None, token=None, **headers):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(f"http://127.0.0.1:{service.port}{path}", data, {"Authorization": f"Bearer {token or service.all}", **{k.replace("_", "-"): v for k, v in headers.items()}}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as got:
            return got.status, got.read()
    except urllib.error.HTTPError as why:
        return why.code, why.read()


def test_only_a_token_opens_it_and_one_of_them_can_only_read(service):
    for route in serve.ROUTES:
        method, right, path = route.method, route.right, route.path.replace("{job}", "job-0123456789").replace("{name}", "one")
        assert ask(service, method, path, token="wrong")[0] == 401
        assert (ask(service, method, path, token=service.read)[0] == 403) == (right not in ("read", "audit", "me"))
    assert ask(service, "GET", "/v1/jobs", Host="nobody.example")[0] == 421
    assert ask(service, "GET", "/v1/jobs/..%2f..%2fetc")[0] == 404
    assert (service.jobs.parent / "home" / "api.token").stat().st_mode & 0o77 == 0
    assert ask(service, "GET", "/", token="x")[0] == 200


def test_one_job_at_a_time_and_the_same_key_is_the_same_job(service):
    assert ask(service, "POST", "/v1/jobs", {"policy": "../secret"})[0] == 404
    assert ask(service, "POST", "/v1/jobs", {"policy": "privacy", "bug": "/bin/sh"})[0] == 400
    code, told = ask(service, "POST", "/v1/jobs", {"policy": "privacy"}, Idempotency_Key="a")
    job = json.loads(told)["job"]
    assert code == 202
    for _ in range(100):
        code, told = ask(service, "GET", f"/v1/jobs/{job}")
        if code == 200:
            break
        time.sleep(0.05)
    assert json.loads(told)["result"] == "running" and b"secret" not in told
    assert ask(service, "POST", "/v1/jobs", {"policy": "privacy"}, Idempotency_Key="a") == (200, json.dumps({"job": job}).encode())
    assert ask(service, "POST", "/v1/jobs", {"policy": "privacy"}, Idempotency_Key="b")[0] == 409
    assert ask(service, "DELETE", f"/v1/jobs/{job}")[0] == 202
    assert service.running[f"{job}-recover"].wait(10) == 0
    assert json.loads(ask(service, "GET", f"/v1/jobs/{job}")[1])["result"] == "interrupted"
    assert ask(service, "DELETE", f"/v1/jobs/{job}")[0] == 409
    assert json.loads(ask(service, "POST", f"/v1/jobs/{job}/revoke")[1]) == {"did": job}


def test_a_job_that_dies_at_once_says_why(service):
    service.command = [sys.executable, "-c", "raise SystemExit('virtax does not answer')"]
    job = json.loads(ask(service, "POST", "/v1/jobs", {"policy": "privacy"})[1])["job"]
    service.running[job].wait(10)
    told = json.loads(ask(service, "GET", f"/v1/jobs/{job}")[1])
    assert told["result"] == "interrupted" and told["why"] == "virtax does not answer"


def test_every_route_is_described(service):
    told = json.loads(ask(service, "GET", "/v1/openapi.json", token="x")[1])
    assert {(m.upper(), p.replace("2}", "}")) for p, ms in told["paths"].items() for m in ms} == {(r.method, r.path) for r in serve.ROUTES}
    assert [p["name"] for p in json.loads(ask(service, "GET", "/v1/policies")[1])["policies"]] == ["privacy", "privacy-cache", "privacy-cache-two", "privacy-two"]
