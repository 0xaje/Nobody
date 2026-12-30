#!/bin/bash
# Runs inside the machine: installs listmonk v6.2.0 beside Postgres and starts it. /shop holds the files it needs.
set -euo pipefail
cd /shop
until pg_isready -q -h 127.0.0.1 -U listmonk; do sleep 0.3; done
# Starts from nothing each time: --install without --idempotent makes the tables anew.
# The program's own path reads "(deleted)" once a new copy was unpacked over it.
running() { for exe in /proc/[0-9]*/exe; do case $(readlink "$exe") in /shop/listmonk*) basename "$(dirname "$exe")" ;; esac; done; }
rm -f keep-running
for pid in $(running); do kill "$pid"; done
for _ in $(seq 50); do [ -n "$(running)" ] || break; sleep 0.2; done
[ -z "$(running)" ] || { echo "an earlier listmonk does not end" >&2; exit 1; }
LISTMONK_ADMIN_USER=owner LISTMONK_ADMIN_PASSWORD="$(cat admin-password)" LISTMONK_ADMIN_API_USER=shop \
    ./listmonk --config config.toml --install --yes >install.log 2>&1 || { tail -n 5 install.log >&2; exit 1; }
# listmonk keeps only a hash of the API token, and prints the token itself once.
sed -n 's/^export LISTMONK_ADMIN_API_TOKEN="\(.*\)"$/\1/p' install.log >api-token
[ -s api-token ] || { echo "listmonk gave no API token" >&2; exit 1; }
rm install.log
psql -qX -h 127.0.0.1 -U listmonk -c 'DELETE FROM subscribers'
# Postgres is process 1 here and takes in every orphan. When an orphan is killed, Postgres believes one of its own servers
# crashed and restarts. So listmonk gets a parent of its own, which also starts it again, as a service manager would.
touch keep-running
setsid nohup bash -c 'while [ -e keep-running ]; do ./listmonk --config config.toml; sleep 0.5; done; exit 0' \
    >listmonk.log 2>&1 </dev/null &
for _ in $(seq 60); do curl -fs -o /dev/null http://127.0.0.1:9000/health && exit 0; sleep 0.3; done
echo "listmonk did not answer" >&2; tail -n 5 listmonk.log >&2; exit 1
