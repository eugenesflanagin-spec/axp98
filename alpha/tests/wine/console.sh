#!/bin/bash
# inside wbox.sh and wsession.sh (NOX=1): console.sh [DIR]: own and original console programs; results are compared with the tools of the PC.
# DIR = folder with CAT.EXE, WC.EXE and SLEEP.EXE of the Resource Kit for Windows NT 4; without it only the own programs run
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
F=$1; cd $(mktemp -d); printf 'alpha beta gamma\nline two\n\n' >t1.txt; seq 5000 >t2.txt; bad=0; n=0
check() { n=$((n+1)); if [ "$1" = "$2" ]; then echo "PASS $3"; else echo "FAIL $3"; bad=$((bad+1)); diff <(echo "$1") <(echo "$2") | head -${LINES_MAX:-8}; fi; }
w() { timeout 60 $WINE "$@" 2>/tmp/err | tr -d '\r'; echo "rc=${PIPESTATUS[0]}"; }
check "$(w /work/run/bin/nt1.exe)" $'Alpha program: ntdll works\nrc=42' nt1
o=$(w /work/run/bin/hello.exe one "two words"); check "$(echo "$o" | tail -1)" "rc=7" hello-exit
check "$(echo "$o" | grep -c '^exception c0000005 caught')" 1 hello-exception
check "$(echo "$o" | grep -o 'processors [0-9]*')" "processors $(nproc)" hello-processors
if [ -n "$F" ]; then
check "$(w $F/CAT.EXE t1.txt)" "$(cat t1.txt; echo rc=0)" "original cat, small file"
check "$(w $F/CAT.EXE t2.txt)" "$(cat t2.txt; echo rc=0)" "original cat, 5000 lines"
check "$(w $F/CAT.EXE < t2.txt)" "$(cat t2.txt; echo rc=0)" "original cat, standard input"
check "$(w $F/WC.EXE t1.txt t2.txt | awk '/rc=/{print;next}{print $1,$2,$3}' | head -2)" "$(wc t1.txt t2.txt | awk '{print $1,$2,$3}' | head -2)" "original wc"
s=$(date +%s%N); o=$(w $F/SLEEP.EXE 2); e=$(( ($(date +%s%N) - s) / 1000000 ))
check "$o" "rc=0" "original sleep 2, exit"; [ $e -ge 2000 ] && [ $e -lt 6000 ]; check $? 0 "original sleep 2, took $e ms"
fi
[ -s /tmp/err ] && head -20 /tmp/err
echo "$((n-bad)) of $n passed"; exit $bad
