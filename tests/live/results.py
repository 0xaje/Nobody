"""Makes results/README.md from the signed files of a batch of runs and its runs.jsonl. No number in it is typed by hand.

    python tests/live/results.py results/FOLDER > results/README.md
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path


def spread(numbers: list[float], digits: int = 1) -> str:
    return f"{statistics.median(numbers):,.{digits}f} ({min(numbers):,.{digits}f} to {max(numbers):,.{digits}f})"


def main(folder: Path) -> None:
    runs = [json.loads(line) for line in (folder / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
    told = {}
    for run in runs:
        file = folder / f"{run['job']}.proof"
        told[run["job"]] = json.loads(file.read_bytes().rstrip(b"\n").rpartition(b"\n")[0]) if file.exists() else None
    good = [told[r["job"]] for r in runs if r["released"]]
    print(f"# Results\n\n{len(good)} of {len(runs)} runs in a row were verified and released. Every run is listed, however it ended.\n")
    print("| Run | Signed file | Result | Seconds | In memory before | In memory after | On disk after | Bug |\n| ---: | --- | --- | ---: | ---: | ---: | ---: | --- |")
    for run in runs:
        one = told[run["job"]] or {"checks": {}}
        checks = one["checks"]
        found = lambda scan: "" if not scan else f"{scan['matches']:,}"  # noqa: E731
        disks = sum(d["matches"] for d in checks["disks"]) if checks.get("disks") else ""
        link = f"[{run['job']}]({folder.name}/{run['job']}.proof)" if told[run["job"]] else run["job"]
        why = f": {run['why']}" if run.get("why") else ""
        row = (run["run"], link, run["result"] + why, run["seconds"], found(checks.get("memory_before")), found(checks.get("memory")), disks, (checks.get("bug") or {}).get("after") or "")
        print("| " + " | ".join(map(str, row)) + " |")
    if not good:
        return
    first = good[0]
    print("\n## Time\n\nSeconds, median (least to most) of the released runs.\n\n| Stage | Seconds |\n| --- | ---: |")
    for n, stage in enumerate(first["stages"]):
        print(f"| {stage['stage']} | {spread([g['stages'][n]['seconds'] for g in good])} |")
    print(f"| all | {spread([sum(s['seconds'] for s in g['stages']) for g in good])} |")

    def speed(scan: dict) -> float:
        return scan["pages_read"] * 4096 / (1 << 30) / scan["seconds"]

    print("\n## Checking speed\n\n| Read | GiB a second |\n| --- | ---: |")
    print(f"| Memory, searched from the host | {spread([speed(g['checks']['memory']) for g in good], 2)} |")
    print(f"| Disk, searched in the inspector machine | {spread([speed(d) for g in good for d in g['checks']['disks']], 2)} |")
    software = first["software"]
    same = all(g["software"] == software for g in good)
    print(f"\n## Where\n\nA Boxd machine with {software['processors']} processors, kernel {software['kernel']}, virtax 0.1.29 with `patches/virtax`. "
          f"{'All runs used the same programs, whose digests are in the signed files.' if same else 'The programs changed between runs: see the digests in the signed files.'}")  # fmt: skip
    print("\nThe source is the example shop with 200 invented customers. To check a file yourself:\n\n"
          f"    nobody-proof verify {folder.name}/{good[0]['job']}.proof --trust proof.key.pub --at {good[0]['made_at']}\n\n"
          "`--at` is the moment to judge it for: these files expire after a day, and their copies were deleted.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
