#!/bin/bash
# As health.sh, and Postgres and Redis agree: each customer in the database has a session under their own email in Redis, with
# the same name and phone in it, and the same number in the other lists. Changes nothing.
set -euo pipefail
cd /shop
health=$(bash checks/health.sh)
REDISCLI_AUTH=$(cat redis-password); export REDISCLI_AUTH
ask() { redis-cli --no-auth-warning; }
rows=$(psql -qXAt -F '|' -h 127.0.0.1 -U listmonk -c "SELECT id, email, name, attribs->>'phone' FROM subscribers ORDER BY id")
want=$(awk -F '|' '{ printf "{\"id\":%s,\"email\":\"%s\",\"name\":\"%s\",\"phone\":\"%s\"}\n%s\n%s\n", $1, $2, $3, $4, $1, 1798700000 + $1 }' <<<"$rows")
have=$(awk -F '|' '{ printf "GET session:%s\nHGET customer-by-email %s\nZSCORE last-seen %s\n", $2, $2, $2 }' <<<"$rows" | ask)
[ "$want" = "$have" ] || { echo "Postgres and Redis do not agree" >&2; exit 1; }
ending=$(awk -F '|' '{ printf "TTL session:%s\n", $2 }' <<<"$rows" | ask | awk '$1 > 0' | wc -l)
[ "$ending" = "$(wc -l <<<"$rows")" ] || { echo "sessions lost their end" >&2; exit 1; }
echo "$health, each with their session in Redis"
