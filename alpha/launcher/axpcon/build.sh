#!/bin/bash
# Build the two helpers axpcon.exe and axpwin.exe with the MinGW-w64 compiler.
# usage: build.sh [OUTPUT_DIR]      (default: this folder)
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
set -e
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-$here}
cc=${CC:-x86_64-w64-mingw32-gcc}
mkdir -p "$out"
# No C library: the file must depend on nothing but kernel32 and user32. No time stamp, so that every build is equal.
# shellcheck disable=SC2054  # the comma belongs to the option
flags=(-Os -Wall -Wextra -Werror -ffreestanding -fno-asynchronous-unwind-tables -fno-stack-protector -mno-stack-arg-probe
       -nostdlib -s -e start -Wl,--no-insert-timestamp)
"$cc" "${flags[@]}" -mconsole -o "$out/axpcon.exe" "$here/axpcon.c" -lkernel32
"$cc" "${flags[@]}" -mwindows -DAXPWIN -o "$out/axpwin.exe" "$here/axpcon.c" -luser32 -lkernel32
echo "$out/axpcon.exe $out/axpwin.exe"
