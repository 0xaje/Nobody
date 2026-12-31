#!/bin/bash
# Asks the other shop, by its name on the network and with its token, for all its customers: they must be the same people
# as here. Prints "connected" and how many. Changes nothing.
set -euo pipefail
cd /shop
ask() { printf 'user = "shop:%s"\n' "$(cat "$1")" | curl -fsS --retry 10 --retry-delay 1 --retry-all-errors --max-time 20 -K - "http://$2:9000/api/subscribers?per_page=all"; }
# The two databases tell the same person by the email; the name and phone have to come with it.
people() { psql -qXAt -h 127.0.0.1 -U listmonk -v ON_ERROR_STOP=1 -c "SELECT r->>'email', r->>'name', r->'attribs'->>'phone' FROM jsonb_array_elements((pg_read_file('$1')::jsonb)->'data'->'results') r ORDER BY 1" | sort; }
there=$(mktemp) here=$(mktemp); trap 'rm -f "$there" "$here"' EXIT
ask partner-token shop-prod >"$there"
ask api-token 127.0.0.1 >"$here"
chmod 644 "$there" "$here"
theirs=$(people "$there") ours=$(people "$here")
[ -n "$ours" ] && [ "$ours" = "$theirs" ] || { echo "the two machines do not hold the same people" >&2; exit 1; }
echo "connected: the same $(wc -l <<<"$ours") customers in both"
