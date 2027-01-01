#!/usr/bin/env bash
# The faster lab: one machine on Boxd, which costs credit while it is awake. Needs the boxd CLI, signed in.
#   lab/boxd.sh make            makes the machine and installs virtax and the example shop in it
#   lab/boxd.sh wake            wakes it and sets its clock, which stands still while it sleeps
#   lab/boxd.sh sync [PROGRAMS] copies the repository there, and a folder with nobody-check, -clean, -proof, -sever, nobody_wipe.ko
#   lab/boxd.sh job [ARGS]      runs one whole job there
#   lab/boxd.sh sleep           hibernates it: only its disk is paid for
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
name=${NOBODY_BOXD:-nobody-lab}
wake() { boxd machine exec "$name" -- "sudo date -u -s @$(date +%s) && date -u" </dev/null; }
on() { boxd machine exec "$name" -- "$@"; }
sync() {
    tar -C "$here" --exclude=target --exclude=.git --exclude=.nobody -cz . | on 'mkdir -p ~/nobody && tar -xz -C ~/nobody'
    [ -z "${1:-}" ] || tar -C "$1" -cz nobody-check nobody-clean nobody-proof nobody-sever nobody-standin nobody_wipe.ko | on 'mkdir -p ~/bin && tar -xz -C ~/bin && chmod 755 ~/bin/nobody-*'
}
case "${1:-}" in
make)
    boxd machine new "$name" --vcpu 4 --memory 16G --auto-hibernate-timeout=3600
    sync
    # From a file: fed through standard input, the rest of it was swallowed by the installer's ssh, and it "succeeded".
    on 'bash ~/nobody/lab/boxd-inside.sh && test -s ~/shop.id' </dev/null
    ;;
wake) wake ;;
sync) sync "${2:-}" ;;
job)
    shift
    wake
    on ". ~/virtax.env; cd ~/nobody/engine; PYTHONUNBUFFERED=1 NOBODY_PROGRAMS=\$HOME/bin timeout 900 ~/venv/bin/python -m nobody make shop-prod --policy ../examples/shop/privacy.yaml --bug ../examples/shop/checks/bug.sh $*" </dev/null
    ;;
sleep) boxd machine hibernate "$name" ;;
*) sed -n '2,7p' "$0" >&2; exit 2 ;;
esac
