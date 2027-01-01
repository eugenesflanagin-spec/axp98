#!/bin/bash
# inside wbox.sh and wsession.sh with WM=1: wordpad and mspaint of Windows NT 4 are used for real; both need mfc42u.dll
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
# usage: mfc.sh DIR_WITH_PROGRAMS SHOT_DIR; WAIT = how many seconds a window may take, default 180
P=$1 S=$2 WAIT=${WAIT:-180}; mkdir -p "$S"; cd "$P" || exit 2; n=0 bad=0; C=$WINEPREFIX/drive_c
# without these files Wine would start its own wordpad
for p in wordpad mspaint; do [ -f $p.exe ] || { echo "$p.exe is not in the folder $P; the name must have small letters"; exit 2; }; done
check() { n=$((n+1)); if [ "$1" = "$2" ]; then echo "PASS $3"; else echo "FAIL $3: got '$1', expected '$2'"; bad=$((bad+1)); fi; }
shot() { sleep 0.5; import -window root "$S/$1.png"; }
# start PROGRAM NAME: sets PID, W (the window) and its position. Without a window the test ends here.
start() {
  $WINE "$1" >"$S/${1%.*}.log" 2>&1 & PID=$!; W=; local end=$((SECONDS+WAIT)) why="within $WAIT seconds"
  while [ $SECONDS -lt $end ]; do
    W=$(xdotool search --onlyvisible --name "$2" 2>/dev/null | tail -1); [ -n "$W" ] && break
    kill -0 $PID 2>/dev/null || { why="before the program ended"; break; }; sleep 0.25
  done
  if [ -z "$W" ]; then shot no-window; tail -5 "$S/${1%.*}.log"; echo "FAIL $1: no window '$2' $why. The rest was not tested."; exit 1; fi
  sleep 3; geo
}
geo() { eval $(xdotool getwindowgeometry --shell $W); }
key() { xdotool key "$@"; sleep 0.6; }
# sets END. Not in $( ): a shell of its own cannot ask for the exit code of a program that this shell has started
waitend() { END=running; for i in $(seq 40); do kill -0 $PID 2>/dev/null || { wait $PID; END="ended $?"; return; }; sleep 0.25; done; }
save() { key Home; key shift+End; xdotool type --delay 40 "$1"; sleep 0.4; shot "$2"; key Return; sleep 2; }
rm -f $C/word.rtf $C/paint.bmp
$WINE wineboot >/dev/null 2>&1    # Wine itself starts here, so that this time isn't lost when waiting for the first window

start wordpad.exe WordPad; key ctrl+b; xdotool type --delay 40 'Bold words'; key ctrl+b; xdotool type --delay 40 ' and plain ones.'; key Return
xdotool type --delay 40 'Second line'; shot wordpad1; key ctrl+s; sleep 1.5; save 'C:\word.rtf' wordpad2; shot wordpad3
check "$(head -c 5 $C/word.rtf 2>/dev/null)" '{\rtf' "wordpad saved an RTF file"
check "$(grep -c '\\b[ \\].*Bold words' $C/word.rtf 2>/dev/null)" 1 "bold text"
check "$(grep -c 'Second line' $C/word.rtf 2>/dev/null)" 1 "second line"
key alt+F4; waitend; check "$END" "ended 0" "wordpad ends"

start mspaint.exe Paint; shot paint0; key ctrl+n; sleep 0.5
for d in "20 60 140 160" "140 60 20 160"; do set -- $d; xdotool mousemove $((X+80+$1)) $((Y+40+$2)) mousedown 1; for i in $(seq 10); do xdotool mousemove $((X+80+$1+($3-$1)*i/10)) $((Y+40+$2+($4-$2)*i/10)); sleep 0.05; done; xdotool mouseup 1; sleep 0.3; done
shot paint1; key ctrl+s; sleep 1.5; save 'C:\paint.bmp' paint2; shot paint3
k=$(magick $C/paint.bmp -alpha off -fuzz 10% -fill white +opaque black -negate -format '%[fx:int(mean*w*h+0.5)]' info: 2>/dev/null); echo "black points in the saved picture: $k"
# each line has 121 points, and they share one or two where they cross
check "$([ "${k:-0}" -ge 240 ] && [ "${k:-0}" -le 242 ] && echo yes)" yes "two lines are in the saved picture"
key alt+F4; waitend; check "$END" "ended 0" "mspaint ends"
echo "$((n-bad)) of $n passed"; exit $bad
