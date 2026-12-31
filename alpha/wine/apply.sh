#!/bin/bash
# apply.sh WINE_SOURCE: changes the source code of Wine into that of axp98. Applies the patches in the order of the file
# "series" and makes the three files that they do not contain: configure and two files of Wine's server.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# Needs patch, perl and autoconf. Stops at the first error. The source must be fresh, and of exactly the version that is named
# in WINE_VERSION.
[ $# = 1 ] && [ -d "$1" ] || { echo "usage: $0 WINE_SOURCE" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
fail() { echo "apply.sh: $1" >&2; exit 1; }
read -r tag _ <"$here/WINE_VERSION"
cd "$1" || exit 2
[ "$(cat VERSION 2>/dev/null)" = "Wine version ${tag#wine-}" ] || fail "$1 is not the source code of $tag, but: $(head -1 VERSION 2>/dev/null || echo 'no Wine at all')"
[ ! -e libs/winecrt0/alpha.c ] || fail "the patches are in $1 already, all of them or a part. Begin with a fresh copy of Wine"
for tool in patch perl autoconf; do command -v $tool >/dev/null || fail "$tool is not installed"; done
while read -r name; do
    echo "== $name"
    case $name in
    *.sh) sh "$here/patches/$name" || fail "$name failed" ;;
    *) patch -p1 --batch --forward <"$here/patches/$name" || fail "$name does not fit" ;;
    esac
done <"$here/series"
autoconf || fail "autoconf failed"
perl tools/make_requests || fail "tools/make_requests failed"
echo "All patches are applied."
