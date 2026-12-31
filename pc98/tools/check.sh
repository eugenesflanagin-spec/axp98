#!/bin/bash
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# check.sh    builds the contract, runs its tests and compares the schemas with the program.
#
# It needs the private Rust (private-rust.sh install) and Python with the package jsonschema. If rustfmt and clippy are
# there, it uses them too; the private Rust does not bring them.
set -euo pipefail
cd "$(dirname "$0")/.."

rust=(tools/private-rust.sh run)
"${rust[@]}" cargo build --offline --locked -p pc98-contract
"${rust[@]}" cargo test --offline --locked -p pc98-contract
RUSTDOCFLAGS="-D warnings" "${rust[@]}" cargo doc --offline --locked --no-deps -p pc98-contract
program=${CARGO_TARGET_DIR:-target}/debug/pc98-check
python3 -B tools/check_schemas.py --program "$program"
python3 -B tools/check_paths.py --program "$program"
"${rust[@]}" python3 -B tools/check_workspace.py
for tool in fmt clippy; do
    if "${rust[@]}" cargo "$tool" --version >/dev/null 2>&1; then
        case $tool in
            fmt) "${rust[@]}" cargo fmt --check -p pc98-contract ;;
            clippy) "${rust[@]}" cargo clippy --offline --locked --all-targets -p pc98-contract -- -D warnings ;;
        esac
    else
        echo "check.sh: cargo $tool is not there, so this check was left out"
    fi
done
echo "check.sh: every check that ran has passed"
