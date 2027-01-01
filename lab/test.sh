#!/usr/bin/env bash
# A look for names that do not exist, and the unit tests, in the laptop's own Linux: bash lab/test.sh [WHAT PYTEST TAKES]
set -euo pipefail
cd "$(dirname "$0")/.."
here=$(pwd -W 2>/dev/null | sed -E 's#^([A-Za-z]):#/mnt/\L\1#' || pwd)
MSYS_NO_PATHCONV=1 exec wsl.exe -d nobody-lab -u root -- sh -s -- "$here" "$@" <<'SH'
set -eu
unit=$(mktemp -d /root/unit.XXXXXX)
trap 'rm -rf "$unit"' EXIT
tar -C "$1" --exclude=target --exclude=.git --exclude=.nobody --exclude='results/20*' -cf - . | tar -xf - -C "$unit"
shift
cd "$unit"
/root/venv/bin/ruff check --select F engine ci sdk tests
[ $# -gt 0 ] || set -- tests/unit
PYTHONPATH=engine /root/venv/bin/python -m pytest -q --no-header -n 4 "$@" </dev/null 2>&1 | tail -60
SH
