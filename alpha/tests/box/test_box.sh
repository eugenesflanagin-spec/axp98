#!/bin/bash
# test_box.sh: checks what box.sh promises. Exit code 0 = all right.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
here=$(cd "$(dirname "$0")" && pwd); t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
mkdir "$t/work" "$t/programs"; echo original > "$t/programs/a.exe"; bad=0 n=0
check() { n=$((n+1)); if [ "$1" = "$2" ]; then echo "PASS $3"; else echo "FAIL $3: got '$1', expected '$2'"; bad=$((bad+1)); fi; }
b() { "$here/box.sh" --work "$t/work" --programs "$t/programs" "$@" 2>&1; }
check "$(b hostname)" axp98-test "name of the computer"
check "$(b sh -c 'whoami; id -un; echo $USER $LOGNAME $HOME' | tr '\n' ' ')" "axp98 axp98 axp98 axp98 /home/axp98 " "name of the user"
check "$(b sh -c 'ls /home')" axp98 "no other home folder"
check "$(b sh -c 'ls -A /home/axp98 | wc -l')" 0 "the home folder is empty"
check "$(b sh -c 'test -e '"$(printf %q "$HOME")"'/.bashrc -o -e '"$(printf %q "$HOME")"'/.config && echo seen || echo hidden')" hidden "the user's home folder is hidden"
check "$(b sh -c 'ls /dev/dri /dev/snd /dev/input 2>/dev/null | wc -l')" 0 "no graphics card, sound or input device"
check "$(b sh -c 'ls /sys/class/net 2>/dev/null; tail -n +3 /proc/net/dev | cut -d: -f1 | tr -d " "')" lo "no network"
# counted by the shell itself: ls and wc would be processes in the box, too, and their number depends on the moment
check "$(b sh -c 'set -- /proc/[0-9]*; echo $#')" 2 "no processes of the PC, only bwrap and the command"
sleep 98.98 & other=$!
all='for p in /proc/[0-9]*; do tr "\0" " " < $p/cmdline; echo; done'
check "$(sh -c "$all" 2>/dev/null | grep -c 'sleep 98[.]98')" 1 "a process of the PC is seen outside the box ..."
check "$(b sh -c "$all" | grep -c 'sleep 98[.]98')" 0 "... and not in it"
kill $other; wait $other 2>/dev/null
check "$(b sh -c 'env | grep -cE "DISPLAY|WAYLAND|DBUS|XDG|WINE|SSH"')" 0 "no variables of the session"
check "$(b sh -c 'grep -c . /etc/passwd; ls /etc | wc -l' | head -1)" 3 "own user list"
check "$(b sh -c 'echo x > /orig/a.exe' >/dev/null; cat "$t/programs/a.exe")" original "programs can only be read"
check "$(b sh -c 'echo x > /work/new; echo x 2>/dev/null > /usr/new || echo refused'; cat "$t/work/new")" $'refused\nx' "only /work can be written"
refused() { "$here/box.sh" "$@" true 2>&1 | grep -c 'has the home folder in it'; }
real=$(getent passwd "$(id -u)" | cut -d: -f6); up=$(dirname "$(realpath "$real")")
check "$(refused --work "$HOME")" 1 "refuses the home folder as /work"
check "$(refused --work "$up")" 1 "refuses the folder above the home folder"
check "$(refused --work /)" 1 "refuses / as /work"
ln -s "$up" "$t/link"; check "$(refused --work "$t/link")" 1 "refuses a link to it"
check "$(HOME=$t refused --work "$up")" 1 "refuses it also when HOME names another folder"
mkdir -p "$t/made/up/home"
check "$(HOME=$t/made/up/home refused --work "$t/made")" 1 "refuses a folder above \$HOME"
check "$(HOME=$t/made/up/home "$here/box.sh" --work "$t/work" sh -c 'echo fine' 2>&1)" fine "takes a folder beside it"
for o in --ro --rw; do check "$(refused --work "$t/work" $o "$up:/x")" 1 "refuses it for $o"; done
for o in --toolchain --programs; do check "$(refused --work "$t/work" $o "$up")" 1 "refuses it for $o"; done
check "$(b sh -c 'exit 7'; echo $?)" 7 "exit code of the command"
check "$(WINEPREFIX=/x b --env A=1 sh -c 'echo $A$WINEPREFIX')" 1 "only named variables arrive"
echo "$((n-bad)) of $n passed"; exit $((bad > 0))
