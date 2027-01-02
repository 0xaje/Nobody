"""Connected machines as one application: copied together, with what waits in Redis counted, then opened together on one sealed
network, where the one still works with the other. And a group of which one is missing, or is of another time, does not open.

Run where virtax runs, from the engine's folder, with both machines there (examples/shop/up.sh, cache.sh and connect.sh):
    PYTHONPATH=. python ../tests/live/group.py POLICY_ONE POLICY_TWO
POLICY_ONE has a `together` check, which asks the other machine for something.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import virtax

from nobody import policy
from nobody.cluster import Guest


def main(client: virtax.Client, one: Path, two: Path) -> bool:
    home, passed, began = Path(tempfile.mkdtemp()), [], time.monotonic()

    def nobody(*what: str) -> tuple[int, dict]:
        env = os.environ | {"NOBODY_PERSON": "ada", "NOBODY_ROLE": "admin", "NOBODY_HOME": str(home)}
        done = subprocess.run([sys.executable, "-m", "nobody", "--json", *what], capture_output=True, text=True, check=False, env=env)
        try:
            return done.returncode, json.loads(done.stdout)
        except ValueError:
            return done.returncode, {"why": done.stderr[-1500:]}

    def expect(what: str, met: object, told: object = "") -> None:
        passed.append(bool(met))
        print("ok    " if met else "FAILED", f"{time.monotonic() - began:5.0f} s ", what, "" if met else told, flush=True)

    def there() -> set[str]:
        return {t.id for kind in (client.machine, client.disk, client.point, client.network) for t in kind.list()}

    before = there()
    code, told = nobody("together", str(one), str(two))
    expect("both are verified", code == 0 and len(told["jobs"]) == 2, told)
    proofs = [str(p) for p in sorted((home / "jobs").glob("*.proof"))]
    if code:
        return False
    queues = [s["state"].get("queues") for p in proofs for s in json.loads(Path(p).with_suffix(".json").read_text(encoding="utf-8"))["stages"] if s.get("state", "") not in ("", "done") and isinstance(s["state"], dict)]
    expect("what waits in Redis was counted", any(q and q.get("list entries") for q in queues), queues)
    now = there()
    code, told = nobody("open", proofs[0], proofs[0])
    expect("one of them twice is not the group", code == 1 and "not all the copies" in str(told.get("why")), told)
    expect("and nothing was started", there() == now, there() - now)
    code, told = nobody("open", *proofs)
    expect("both open", code == 0 and len(told["machines"]) == 2, told)
    asked, answers = policy.load(one), []
    for machine in told.get("machines", []):
        # Only the machine of the first policy has the other's token.
        done = Guest(client, machine).run(["bash", "-s"], (one.parent / asked.together).read_bytes(), seconds=60)
        answers.append((done.code, done.text.strip()[:200]))
    expect("the one works with the other, on their own network", any(code == 0 for code, _ in answers), answers)
    sealed = [client.machine.get(m) for m in told.get("machines", [])]
    networks = {str(d.network) for m in sealed for d in m.shape.devices if isinstance(d, virtax.NetDevice)}
    egress = [d.egress for m in sealed for d in m.shape.devices if isinstance(d, virtax.NetDevice)]
    expect("which is one, and has no way out", len(networks) == 1 and not any(egress), (networks, egress))
    expect("both close", nobody("close", str(told.get("job")))[0] == 0 and there() == now, there() - now)
    for proof in proofs:
        nobody("copy", "archive", Path(proof).stem)
    nobody("recover")
    expect("nothing is left", there() == before, there() - before)
    return all(passed)


if __name__ == "__main__":
    with virtax.Client() as asking:
        good = main(asking, *(Path(p).resolve() for p in sys.argv[1:3]))
    print("PASSED" if good else "FAILED")
    sys.exit(0 if good else 1)
