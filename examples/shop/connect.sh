#!/usr/bin/env bash
# Lets one example shop ask another over their network, with the other's API token: two machines that hold the same customers.
#   examples/shop/connect.sh ASKING ASKED      both are names of machines that up.sh made
set -euo pipefail
id() { vx machine list --json | jq -r --arg n "$1" '(.machines? // .)[] | select(.name==$n) | .id' | head -1; }
asking=$(id "$1") asked=$(id "$2")
[ -n "$asking" ] && [ -n "$asked" ] || { echo "there is no machine $1 or $2" >&2; exit 1; }
vx machine exec "$asked" -- cat /shop/api-token | vx machine exec --input "$asking" -- bash -c 'umask 077; cat >/shop/partner-token'
vx machine exec --input "$asking" -- bash -c 'cat >/shop/checks/together.sh' <"$(dirname "$0")/checks/together.sh"
vx machine exec "$asking" -- bash /shop/checks/together.sh
