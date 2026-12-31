#!/usr/bin/env bash
# Makes the second example: a small help desk with SQLite, 200 invented customers, and its bug. Prints the machine's id.
#   examples/desk/up.sh [NAME]
set -euo pipefail
cd "$(dirname "$0")"
name=${1:-desk-prod}
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
[ -z "$(vx machine list --json | jq -r --arg n "$name" '(.machines? // .)[] | select(.name==$n) | .id')" ] || { echo "$name exists already" >&2; exit 1; }
net=$(vx network list --json | jq -r '(.networks? // .)[] | select(.name=="shop") | .id' | head -1)
[ -n "$net" ] || net=$(vx network create --name shop --json | jq -r .id)
disk=$(vx disk from-image docker.io/library/python:3.13-slim-bookworm --name "$name-boot" --json | jq -r .id)
vx disk wait "$disk" >&2
machine=$(vx machine create "$disk" --name "$name" --cpus 2 --memory 1G --net "eth0=$net" --known-as "eth0=$name" \
    --env "DESK_TOKEN=$(python3 -c 'import secrets; print(secrets.token_hex(16))')" --command sleep --wait --json -- infinity | jq -r .id)
mkdir "$work/desk"; cp inside/* ../shop/make_customers.py "$work/desk/"; cp -r checks "$work/desk/"
tar -cz -C "$work" desk | vx machine exec --input "$machine" -- tar -xz -C /
vx machine exec "$machine" -- bash /desk/start.sh >&2
echo "desk: $(vx machine exec "$machine" -- bash /desk/checks/health.sh)" >&2
echo "$machine"
