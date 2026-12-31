#!/bin/bash
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# check.sh FOLDER [--long]    builds the store and runs its tests.
#
# FOLDER is a scratch folder on a real disk, best on the kind of file system that the user's titles are on. With --long
# the two slow tests run too, about 15 minutes together: every single system call (every_call.py, needs strace) and power
# failures in a virtual machine (power_cut.py, needs QEMU and /dev/kvm).
# It needs the private Rust (tools/private-rust.sh install). rustfmt and clippy are used if they are there.
set -euo pipefail
[ $# -ge 1 ] || { echo "check.sh FOLDER [--long]"; exit 2; }
mkdir -p "$1"
scratch=$(cd "$1" && pwd) long=${2:-}
cd "$(dirname "$0")/../.."

rust=(tools/private-rust.sh run)
"${rust[@]}" cargo build --offline --locked -p pc98-store
AXP98_STORE_FOLDER=$scratch "${rust[@]}" cargo test --offline --locked -p pc98-store
RUSTDOCFLAGS="-D warnings" "${rust[@]}" cargo doc --offline --locked --no-deps -p pc98-store
for tool in fmt clippy; do
    if "${rust[@]}" cargo "$tool" --version >/dev/null 2>&1; then
        case $tool in
            fmt) "${rust[@]}" cargo fmt --check -p pc98-store ;;
            clippy) "${rust[@]}" cargo clippy --offline --locked --all-targets -p pc98-store -- -D warnings ;;
        esac
    else
        echo "check.sh: cargo $tool is not there, so this check was left out"
    fi
done
programs=$(cd "${CARGO_TARGET_DIR:-target}/debug" && pwd)
AXP98_PROGRAMS=$programs TMPDIR=$scratch python3 -B store/tests/launcher.py
python3 -B store/tests/test_power_cut.py
sh store/tests/full_disk.sh "$programs"
if [ "$long" = --long ]; then
    python3 -B store/tests/every_call.py "$programs" "$scratch"
    python3 -B store/tests/power_cut.py "$programs" "$scratch"
fi
echo "check.sh: every check that ran has passed"
