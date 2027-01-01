#!/bin/bash
# build.sh FOLDER: builds the test programs into FOLDER. Needs MinGW-w64 for i386 and Python 3.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
[ $# = 1 ] || { echo "usage: $0 FOLDER" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd); mkdir -p "$1" && cd "$1" || exit 2
for p in regs label ime many starter second dib16; do python3 -B "$here/makene.py" "$here/$p.S" $p.exe || exit 1; done
for p in drawdib cursor entry; do ${CROSS32:-i686-w64-mingw32-}gcc -O2 -Wall -o $p.exe "$here/$p.c" -lvfw32 -lgdi32 -luser32 || exit 1; done
echo "10 test programs built"
