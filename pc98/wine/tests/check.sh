#!/bin/bash
# check.sh FOLDER [on|off]...: runs the programs that build.sh made in FOLDER and compares what they say, with the switch
# AXP98_PC98=1 (on) and without it (off). "off" must give the same as Wine without the PC-98 patches.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
#
# Inside the closed box: WINE, WINESERVER and WINEPREFIX come from wsession.sh. The drive A: of the prefix becomes a folder
# of the test with the disk name GAMEDISK2.
programs=$1; shift; here=$(cd "$(dirname "$0")" && pwd); failed=0 passed=0
export WINEDEBUG=-all
C=$WINEPREFIX/drive_c; disk=$(mktemp -d); run=$(mktemp -d); trap 'rm -rf "$disk" "$run"' EXIT
cp "$programs"/*.exe "$run/"; echo GAMEDISK2 >"$disk/.windows-label"; echo x >"$disk/readme.txt"
ln -sfn "$disk" "$WINEPREFIX/dosdevices/a:"
$WINE reg add 'HKLM\Software\Wine\Drives' /v a: /d floppy /f >/dev/null

same() { # NAME EXPECTED FOUND
  if [ "$2" = "$3" ]; then passed=$((passed + 1)); echo "ok      $mode $1"
  else failed=$((failed + 1)); echo "FAILED  $mode $1"; diff <(echo "$2") <(echo "$3") | sed 's/^/          /'; fi
}
words() { [ -e "$1" ] && od -An -v -tx2 "$1" | tr -s ' \n' ' ' | sed 's/^ //; s/ $//' || echo "no file"; }
start() { # PROGRAM FILE SECONDS: runs it until FILE is there, at most SECONDS
  rm -f "$C/$2"; (cd "$run" && exec timeout $3 $WINE $1.exe >/dev/null 2>&1) & local pid=$!
  for ((i = 0; i < $3 * 10; i++)); do [ -s "$C/$2" ] && break; kill -0 $pid 2>/dev/null || { sleep 1; break; }; sleep 0.1; done
  sleep 0.3
}
finish() { $WINESERVER -k; $WINESERVER -w; }

[ $# -gt 0 ] || set -- off on
for mode in "$@"; do
  case $mode in off) unset AXP98_PC98;; on) export AXP98_PC98=1;; *) echo "on or off?" >&2; exit 2;; esac
  finish

  start regs REGS.BIN 60
  same "regs: INT 21h leaves DS and ES alone" "0000 0000" "$(words "$C/REGS.BIN")"

  # without the switch the fault of "many" can hit this program too, so it gets five tries
  for _ in 1 2 3 4 5; do start label LABEL.BIN 30; [ -s "$C/LABEL.BIN" ] || [ $mode = on ] && break; finish; done
  # a word (0 = found, 12h = no more files) and the name of the disk
  name=$'0000 GAMEDISK.2'; none='0012 '
  found=$(for i in 0 1 2; do
    [ -e "$C/LABEL.BIN" ] || { echo "no file"; break; }
    echo "$(od -An -tx2 -j$((i * 16)) -N2 "$C/LABEL.BIN" | tr -d ' ') $(dd if="$C/LABEL.BIN" bs=1 skip=$((i * 16 + 2)) count=13 2>/dev/null | tr -d '\0')"; done)
  if [ $mode = on ]; then same "label: name of the disk, 3 ways to ask" "$name"$'\n'"$name"$'\n'"$name" "$found"
  else same "label: only a name with a drive finds it" "$none"$'\n'"$none"$'\n'"$name" "$found"; fi

  start ime IME.BIN 20
  if [ $mode = on ]; then same "ime: 'no input method' as the answer" "0000 0000 0002 0000 0000 0002" "$(words "$C/IME.BIN")"
  else same "ime: the program is ended" "no file" "$(words "$C/IME.BIN")"; fi
  finish

  start many MANY.BIN 60
  if [ $mode = on ]; then same "many: name of the disk, 500 times" 01f4 "$(words "$C/MANY.BIN")"
  else same "many: the program crashes on the way" "no file" "$(words "$C/MANY.BIN")"; fi
  finish

  rm -f "$C/STARTER.BIN"; start starter SECOND.BIN 20
  if [ $mode = on ]; then same "starter: the second program goes on" "alive" "$(cat "$C/SECOND.BIN" 2>/dev/null)"
  else same "starter: the second program is stuck" "" "$(cat "$C/SECOND.BIN" 2>/dev/null)"; fi
  same "starter: it had run itself" yes "$([ -s "$C/STARTER.BIN" ] && echo yes || echo no)"
  finish

  found=$(cd "$run" && timeout 60 $WINE drawdib.exe 2>/dev/null | tr -d '\r')
  same "drawdib: colours of an image" "$(cat "$here/drawdib-$mode.txt")" "$found"
done
finish
echo "$passed passed, $failed failed"; [ $failed = 0 ]
