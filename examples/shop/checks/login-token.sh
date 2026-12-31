#!/bin/bash
# Asks listmonk's API for something with the token on standard input. Prints "accepted" or "refused".
set -euo pipefail
IFS= read -r token
code=$(printf 'user = "shop:%s"\n' "$token" | curl -sS -K - -o /dev/null -w '%{http_code}' 'http://127.0.0.1:9000/api/subscribers?per_page=1')
case $code in 200) echo accepted ;; 401 | 403) echo refused ;; *) echo "an answer that is neither: $code" >&2; exit 2 ;; esac
