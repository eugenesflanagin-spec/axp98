#!/bin/bash
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# private-rust.sh install            puts Rust 1.101.0 into a folder of its own
# private-rust.sh run COMMAND...     runs COMMAND with that Rust, for example: private-rust.sh run cargo test
# private-rust.sh where              prints the folder
#
# The folder is $AXP98_RUST, otherwise axp98/rust in your cache folder. A Rust that is already installed on this
# computer, your PATH and your shell settings are not touched. To remove it, delete the folder.
#
# The installer comes from static.rust-lang.org. Its SHA-256 is compared with the one in this file, and the installer
# compares every package with the checksums of the release.
set -euo pipefail

RUST=1.101.0
RUSTUP=1.29.4
HOST=x86_64-unknown-linux-gnu
SHA256=dd881cd289f588cae10e098b675fe77e2dc66cba7246a2ef2381f33a0f363c13

fail() { echo "private-rust.sh: $*" >&2; exit 1; }

folder=${AXP98_RUST:-${XDG_CACHE_HOME:-$HOME/.cache}/axp98/rust}
[[ $folder == /* ]] || fail "AXP98_RUST must be a full path"
export RUSTUP_HOME=$folder/rustup CARGO_HOME=$folder/cargo
unset RUSTUP_TOOLCHAIN RUSTUP_DIST_SERVER RUSTUP_UPDATE_ROOT
bin=$RUSTUP_HOME/toolchains/$RUST-$HOST/bin

install() {
    [[ $(uname -m) == x86_64 ]] || fail "this script knows only x86-64"
    mkdir -p "$(dirname "$folder")"
    exec 9>"$folder.lock"
    flock 9                                    # two packages may ask at the same moment
    if [[ -x $bin/cargo ]] && "$bin/rustc" --version >/dev/null; then
        echo "Rust $RUST is already in $folder"
        return
    fi
    mkdir -p "$folder"
    local setup=$folder/rustup-init
    curl --proto '=https' --tlsv1.2 --fail --silent --show-error --location --output "$setup" \
        "https://static.rust-lang.org/rustup/archive/$RUSTUP/$HOST/rustup-init"
    if ! echo "$SHA256  $setup" | sha256sum --check --quiet; then
        rm -f "$setup"
        rmdir --ignore-fail-on-non-empty "$folder"
        fail "the installer has another checksum than expected; nothing was installed"
    fi
    chmod +x "$setup"
    # The installer also explains how to change your PATH. That is not wanted here, so its text goes into a file.
    if ! RUSTUP_INIT_SKIP_PATH_CHECK=yes "$setup" -y --quiet --no-modify-path --profile minimal \
        --default-host "$HOST" --default-toolchain "$RUST" >"$folder/install.log" 2>&1; then
        tail -n 20 "$folder/install.log" >&2
        fail "the installer failed; its whole text is in $folder/install.log"
    fi
    rm -f "$setup"
    "$bin/rustc" --version
}

case ${1-} in
    install) install ;;
    where) echo "$folder" ;;
    run)
        shift
        (($#)) || fail "run what?"
        [[ -x $bin/cargo ]] || fail "Rust $RUST is not in $folder; first: private-rust.sh install"
        PATH=$bin:$PATH exec "$@"
        ;;
    *) sed -n '5,14s/^# \{0,1\}//p' "$0"; exit 2 ;;
esac
