#!/usr/bin/env bash
# Makes the example "production" on virtax: Postgres 17 and listmonk v6.2.0 in one machine, 200 invented customers, and
# the real bug triggered. Needs vx signed in, jq and python3. Prints the machine's id.
#   examples/shop/up.sh [NAME]
set -euo pipefail
cd "$(dirname "$0")"
name=${1:-shop-prod}
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
cache=${XDG_CACHE_HOME:-$HOME/.cache}/nobody; mkdir -p "$cache"
sum=ce78c89d8aac0df3ffe0e110b008e7bb5dae13e6ad0c57b43aa7094971e8698e
tar=$cache/listmonk_6.2.0_linux_amd64.tar.gz
[ -s "$tar" ] || curl -fsSL --retry 3 -o "$tar" https://github.com/knadh/listmonk/releases/download/v6.2.0/listmonk_6.2.0_linux_amd64.tar.gz
echo "$sum  $tar" | sha256sum -c --quiet
secret() { python3 -c 'import secrets; print(secrets.token_hex(16))'; }
mkdir "$work/shop"; cp -r inside checks "$work/shop/"
tar -xzf "$tar" -C "$work/shop" listmonk
python3 make_customers.py "$work/shop" 200
say() { echo "shop: $*" >&2; }
inside() { vx machine exec "$machine" -- "$@"; }
# A machine an earlier run left half made is taken up again: turning the image into a disk is the slow part.
machine=$(vx machine list --json | jq -r --arg n "$name" '(.machines? // .)[] | select(.name==$n) | .id' | head -1)
if [ -n "$machine" ]; then
    say "taking up $machine again"
    inside test ! -e /shop/ready || { say "it is already up"; echo "$machine"; exit 0; }
    database=$(inside printenv POSTGRES_PASSWORD)
else
    database=$(secret)
    net=$(vx network list --json | jq -r '(.networks? // .)[] | select(.name=="shop") | .id' | head -1)
    [ -n "$net" ] || net=$(vx network create --name shop --json | jq -r .id)
    say "Postgres 17"
    disk=$(vx disk from-image docker.io/library/postgres:17-bookworm --name "$name-boot" --json | jq -r .id)
    vx disk wait "$disk" >&2
    machine=$(vx machine create "$disk" --name "$name" --cpus 2 --memory 2G --net "eth0=$net" --known-as "eth0=$name" \
        --env POSTGRES_USER=listmonk --env "POSTGRES_PASSWORD=$database" --env POSTGRES_DB=listmonk --wait --json | jq -r .id)
fi
secret >"$work/shop/admin-password"
printf '[app]\naddress = "0.0.0.0:9000"\n[db]\nhost = "127.0.0.1"\nport = 5432\nuser = "listmonk"\npassword = "%s"\ndatabase = "listmonk"\nssl_mode = "disable"\nmax_open = 10\nmax_idle = 10\nmax_lifetime = "300s"\n' "$database" >"$work/shop/config.toml"
say "listmonk v6.2.0"
tar -cz -C "$work" shop | vx machine exec --input "$machine" -- tar -xz -C /
inside bash -c 'apt-get update -qq && apt-get install -y -qq --no-install-recommends curl >/dev/null 2>&1; curl --version | head -1' >&2
inside bash -c "echo '127.0.0.1:5432:listmonk:listmonk:$database' >/root/.pgpass && chmod 600 /root/.pgpass"
inside bash /shop/inside/start.sh >&2
# Kept in a variable first: a failure inside an argument would not stop the script.
good=$(inside bash /shop/inside/import.sh good.csv); say "customers: $good"; [ "$good" = finished ]
broken=$(inside bash /shop/inside/import.sh broken.csv); say "the broken file: $broken"; [ "$broken" = failed ]
inside rm -f /shop/good.csv /shop/broken.csv
health=$(inside bash /shop/checks/health.sh); say "$health"
inside touch /shop/ready
echo "$machine"
