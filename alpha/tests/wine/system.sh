#!/bin/bash
# inside wbox.sh and wsession.sh (NOX=1): processor type and number, own libraries, exit codes, message for a missing library
# OWN = folder with an original msvcrt.dll of the user, MISSING = a console program that needs a library that is absent
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
cd /work/run/bin; n=0; bad=0
# backslashes are compared as slashes, they have a meaning in patterns
check() { n=$((n+1)); set -- "$1" "${2//\\//}" "${3//\\//}"; if [[ "$2" == $3 ]]; then echo "ok   $1"; else bad=$((bad+1)); echo "FAIL $1: '$2' instead of '$3'"; fi; }
run() { timeout 60 $WINE "$@" 2>/tmp/err | tr -d '\r'; }
all=$(nproc)
check "processor"            "$(run sysinfo.exe)" "architecture 2 (ALPHA) type 21064 *processors $all *"
for c in 1 3; do check "AXP98_CPUS=$c" "$(AXP98_CPUS=$c run sysinfo.exe)" "*processors $c mask $(printf %x $((2**c-1))) *"; $WINESERVER -k; $WINESERVER -w; done
check "AXP98_CPUS=0 is ignored" "$(AXP98_CPUS=0 run sysinfo.exe)" "*processors $all *"
$WINESERVER -k; $WINESERVER -w
check "library of Wine"      "$(run sysinfo.exe module msvcrt)" 'C:\windows\sys*\msvcrt.dll'
if [ -f "$OWN/msvcrt.dll" ]; then
  O=$WINEDLLOVERRIDES
  export AXP98_OWN_DLLS=$OWN
  check "own library without override" "$(run sysinfo.exe module msvcrt)" "?:*$OWN/msvcrt.dll"
  export WINEDLLOVERRIDES="$O;msvcrt=n,b"
  check "own library, Unix path"    "$(run sysinfo.exe module msvcrt)" "?:*$OWN/msvcrt.dll"
  AXP98_OWN_DLLS=$($WINE winepath -w "$OWN" 2>/dev/null | tr -d '\r')
  check "own library, Windows path" "$(run sysinfo.exe module msvcrt)" "$AXP98_OWN_DLLS"'\msvcrt.dll'
  check "own library in a child process" "$(run cmd /c sysinfo.exe module msvcrt)" "$AXP98_OWN_DLLS"'\msvcrt.dll'
  check "other libraries still found" "$(run sysinfo.exe module version)" 'C:\windows\sys*\version.dll'
  AXP98_OWN_DLLS=/does/not/exist
  check "folder does not exist" "$(run sysinfo.exe module msvcrt)" 'C:\windows\sys*\msvcrt.dll'
  export WINEDLLOVERRIDES=$O; unset AXP98_OWN_DLLS
fi
timeout 60 $WINE sysinfo.exe code 7 2>/dev/null; check "exit code 7" $? 7
WINEDEBUG=err-all timeout 60 $WINE sysinfo.exe crash >/tmp/out 2>/tmp/err; check "exit code of a crash" $? 5
check "output before the crash" "$(tr -d '\r' </tmp/out)" crash
check "no debugger" "$(pgrep -c winedbg)" 0
cat /tmp/err
if [ -n "$MISSING" ]; then cd "$(dirname "$MISSING")"; run "$(basename "$MISSING")"; cat /tmp/err; fi
echo "system: $((n-bad)) of $n passed"; [ $bad = 0 ]
