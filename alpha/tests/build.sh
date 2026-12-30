#!/bin/bash
# axp98 - builds the native test programs
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
# build.sh OUTDIR     engine sources: AXP_SRC, or alpha/src beside this folder; FP source: AXP_FP (optional)
# The engine is interp.c, fp.c or else fp_stub.c, disasm.c, and the files named in AXP_EXTRA.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$1
src=${AXP_SRC:-$here/../src}
mkdir -p "$out"
rm -f "$out"/caserun "$out"/host_tests "$out"/pe_run
if [ ! -e "$src/interp.c" ]; then
    echo "no engine in $src" >&2
    exit 3
fi
engine=("$src"/interp.c)
fp=$src/fp_stub.c
if [ -e "$src/fp.c" ]; then fp=$src/fp.c; fi
if [ -n "${AXP_FP:-}" ]; then fp=$AXP_FP/fp.c; fi
engine+=("$fp")
for f in "$src"/disasm.c ${AXP_EXTRA:-}; do
    if [ -e "$f" ]; then engine+=("$f"); fi
done
cc=${CC:-gcc}
flags="-std=gnu11 -O2 -g -Wall -Wextra ${CFLAGS:-}"
rm -f "$out/no-fp"
if [ "$(basename "$fp")" = fp_stub.c ]; then touch "$out/no-fp"; fi      # for run-all.sh
$cc $flags -I"$here/../include" -I"$src" -o "$out/caserun" "$here/compare/caserun.c" "${engine[@]}" -lm
if [ -e "$here/directed/host_tests.c" ]; then
    python3 "$here/directed/make_code.py" "$out/guest_code.h"
    $cc $flags -I"$here/../include" -I"$out" -o "$out/host_tests" "$here/directed/host_tests.c" "${engine[@]}" -lm -lpthread
fi
if [ -e "$src/peload.c" ]; then
    $cc $flags -I"$here/../include" -I"$src" -o "$out/pe_run" "$here/directed/pe_run.c" "$src/peload.c" \
        $([ -e "$src/lowmem.c" ] && echo "$src/lowmem.c") "${engine[@]}" -lm
fi
