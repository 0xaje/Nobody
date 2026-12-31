"""What a proof of a verified job is worth: changed, expired, revoked and mismatched ones must open nothing.

Run where virtax runs, from the engine's folder, with the proof of a copy that is still there:
    PYTHONPATH=. python ../tests/live/proof.py PROOF POLICY
"""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path

import virtax

from nobody.cluster import Guest
from nobody.release import signed

PROGRAMS = Path(os.environ.get("NOBODY_PROGRAMS", "/usr/local/bin"))
KEY = Path.home() / ".nobody" / "proof.key"


def nobody(*what: str) -> tuple[int, str]:
    done = subprocess.run([sys.executable, "-m", "nobody", *what], capture_output=True, text=True, check=False)
    return done.returncode, (done.stdout + done.stderr).strip()


def judged(proof: bytes, *more: str) -> int:
    with tempfile.NamedTemporaryFile(suffix=".proof") as file:
        file.write(proof)
        file.flush()
        return subprocess.run([PROGRAMS / "nobody-proof", "verify", file.name, "--trust", f"{KEY}.pub", *more], capture_output=True, check=False).returncode


def main(client: virtax.Client, path: Path, policy: str) -> bool:
    proof, evidence, passed = path.read_bytes(), signed(path), []

    def expect(what: str, met: bool, told: object = "") -> None:
        passed.append(met)
        print("ok    " if met else "FAILED", what, "" if met else told, flush=True)

    def machines() -> set[str]:
        """And everything else that something could be left behind as."""
        return {t.id for kind in (client.machine, client.disk, client.point, client.network) for t in kind.list()}

    expect("the proof allows a release", nobody("proof", "verify", str(path), "--policy", policy)[0] == 0)
    places = {0, len(proof) - 1, *random.sample(range(len(proof)), 300)}
    changed = [judged(proof[:at] + bytes([proof[at] ^ 1]) + proof[at + 1 :]) for at in places]
    expect(f"one byte changed, at {len(places)} places: never genuine", set(changed) == {1}, set(changed))
    expect("expired: no release", judged(proof, "--at", str(evidence["expires_at"])) == 3)
    expect("another policy: no release", judged(proof, "--policy", "0" * 64) == 3)

    before = machines()
    code, said = nobody("open", str(path))
    expect("a verified copy opens", code == 0, said)
    if code == 0:
        guest = Guest(client, said)
        expect("and runs", guest.run(["true"]).code == 0)
        client.machine.stop(said, force=True, wait=True)
        network = next(d.network for d in client.machine.get(said).shape.devices if isinstance(d, virtax.NetDevice))
        client.machine.remove(said, disks="all")
        client.network.remove(network)

    # As if one with the key had signed for another copy: the artifact itself is still compared.
    for what in ("config", "memory", "disk"):
        other = json.loads(json.dumps(evidence))
        wrong = "0" * 64
        match what:
            case "config":
                other["artifact"]["config"] = wrong
            case "memory":
                other["artifact"]["memory"]["digest"] = other["checks"]["memory"]["digest"] = wrong
            case "disk":
                other["artifact"]["disks"][0]["digest"] = other["checks"]["disks"][0]["digest"] = wrong
        done = subprocess.run([PROGRAMS / "nobody-proof", "sign", KEY], input=json.dumps(other).encode(), capture_output=True, check=True)
        with tempfile.NamedTemporaryFile(suffix=".proof") as file:
            file.write(done.stdout)
            file.flush()
            code, said = nobody("open", file.name)
        expect(f"signed for another {what}: not opened", code == 1 and "not" in said and machines() == before, said)

    nobody("revoke", evidence["job"])
    code, said = nobody("open", str(path))
    expect("revoked: not opened", code == 3 and "revoked" in said, said)
    expect("nothing is left behind", machines() == before)
    return all(passed)


if __name__ == "__main__":
    with virtax.Client() as asking:
        good = main(asking, Path(sys.argv[1]), sys.argv[2])
    print("PASSED" if good else "FAILED")
    sys.exit(0 if good else 1)
