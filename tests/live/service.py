"""The service as a team uses it, over HTTP on real virtax: people with their own tokens and rights, an environment, rules, a
schedule that runs by itself, a job that waits for another, workspaces, an agent's fix, an approval, a page, a PDF.

Run where virtax runs, from the engine's folder:   PYTHONPATH=. python ../tests/live/service.py ../examples/desk
It has a folder of its own, and removes all it makes.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import virtax
from product import REPAIR

from nobody import serve


def main(client: virtax.Client, policies: Path) -> bool:
    home, passed, began = Path(tempfile.mkdtemp()), [], time.monotonic()
    os.environ["NOBODY_HOME"] = str(home)
    service = serve.Service(jobs=home / "jobs", policies=policies, key=home / "proof.key", programs=Path(os.environ["NOBODY_PROGRAMS"]), home=home)
    server = serve.serve(service, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    service.runner.watch()

    def ask(method: str, path: str, body: dict | None = None, token: str | None = None) -> tuple[int, dict]:
        head = {"Authorization": f"Bearer {token or service.all}"}
        request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/v1{path}", json.dumps(body).encode() if body is not None else None, head, method=method)
        try:
            with urllib.request.urlopen(request, timeout=300) as got:
                code, said = got.status, got.read()
        except urllib.error.HTTPError as why:
            code, said = why.code, why.read()
        try:
            return code, json.loads(said)
        except ValueError:
            return code, {"bytes": said}

    def expect(what: str, met: object, told: object = "") -> None:
        passed.append(bool(met))
        print("ok    " if met else "FAILED", f"{time.monotonic() - began:5.0f} s ", what, "" if met else str(told)[:1500], flush=True)

    def until(path: str, met, seconds: int) -> dict:
        ends = time.monotonic() + seconds
        while not met(told := ask("GET", path)[1]) and time.monotonic() < ends:
            time.sleep(1)
        return told

    def there() -> set[str]:
        return {t.id for kind in (client.machine, client.disk, client.point, client.network) for t in kind.list()}

    before = there()
    dev, agent, lead = (service.people.add(name, role) for name, role in (("dev", "developer"), ("bot", "agent"), ("lead", "reviewer")))
    code, told = ask("POST", "/people", {"name": "new", "role": "developer"})
    expect("an administrator invites somebody, and a developer cannot", code == 201 and ask("POST", "/people", {"name": "x", "role": "admin"}, dev)[0] == 403, told)
    code, told = ask("GET", "/machines")
    expect("virtax's machines are found", code == 200 and any(m["source"] == "desk-prod" for m in told["machines"]), told)
    code, told = ask("POST", "/environments", {"name": "desk", "source": "desk-prod", "policy": "privacy"})
    expect("an environment is added", code == 201, told)
    code, told = ask("POST", "/schedules", {"name": "watch", "what": "look", "when": "1h"})
    code, told = ask("POST", "/schedules/watch/now", {})
    told = until("/environments/desk", lambda e: e.get("seen"), 60)
    expect("a schedule looks at it by itself", told.get("seen") and str(told["health"]["health"]).startswith("healthy"), told)
    code, told = ask("PUT", "/rules/most_hours", {"value": "1"})
    refused = ask("POST", "/jobs", {"policy": "privacy"})
    job = refused[1].get("job", "")
    told = until(f"/jobs/{job}", lambda j: j.get("result") not in (None, "running", "waiting"), 30) if job else refused[1]
    expect("a policy that breaks a rule makes no copy", not told.get("released"), (refused, told))
    ask("PUT", "/rules/most_hours", {"value": "off"})

    code, told = ask("POST", "/jobs", {"policy": "privacy", "name": "desk-copy"})
    first = told.get("job", "")
    expect("a job starts", code == 202, told)
    code, told = ask("POST", "/jobs", {"policy": "privacy", "wait": True})
    second = told.get("job", "")
    expect("a second one waits for it", code in (200, 202), told)
    told = until(f"/jobs/{first}", lambda j: j.get("result") not in (None, "running"), 300)
    expect("the first is verified", told.get("released"), told.get("why", told))
    started = until(f"/jobs/{second}", lambda j: len(j.get("stages", [])) > 1, 60)
    expect("then the second begins by itself", started.get("stages"), started)
    expect("and is stopped", ask("DELETE", f"/jobs/{second}")[0] == 202)
    told = until(f"/jobs/{second}", lambda j: j.get("cleared"), 90)
    expect("and cleared up", told.get("cleared") and not told["released"], told)

    for what, needs in (("map", "before"), ("evidence", None), ("report", "bytes"), ("pdf", "bytes")):
        code, told = ask("GET", f"/jobs/{first}/{what}", token=dev)
        expect(f"a developer reads its {what}", code == 200 and (not needs or told.get(needs)), told)
    code, told = ask("POST", "/workspaces", {"name": "mine", "copy": "desk-copy", "hours": 1}, dev)
    expect("a developer makes a workspace", code == 201 and told["owner"] == "dev", told)
    expect("which another does not see", ask("GET", "/workspaces/mine", token=agent)[0] in (403, 404, 409))
    code, told = ask("POST", "/workspaces/mine/run", {"script": "echo $((6 * 7))"}, dev)
    expect("and works in it", code == 200 and told["out"].strip() == "42", told)
    code, told = ask("POST", "/workspaces/mine/check", {}, dev)
    expect("the bug is in it", code == 200 and told["bug"] == "present", told)
    code, told = ask("POST", "/workspaces/mine/online", {"on": True}, dev)
    expect("a developer cannot let it online", code == 409 and "only an operator" in str(told), (code, told))
    code, told = ask("POST", "/fixes", {"name": "repair", "copy": first, "script": REPAIR}, agent)
    expect("an agent proposes a fix", code == 201, told)
    code, told = ask("POST", "/fixes/repair/try", {}, agent)
    expect("it works", code == 200 and told["fixes"][0]["result"] == "works", told)
    expect("the agent cannot accept it", ask("POST", "/fixes/repair/accept", {}, agent)[0] == 403)
    code, told = ask("POST", "/fixes/repair/accept", {"why": "tried"}, lead)
    expect("a reviewer does", code == 200 and told["state"] == "accepted", told)
    code, told = ask("GET", "/audit")
    expect("all of it is in the log, which is whole", code == 200 and told["whole"] and len(told["entries"]) > 8, told)
    code, told = ask("DELETE", "/workspaces/mine", token=dev)
    expect("the workspace is removed", code == 200, told)
    code, told = ask("DELETE", "/copies/desk-copy")
    expect("the copy is archived", code == 200, told)
    subprocess.run([sys.executable, "-m", "nobody", "recover"], check=True, capture_output=True)
    expect("nothing is left", there() == before, there() - before)
    server.shutdown()
    return all(passed)


if __name__ == "__main__":
    with virtax.Client() as asking:
        good = main(asking, Path(sys.argv[1]).resolve())
    print("PASSED" if good else "FAILED")
    sys.exit(0 if good else 1)
