#!/usr/bin/env bash
# Copies the repository and the built programs into the lab VM and runs one job there. Run in the WSL distribution.
#   lab/job.sh [--leave]     --leave keeps the job's machines, to look at what went wrong
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
target=${CARGO_TARGET_DIR:-/root/target}/x86_64-unknown-linux-musl/release
vm() { "$here/lab/vm.sh" ssh "$@"; }
vm "sudo date -s '@$(date +%s)' >/dev/null" </dev/null
tar -C "$here" --exclude=target --exclude=.git -cz . | vm 'mkdir -p ~/nobody && tar -xz -C ~/nobody'
tar -cz -C "$target" nobody-check nobody-clean nobody-proof nobody-sever nobody-standin -C "${NOBODY_MODULE:-/root/target/module/module}" nobody_wipe.ko | vm 'mkdir -p ~/bin && tar -xz -C ~/bin'
vm ". ~/virtax.env; cd ~/nobody/engine; PYTHONUNBUFFERED=1 NOBODY_PROGRAMS=\$HOME/bin timeout 900 ~/venv/bin/python -m nobody make shop-prod --policy ../examples/shop/privacy.yaml --bug ../examples/shop/checks/bug.sh ${1:-}" </dev/null
