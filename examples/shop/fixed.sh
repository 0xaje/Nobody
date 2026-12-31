#!/usr/bin/env bash
# Builds listmonk 6.2.0 with nothing but its own public fix for issue 3331 (commit 9df3145), and the released program's own
# web files. Needs git and Go.
#   examples/shop/fixed.sh OUT
set -euo pipefail
out=$(realpath -m "${1:?where to write the program}")
fix=9df3145111
tar=${XDG_CACHE_HOME:-$HOME/.cache}/nobody/listmonk_6.2.0_linux_amd64.tar.gz
[ -s "$tar" ] || { echo "run up.sh first: it fetches the release" >&2; exit 1; }
work=$(mktemp -d); trap 'chmod -R u+w "$work"; rm -rf "$work"' EXIT
git clone -q --filter=blob:none https://github.com/knadh/listmonk "$work/source"
cd "$work/source"
git checkout -q v6.2.0
# The two versions differ in one line of imports beside the fix's own, for something 6.2.0 does not have: it is left out.
git cherry-pick --no-commit "$fix" >&2 2>/dev/null || sed -i -e '/^<<<<<<< /d' -e '/^=======$/d' -e '/^>>>>>>> /d' -e '/^\t"unicode\/utf8"$/d' internal/subimporter/importer.go
[ -z "$(gofmt -l internal/subimporter)" ]
git diff --stat v6.2.0 >&2
CGO_ENABLED=0 go build -o "$work/listmonk" -ldflags="-s -w -X 'main.buildString=v6.2.0 and 9df3145' -X 'main.versionString=v6.2.0'" ./cmd
GOBIN=$work/bin go install github.com/knadh/stuffbin/...@latest
mkdir "$work/release"; tar -xzf "$tar" -C "$work/release" listmonk
"$work/bin/stuffbin" -a unstuff -in "$work/release/listmonk" -out "$work/files.zip" >&2
mkdir "$work/files"; (cd "$work/files" && python3 -m zipfile -e "$work/files.zip" .)
(cd "$work/files" && find . -type f | sed 's|^\./||; s|.*|&:/&|' >"$work/list")
(cd "$work/files" && xargs -d '\n' "$work/bin/stuffbin" -a stuff -in "$work/listmonk" -out "$out" <"$work/list") >&2
chmod 755 "$out"; "$out" --version
