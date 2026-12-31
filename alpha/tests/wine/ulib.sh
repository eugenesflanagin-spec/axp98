#!/bin/bash
# inside wbox.sh and wsession.sh (NOX=1): console programs of Windows NT that need ulib.dll from the user's own disc
# more and chcp are left out: without a console they print nothing, the i386 versions neither
# usage: ulib.sh DIR (with find.exe, fc.exe, comp.exe, attrib.exe and tree.com)
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
D=$1; T=$(mktemp -d); cd "$T"; n=0; bad=0
prog() { find "$D" -maxdepth 1 \( -iname "$1.exe" -o -iname "$1.com" \) | head -1; }
for p in find fc comp attrib tree; do [ -n "$(prog $p)" ] || { echo "$p is not in the folder $D"; exit 2; }; done
check() { n=$((n+1)); if [[ "$2" == *"$3"* ]]; then echo "ok   $1"; else bad=$((bad+1)); echo "FAIL $1: '$2'"; fi; }
run() { p=$(prog $1); shift; timeout 60 $WINE "$p" "$@" 2>/tmp/err | tr -d '\r'; }
# words with quotes must come from a batch file
bat() { p=$(prog $1); printf '@"Z:%s" %s\r\n' "${p//\//\\}" "$2" >t.bat; timeout 60 $WINE cmd /c t.bat 2>/tmp/err | tr -d '\r'; }
printf 'one line\r\nthe second\r\nthird line\r\n' >a.txt; printf 'one line\r\nthe 2nd...\r\nthird line\r\n' >b.txt; mkdir -p dir/sub
check find      "$(bat find '"second" a.txt')" "the second"
check "find, count" "$(bat find '/c "line" a.txt')" "A.TXT: 2"
check fc        "$(run fc a.txt b.txt)" "the 2nd..."
check comp      "$(echo n | run comp a.txt b.txt)" "Compare error at OFFSET"
check attrib    "$(run attrib a.txt)" "a.txt"
run attrib +r a.txt; check "attrib +r" "$([ -w a.txt ] || echo readonly)" readonly
check tree      "$(run tree /a)" "sub"
echo "ulib: $((n-bad)) of $n passed"; [ $bad = 0 ]
