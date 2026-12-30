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
check "$(b sh -c 'ls -d /proc/[0-9]* | wc -l')" 3 "no processes of the PC"
check "$(b sh -c 'env | grep -cE "DISPLAY|WAYLAND|DBUS|XDG|WINE|SSH"')" 0 "no variables of the session"
check "$(b sh -c 'grep -c . /etc/passwd; ls /etc | wc -l' | head -1)" 3 "own user list"
check "$(b sh -c 'echo x > /orig/a.exe' >/dev/null; cat "$t/programs/a.exe")" original "programs can only be read"
check "$(b sh -c 'echo x > /work/new; echo x 2>/dev/null > /usr/new || echo refused'; cat "$t/work/new")" $'refused\nx' "only /work can be written"
check "$("$here/box.sh" --work "$HOME" true 2>&1 | grep -c 'folder of its own')" 1 "refuses the home folder as /work"
check "$(b sh -c 'exit 7'; echo $?)" 7 "exit code of the command"
check "$(WINEPREFIX=/x b --env A=1 sh -c 'echo $A$WINEPREFIX')" 1 "only named variables arrive"
echo "$((n-bad)) of $n passed"; exit $((bad > 0))
