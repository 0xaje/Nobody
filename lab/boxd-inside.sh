# Run in a new Boxd machine by lab/boxd.sh.
set -euo pipefail
# Copied machines' clocks were seen to stand still where the host's own clock was kvm-clock.
echo tsc | sudo tee /sys/devices/system/clocksource/clocksource0/current_clocksource >/dev/null
# virtax's installer reaches its host over ssh, and Boxd's machines have no usual ssh service. This one listens on the
# machine's own address, takes a key only, and only from the machine itself.
address=$(ip -4 -j route get 1.1.1.1 | jq -r '.[0].prefsrc')
printf 'ListenAddress %s\nPasswordAuthentication no\nPermitRootLogin no\nAllowUsers %s@%s\n' "$address" "$USER" "$address" |
    sudo tee /etc/ssh/sshd_config.d/10-nobody.conf >/dev/null
sudo tee /etc/systemd/system/nobody-ssh.service >/dev/null <<END
[Unit]
Description=SSH from this machine to itself, for virtax's installer
After=network-online.target
[Service]
RuntimeDirectory=sshd
RuntimeDirectoryPreserve=yes
ExecStart=/usr/sbin/sshd -D
Restart=on-failure
[Install]
WantedBy=multi-user.target
END
sudo systemctl daemon-reload
sudo systemctl enable --now nobody-ssh.service
# Docker leaves forwarding closed, and virtax's machines need a way out while the example shop is made.
sudo iptables -I DOCKER-USER -s 10.64.0.0/10 -j ACCEPT
sudo iptables -I DOCKER-USER -d 10.64.0.0/10 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
mkdir -p ~/.ssh && touch ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys
bash ~/nobody/lab/install-virtax.sh 0.1.27 40GiB
uv venv -q --python 3.12 ~/venv
uv pip install -q --python ~/venv/bin/python virtax==0.1.27 pynacl pyyaml bcrypt pytest
. ~/virtax.env
bash ~/nobody/examples/shop/up.sh | tail -1 >~/shop.id
