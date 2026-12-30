#!/bin/bash
# listmonk issue 3331: after an import fails on a malformed line, a valid import hangs until listmonk is restarted.
# Prints "present" or "absent". It starts an import, so Nobody runs it only in throwaway forks, never in the original
# or in the copy to be released. It takes a customer from the copy's own database: the bug depends on no name.
set -euo pipefail
cd /shop
row=$(mktemp); trap 'rm -f "$row"' EXIT
psql -qXAt -h 127.0.0.1 -U listmonk -c "COPY (SELECT email, name, attribs AS attributes FROM subscribers ORDER BY id LIMIT 1) TO STDOUT (FORMAT csv, HEADER)" >"$row"
[ "$(wc -l <"$row")" -eq 2 ] || { echo "no customer to try with" >&2; exit 2; }
case $(bash inside/import.sh "$row" 6) in
finished) echo absent ;;
importing) echo present ;;
*) echo "the import ended in an unknown way" >&2; exit 2 ;;
esac
