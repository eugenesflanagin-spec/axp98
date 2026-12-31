#!/bin/bash
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# check.sh    builds pc98-media, runs its tests and compares it with other programs.
#
# It needs the private Rust (tools/private-rust.sh install) and Python. rustfmt, clippy, mtools, 7-Zip, fsck.fat and
# Flips are used when they are there; what is missing is named.
set -euo pipefail
cd "$(dirname "$0")/../.."

rust=(tools/private-rust.sh run)
"${rust[@]}" cargo test --offline --locked -p pc98-media
RUSTDOCFLAGS="-D warnings" "${rust[@]}" cargo doc --offline --locked --no-deps --lib -p pc98-media
"${rust[@]}" cargo build --offline --locked --release -p pc98-media
python3 -B media/tools/make_rows.py --check --iconv
media/tools/compare_tools.sh "${CARGO_TARGET_DIR:-target}/release/pc98-media"
for tool in fmt clippy; do
    if "${rust[@]}" cargo "$tool" --version >/dev/null 2>&1; then
        case $tool in
            fmt) "${rust[@]}" cargo fmt --check -p pc98-media ;;
            clippy) "${rust[@]}" cargo clippy --offline --locked --all-targets -p pc98-media -- -D warnings ;;
        esac
    else
        echo "check.sh: cargo $tool is not there, so this check was left out"
    fi
done
echo "check.sh: every check that ran has passed"
