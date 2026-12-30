#!/bin/bash
# Builds nobody_wipe.ko for virtax's x86-64 guest kernel, from the source and configuration virtax builds it with.
#   build.sh VIRTAX_SOURCE [WORK_DIRECTORY]
# Needs gcc 13, make, bc, flex, bison, xz and the headers of libelf and OpenSSL.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
recipe=$1/guest/linux
work=${2:-$here/../../../target/module}
mkdir -p "$work"
work=$(cd "$work" && pwd)

# The version, address and sum are virtax's own, read out of its recipe (which may be checked out with CRLF).
said() { tr -d '\r' <"$recipe/build" | sed -n "s/^$1=//p" | head -1; }
version=$(said version)
sum=$(said sha256)
url=$(said url)
url=${url//\$version/$version}
archive=$work/linux-$version.tar.xz
tree=$work/linux-$version

[ -f "$archive" ] || { curl -fsSL -o "$archive.part" "$url" && mv "$archive.part" "$archive"; }
echo "$sum  $archive" | sha256sum -c --quiet
[ -f "$tree/Makefile" ] || tar -C "$work" -xf "$archive"
tr -d '\r' <"$recipe/configs/$version/x86-64.config" >"$tree/.config"
make -s -C "$tree" olddefconfig
make -s -C "$tree" -j"${JOBS:-3}" modules_prepare

rm -rf "$work/module" && mkdir "$work/module"
cp "$here"/{Kbuild,nobody_wipe.c} "$work/module/"
# virtax publishes no list of the kernel's symbols, so what is missing shows only when the module is loaded.
make -s -C "$tree" M="$work/module" KBUILD_MODPOST_WARN=1 modules
strip --strip-debug "$work/module/nobody_wipe.ko"
modinfo -F vermagic "$work/module/nobody_wipe.ko"
