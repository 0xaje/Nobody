#!/bin/bash
# Runs inside the machine: installs listmonk v6.2.0 beside Postgres and starts it. /shop holds the files it needs.
set -euo pipefail
cd /shop
until pg_isready -q -h 127.0.0.1 -U listmonk; do sleep 0.3; done
export LISTMONK_ADMIN_USER=owner LISTMONK_ADMIN_PASSWORD="$(cat admin-password)" LISTMONK_ADMIN_API_USER=shop
./listmonk --config config.toml --install --yes --idempotent >install.log 2>&1
unset LISTMONK_ADMIN_USER LISTMONK_ADMIN_PASSWORD LISTMONK_ADMIN_API_USER
psql -qX -h 127.0.0.1 -U listmonk -v token="$(cat api-token)" <<'SQL'
UPDATE users SET password = :'token' WHERE type = 'api';
DELETE FROM subscribers;
SQL
setsid nohup ./listmonk --config config.toml >listmonk.log 2>&1 </dev/null &
for _ in $(seq 60); do curl -fs -o /dev/null http://127.0.0.1:9000/health && exit 0; sleep 0.3; done
echo "listmonk did not answer" >&2; tail -5 listmonk.log >&2; exit 1
