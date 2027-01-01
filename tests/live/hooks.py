"""Webhooks on a real copy: the service is told nothing, and still every step of a job started by the command arrives, signed,
once and in order, also when the receiver is down at first and the service is started again in between.

Run where virtax runs, from the engine's folder:   PYTHONPATH=. python ../tests/live/hooks.py POLICY
"""

from __future__ import annotations

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "sdk/python"))
from nobody_client import webhook  # noqa: E402

from nobody.release import signed  # noqa: E402

GOT: list[tuple[dict, bytes]] = []


class Receiver(http.server.BaseHTTPRequestHandler):
    up = False

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if Receiver.up:
            GOT.append((dict(self.headers), body))
        self.send_response(204 if Receiver.up else 503)
        self.end_headers()

    def log_message(self, *_: object) -> None:
        pass


def main(path: Path) -> bool:
    folder, passed = Path(tempfile.mkdtemp()), []
    env = os.environ | {"NOBODY_HOME": str(folder), "NOBODY_PERSON": "ada"}
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def nobody(*what: str, person: str = "ada") -> dict:
        done = subprocess.run([sys.executable, "-m", "nobody", "--json", *what], capture_output=True, text=True, check=False, env=env | {"NOBODY_PERSON": person})
        return json.loads(done.stdout or "{}") | {"code": done.returncode}

    def service() -> subprocess.Popen:
        return subprocess.Popen([sys.executable, "-m", "nobody", "serve", "--policies", str(path.parent), "--port", "8799"], env=env, stdout=subprocess.DEVNULL)

    def expect(what: str, met: bool, told: object = "") -> None:
        passed.append(met)
        print("ok    " if met else "FAILED", what, "" if met else told, flush=True)

    def arrived() -> list[str]:
        return [json.loads(body)["type"] for _, body in GOT]

    def wait(count: int, seconds: float) -> None:
        ends = time.monotonic() + seconds
        while len(GOT) < count and time.monotonic() < ends:
            time.sleep(0.3)

    secret = nobody("hook", "add", "test", f"http://127.0.0.1:{server.server_address[1]}/")["secret"]
    running = service()
    try:
        made = nobody("make", "--policy", str(path))
        expect("a copy is made by the command, not by the service", made["code"] == 0, made)
        time.sleep(4)
        expect("the receiver is down, and nothing is taken as sent", not GOT and not [s for s in nobody("hook", "list")["hooks"] if s["last"]])
        Receiver.up = True
        wait(1, 45)
        expect("it is up, and the message comes", arrived() == ["job.verified"], arrived())
        running.terminate()
        running.wait(10)
        opened = nobody("open", made["proof"])
        expect("the copy opens while the service is down", opened["code"] == 0, opened)
        running = service()
        wait(2, 20)
        nobody("close", opened["job"])
        wait(3, 20)
        nobody("revoke", made["job"])
        wait(4, 20)
        time.sleep(5)
        expect("each step came once, in order", arrived() == ["job.verified", "copy.opened", "copy.closed", "copy.revoked"], arrived())
        told = [webhook(secret, headers, body) for headers, body in GOT[1:]]
        expect("signed, and about these jobs", [t["data"]["job"] for t in told] == [opened["job"], opened["job"], made["job"]], told)
        proof = signed(Path(made["proof"]))
        sent = b"".join(body for _, body in GOT).decode()
        expect("no address or digest of the copy goes out", proof["artifact"]["point"] not in sent and "sha256" not in sent)
    finally:
        running.terminate()
        nobody("hook", "remove", "test")
    return all(passed)


if __name__ == "__main__":
    good = main(Path(sys.argv[1]))
    print("PASSED" if good else "FAILED")
    sys.exit(0 if good else 1)
