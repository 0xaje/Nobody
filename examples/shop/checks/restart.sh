#!/bin/bash
# Restarts listmonk alone, and waits until it answers. The bug goes away with it, which shows the bug lives in memory.
set -euo pipefail
running() { for exe in /proc/[0-9]*/exe; do case $(readlink "$exe") in /shop/listmonk*) basename "$(dirname "$exe")" ;; esac; done; }
old=$(running); [ -n "$old" ] || { echo "listmonk does not run" >&2; exit 1; }
kill -9 $old
for _ in $(seq 60); do
    new=$(running)
    if [ -n "$new" ] && [ "$new" != "$old" ] && curl -fs -o /dev/null http://127.0.0.1:9000/health; then echo "restarted"; exit 0; fi
    sleep 0.2
done
echo "listmonk did not come back" >&2; exit 1
