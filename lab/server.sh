#!/usr/bin/env bash
# From an empty, disposable Linux server to a verified copy. Run it on the server, from a clone of this repository, as a
# user with passwordless sudo.
#   lab/server.sh            everything below but desk, in order; a step that was done is not done again
#   lab/server.sh STEP...    only these: virtax programs patched module python shop job desk
#
# Needs Ubuntu 24.04, x86-64, KVM, a kernel of 6.17 or later, 16 GiB of memory and 60 GiB of disk. It installs virtax and
# changes the system, so use only a server that you can erase. Most of its time goes to building virtax with our patch.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
version=0.1.29
source=${VIRTAX_SOURCE:-$HOME/virtax-src}
bin=$HOME/bin
venv=$HOME/venv
export PATH=$HOME/.cargo/bin:$HOME/.local/bin:/usr/local/bin:$PATH
say() { echo "== $*" >&2; }

fetch() {
    [ -d "$source/.git" ] || git clone -q --depth 1 -b "v$version" https://github.com/boxd-sh/virtax "$source"
}

virtax() {
    ! command -v vx >/dev/null || return 0
    sudo apt-get update -qq
    sudo apt-get install -y -qq curl git jq iptables openssh-server >/dev/null
    # virtax's installer reaches its host over ssh, also when that is this one.
    sudo systemctl start ssh
    # Docker, where it is installed, leaves forwarding closed, and virtax's machines need a way out while the shop is made.
    if sudo iptables -n -L DOCKER-USER >/dev/null 2>&1; then
        sudo iptables -I DOCKER-USER -s 10.64.0.0/10 -j ACCEPT
        sudo iptables -I DOCKER-USER -d 10.64.0.0/10 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
    fi
    bash "$here/lab/install-virtax.sh" "$version" 40GiB
}

programs() {
    sudo apt-get install -y -qq build-essential musl-tools redis-server >/dev/null
    command -v cargo >/dev/null || curl -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal
    rustup target add x86_64-unknown-linux-musl
    (cd "$here" && NOBODY_NEEDS_REDIS=1 CARGO_TARGET_DIR=$here/target bash lab/build.sh)
    mkdir -p "$bin"
    install -m 755 "$here"/target/x86_64-unknown-linux-musl/release/nobody-{check,clean,proof,sever,standin} "$bin/"
}

patched() {
    [ ! -e "$source/.nobody-built" ] || return 0
    fetch
    (
        cd "$source"
        ./setup --release
        git apply --check "$here"/patches/virtax/*.patch 2>/dev/null && git apply "$here"/patches/virtax/*.patch
        grep -q virtax.same-as cluster/src/apply.rs
        cargo build --release --locked --package virtax-control --package virtax-worker --package virtax-ingress
    )
    for one in control ingress worker; do
        sudo install -m 755 "$source/target/release/virtax-$one" "/usr/local/bin/virtax-$one.new"
        [ -e "/usr/local/bin/virtax-$one.release" ] || sudo cp -p "/usr/local/bin/virtax-$one" "/usr/local/bin/virtax-$one.release"
        sudo mv "/usr/local/bin/virtax-$one.new" "/usr/local/bin/virtax-$one"
    done
    sudo systemctl restart virtax-control virtax-ingress virtax-storage virtax-worker
    touch "$source/.nobody-built"
}

module() {
    [ ! -s "$bin/nobody_wipe.ko" ] || return 0
    fetch
    sudo apt-get install -y -qq build-essential bc flex bison xz-utils libelf-dev libssl-dev >/dev/null
    JOBS=$(nproc) bash "$here/crates/clean/module/build.sh" "$source" "$HOME/nobody-module"
    install -m 644 "$HOME/nobody-module/module/nobody_wipe.ko" "$bin/"
}

python() {
    command -v uv >/dev/null || curl -fsSL https://astral.sh/uv/install.sh | sh
    [ -x "$venv/bin/python" ] || uv venv -q --python 3.12 "$venv"
    uv pip install -q --python "$venv/bin/python" -e "$here" pytest
    (cd "$here" && "$venv/bin/python" -m pytest -q)
}

shop() {
    . "$HOME/virtax.env"
    bash "$here/examples/shop/up.sh"
}

job() {
    . "$HOME/virtax.env"
    export NOBODY_PROGRAMS=$bin
    "$venv/bin/nobody" make shop-prod --policy "$here/examples/shop/privacy.yaml" --bug "$here/examples/shop/checks/bug.sh"
    local proof
    proof=$(ls -t "$HOME"/.nobody/jobs/*.proof | head -1)
    "$venv/bin/nobody" proof verify "$proof"
    "$venv/bin/nobody" report "$proof" --out "${proof%.proof}.html"
}

desk() {
    . "$HOME/virtax.env"
    bash "$here/examples/desk/up.sh"
}

for step in "${@:-all}"; do
    case $step in
    all) for one in virtax programs patched module python shop job; do say "$one"; "$one"; done ;;
    virtax | programs | patched | module | python | shop | job | desk) say "$step"; "$step" ;;
    *) sed -n '2,9p' "$0" >&2; exit 2 ;;
    esac
done
