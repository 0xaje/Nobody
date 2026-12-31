#!/usr/bin/env bash
# Puts Redis beside the example shop's Postgres, in the same machine, and fills it as a shop's session cache: each customer
# has a session under a key with their email in it, which ends by itself. Three customers are only in Redis.
#   examples/shop/cache.sh NAME      NAME is a machine that up.sh made
set -euo pipefail
cd "$(dirname "$0")"
machine=$(vx machine list --json | jq -r --arg n "$1" '(.machines? // .)[] | select(.name==$n) | .id' | head -1)
[ -n "$machine" ] || { echo "no machine is called $1" >&2; exit 1; }
vx machine exec --input "$machine" -- bash -s <inside/cache.sh
