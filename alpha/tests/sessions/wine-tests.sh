#!/bin/bash
# wine-tests.sh OUTPUT_FOLDER DLL:TEST...: Wine's own tests as Alpha and as i386 programs; both must give the same result.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# Runs in box.sh, inside session.sh. Example: wine-tests.sh run/tests gdi32:dib opengl32:opengl
# A failure that both have comes from Wine or from the box (fonts, no real screen) and not from the Alpha part. LIMIT is the
# time for each run in seconds, REFERENCE another processor to compare with. One line for each test:
#   same  both ran to their end with the same failures, down to the last digit
#   DIFF  both ran to their end, but the results differ
#   TIME  stopped by the time limit
#   NONE  no test program, or it ended before its end, or it tested nothing
# Exit code 0 only if every line says "same".
. "$(dirname "$(readlink -f "$0")")/wine-env.sh"
out=$(realpath -m "$1"); shift; mkdir -p "$out"; reference=${REFERENCE:-i386}; limit=${LIMIT:-240}; bad=0
export WINEDEBUG=-all
use_driver || exit 1
cd /tmp || exit 1

result() {  # result FILE: number of tests, and the failures without process numbers and times
    tr -d '\r' <"$1" | grep -aE 'tests executed|Test failed|Test succeeded inside todo|unhandled exception' |
        sed -E 's/^[0-9a-f]+://; s/^([a-z0-9_]+\.c:[0-9]+):[0-9.]+ /\1 /'
}
without_long_numbers() { sed -E 's/\b(0x)?[0-9a-fA-F]{8,16}\b/#/g' "$1"; }

for t in "$@"; do
    dll=${t%:*} test=${t#*:}; name=$out/$AXP98_SESSION-$dll-$test; title="$AXP98_SESSION $t"
    missing=; times=; late=; short=
    for arch in alpha "$reference"; do
        rm -f "$name-$arch.log" "$name-$arch.txt"  # what an earlier run left here must not count
        [ -f "$build/dlls/$dll/tests/$arch-windows/${dll%.dll}_test.exe" ] || missing+=" $arch"
    done
    if [ -n "$missing" ]; then echo "NONE $title: no test program for$missing"; bad=1; continue; fi
    for arch in alpha "$reference"; do
        start=$SECONDS
        timeout "$limit" "$WINE" "$build/dlls/$dll/tests/$arch-windows/${dll%.dll}_test.exe" "$test" >"$name-$arch.log" 2>&1; rc=$?
        echo "exit code $rc" >>"$name-$arch.log"
        { result "$name-$arch.log"; echo "exit code $rc"; } >"$name-$arch.txt"
        "$WINESERVER" -k; "$WINESERVER" -w
        times+="${times:+, }$arch $((SECONDS - start)) s"
        # The last line of a test tells how much was tested. Without it, or with "0 tests", equal texts would prove nothing.
        # It must be the last line, because a child of the test prints such a line too.
        end=$(tail -2 "$name-$arch.txt" | head -1)
        if [[ $end != *"tests executed"* ]]; then
            short+="${short:+, }$arch: exit code $rc"
            [ $rc = 124 ] && late+="${late:+ }$arch"
        elif [[ $end == *" 0 tests executed"* ]]; then
            short+="${short:+, }$arch: 0 tests"
        fi
    done
    summary=$(grep -a 'tests executed' "$name-alpha.txt" | tail -1); summary=${summary#*: }
    if [ -n "$late" ]; then
        echo "TIME $title: stopped after $limit s ($late); $times"; bad=1
    elif [ -n "$short" ]; then
        echo "NONE $title: no complete result, $short; $times"; bad=1
    elif cmp -s "$name-alpha.txt" "$name-$reference.txt"; then
        echo "same $title: $summary; $times"
    else
        lines=$(diff "$name-alpha.txt" "$name-$reference.txt" | grep -c '^[<>]'); only=
        cmp -s <(without_long_numbers "$name-alpha.txt") <(without_long_numbers "$name-$reference.txt") &&
            only=", only in long numbers (addresses, error codes, colours)"
        echo "DIFF $title: $summary; $times; $lines lines differ$only"; bad=1
    fi
done
exit $bad
