#!/usr/bin/env bash
# Runs the Rust tests, then builds the checker and the cleaner as static programs. Run in the WSL distribution.
set -euo pipefail
cd "$(dirname "$0")/.."
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-/root/target}
[ ! -f /root/.cargo/env ] || . /root/.cargo/env
cargo test -q --workspace
cargo build -q --release --target x86_64-unknown-linux-musl --workspace
