#!/bin/bash
# all.sh: build the own test programs and run all tests, one after the other. Runs outside the box, see README.md.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
#
# The variables of wbox.sh, and folders with programs from the user's own discs, as seen in the box (/orig/...).
# A test without its folder is left out, and that is said. README.md shows how to unpack the programs from a disc.
#   T_FILEBAT   CAT.EXE, WC.EXE, SLEEP.EXE and ROBOCOPY.EXE of the Resource Kit for Windows NT 4
#   T_PROGRAMS  notepad.exe, calc.exe, winmine.exe, wordpad.exe and mspaint.exe of Windows NT 4
#   T_ULIB      find.exe, fc.exe, comp.exe, attrib.exe and tree.com of Windows NT 4; may be the same folder as T_PROGRAMS
#   T_MSVCRT    an original msvcrt.dll
#   T_PREFIX    prefix, default /work/run/prefix
#   WAIT        how many seconds a window may take to appear, default 180
here=$(cd "$(dirname "$0")" && pwd); fail=0 left=0
t() { # NAME VARIABLES... -- COMMAND...
  local n=$1 v=(); shift; while [ "$1" != -- ]; do v+=("$1"); shift; done; shift
  local o; o=$("$here/wbox.sh" env ${T_PREFIX:+WINEPREFIX="$T_PREFIX"} ${WAIT:+WAIT="$WAIT"} "${v[@]}" wsession.sh "$@" 2>&1); local rc=$?
  if [ $rc = 0 ]; then echo "PASS $n: $(echo "$o" | tail -1)"; else echo "FAIL $n, exit code $rc"; echo "$o" | tail -${N:-30} | sed 's/^/    /'; fail=$((fail+1)); fi
}
out() { echo "LEFT OUT $1: $2 is missing"; left=$((left+1)); }
"$here/wbox.sh" build.sh || exit 1
t console NOX=1 -- console.sh $T_FILEBAT
for i in thr rules fault cxxeh stack overflow suspend pages; do t $i NOX=1 -- rules.sh $i; done
if [ -n "$T_MSVCRT" ]; then t crtcmp NOX=1 -- bash -c 'cp "$1/msvcrt.dll" /tmp/orig.dll; cd /work/run/bin; $WINE crtcmp.exe Z:\\tmp\\orig.dll 2>/tmp/err' - "$T_MSVCRT"
else t crtcmp NOX=1 -- rules.sh crtcmp; fi
v=; "$here/video.sh" "$AXP98_WORK/run/colours.avi" && v=/work/run/colours.avi || out "libs, video part" ffmpeg
t libs NOX=1 -- libs.sh $v
t oldnt -- oldnt.sh
t system NOX=1 OWN="$T_MSVCRT" -- system.sh
t msgbox -- msgbox.sh
[ -n "$T_ULIB" ] && t ulib NOX=1 -- ulib.sh "$T_ULIB" || out ulib T_ULIB
[ -n "$T_FILEBAT" ] && t robocopy NOX=1 -- robocopy.sh "$T_FILEBAT/ROBOCOPY.EXE" || out robocopy T_FILEBAT
[ -n "$T_PROGRAMS" ] && t input WM=1 -- input.sh "$T_PROGRAMS" /work/run/shots/input || out input T_PROGRAMS
[ -n "$T_PROGRAMS" ] && t mfc WM=1 -- mfc.sh "$T_PROGRAMS" /work/run/shots/mfc || out mfc T_PROGRAMS
echo "$fail failed, $left left out"; [ $fail = 0 ]
