#!/bin/bash
# Signs in to listmonk as its owner with the password on standard input. Prints "accepted" or "refused".
set -euo pipefail
IFS= read -r password
code=$(printf %s "$password" | curl -sS -o /dev/null -w '%{http_code}' --data-urlencode username=owner --data-urlencode password@- http://127.0.0.1:9000/admin/login)
# It sends one who is signed in on to the next page, and shows anyone else the form again.
case $code in 302) echo accepted ;; 200 | 401 | 403) echo refused ;; *) echo "an answer that is neither: $code" >&2; exit 2 ;; esac
