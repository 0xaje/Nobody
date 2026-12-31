#!/bin/bash
# After one export has died, every later one waits for ever. Prints "present" or "absent". It starts an export, so Nobody
# runs it only in throwaway forks.
set -euo pipefail
ask() { python3 /desk/ask.py "$@" </desk/api-token; }
ask POST /export >/dev/null
for _ in $(seq 20); do said=$(ask GET /export); [ "$said" != '200 "finished"' ] || break; sleep 0.2; done
case $said in
'200 "finished"') echo absent ;;
'200 "waiting"') echo present ;;
*) echo "the export ended in an unknown way" >&2; exit 2 ;;
esac
