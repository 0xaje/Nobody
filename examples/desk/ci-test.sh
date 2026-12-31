#!/usr/bin/env bash
# What a CI job runs for the help desk (ci/run.py), in a sealed copy: puts this repository's desk.py in place, starts it,
# writes a ticket that breaks an export, and looks whether the next export still works. NO_FIX=1 leaves out fix.patch, and
# then it has to fail.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
inside() { vx machine exec "${NOBODY_MACHINE:?}" -- "$@"; }
program=$(mktemp); trap 'rm -f "$program"' EXIT
cp "$here/inside/desk.py" "$program"
[ -n "${NO_FIX:-}" ] || patch -s "$program" "$here/fix.patch"
inside bash -c 'printf %s "$0" | base64 -d >/desk/desk.new && mv /desk/desk.new /desk/desk.py' "$(base64 -w0 "$program")"
inside bash -c '
    ask() { python3 /desk/ask.py "$@" </desk/api-token; }
    for p in /proc/[0-9]*; do
        [ "$(tr "\0" " " <"$p/cmdline" 2>/dev/null)" != "python3 /desk/desk.py " ] || kill "${p#/proc/}"
    done
    sleep 1
    for _ in $(seq 50); do ! ask GET /health >/dev/null 2>&1 || break; sleep 0.2; done
    python3 -c "import sqlite3; d = sqlite3.connect(\"/desk/desk.db\"); d.execute(\"INSERT INTO tickets(customer, details) VALUES (1, ?)\", (\"{}\",)); d.commit()"
    ask POST /export >/dev/null; sleep 1'
said=$(inside bash /desk/checks/bug.sh)
echo "the bug is $said"
[ "$said" = absent ]
