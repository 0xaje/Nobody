"""What a policy can ask for beyond the usual, each on real virtax: invented names of a country, the same invented person in every
copy, the machine's own identity made anew, old logs left out, checks of one's own, and nothing lost.

Run where virtax runs, from the engine's folder:   PYTHONPATH=. python ../tests/live/options.py SOURCE
SOURCE is a machine of its own that examples/desk/up.sh made. This gives it a compressed log with a customer in it, a machine id
and SSH host keys, so use no machine that matters.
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

from nobody.cluster import Cluster, Guest

SETUP = """set -e
command -v ssh-keygen >/dev/null || { apt-get update -qq; apt-get install -y -qq --no-install-recommends openssh-client; } >/dev/null 2>&1
mkdir -p /etc/ssh /var/log/desk
ls /etc/ssh/ssh_host_*_key >/dev/null 2>&1 || ssh-keygen -A >/dev/null
[ -s /etc/machine-id ] || od -An -tx1 -N16 /dev/urandom | tr -d ' \\n' >/etc/machine-id
python3 -c "
import gzip, sqlite3
mail = sqlite3.connect('/desk/desk.db').execute('SELECT email FROM customers WHERE id = 7').fetchone()[0]
gzip.open('/var/log/desk/old.log.gz', 'wt').write('signed in: ' + mail + chr(10))"
"""
LOOK = """python3 -c "
import hashlib, sqlite3
rows = sqlite3.connect('/desk/desk.db').execute('SELECT email, name, phone FROM customers ORDER BY id').fetchall()
print(len(rows), hashlib.sha256(repr(rows).encode()).hexdigest())"
cat /etc/machine-id; echo
cat /etc/ssh/ssh_host_ed25519_key.pub | cut -d' ' -f2
ls /var/log/desk | wc -l
"""


def main(client: virtax.Client, source: str) -> bool:
    home, passed, began = Path(tempfile.mkdtemp()), [], time.monotonic()
    desk = Path("../examples/desk").resolve()
    (home / "checks").mkdir()
    for script in (desk / "checks").iterdir():
        (home / "checks" / script.name).write_bytes(script.read_bytes())
    (home / "checks" / "tickets.sh").write_text("python3 /desk/ask.py GET /tickets </desk/api-token\n", encoding="utf-8")
    text = (desk / "privacy.yaml").read_text(encoding="utf-8").replace("source: desk-prod", f"source: {source}")
    plain, full = home / "plain.yaml", home / "full.yaml"
    plain.write_text(text, encoding="utf-8")
    text = text.replace("  bug: checks/bug.sh\n", "  bug: checks/bug.sh\n  also: [checks/health.sh]\n  same: [checks/tickets.sh]\n")
    text = text.replace("separate_from_source: true", "separate_from_source: true, same_state: true, no_step_back: true")
    full.write_text(text + "invent: {locale: LOCALE, repeat: true, identity: true}\ndrop: [/var/log/desk/*.gz]\nwatch: [/desk]\nmay_change: [/desk/desk.db-wal, /desk/desk.db-shm]\n".replace("LOCALE", sys.argv[2] if len(sys.argv) > 2 else "de"), encoding="utf-8")

    def nobody(*what: str) -> tuple[int, dict]:
        done = subprocess.run([sys.executable, "-m", "nobody", "--json", *what], capture_output=True, text=True, check=False, env=os.environ | {"NOBODY_HOME": str(home)})
        try:
            return done.returncode, json.loads(done.stdout)
        except ValueError:
            return done.returncode, {"why": done.stderr[-1500:]}

    def expect(what: str, met: object, told: object = "") -> None:
        passed.append(bool(met))
        print("ok    " if met else "FAILED", f"{time.monotonic() - began:5.0f} s ", what, "" if met else str(told)[:1500], flush=True)

    def there() -> set[str]:
        return {t.id for kind in (client.machine, client.disk, client.point, client.network) for t in kind.list()}

    real = Guest(client, Cluster(client).find(source).id)
    real.must("setting up", ["bash", "-s"], SETUP.encode(), seconds=180)
    was = real.must("looking", ["bash", "-s"], LOOK.encode()).decode().split()
    before = there()
    try:
        code, told = nobody("make", "--policy", str(plain))
        expect("a customer in a compressed log stops the job", code == 1 and not told["released"], told.get("why", told))
        print("       ", told.get("why"))
        seen = []
        for number in (1, 2):
            code, told = nobody("make", "--policy", str(full))
            expect(f"copy {number} with all options is verified", code == 0 and told["released"], told.get("why", told))
            if code:
                return False
            code, opened = nobody("open", told["proof"])
            expect(f"copy {number} opens", code == 0, opened)
            seen.append(Guest(client, opened["opened"]).must("looking", ["bash", "-s"], LOOK.encode()).decode().split())
            nobody("close", opened["job"])
            nobody("copy", "archive", told["job"])
        one, two = seen
        expect("200 people, and none of the real ones", one[0] == "200" and one[1] != was[1], (one[0], one[1] == was[1]))
        expect("the same invented people in both copies", one[1] == two[1])
        expect("a new machine id", one[2] != was[2] and len(one[2]) == 32, len(one[2]))
        expect("new SSH host keys", one[3] != was[3] and len(one[3]) > 40)
        expect("the old log is gone, and still in the source", one[4] == "0" and was[4] == "1", (one[4], was[4]))
        expect("the source is as it was", real.must("looking", ["bash", "-s"], LOOK.encode()).decode().split() == was)
    finally:
        # Else every other job for this machine is refused, as it should be.
        real.run(["rm", "-f", "/var/log/desk/old.log.gz"])
        nobody("recover")
        expect("nothing is left", there() == before, there() - before)
    return all(passed)


if __name__ == "__main__":
    with virtax.Client() as asking:
        good = main(asking, sys.argv[1])
    print("PASSED" if good else "FAILED")
    sys.exit(0 if good else 1)
