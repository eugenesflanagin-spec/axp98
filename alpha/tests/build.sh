#!/bin/bash
# axp98 - builds the native test programs
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
# build.sh OUTDIR     engine sources: AXP_SRC, or alpha/src beside this folder; FP source: AXP_FP (optional)
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$1
src=${AXP_SRC:-$here/../src}
mkdir -p "$out"
if [ ! -e "$src/interp.c" ]; then
    echo "no engine in $src" >&2
    exit 3
fi
engine=("$src"/interp.c)
for f in fp.c fp_stub.c; do
    if [ -n "${AXP_FP:-}" ] && [ -e "$AXP_FP/$f" ]; then engine+=("$AXP_FP/$f")
    elif [ -e "$src/$f" ]; then engine+=("$src/$f"); fi
done
for f in "$src"/*.c; do
    case $(basename "$f") in interp.c|fp.c|fp_stub.c|pe*.c|main.c) ;; *) engine+=("$f") ;; esac
done
cc=${CC:-gcc}
flags="-std=gnu11 -O2 -g -Wall -Wextra ${CFLAGS:-}"
$cc $flags -I"$here/../include" -o "$out/axprun" "$here/compare/axprun.c" "${engine[@]}" -lm
if [ -e "$here/directed/host_tests.c" ]; then
    python3 "$here/directed/make_code.py" "$out/guest_code.h"
    $cc $flags -I"$here/../include" -I"$out" -o "$out/host_tests" "$here/directed/host_tests.c" "${engine[@]}" -lm -lpthread
fi
