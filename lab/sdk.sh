#!/usr/bin/env bash
# Writes the SDKs anew from the routes, in the laptop's own Linux.
set -euo pipefail
cd "$(dirname "$0")/.."
here=$(pwd -W 2>/dev/null | sed -E 's#^([A-Za-z]):#/mnt/\L\1#' || pwd)
MSYS_NO_PATHCONV=1 exec wsl.exe -d nobody-lab -u root -- sh -c "cd '$here' && PYTHONPATH=engine PYTHONDONTWRITEBYTECODE=1 /root/venv/bin/python sdk/generate.py"
