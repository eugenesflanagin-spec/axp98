#!/bin/bash
# inside wsession.sh with WM=1: real input (XTEST) to programs in windows with a title bar
# usage: input.sh DIR_WITH_PROGRAMS SHOT_DIR; WAIT = how many seconds a window may take, default 180
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
P=$1 S=$2 WAIT=${WAIT:-180}; mkdir -p $S; cd $P || exit 2; n=0 bad=0
# without these files Wine would start its own notepad
for p in notepad calc winmine; do [ -f $p.exe ] || { echo "$p.exe is not in the folder $P; the name must have small letters"; exit 2; }; done
C=$WINEPREFIX/drive_c
check() { n=$((n+1)); if [ "$1" = "$2" ]; then echo "PASS $3"; else echo "FAIL $3: got '$1', expected '$2'"; bad=$((bad+1)); fi; }
shot() { sleep 0.5; import -window root $S/$1.png; }
# start PROGRAM NAME: sets PID, W (the window) and its position. Without a window the test ends here.
start() {
  $WINE "$1" >"$S/${1%.*}.log" 2>&1 & PID=$!; W=; local end=$((SECONDS+WAIT)) why="within $WAIT seconds"
  while [ $SECONDS -lt $end ]; do
    W=$(xdotool search --onlyvisible --name "$2" 2>/dev/null | tail -1); [ -n "$W" ] && break
    kill -0 $PID 2>/dev/null || { why="before the program ended"; break; }; sleep 0.25
  done
  if [ -z "$W" ]; then shot no-window; tail -5 "$S/${1%.*}.log"; echo "FAIL $1: no window '$2' $why. The rest was not tested."; exit 1; fi
  sleep 1.5; geo
}
geo() { eval $(xdotool getwindowgeometry --shell $W); }
frame() { xprop -id $W _NET_FRAME_EXTENTS | grep -oE '[0-9]+, [0-9]+, [0-9]+, [0-9]+'; }
click() { xdotool mousemove $((X+$1)) $((Y+$2)); sleep 0.1; xdotool click ${3:-1}; sleep 0.3; }
key() { xdotool key "$@"; sleep 0.4; }
closebutton() { geo; echo "$X $Y $WIDTH"; xdotool mousemove $((X+WIDTH-12)) $((Y-20)) click 1; }
# sets END. Not in $( ): a shell of its own cannot ask for the exit code of a program that this shell has started
waitend() { END=running; for i in $(seq 40); do kill -0 $PID 2>/dev/null || { wait $PID; END="ended $?"; return; }; sleep 0.25; done; }

$WINE wineboot >/dev/null 2>&1    # Wine itself starts here, so that this time isn't lost when waiting for the first window

# --- notepad: type, save through the menu and the file dialog, move by the title bar, close with the close button
rm -f $C/typed.txt; start notepad.exe Notepad; check "$(frame)" "5, 5, 42, 5" "notepad has a title bar"
xdotool type --delay 30 'Alpha typed this: 0123456789 (a+b)*c = "x"; Umlaut no, TAB:'; key Tab; xdotool type 'end'; key Return
xdotool type --delay 30 'second line'; shot notepad1
key alt+f; shot notepad2; key a; sleep 1.5; shot notepad3
key Home; key shift+End; xdotool type --delay 40 'C:\typed.txt'; sleep 0.3; shot notepad4; key Return; sleep 1.5; shot notepad5
check "$(cat $C/typed.txt 2>/dev/null | od -c | head -20)" "$(printf 'Alpha typed this: 0123456789 (a+b)*c = "x"; Umlaut no, TAB:\tend\r\nsecond line' | od -c)" "notepad saved what was typed"
closebutton; waitend; check "$END" "ended 0" "notepad ends by its close button"

# --- calc
start calc.exe Calculator; shot calc1
A=$X,$Y; xdotool mousemove $((X+80)) $((Y-20)) mousedown 1; for i in 1 2 3 4 5 6 7 8; do xdotool mousemove_relative 20 10; sleep 0.05; done; xdotool mouseup 1; sleep 0.7; geo
check "$X,$Y" "$((${A%,*}+160)),$((${A#*,}+80))" "calc moves with its title bar"
xdotool type --delay 60 '1234*5678='; shot calc2
key ctrl+c; sleep 0.5; check "$(xclip -o -selection clipboard 2>/dev/null | tr -d ' ')" "7006652" "calc calculates, result through the clipboard"
closebutton; waitend; check "$END" "ended 0" "calc ends by its close button"

# --- winmine
start winmine.exe Minesweeper; shot winmine1
click 20 70; shot winmine2; click 100 150; click 60 120; click 36 150 3; shot winmine3
echo "winmine size $WIDTH x $HEIGHT"; closebutton; waitend; check "$END" "ended 0" "winmine ends by its close button"
echo "$((n-bad)) of $n passed"; exit $bad
