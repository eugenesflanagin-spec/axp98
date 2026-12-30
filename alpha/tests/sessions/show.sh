#!/bin/bash
# show.sh OUTPUT_FOLDER: the original winver and winmine in the running session, seen and operated from outside of Wine.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# Runs in box.sh, inside session.sh. Needs the user's own files winver.exe and winmine.exe of Windows NT 4 for Alpha, anywhere
# in the folder AXP98_PROGRAMS. ORIG names another folder as seen in the box. If there are several versions, ORIG_PART, a part
# of the path, chooses one. Exit code 0 passed, 1 failed, 77 programs not there.
# Checks for each program: the right display driver is loaded; the process runs our engine; the desktop knows the window;
# something is drawn in it; it obeys mouse and keyboard of the desktop; it ends with the expected code.
here=$(dirname "$(readlink -f "$0")"); . "$here/wine-env.sh"
scale=${SCALE:-1}  # places on the desktop are in its own units, pictures and Wine's windows in points of the screen
out=$1; mkdir -p "$out"; desk=$here/desk.py; fails=0
winver=$(find_program winver.exe) && winmine=$(find_program winmine.exe) ||
    { echo "SKIPPED: no winver.exe or no winmine.exe for Alpha in ${ORIG:-/orig (AXP98_PROGRAMS)}${ORIG_PART:+ with $ORIG_PART in the path}"; exit 77; }
printf 'program: %s\n' "$winver" "$winmine"

ok() { echo "ok   $1"; }
no() { echo "FAIL $1"; fails=$((fails + 1)); }
check() { local text=$1; shift; if "$@"; then ok "$text"; else no "$text"; fi; }
picture() { [ "$AXP98_SESSION" = kwin ] || "$desk" shot "$out/$AXP98_SESSION-$1.png"; }
field() { python3 -c 'import json,sys; w=json.load(sys.stdin); print(eval(sys.argv[1], {}, {"w": w}))' "$1"; }
colours() {  # colours FILE X Y W H: number of different colours in this part of a picture
    python3 -c 'import sys; from PIL import Image
x, y, w, h = map(int, sys.argv[2:]); print(len(Image.open(sys.argv[1]).convert("RGB").crop((x, y, x+w, y+h)).getcolors(99999999)))' "$@"
}
start() {  # start PROGRAM TITLE: sets pid and win
    "$WINE" "$1" >"$out/$AXP98_SESSION-$(basename "$1").log" 2>&1 & pid=$!
    local t=$SECONDS
    if win=$("$desk" wait "$2" 60); then ok "window '$2' after $((SECONDS - t)) s"; else no "window '$2'"; kill $pid; return 1; fi
    echo "     $win"
    # the process that owns the window must have our engine and the driver of this kind of session
    local maps; maps=$(cat /proc/$pid/maps)
    check "Linux half of the $driver driver is loaded" grep -q "/wine$driver.so" <<<"$maps"
    check "Alpha half of the $driver driver is loaded" grep -qE "(sysalpha|alpha-windows)/wine$driver.drv" <<<"$maps"
    check "the processor library for Alpha is loaded" grep -q "/wow64axp.dll" <<<"$maps"
    sleep 1.5  # until everything is painted
}
finish() {  # finish CODE TEXT
    local i; for i in $(seq 50); do kill -0 $pid 2>/dev/null || break; sleep 0.2; done
    if kill -0 $pid 2>/dev/null; then no "$2: still running"; kill $pid; else wait $pid; local rc=$?; check "$2, exit code $rc" [ $rc = "$1" ]; fi
}

use_driver || exit 1

echo "== winver"
if start "$winver" "About"; then
    picture winver
    if [ "$AXP98_SESSION" != kwin ]; then
        # shellcheck disable=SC2046
        n=$(colours "$out/$AXP98_SESSION-winver.png" $(field "' '.join(str(int(v * $scale)) for v in w['frame'])" <<<"$win"))
        check "the window has $n colours" [ "$n" -gt 20 ]
    fi
    # the middle of the OK button, seen from the lower right corner of the window
    # shellcheck disable=SC2046
    "$desk" click $(field "w['frame'][0] + w['frame'][2] - 73 / $scale, w['frame'][1] + w['frame'][3] - 26 / $scale" <<<"$win" | tr -d '(,)')
    finish 0 "a mouse click on OK closes it"
fi

echo "== winmine"
if start "$winmine" "Minesweeper"; then
    picture winmine
    # lower right corner of the window; on X11 the desktop's frame does not count
    box=client; [ $driver = wayland ] && box=frame
    read -r right low < <(field "(w['$box'][0] + w['$box'][2]) * $scale, (w['$box'][1] + w['$box'][3]) * $scale" <<<"$win" | tr -d '(,)')
    # The field ends 8 points before the right and lower edge and has cells of 16 points. The offset is that of the frame,
    # which Wine draws itself on Wayland.
    e=$([ $driver = wayland ] && echo "${FRAME:-3}" || echo 0)
    cx=$((${right%.*} - e - 8 - 5 * 16 + 8)) cy=$((${low%.*} - e - 8 - 5 * 16 + 8))
    "$desk" click "$(python3 -c "print($cx / $scale)")" "$(python3 -c "print($cy / $scale)")"; sleep 1; picture winmine-click
    if [ "$AXP98_SESSION" != kwin ]; then
        a=$(colours "$out/$AXP98_SESSION-winmine.png" $((cx - 6)) $((cy - 6)) 13 13)
        b=$(colours "$out/$AXP98_SESSION-winmine-click.png" $((cx - 6)) $((cy - 6)) 13 13)
        changed=$(compare -metric AE "$out/$AXP98_SESSION-winmine.png" "$out/$AXP98_SESSION-winmine-click.png" null: 2>&1)
        check "a click changes the picture ($changed points, colours in the cell $a, then $b)" [ "${changed%%[ .]*}" -gt 30 ]
    fi
    "$desk" key F2; sleep 0.5; "$desk" key alt+F4; finish 0 "Alt+F4 closes it"
fi
echo "== $AXP98_SESSION: $fails failed"
exit $((fails > 0))
