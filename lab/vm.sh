#!/usr/bin/env bash
# The disposable development host: one Ubuntu 26.04 VM with nested KVM, for virtax to be installed in.
#   lab/vm.sh make IMAGE   makes the VM's disk, key and first-boot settings (refuses if they exist)
#   lab/vm.sh run          runs it in the foreground; ssh on 127.0.0.1:2222
#   lab/vm.sh ssh [CMD]    runs CMD in it
set -euo pipefail
dir=${NOBODY_LAB:-/root/lab}
case "${1:-}" in
make)
    [ ! -e "$dir/disk.qcow2" ] || { echo "$dir/disk.qcow2 exists; remove it yourself to start over" >&2; exit 1; }
    mkdir -p "$dir"
    [ -e "$dir/key" ] || ssh-keygen -q -t ed25519 -N '' -C nobody-lab -f "$dir/key"
    cp "$2" "$dir/base.img"
    qemu-img create -q -f qcow2 -b "$dir/base.img" -F qcow2 "$dir/disk.qcow2" 160G
    printf 'instance-id: nobody-lab\nlocal-hostname: nobody-lab\n' >"$dir/meta-data"
    cat >"$dir/user-data" <<END
#cloud-config
users:
  - name: ubuntu
    shell: /bin/bash
    sudo: ALL=(ALL) NOPASSWD:ALL
    ssh_authorized_keys: ["$(cat "$dir/key.pub")"]
package_update: false
# KVM gives virtax's machines a steady clock only where this VM's own clock is the processor's counter. On kvm-clock, a
# machine's clock was seen to stand still after a fork.
write_files:
  - path: /etc/default/grub.d/90-nobody-clock.cfg
    content: |
      GRUB_CMDLINE_LINUX_DEFAULT="\$GRUB_CMDLINE_LINUX_DEFAULT clocksource=tsc tsc=reliable"
runcmd:
  - [sh, -c, "echo tsc >/sys/devices/system/clocksource/clocksource0/current_clocksource; update-grub"]
  # Automatic updates restart every service, virtax among them, in the middle of whatever runs.
  - [systemctl, mask, --now, apt-daily.timer, apt-daily-upgrade.timer, apt-daily.service, apt-daily-upgrade.service, unattended-upgrades.service, fwupd-refresh.timer]
END
    cloud-localds "$dir/seed.img" "$dir/user-data" "$dir/meta-data"
    ;;
run)
    exec qemu-system-x86_64 -name nobody-lab -machine q35,accel=kvm -cpu host \
        -smp "${CPUS:-4}" -m "${MEMORY:-8G}" -display none -vga none -serial "file:$dir/console.log" \
        -drive "file=$dir/disk.qcow2,if=virtio,discard=unmap,cache=writeback" \
        -drive "file=$dir/seed.img,if=virtio,format=raw,readonly=on" \
        -netdev user,id=n0,hostfwd=tcp:127.0.0.1:2222-:22,hostfwd=tcp:127.0.0.1:7400-:7400 \
        -device virtio-net-pci,netdev=n0 -device virtio-rng-pci
    ;;
ssh)
    shift
    exec ssh -i "$dir/key" -p 2222 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile="$dir/known_hosts" \
        -o LogLevel=ERROR -o ConnectTimeout=5 ubuntu@127.0.0.1 "$@"
    ;;
*) sed -n '2,5p' "$0" >&2; exit 2 ;;
esac
