"""The SDKs against the real service, with something in place of the engine."""

import dis
import importlib.util
import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from nobody import serve

sys.path.insert(0, "sdk/python")
from nobody_client import Nobody, NobodyError  # noqa: E402

ENGINE = """
import json, sys, pathlib
folder, args = pathlib.Path(sys.argv[1]), sys.argv[2:]
if "make" in args:
    job = args[args.index("--id") + 1]
    stages = [{"stage": "capture", "state": "done"}, {"stage": "clean", "state": "done"}]
    (folder / f"{job}.json").write_text(json.dumps({"job": job, "what": "make", "source": "shop", "began": "2026", "result": "refused", "why": "a test", "released": False, "stages": stages}))
else:
    print(json.dumps({args[-2]: args[-1]}))
"""

TS = """
import { Nobody, NobodyError } from "./sdk/typescript/nobody.ts";
const api = new Nobody(process.env.TOKEN!, process.env.URL_);
const job = (await api.make("privacy", "monday")).job;
const seen: string[] = [];
const done = await api.wait(job, (s) => seen.push(s), 20);
const no = async (f: () => Promise<unknown>) => { try { await f(); } catch (e) { return e instanceof NobodyError ? e.status : (e as Error).name; } };
console.log(JSON.stringify({
  same: (await api.make("privacy", "monday")).job === job, seen, result: done.result, released: done.released,
  jobs: (await api.jobs()).length, policies: (await api.policies()).map((p) => p.name), revoked: await api.revoke(job),
  nothing: await no(() => api.proof(job)), name: await no(() => api.job("../x")), wrong: await no(() => new Nobody("x", process.env.URL_).jobs()),
}));
"""


@pytest.fixture
def service(tmp_path):
    (tmp_path / "engine.py").write_text(ENGINE)
    (jobs := tmp_path / "jobs").mkdir()
    made = serve.Service(jobs=jobs, policies=Path("examples/shop"), key=tmp_path / "k", programs=tmp_path, home=tmp_path / "home", command=[sys.executable, str(tmp_path / "engine.py"), str(jobs)])
    server = serve.serve(made, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    made.url = f"http://127.0.0.1:{server.server_address[1]}"
    yield made
    server.shutdown()


def test_python(service):
    api, seen = Nobody(service.all, service.url), []
    job = api.make("privacy", key="monday")["job"]
    done = api.wait(job, seen.append, seconds=20)
    assert (done["result"], done["released"], seen) == ("refused", False, ["capture", "clean"])
    assert api.make("privacy", key="monday")["job"] == job and len(api.jobs()) == 1
    assert "privacy" in [p["name"] for p in api.policies()]
    assert api.revoke(job) == {"revoke": job}
    with pytest.raises(NobodyError) as no:
        api.proof(job)
    assert no.value.status == 404 and "signed file" in str(no.value)
    with pytest.raises(ValueError):
        api.job("../x")
    with pytest.raises(NobodyError) as no:
        Nobody("x", service.url).jobs()
    assert no.value.status == 401


def test_a_route_that_answers_a_file_says_so():
    """Or the SDKs read it as JSON, which a PDF is not."""
    for route in serve.ROUTES:
        steps = list(dis.get_instructions(route.do))
        called = [getattr(serve.Service, str(then.argval), None) for one, then in zip(steps, steps[1:]) if one.argval == "s" and then.argval != "path"]
        file = "read_bytes" in route.do.__code__.co_names or any(getattr(c, "__annotations__", {}).get("return") in ("bytes", "str") for c in called if callable(c))
        assert route.raw == file, route.path


def test_every_route_has_a_method_in_both():
    """So that a new part of the API is not forgotten: run sdk/generate.py after a change of the routes."""
    spec = importlib.util.spec_from_file_location("generate", "sdk/generate.py")
    spec.loader.exec_module(made := importlib.util.module_from_spec(spec))
    names = [r.name for r in serve.ROUTES]
    assert len(names) == len(set(names)) and made.BY_HAND <= set(names)
    for path, text in made.files().items():
        assert path.read_text(encoding="utf-8") == text, path


@pytest.mark.skipif(not shutil.which("node"), reason="node is not here")
def test_typescript(service, tmp_path):
    shutil.copytree("sdk", tmp_path / "sdk", ignore=shutil.ignore_patterns("target"))
    (tmp_path / "try.mts").write_text(TS)
    done = subprocess.run(["node", "try.mts"], cwd=tmp_path, capture_output=True, text=True, timeout=60, env={"PATH": "/usr/local/bin:/usr/bin:/bin", "TOKEN": service.all, "URL_": service.url})
    assert done.returncode == 0, done.stderr
    said = json.loads(done.stdout)
    job = said.pop("revoked")["revoke"]
    assert serve.JOB.fullmatch(job)
    assert "privacy" in said.pop("policies")
    assert said == {"same": True, "seen": ["capture", "clean"], "result": "refused", "released": False, "jobs": 1, "nothing": 404, "name": "TypeError", "wrong": 401}
