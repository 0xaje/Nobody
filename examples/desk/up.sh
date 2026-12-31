#!/usr/bin/env bash
# Makes the second example: a small help desk with SQLite, or with MySQL 8.0, 200 invented customers, and its bug. Prints the
# machine's id.
#   examples/desk/up.sh [NAME] [mysql]
set -euo pipefail
cd "$(dirname "$0")"
name=${1:-desk-prod}
if [ "${2:-}" = mysql ]; then image=ubuntu:24.04 start=start-mysql.sh memory=2G; else image=python:3.13-slim-bookworm start=start.sh memory=1G; fi
secret() { python3 -c 'import secrets; print(secrets.token_hex(16))'; }
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
[ -z "$(vx machine list --json | jq -r --arg n "$name" '(.machines? // .)[] | select(.name==$n) | .id')" ] || { echo "$name exists already" >&2; exit 1; }
net=$(vx network list --json | jq -r '(.networks? // .)[] | select(.name=="shop") | .id' | head -1)
[ -n "$net" ] || net=$(vx network create --name shop --json | jq -r .id)
disk=$(vx disk from-image docker.io/library/$image --name "$name-boot" --json | jq -r .id)
vx disk wait "$disk" >&2
# The first process is a shell, as one has to clear away processes that ended: MySQL's installer waits for that.
machine=$(vx machine create "$disk" --name "$name" --cpus 2 --memory $memory --net "eth0=$net" --known-as "eth0=$name" \
    --env "DESK_TOKEN=$(secret)" ${2:+--env "MYSQL_DESK=$(secret)" --env "MYSQL_ROOT=$(secret)"} --command bash --wait --json -- -c 'sleep infinity & wait' | jq -r .id)
mkdir "$work/desk"; cp inside/* ../shop/make_customers.py "$work/desk/"; cp -r checks "$work/desk/"
tar -cz -C "$work" desk | vx machine exec --input "$machine" -- tar -xz -C /
vx machine exec "$machine" -- bash "/desk/$start" >&2
echo "desk: $(vx machine exec "$machine" -- bash /desk/checks/health.sh)" >&2
echo "$machine"
