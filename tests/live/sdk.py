"""The three SDKs on real virtax: a job asked for with Python, opened and closed with TypeScript, and a second job from Rust whose
policy leaves a column out, which is refused because the first was checked better. And a schedule that is paused, fails and is tried
again.

Run where virtax runs, from the engine's folder:   PYTHONPATH=. python ../tests/live/sdk.py ../examples/desk RUST_EXAMPLE
RUST_EXAMPLE is the built sdk/rust/examples/whole.rs. Needs Node. It has a folder of its own, and removes all it makes.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import virtax

from nobody import serve

SDK = Path(__file__).resolve().parents[2] / "sdk"
sys.path.insert(0, str(SDK / "python"))
from nobody_client import Nobody, NobodyError  # noqa: E402

TYPESCRIPT = """import { Nobody } from "%s";
const [token, url, job] = process.argv.slice(2);
const api = new Nobody(token, url);
const pdf = await api.jobPdf(job);
const machine = await api.open(job);
const shut = await api.close(machine.job);
console.log(new TextDecoder().decode(pdf.slice(0, 5)), (await api.proof(job)).length > 500, (await api.report(job)).includes(job), shut.left.length, (await api.verify(job)).release);
"""


def main(client: virtax.Client, desk: Path, rust: str) -> bool:
    home, passed, began = Path(tempfile.mkdtemp()), [], time.monotonic()
    os.environ["NOBODY_HOME"] = str(home)
    shutil.copytree(desk, home / "policies")
    good = (home / "policies/privacy.yaml").read_text(encoding="utf-8").replace("separate_from_source: true", "separate_from_source: true, no_step_back: true")
    (home / "policies/privacy.yaml").write_text(good, encoding="utf-8")
    lesser = good.replace("  - customers.phone\n", "").replace("reviewed: [", "reviewed: [customers.phone, ")
    (home / "policies/lesser.yaml").write_text(lesser, encoding="utf-8")
    (home / "policies/gone.yaml").write_text(good.replace("source: desk-prod", "source: no-such-machine"), encoding="utf-8")
    service = serve.Service(jobs=home / "jobs", policies=home / "policies", key=home / "proof.key", programs=Path(os.environ["NOBODY_PROGRAMS"]), home=home)
    server = serve.serve(service, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    service.runner.watch()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    api = Nobody(service.all, url)

    def expect(what: str, met: object, told: object = "") -> None:
        passed.append(bool(met))
        print("ok    " if met else "FAILED", f"{time.monotonic() - began:5.0f} s ", what, "" if met else str(told)[:1500], flush=True)

    def schedule() -> dict:
        return next(s for s in api.schedules()["schedules"] if s["name"] == "try")

    def until(met, seconds: int) -> dict:
        ends = time.monotonic() + seconds
        while not met(told := schedule()) and time.monotonic() < ends:
            time.sleep(1)
        return told

    def there() -> set[str]:
        return {t.id for kind in (client.machine, client.disk, client.point, client.network) for t in kind.list()}

    before = there()
    api.add_schedule(name="try", what="make", when="1d", policy="gone", retries=1)
    api.pause_schedule("try")
    api.now_schedule("try")
    time.sleep(3)
    expect("a paused schedule does nothing", not schedule()["runs"], schedule())
    api.resume_schedule("try")
    api.now_schedule("try")
    told = until(lambda s: s["runs"], 60)
    expect("resumed, its job fails, and it is to be tried again in a minute", told["tries"] == 1 and told["next"] - time.time() < 61, told)
    told = until(lambda s: len(s["runs"]) > 1, 90)
    expect("it is tried again once, and then not", len(told["runs"]) == 2 and told["tries"] == 0 and told["next"] - time.time() > 3600, told)

    job = api.wait(api.make("privacy", key="first")["job"])
    expect("Python: a job is made and released", job["released"], job)
    expect("the same key is the same job", api.make("privacy", key="first")["job"] == job["job"])
    expect("its PDF, evidence and map are read", api.job_pdf(job["job"])[:5] == b"%PDF-" and api.job_evidence(job["job"]) and api.job_map(job["job"]))
    try:
        api.open("job-0000000000")
        expect("what is not there is an error", False)
    except NobodyError as why:
        expect("what is not there is an error", why.status == 404, why)

    (home / "try.ts").write_text(TYPESCRIPT % (SDK / "typescript/nobody.ts"), encoding="utf-8")
    done = subprocess.run(["node", home / "try.ts", service.all, url, job["job"]], capture_output=True, text=True, timeout=200)
    expect("TypeScript: its copy is opened and closed, the files are read", done.stdout.split() == ["%PDF-", "true", "true", "0", "true"], done)

    command = home / "nobody"
    command.write_text(f'#!/bin/sh\nexec {sys.executable} -m nobody --jobs {home}/jobs "$@"\n', encoding="utf-8")
    command.chmod(0o755)
    Path(rust).chmod(0o755)
    done = subprocess.run([rust, home / "policies/lesser.yaml"], capture_output=True, text=True, timeout=400, env=os.environ | {"NOBODY": str(command)})
    expect("Rust: a job that leaves a column out is refused, as the last one was checked better", done.returncode == 1 and "no longer in the policy: customers.phone" in done.stdout, done)

    api.remove_copy(job["job"])
    left = there() - before
    expect("nothing is left", not left, left)
    server.shutdown()
    return all(passed)


if __name__ == "__main__":
    with virtax.Client() as asking:
        good = main(asking, Path(sys.argv[1]), sys.argv[2])
    print("PASSED" if good else "FAILED")
    sys.exit(not good)
