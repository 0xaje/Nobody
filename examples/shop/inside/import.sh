#!/bin/bash
# import.sh FILE [SECONDS]: imports a CSV through listmonk's API, then waits for it to end; prints the last status.
set -euo pipefail
cd /shop
api() { curl -fsS -u "shop:$(cat api-token)" "$@"; }
api -o /dev/null -F 'params={"mode":"subscribe","subscription_status":"confirmed","delim":",","lists":[1],"overwrite_userinfo":true,"overwrite_subscription_status":true}' \
    -F "file=@$1;filename=customers.csv" http://127.0.0.1:9000/api/import/subscribers
for _ in $(seq $((${2:-10} * 5))); do
    status=$(api http://127.0.0.1:9000/api/import/subscribers | sed 's/.*"status":"\([a-z]*\)".*/\1/')
    case $status in finished | failed) break ;; esac
    sleep 0.2
done
echo "$status"
