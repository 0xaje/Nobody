"""What people do with a copy, on real virtax from one end to the other: an environment, a kept machine, a copy from it, an
incident, workspaces, stand-ins for outside services, fixes side by side, an agent, a PDF, an attack on the signed file.

Run where virtax runs, from the engine's folder:   PYTHONPATH=. python ../tests/live/product.py ../examples/desk/privacy.yaml
It has a folder of its own, and removes all it makes. The machine in the policy is only read.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPAIR = r"""set -e
sed -i "s/json.loads(details)\['subject'\]/json.loads(details).get('subject', '')/" /desk/desk.py
for p in /proc/[0-9]*; do [ "$(tr '\0' ' ' <$p/cmdline 2>/dev/null)" != "python3 /desk/desk.py " ] || kill ${p#/proc/}; done
sleep 1
for _ in $(seq 50); do ! python3 /desk/ask.py GET /health </desk/api-token >/dev/null 2>&1 || exit 0; sleep 0.2; done; exit 1
"""
NOTHING = "true\n"
BREAKS = "mv /desk/desk.py /desk/gone.py; for p in /proc/[0-9]*; do [ \"$(tr '\\0' ' ' <$p/cmdline 2>/dev/null)\" != 'python3 /desk/desk.py ' ] || kill ${p#/proc/}; done; sleep 1\n"
SECURE = """import smtplib, ssl, urllib.request
print(urllib.request.urlopen("https://api.pay.example/v1/charge", b"{}", timeout=5).status)
with smtplib.SMTP("mail.example.com", 587, timeout=5) as post:
    post.starttls(context=ssl.create_default_context())
    post.sendmail("a@example.com", ["b@example.com"], "Subject: x\\n\\nno one reads this")
print("sent")"""
SENDS = """
import smtplib, socket, urllib.request
with smtplib.SMTP('mail.example.com', 25, timeout=10) as mail:
    mail.sendmail('shop@example.com', ['a@example.com', 'b@example.com'], 'Subject: hello\\r\\n\\r\\nno one reads this')
print(urllib.request.urlopen(urllib.request.Request('http://api.pay.example/charge', b'{}', method='POST'), timeout=10).status)
"""


def main(path: Path) -> bool:
    home, passed = Path(tempfile.mkdtemp()), []
    source = next(line.split(": ")[1].strip() for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("source: "))

    def nobody(*what: str, given: str = "", person: str = "ada", role: str = "admin") -> tuple[int, dict]:
        env = os.environ | {"NOBODY_PERSON": person, "NOBODY_ROLE": role, "NOBODY_HOME": str(home)}
        done = subprocess.run([sys.executable, "-m", "nobody", "--json", *what], capture_output=True, text=True, check=False, env=env, input=given)
        try:
            return done.returncode, json.loads(done.stdout)
        except ValueError:
            return done.returncode, {"why": done.stderr[-1500:]}

    def expect(what: str, met: object, told: object = "") -> None:
        passed.append(bool(met))
        print("ok    " if met else "FAILED", f"{time.monotonic() - began:5.0f} s ", what, "" if met else told, flush=True)

    began = time.monotonic()
    try:
        code, told = nobody("env", "discover")
        expect("virtax's machines are found", code == 0 and any(m["source"] == source for m in told["machines"]), told)
        code, told = nobody("env", "add", "desk", "--source", source, "--policy", str(path), "--project", "help")
        expect("an environment is added", code == 0, told)
        code, told = nobody("env", "look", "desk")
        code, told = nobody("env", "show", "desk")
        expect("it is asked how it is", code == 0 and str(told["health"]["health"]).startswith("healthy") and told["seen"][-1]["stores"], told)
        code, told = nobody("capture", "new", "monday", source, "--hours", "2")
        expect("the machine is kept as it is now", code == 0, told)
        code, told = nobody("incident", "new", "stuck", "--title", "An export never ends", "--source", source, "--policy", str(path))
        expect("an incident is opened", code == 0, told)
        code, told = nobody("make", "--policy", str(path), "--capture", "monday", "--incident", "stuck", "--name", "desk-monday")
        job = told.get("job", "")
        expect("a copy from the kept machine is verified", code == 0 and told["released"], told.get("why", told))
        if code:
            return False
        code, told = nobody("copy", "show", "desk-monday")
        expect("the library knows where it is from", code == 0 and told["lineage"]["capture"] == "monday" and told["job"] == job, told)
        code, told = nobody("incident", "show", "stuck")
        expect("the incident has the copy", code == 0 and job in told["copies"], told)
        pages = json.loads((home / "jobs" / f"{job}.map").read_text(encoding="utf-8")) if (home / "jobs" / f"{job}.map").exists() else {}
        expect("there is a map of its memory, before and after", pages.get("before", {}).get("pages_matched") and not pages["after"]["pages_matched"], list(pages))

        code, told = nobody("workspace", "new", "mine", "--from", "desk-monday", "--hours", "1")
        expect("a workspace is made", code == 0 and told["machine"], told)
        code, told = nobody("workspace", "check", "mine")
        expect("the app works in it and the bug is there", code == 0 and told["bug"] == "present" and told["health"].startswith("healthy"), told)
        code, told = nobody("workspace", "run", "mine", "--script", "-", given="cd /desk && echo here >note")
        code, told = nobody("workspace", "run", "mine", "--script", "-", given="pwd; cat note")
        expect("its shell stays in the folder", code == 0 and told["out"].split() == ["/desk", "here"], told)
        code, told = nobody("workspace", "save", "mine", "before")
        code, told = nobody("workspace", "run", "mine", "--script", "-", given="echo changed >/desk/note")
        code, told = nobody("workspace", "back", "mine", "before")
        code, told = nobody("workspace", "run", "mine", "--script", "-", given="cat /desk/note")
        expect("it goes back to a saved moment", code == 0 and told["out"].strip() == "here", told)
        expect("and the bug is still in its memory", nobody("workspace", "check", "mine")[1].get("bug") == "present")
        code, told = nobody("workspace", "clone", "mine", "second")
        expect("a second one is made of it", code == 0, told)
        code, told = nobody("workspace", "sleep", "second")
        refused = nobody("workspace", "run", "second", "--script", "-", given="true")[0]
        code, told = nobody("workspace", "wake", "second")
        expect("it sleeps and wakes", refused == 1 and code == 0 and nobody("workspace", "check", "second")[1].get("bug") == "present", told)
        code, told = nobody("workspace", "size", "second", "--cpus", "1")
        expect("its size changes", code == 0 and told["cpus"] == 1, told)

        code, told = nobody("workspace", "standin", "mine", "mail.example.com:25=mail", "api.pay.example:80=web", "api.pay.example:443=web", "mail.example.com:587=mail")
        expect("stand-ins take the place of two services, with TLS and without", code == 0 and told["stand_ins_trusted"], told)
        code, told = nobody("workspace", "run", "mine", "--script", "-", given=f"python3 - <<'X'\n{SENDS}\nX\n(python3 -c \"import socket; socket.create_connection(('203.0.113.5', 443), 30)\" >/dev/null 2>&1 &) ; sleep 1")
        expect("the app's mail and payment are taken", code == 0 and told["out"].strip() == "200", told)
        code, told = nobody("workspace", "traffic", "mine")
        kinds = sorted(s["kind"] for s in told.get("sent", []))
        secure = nobody("workspace", "run", "mine", "--script", "-", given=f"python3 - <<'X'\n{SECURE}\nX")[1]
        taken = [(s["kind"], s["tls"]) for s in nobody("workspace", "traffic", "mine")[1]["sent"]][-2:]
        expect("over TLS too, and the app believes the certificate", secure["out"].split() == ["200", "sent"] and taken == [("web", True), ("mail", True)], (secure, taken))
        expect("both are seen, with what it tries in vain", code == 0 and kinds == ["mail", "web"] and "203.0.113.5" in str(told["trying"]) and "no one reads" not in str(told), told)

        code, told = nobody("workspace", "new", "robot", "--from", "desk-monday", "--hours", "1", "--agent", person="bot", role="agent")
        expect("an agent gets its own", code == 0 and told["owner"] == "bot" and told["agent"], told)
        code, told = nobody("workspace", "online", "robot", "on")
        expect("which nobody can let online", code == 1, told)
        for name, script in (("repair", REPAIR), ("nothing", NOTHING), ("breaks", BREAKS)):
            code, told = nobody("fix", "add", name, "--copy", job, "--incident", "stuck", given=script, person="bot", role="agent")
        code, told = nobody("incident", "compare", "stuck")
        results = {f["name"]: f["result"] for f in told.get("fixes", [])}
        expect("three fixes side by side: one works", results == {"repair": "works", "nothing": "the bug is still there", "breaks": "broke the app"}, told)
        expect("who wrote it cannot accept it", nobody("fix", "accept", "repair", person="bot")[0] == 1)
        expect("one that does not work is not accepted", nobody("fix", "accept", "nothing")[0] == 1)
        code, told = nobody("fix", "accept", "repair")
        expect("somebody else accepts it", code == 0 and told["state"] == "accepted", told)
        code, told = nobody("fix", "again")
        expect("accepted fixes are tried again", code == 0, told)

        code, told = nobody("resources", "show")
        expect("what is used is told", code == 0 and told["workspaces"] == 3 and told["memory"] > 0, told)
        code, told = nobody("challenge", "run", job)
        expect("the signed file is attacked, and stands", code == 0 and told["stood"], told)
        proof = home / "jobs" / f"{job}.proof"
        code, told = nobody("report", str(proof), "--out", str(home / "one.pdf"))
        expect("a PDF is made of it", code == 0 and (home / "one.pdf").read_bytes()[:5] == b"%PDF-", told)
        code, told = nobody("incident", "export", "stuck", "--out", str(home / "stuck.zip"))
        expect("the incident is exported", code == 0 and (home / "stuck.zip").stat().st_size > 500, told)
        code, told = nobody("audit")
        expect("the log is whole", code == 0 and told["whole"], told)
    finally:
        for name in ("mine", "second", "robot"):
            nobody("workspace", "remove", name)
        nobody("capture", "remove", "monday")
        code, told = nobody("copy", "archive", "desk-monday")
        nobody("recover")
        code, told = nobody("workspace", "list")
        expect("nothing is left", not told.get("workspaces") and not nobody("capture", "list")[1].get("captures") and not nobody("copy", "list")[1].get("copies"), told)
    return all(passed)


if __name__ == "__main__":
    good = main(Path(sys.argv[1]).resolve())
    print("PASSED" if good else "FAILED")
    sys.exit(0 if good else 1)
