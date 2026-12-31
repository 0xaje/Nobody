#!/usr/bin/env bash
# Whole jobs, one after the other. Each one's proof and one line about it go to OUT, however it ended.
#   tests/live/runs.sh COUNT OUT     run where virtax runs, with NOBODY_PROGRAMS set
set -uo pipefail
here=$(cd "$(dirname "$0")/../.." && pwd); count=$1; mkdir -p "$2"; out=$(cd "$2" && pwd)
cd "$here/engine"
for n in $(seq "$count"); do
    began=$(date +%s)
    said=$("${PYTHON:-python3}" -m nobody --json make shop-prod --policy ../examples/shop/privacy.yaml --bug ../examples/shop/checks/bug.sh 2>/dev/null)
    code=$?
    echo "$said" | jq -c --argjson n "$n" --argjson code "$code" --argjson s $(($(date +%s) - began)) \
        '{run: $n, job, result, released, why, exit: $code, seconds: $s}' | tee -a "$out/runs.jsonl"
    cp "$(echo "$said" | jq -r .proof)" "$out/" || echo "run $n left no proof"
    # The copies are not needed: their room is.
    point=$(jq -r '.stages[] | select(.stage == "start apart") | .point // empty' <<<"$said")
    [ -z "$point" ] || vx point remove "$point" >/dev/null
done
