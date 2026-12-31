#!/bin/bash
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# check.sh [FILE]   compares vendor/sdl3-sys with the crate from crates.io, or with a FILE that is that crate
set -euo pipefail

NAME=sdl3-sys
VERSION=0.7.4+SDL-3.4.22
SHA256=bc59faf6b7d40cad5afe0c52d75a5d0b32dd147fa1dede33dc938fa34c892aec

here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
if [[ $# -gt 0 ]]; then
    cp -- "$1" "$work/crate"
else
    curl --proto '=https' --tlsv1.2 --fail --silent --show-error --output "$work/crate" \
        "https://static.crates.io/crates/$NAME/$NAME-${VERSION/+/%2B}.crate"
fi
echo "$SHA256  $work/crate" | sha256sum --check --quiet
mkdir "$work/new"
tar -xzf "$work/crate" -C "$work/new" --no-same-owner
diff -r "$work/new/$NAME-$VERSION" "$here/$NAME"
echo "check.sh: vendor/$NAME is $NAME $VERSION from crates.io, unchanged"
