#!/bin/bash
# wine-tests.sh OUTPUT_FOLDER DLL:TEST...: Wine's own tests as Alpha and as i386 programs; both must give the same result.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# Runs in box.sh, inside session.sh. Example: wine-tests.sh run/tests gdi32:dib opengl32:opengl
# A failure that both have comes from Wine or from the box (fonts, no real screen) and not from the Alpha part. LIMIT is the
# time for each run in seconds, REFERENCE another processor to compare with. Exit code 1 if a result differs or is missing.
. "$(dirname "$(readlink -f "$0")")/wine-env.sh"
out=$(realpath -m "$1"); shift; mkdir -p "$out"; reference=${REFERENCE:-i386}; bad=0
export WINEDEBUG=-all
use_driver || exit 1
cd /tmp || exit 1

result() {  # result FILE: number of tests, and the failures without process numbers and times
    tr -d '\r' <"$1" | grep -aE 'tests executed|Test failed|Test succeeded inside todo|unhandled exception' |
        sed -E 's/^[0-9a-f]+://; s/^([a-z0-9_]+\.c:[0-9]+):[0-9.]+ /\1 /; s/\b(0x)?[0-9a-fA-F]{8,16}\b/#/g'
}
for t in "$@"; do
    dll=${t%:*} test=${t#*:}; name=$AXP98_SESSION-$dll-$test
    for arch in alpha "$reference"; do
        exe=$build/dlls/$dll/tests/$arch-windows/${dll%.dll}_test.exe
        [ -f "$exe" ] || { echo "$t: no test program for $arch"; continue; }
        start=$SECONDS
        timeout "${LIMIT:-240}" "$WINE" "$exe" "$test" >"$out/$name-$arch.log" 2>&1; rc=$?
        echo "exit code $rc" >>"$out/$name-$arch.log"
        result "$out/$name-$arch.log" >"$out/$name-$arch.txt"; echo "exit code $rc" >>"$out/$name-$arch.txt"
        "$WINESERVER" -k; "$WINESERVER" -w
        declare "time_${arch}=$((SECONDS - start))"
    done
    summary=$(grep -a 'tests executed' "$out/$name-alpha.txt" | tail -1); summary=${summary#*: }
    # shellcheck disable=SC2154
    times="alpha ${time_alpha} s, $reference $(eval "echo \$time_$reference") s"
    if grep -q '^exit code 124' "$out/$name-alpha.txt" "$out/$name-$reference.txt"; then
        echo "TIME $AXP98_SESSION $t: stopped after ${LIMIT:-240} s ($(grep -l '^exit code 124' "$out/$name-alpha.txt" "$out/$name-$reference.txt" | sed 's/.*-//;s/\.txt//' | paste -sd' ')); $times"; bad=1
    elif ! grep -q 'tests executed' "$out/$name-alpha.txt" || ! grep -q 'tests executed' "$out/$name-$reference.txt"; then
        # no such test, or it ended before its end: equal texts would prove nothing
        echo "NONE $AXP98_SESSION $t: no complete result, alpha: $(tail -1 "$out/$name-alpha.txt"), $reference: $(tail -1 "$out/$name-$reference.txt"); $times"; bad=1
    elif cmp -s "$out/$name-alpha.txt" "$out/$name-$reference.txt"; then
        echo "same $AXP98_SESSION $t: $summary; $times"
    else
        echo "DIFF $AXP98_SESSION $t: $summary; $times; $(diff "$out/$name-alpha.txt" "$out/$name-$reference.txt" | grep -c '^[<>]') lines differ"; bad=1
    fi
done
exit $bad
