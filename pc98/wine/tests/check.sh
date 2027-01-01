#!/bin/bash
# check.sh FOLDER [on|off]...: runs the programs that build.sh made in FOLDER and compares what they say, with the switch
# AXP98_PC98=1 (on) and without it (off). "off" must give the same as Wine without the PC-98 patches.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
#
# Inside the closed box: WINE, WINESERVER and WINEPREFIX come from wsession.sh. The drive A: of the prefix becomes a folder
# of the test with the disk name GAMEDISK2.
#
# Without the switch, Wine ends programs for Windows 3.1 at random (the fault that W6 repairs), now and then even the first
# time that they use a disk. So a program that must leave a file gets up to 20 starts then. With the switch it gets one.
programs=$1; shift; here=$(cd "$(dirname "$0")" && pwd); failed=0 passed=0 notes=0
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
finish() { $WINESERVER -k; $WINESERVER -w; }
start() { # FILE SECONDS COMMAND...: runs a command of Windows until FILE is there, at most SECONDS; its messages go to $run/log
  local file=$1 seconds=$2 pid i; shift 2; rm -f "$C/$file"
  (cd "$run" && exec timeout $seconds $WINE "$@" >"$run/log" 2>&1) & pid=$!
  for ((i = 0; i < seconds * 10; i++)); do [ -s "$C/$file" ] && break; kill -0 $pid 2>/dev/null || { sleep 1; break; }; sleep 0.1; done
  sleep 0.3
}
starts() { # COUNT FILE start's arguments...: starts it until FILE is there, at most COUNT times
  local count=$1 file=$2 n; shift 2
  for ((n = 1; n <= count; n++)); do rm -f "$C/$file"; start "$@"; [ -s "$C/$file" ] && break; finish; done
}
ended() { # PROGRAM FILE: the function that Wine doesn't have and for which it ends the program, or the content of FILE
  local n found
  for ((n = 1; n <= 20; n++)); do
    WINEDEBUG=-all,err+all start $2 20 $1.exe
    found=$(grep -a -o 'unimplemented function [A-Za-z0-9._]*' "$run/log" | head -1)
    [ -n "$found" ] || [ -s "$C/$2" ] && break; finish
  done
  [ -s "$C/$2" ] && words "$C/$2" || echo "${found:-no file}"
}
pair() { # COUNT SECONDS COMMAND...: starter.exe, which starts second.exe and ends. What did the two leave?
  local count=$1 seconds=$2; shift 2; starts $count STARTER.BIN SECOND.BIN $seconds "$@"
  echo "starter $([ -s "$C/STARTER.BIN" ] && echo ran || echo failed), second $(cat "$C/SECOND.BIN" 2>/dev/null || echo stuck)"; finish
}

[ $# -gt 0 ] || set -- off on
for mode in "$@"; do
  case $mode in off) unset AXP98_PC98; tries=20;; on) export AXP98_PC98=1; tries=1;; *) echo "on or off?" >&2; exit 2;; esac
  finish

  starts $tries REGS.BIN REGS.BIN 60 regs.exe
  same "regs: INT 21h leaves DS and ES alone" "0000 0000" "$(words "$C/REGS.BIN")"

  starts $tries LABEL.BIN LABEL.BIN 30 label.exe
  # a word (0 = found, 12h = no more files) and the name of the disk
  name=$'0000 GAMEDISK.2'; none='0012 '
  found=$(for i in 0 1 2; do
    [ -e "$C/LABEL.BIN" ] || { echo "no file"; break; }
    echo "$(od -An -tx2 -j$((i * 16)) -N2 "$C/LABEL.BIN" | tr -d ' ') $(dd if="$C/LABEL.BIN" bs=1 skip=$((i * 16 + 2)) count=13 2>/dev/null | tr -d '\0')"; done)
  if [ $mode = on ]; then same "label: name of the disk, 3 ways to ask" "$name"$'\n'"$name"$'\n'"$name" "$found"
  else same "label: only a name with a drive finds it" "$none"$'\n'"$none"$'\n'"$name" "$found"; fi

  if [ $mode = on ]; then
    start IME.BIN 20 ime.exe; same "ime: 'no input method' as the answer" "0000 0000 0002 0000 0000 0002" "$(words "$C/IME.BIN")"
    start DIB16.BIN 20 dib16.exe; same "dib16: colours of an image, Windows 3.1" "1010 0010 0001 80ff 0000" "$(words "$C/DIB16.BIN")"
  else
    same "ime: the program is ended" "unimplemented function winnls.dll16.SENDIMEMESSAGE" "$(ended ime IME.BIN)"
    same "dib16: the program is ended" "unimplemented function msvideo.dll16.DRAWDIBCHANGEPALETTE" "$(ended dib16 DIB16.BIN)"
  fi
  finish

  # the fault is random, so this test needs more than one start, and without the switch it can't fail for want of a crash
  found=$(cd "$run" && timeout 60 $WINE entry.exe 2>/dev/null | tr -d '\r')
  same "entry: the way into Wine" $([ $mode = on ] && echo own || echo usual) "$found"
  if [ $mode = on ]; then
    found=$(for i in 1 2 3 4 5; do start MANY.BIN 60 many.exe; echo "$(words "$C/MANY.BIN")"; finish; done)
    same "many: name of the disk 500 times, 5 starts" $'01f4\n01f4\n01f4\n01f4\n01f4' "$found"
  else
    for ((n = 1; n <= 20; n++)); do start MANY.BIN 60 many.exe; finish; [ "$(words "$C/MANY.BIN")" = 01f4 ] || break; done
    if [ $n -le 20 ]; then same "many: the program crashes, here in start $n" "no file" "$(words "$C/MANY.BIN")"
    else notes=$((notes + 1)); echo "note    $mode many: no crash in 20 starts on this PC, so nothing is shown here; see entry"; fi
  fi

  if [ $mode = on ]; then same "starter: the second program goes on" "starter ran, second alive" "$(pair 1 60 starter.exe)"
    same "starter: switched off inside of Windows" "starter ran, second stuck" "$(pair 20 20 cmd /c 'set AXP98_PC98=&& starter.exe')"
    same "starter: switched on inside of Windows" "starter ran, second alive" \
      "$(unset AXP98_PC98; pair 1 60 cmd /c 'set AXP98_PC98=1&& starter.exe')"
  else same "starter: the second program is stuck" "starter ran, second stuck" "$(pair 20 20 starter.exe)"; fi

  found=$(cd "$run" && timeout 60 $WINE cursor.exe 2>/dev/null | tr -d '\r')
  same "cursor: DestroyCursor answers as always" "no pointer set: arrow 1, wait 0, large wait 1 (another one), icon 1, nothing 0
arrow set: arrow 0, wait 1, large wait 1 (another one), icon 1, nothing 0" "$found"

  found=$(cd "$run" && timeout 60 $WINE drawdib.exe 2>/dev/null | tr -d '\r')
  same "drawdib: colours of an image" "$(cat "$here/drawdib-$mode.txt")" "$found"
done
finish
echo "$passed passed, $failed failed$([ $notes = 0 ] || echo ", $notes without a result")"; [ $failed = 0 ]
