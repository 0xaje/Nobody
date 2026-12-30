#!/usr/bin/env bash
# Removes what jobs left behind (names beginning with job- or nobody-inspect) and nothing else. Run in the lab VM.
. ~/virtax.env
for m in $(vx machine list --json | jq -r '(.machines? // .)[] | select((.name//"")|startswith("job-")) | .id'); do
    vx machine stop "$m" --force >/dev/null 2>&1
    # It can be removed only once it has really stopped.
    for _ in $(seq 30); do said=$(vx machine remove "$m" --disks all 2>&1) && break; sleep 1; done
    grep error <<<"$said"
done
for p in $(vx point list --json | jq -r '(.points? // .)[] | select((.name//"")|startswith("job-")) | .id'); do vx point remove $p | grep error; done
for d in $(vx disk list --json | jq -r '(.disks? // .)[] | select((.name//"")|startswith("job-") or startswith("nobody-inspect")) | .id'); do vx disk remove $d | grep error; done
for n in $(vx network list --json | jq -r '(.networks? // .)[] | select((.name//"")|startswith("job-")) | .id'); do vx network remove $n | grep error; done
vx machine list; vx disk list; vx network list
