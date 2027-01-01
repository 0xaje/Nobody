#!/usr/bin/env bash
# A look for names that do not exist, and the unit tests, in the laptop's own Linux: bash lab/test.sh [WHAT PYTEST TAKES]
set -euo pipefail
cd "$(dirname "$0")/.."
here=$(pwd -W 2>/dev/null | sed -E 's#^([A-Za-z]):#/mnt/\L\1#' || pwd)
MSYS_NO_PATHCONV=1 exec wsl.exe -d nobody-lab -u root -- sh -c "rm -rf /root/unit; mkdir /root/unit; cd '$here' && tar --exclude=target --exclude=.git --exclude=.nobody --exclude=results -cf - . | tar -xf - -C /root/unit; cd /root/unit; /root/venv/bin/ruff check --select F engine ci sdk tests && PYTHONPATH=engine /root/venv/bin/python -m pytest -q --no-header -n 4 $* 2>&1 | tail -40"
