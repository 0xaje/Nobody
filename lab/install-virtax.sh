#!/usr/bin/env bash
# Installs one pinned virtax release on this disposable host, as a single node. Run it on the host itself, as a user
# with passwordless sudo.   lab/install-virtax.sh [VERSION] [POOL_SIZE]
set -euo pipefail
version=${1:-0.1.27}
pool=${2:-40GiB}
base=https://github.com/boxd-sh/virtax/releases/download/v$version
# The worker's kernel module is built here, for the kernel that runs. A boxd machine comes without the headers for it.
[ -e "/lib/modules/$(uname -r)/build" ] || { sudo apt-get update -qq; sudo apt-get install -y -qq "linux-headers-$(uname -r)" >/dev/null; }
mkdir -p ~/virtax-one && cd ~/virtax-one
read -r card address < <(ip -j route get 1.1.1.1 | python3 -c 'import json,sys; r=json.load(sys.stdin)[0]; print(r["dev"], r["prefsrc"])')
for file in SHA256SUMS virtax-install-linux-x86_64 vx-linux-x86_64.tar.gz; do
    [ -s "$file" ] || curl -fsSL --retry 3 -O "$base/$file"
done
sha256sum -c --ignore-missing SHA256SUMS
install -m 755 virtax-install-linux-x86_64 virtax-install
tar -xzf vx-linux-x86_64.tar.gz
sudo install -m 755 "$(find . -name vx -type f | head -1)" /usr/local/bin/vx
# The installer reaches its host over ssh, also when that is this one.
[ -e ~/.ssh/id_ed25519 ] || ssh-keygen -q -t ed25519 -N '' -f ~/.ssh/id_ed25519
grep -qf ~/.ssh/id_ed25519.pub ~/.ssh/authorized_keys || cat ~/.ssh/id_ed25519.pub >>~/.ssh/authorized_keys
ssh-keyscan -H "$address" 2>/dev/null >>~/.ssh/known_hosts
[ -e cluster.toml ] || cat >cluster.toml <<END
[release]
url = "https://storage.googleapis.com/virtax-releases"
version = "$version"

[cluster]
ssh = "$USER@$address"
at = "$address"
name_servers = ["1.1.1.1", "8.8.8.8"]

[[cluster.ranges]]
name = "ports"
use = "ports"
blocks = ["$address/32"]
only = [{ from = 30000, to = 32767 }]

[[cluster.ranges]]
name = "hosts"
use = "hosts"
blocks = ["$address/32"]

[cluster.worker]
outside = "$card"

[[control]]
name = "ctl-0"

[[worker]]
name = "worker-0"

[worker.storage.pools.local]
file = "/var/lib/virtax/pool.img"
size = "$pool"

[[ingress]]
name = "ingress-0"
addresses = ["$address"]
END
./virtax-install up cluster.toml --dry-run
./virtax-install up cluster.toml
printf 'export VIRTAX_API=%s\nexport VIRTAX_API_KEY="$(cat ~/virtax-one/.virtax-state/api-key)"\n' "$address" >~/virtax.env
. ~/virtax.env
vx node list
