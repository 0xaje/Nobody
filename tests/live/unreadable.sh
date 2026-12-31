#!/usr/bin/env bash
# A disk of which the kernel cannot read one page: the check must say inconclusive, and give no digest. Needs root.
#   tests/live/unreadable.sh NOBODY-CHECK
set -euo pipefail
file=$(mktemp); truncate -s 8M "$file"; loop=$(losetup -f --show "$file")
trap 'dmsetup remove nobody-bad || true; losetup -d "$loop"; rm -f "$file"' EXIT
printf '0 8192 linear %s 0\n8192 8 error\n8200 8184 linear %s 8200\n' "$loop" "$loop" | dmsetup create nobody-bad
dmsetup mknodes
code=0
said=$(echo "{\"id\":\"v0\",\"kind\":\"email\",\"value\":\"$(printf nobody@example.test | base64)\"}" | "$1" disk /dev/mapper/nobody-bad) || code=$?
echo "$said" | jq -c '{result, why, pages, pages_read, pages_failed, digest}'
[ "$code" = 3 ] && [ "$(echo "$said" | jq -c '[.result, .pages_failed, .digest]')" = '["inconclusive",1,null]' ]
code=0; "$1" digest disk /dev/mapper/nobody-bad || code=$?
[ "$code" = 3 ]
echo PASSED
