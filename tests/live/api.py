"""The HTTP API on real virtax, used as a client would: start and stop a job, make a copy, verify, open, close and revoke it.

Run where virtax runs, from the engine's folder, with the shop that privacy.yaml names:
    PYTHONPATH=. python ../tests/live/api.py ../examples/shop
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import virtax

from nobody import serve


def main(client: virtax.Client, policies: Path) -> bool:
    folder, passed = Path(tempfile.mkdtemp()), []
    service = serve.Service(jobs=folder / "jobs", policies=policies, key=folder / "proof.key", programs=Path(os.environ["NOBODY_PROGRAMS"]), home=folder)
    server = serve.serve(service, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def ask(method: str, path: str, body: dict | None = None, *, token: str | None = None, key: str | None = None) -> tuple[int, bytes]:
        head = {"Authorization": f"Bearer {token or service.all}"} | ({"Idempotency-Key": key} if key else {})
        request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/v1{path}", json.dumps(body).encode() if body else None, head, method=method)
        try:
            with urllib.request.urlopen(request, timeout=300) as got:
                return got.status, got.read()
        except urllib.error.HTTPError as why:
            return why.code, why.read()

    def expect(what: str, met: bool, told: object = "") -> None:
        passed.append(met)
        print("ok    " if met else "FAILED", what, "" if met else told, flush=True)

    def there() -> set[str]:
        return {t.id for kind in (client.machine, client.disk, client.point, client.network) for t in kind.list()}

    def until(job: str, met, seconds: int) -> dict:
        ends = time.monotonic() + seconds
        while not met(told := json.loads(ask("GET", f"/jobs/{job}")[1])) and time.monotonic() < ends:
            time.sleep(0.5)
        return told

    before = there()
    code, said = ask("POST", "/jobs", {"policy": "privacy"}, key="first")
    first = json.loads(said).get("job", "")
    expect("a job starts", code == 202, said)
    expect("the same key is the same job", ask("POST", "/jobs", {"policy": "privacy"}, key="first")[0] == 200)
    expect("a second one has to wait", ask("POST", "/jobs", {"policy": "privacy"})[0] == 409)
    until(first, lambda j: any(s["stage"] == "clean" for s in j["stages"]), 90)
    expect("the reading token cannot stop it", ask("DELETE", f"/jobs/{first}", token=service.read)[0] == 403)
    expect("it stops", ask("DELETE", f"/jobs/{first}")[0] == 202)
    service.running[f"{first}-recover"].wait(90)
    told = json.loads(ask("GET", f"/jobs/{first}")[1])
    expect("stopped, it has released nothing", told["result"] == "interrupted" and not told["released"] and told["cleared"], told)
    expect("and has left nothing", there() == before, there() - before)

    second = json.loads(ask("POST", "/jobs", {"policy": "privacy"})[1])["job"]
    told = until(second, lambda j: j["result"] != "running", 300)
    service.running[second].wait(60)
    expect("a whole job is verified", told["result"] == "verified" and told["released"], told.get("why"))
    expect("its signed file allows a release", json.loads(ask("GET", f"/jobs/{second}/verify", token=service.read)[1])["release"])
    expect("its report is a page", b"Verified" in ask("GET", f"/jobs/{second}/report")[1])
    code, said = ask("POST", f"/jobs/{second}/open")
    opened = json.loads(said)
    expect("the copy opens", code == 200 and opened["opened"] in there(), said)
    code, said = ask("POST", f"/jobs/{opened.get('job')}/close")
    expect("and closes", code == 200 and opened["opened"] not in there(), said)
    expect("it is revoked", ask("POST", f"/jobs/{second}/revoke")[0] == 200)
    expect("and opens no more", ask("POST", f"/jobs/{second}/open")[0] == 409)
    artifact = json.loads(ask("GET", f"/jobs/{second}/proof")[1].rstrip(b"\n").rpartition(b"\n")[0])["artifact"]
    client.point.remove(artifact["point"])
    expect("nothing is left behind", there() == before, there() - before)
    server.shutdown()
    return all(passed)


if __name__ == "__main__":
    with virtax.Client() as asking:
        good = main(asking, Path(sys.argv[1]))
    print("PASSED" if good else "FAILED")
    sys.exit(0 if good else 1)
