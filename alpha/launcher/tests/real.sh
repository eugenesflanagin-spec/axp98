#!/bin/bash
# real.sh FOLDER PROBES [PROGRAMS]: tests the launcher with the real Wine, in a private session that nobody sees.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# Runs in alpha/tests/sessions/box.sh, inside session.sh. All three are folders as they are called in the box:
#   FOLDER    what alpha/wine/install.py has made
#   PROBES    probe.exe and probew.exe, made by guest/build.sh
#   PROGRAMS  has your own winmine.exe, notepad.exe, calc.exe and msvcrt.dll of Windows NT 4 for Alpha in it, in any
#             folder. May be left out; then these tests are reported as SKIP.
# The home folder is a new one in /work/run. SHOTS names the folder for pictures (default: the home folder). They show
# programs of other makers, so do not publish them. Exit code 0 passed, 1 failed.
[ $# -ge 2 ] || { sed -n '2,12s/^# \?//p' "$0" >&2; exit 2; }
folder=$(realpath "$1") probes=$(realpath "$2") programs=$3
here=$(dirname "$(readlink -f "$0")"); desk=$here/../../tests/sessions/desk.py
mkdir -p /work/run; HOME=$(mktemp -d /work/run/launcher.XXXXXX); export HOME PYTHONDONTWRITEBYTECODE=1
unset XDG_CONFIG_HOME XDG_DATA_HOME XDG_DATA_DIRS XDG_CONFIG_DIRS
shots=${SHOTS:-$HOME}/$AXP98_SESSION; mkdir -p "$shots" "$HOME/.local/bin" "$HOME/games" "$HOME/two" "$HOME/letters"
PATH=$HOME/.local/bin:$PATH; ln -s "$folder/launcher/bin/axp98" "$HOME/.local/bin/axp98"
cp "$probes"/probe*.exe "$HOME/games"; cp "$probes/probe.exe" "$HOME/two"; echo "a letter" >"$HOME/letters/letter.txt"
prefix=$HOME/.local/share/axp98/alpha/prefix config=$HOME/.config/axp98
probe=$HOME/games/probe.exe; err=$HOME/messages.txt; passed=0 failed=0
export WINEPREFIX=$HOME/not-this-one WINEDEBUG=+all AXP98_CPUS=3   # settings of somebody else: they must have no effect

t() {  # t NAME GOT WANTED
    if [ "$2" = "$3" ]; then echo "PASS $1"; passed=$((passed + 1)); else echo "FAIL $1: '$2', not '$3'"; failed=$((failed + 1)); fi
}
has() { grep -qaF -- "$2" "$1" && echo yes || echo "no: $(tail -c 300 "$1")"; }  # has FILE TEXT
# Without a terminal the launcher shows its messages in windows of kdialog and waits. Here a stand-in closes them at once.
printf '#!/bin/sh\n[ -z "$REAL_DIALOG" ] || exec /usr/bin/kdialog "$@"\nexit 1\n' >"$HOME/.local/bin/kdialog"
chmod +x "$HOME/.local/bin/kdialog"
r() { timeout -k 5 180 axp98 --console terminal "$@" </dev/null 2>"$err"; }     # the messages are also in this file
look() { r "$@" look | tr -d '\r'; }
line() { grep -a "^$1" | head -1; }
server() { WINEPREFIX=$prefix WINEDEBUG=-all "$folder/wine/bin/wineserver" "$@"; }
picture() { "$desk" shot "$shots/$1.png" 2>/dev/null; }
window() { "$desk" wait "$1" "${2:-120}" >/dev/null && echo yes || { echo no; picture "missing-$1"; }; }
ended() {  # ended PID: its exit code; a program that stays is stopped after 40 s
    local _; for _ in $(seq 200); do kill -0 "$1" 2>/dev/null || break; sleep 0.2; done
    if kill -0 "$1" 2>/dev/null; then echo "still running"; server -k; else wait "$1"; echo $?; fi
}
original() {  # original NAME: the first file with this name that is for Alpha
    [ -n "$programs" ] && find "$programs" -iname "$1" -type f | sort | while read -r f; do
        axp98 --info "$f" | grep -qE ' (on|for) Alpha' && { echo "$f"; break; }
    done
}
# "wait" works only for children of this shell, so the answer goes through a variable
finish() { ended "$1" >"$HOME/code"; code=$(cat "$HOME/code"); }

echo "== before the first start"
axp98 --version | grep -q '^axp98 [0-9]'; t "--version" $? 0
axp98 --help >"$HOME/help" 2>&1; t "--help" "$?$(has "$HOME/help" --own-library)" 0yes
axp98 --info >"$HOME/info" 2>&1; t "--info without a file" "$?$(has "$HOME/info" 'not made yet')" 0yes
axp98 --info "$probe" >"$HOME/info" 2>&1; t "--info with a program" "$?$(has "$HOME/info" 'SHA-256')" 0yes
axp98 --dry-run "$probe" >"$HOME/plan" 2>&1; t "--dry-run" "$?$(has "$HOME/plan" 'the Windows folder must be made')" 0yes
t "nothing was written until now" "$(ls -A "$HOME/.local/share" "$config" 2>/dev/null)" ""

echo "== first start"
start=$SECONDS; r "$probe" exit 5; t "a text program and its exit code" $? 5; echo "     the first start took $((SECONDS - start)) s"
t "message of the first start" "$(has "$err" 'is preparing its Windows folder')" yes
start=$SECONDS; r "$probe" exit 5; t "second start" $? 5; echo "     the second start took $((SECONDS - start)) s"
t "no message at the second start" "$(cat "$err")" ""
t "links out of the Windows folder" "$(find "$prefix" -type l ! -path '*/dosdevices/*' -lname '/*' | grep -v /own- | head -3)" ""
t "nothing beside the folders of axp98" "$(ls -A "$HOME" | grep -vxE 'games|two|letters|help|info|plan|messages.txt|code|.local|none|wayland|x11|xwayland|.config' | tr '\n' ' ')" ""
t "settings of another Wine have no effect" "$(ls -d "$HOME/not-this-one" 2>/dev/null)" ""

echo "== how it ends"
r "$probe" exit 256; t "256 is no success" $? 1
r "$probe" crash; t "crash" $? 122; t "message with code" "$(has "$err" 'stopped with an error (code C0000005')" yes
axp98 --save-report "$HOME/report.txt" 2>/dev/null; t "--save-report" "$?$(has "$HOME/report.txt" C0000005)" 0yes
t "the report names no folder and no person" "$(grep -c -e "$HOME" -e probe -e "$(uname -n)" "$HOME/report.txt")" 0
axp98 --save-report "$probe" 2>/dev/null; t "a report never replaces a file" "$?$(cmp "$probe" "$probes/probe.exe")" 120
r "$probe" exit 0xE0A80001; t "code of an error of the engine (made up by the program)" $? 123
t "through a pipe" "$(echo x | axp98 "$probe" look 2>/dev/null | tr -d '\r' | line processors | wc -l)$(axp98 "$probe" look </dev/zero 2>/dev/null | grep -ac '^version')" 01

echo "== what a program sees"
look "$probe" >"$HOME/seen"
t "its folder" "$(line folder <"$HOME/seen")" 'folder D:\'
t "drives" "$(grep -a '^drive ' "$HOME/seen" | cut -c1-7 | tr '\n' ' ')" 'drive C drive D '
t "the disk of the PC" "$(line disk <"$HOME/seen")" 'disk hidden'
t "variables of Wine" "$(grep -a -c -e not-this-one -e AXP98_CPUS "$HOME/seen")" 0
t "all processors" "$(line architecture <"$HOME/seen" | cut -d' ' -f4)" "$(n=$(nproc); echo $((n > 32 ? 32 : n)))"
t "--cores 1" "$(look --cores 1 "$probe" | line architecture)" 'architecture 2 processors 1 mask 1'
t "Windows 2000" "$(line version <"$HOME/seen" | cut -d' ' -f1-4)" 'version 5.0 build 2195'
t "--windows nt40" "$(look --windows nt40 "$probe" | line version | cut -d' ' -f1-4)" 'version 4.0 build 1381'
t "--windows nt351" "$(look --windows nt351 "$probe" | line version | cut -d' ' -f1-4)" 'version 3.51 build 1057'
r "$probe" look "$HOME/letters/letter.txt"; t "a file in another folder is hidden" "$?$(has "$err" "--share")" 120yes
t "--share" "$(r --share "$HOME/letters" "$probe" exit 3; echo $?; r --share "$HOME/letters" "$probe" look x "$HOME/letters/letter.txt" >/dev/null; echo $?)" "3
0"
grep -a argument "$HOME/games/x" | tail -1 | tr -d '\r' >"$HOME/seen"; t "a shared file gets its Windows name" "$(cat "$HOME/seen")" 'argument 3 [E:\letter.txt]'
rm "$HOME/games/x"

echo "== settings"
r --cores 2 --windows nt40 --remember "$probe" exit 0; t "--remember" $? 0
look "$probe" >"$HOME/seen"; t "both are kept" "$(line architecture <"$HOME/seen" | cut -d' ' -f4) $(line version <"$HOME/seen" | cut -d' ' -f2)" "2 4.0"
t "an option counts more" "$(look --cores 1 "$probe" | line architecture | cut -d' ' -f4)" 1
rm -r "$config"; mkdir -p "$config"; printf '[run]\ncores = 3\n' >"$config/alpha.ini"
t "alpha.ini, for all programs" "$(look "$HOME/two/probe.exe" | line architecture | cut -d' ' -f4)" 3
printf '[run]\ncores = many\n' >"$config/alpha.ini"; r "$probe" exit 0; t "a wrong value is named" "$?$(has "$err" 'cores = many')" 120yes
rm -r "$config"

echo "== files that cannot be started"
make() { python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import builders as b; open(sys.argv[2], "wb").write(eval(sys.argv[3]))' "$here" "$@"; }
make "$HOME/games/lib.exe" 'b.pe(subsystem=b.CONSOLE, imports=("kernel32.dll", "notthere.dll"))'
r "$HOME/games/lib.exe"; t "missing library" "$?$(has "$err" 'needs libraries that are missing: notthere.dll')" 120yes
# such files go to the program that the desktop has for them; here there is none
make "$HOME/games/pc.exe" 'b.pe(b.I386)'; export XDG_DATA_DIRS=$HOME/two
r "$HOME/games/pc.exe"; t "program for a normal PC" "$?$(has "$err" 'is not a program for Windows NT on Alpha')" 120yes
mkdir -p "$HOME/two/applications"; printf '[MIME Cache]\napplication/x-dosexec=other.desktop;\n' >"$HOME/two/applications/mimeinfo.cache"
printf '[Desktop Entry]\nType=Application\nName=Other\nExec=sh -c "exit 9" x %%f\n' >"$HOME/two/applications/other.desktop"
r "$HOME/games/pc.exe"; t "the same with a program that opens such files" $? 9
unset XDG_DATA_DIRS; rm -r "$HOME/two/applications"
make "$HOME/games/wide.exe" 'b.pe(b.ALPHA64)'; r "$HOME/games/wide.exe"; t "64-bit Alpha" "$?$(has "$err" '64-bit')" 120yes
cp "$probe" "$HOME"; r "$HOME/probe.exe" exit 0; t "directly in the home folder" "$?$(has "$err" 'lies directly in')" 120yes; rm "$HOME/probe.exe"

echo "== limits of Windows"
long() { printf "%$1s" | tr ' ' "$2"; }          # long NUMBER LETTER
good=$HOME/games/$(long 84 x)/$(long 84 x)/$(long 85 x)             # D:\ and 255 letters
mkdir -p "$good" "${good}x" "$HOME/games/con"
t "a current folder with 258 letters" "$(cd "$good" && look "$probe" | line folder | wc -c; cd "$good" && r "$probe" exit 7; echo $?)" "266
7"
(cd "${good}x" && r "$probe" exit 7); t "one with 259 letters" "$?$(has "$err" 'is too long for Windows programs')" 120yes
(cd "$HOME/games/con" && r "$probe" exit 7); t "a current folder named con" "$?$(has "$err" 'for a device')" 120yes
cp "$probe" "$HOME/games/con"; (cd "$HOME/games/con" && r probe.exe exit 7); t "a program in a folder named con" $? 7
cp "$probe" "$HOME/games/CON.exe"; r "$HOME/games/CON.exe" exit 7; t "a program named CON.exe" "$?$(has "$err" 'keeps the name CON.exe')" 120yes
r "$probe" exit 7 "$(long 32500 a)"; t "an argument of 32500 letters" $? 7
r "$probe" exit 7 "$(long 32619 a)"; t "one of 32619 letters, the longest" $? 7
r "$probe" exit 7 "$(long 32620 a)"; t "one letter more" "$?$(has "$err" 'is too long. Windows programs')" 120yes
r "$probe" exit 7 "$(long 40000 a)"; t "one of 40000 letters" "$?$(has "$err" 'is too long. Windows programs')" 120yes
rm -r "$HOME/games/con" "$HOME/games/CON.exe" "$HOME/games/$(long 84 x)"

echo "== something else in the place of our files"
echo "my own text" >"$HOME/victim"; note=$prefix/drive_c/windows/axp98.reg
rm -f "$note"; ln -s "$HOME/victim" "$note"
t "--windows with a link in the way" "$(look --windows nt40 "$probe" | line version | cut -d' ' -f2)$(cat "$HOME/victim")" "4.0my own text"
python3 -c 'import json, sys; note = json.load(open(sys.argv[1])); note["versions"] = []; json.dump(note, open(sys.argv[1], "w"))' "$prefix/axp98.json"
t "--windows with a damaged note" "$(grep -c '"versions": \[\]' "$prefix/axp98.json")$(look --windows nt351 "$probe" | line version | cut -d' ' -f2)" 13.51
mkdir -p "$config"; mkfifo "$config/alpha.ini"; r "$probe" exit 0; t "a pipe as settings file" "$?$(has "$err" 'not an ordinary file')" 120yes
rm -r "$config"; for n in 1 2 3 4 5 6; do axp98 --console terminal --cores $n --remember "$probe" exit $n </dev/null 2>/dev/null & eval "p$n=$!"; done
codes=; for n in 1 2 3 4 5 6; do eval "wait \$p$n"; codes=$codes$?; done
t "six starts with --remember at once" "$codes $(ls "$config/programs" | wc -l)" "123456 1"
rm -r "$config" "$HOME/victim"

if [ "$AXP98_SESSION" != none ]; then
    echo "== windows, $AXP98_SESSION"
    axp98 "$HOME/games/probew.exe" sleep 25000 </dev/null 2>"$err" & a=$!
    t "a window" "$(window probe)" yes
    maps=$(cat /proc/[0-9]*/maps 2>/dev/null | grep -aoE 'wine(x11|wayland)\.so' | sort -u | tr '\n' ' ')
    case $AXP98_SESSION in wayland) want='winewayland.so ' ;; *) want='winex11.so ' ;; esac
    t "the display driver of this session" "$maps" "$want"
    look "$HOME/two/probe.exe" >"$HOME/seen"; t "a second program meanwhile, with a letter of its own (E: is that of the letters)" "$(line folder <"$HOME/seen")" 'folder F:\'
    axp98 --reset-alpha 2>"$err"; t "no reset while a program runs" "$?$(has "$err" 'still running')" 120yes
    finish $a; t "it ends by itself" "$code" 0
    if [ -x /usr/bin/kdialog ]; then
        REAL_DIALOG=1 axp98 --console terminal "$probe" crash </dev/null 2>"$err" & a=$!
        t "a message in a window" "$(window axp98)" yes; sleep 2; picture message; "$desk" key Escape
        finish $a; t "Escape closes it, and no report is saved" "$code$(ls "$prefix/../reports" 2>/dev/null)" 122
    else echo "SKIP a message in a window: there is no kdialog"; fi
    axp98 "$probe" exit 4 </dev/null 2>"$err" & a=$!
    t "a text program without a terminal gets a console window" "$(window probe.exe)" yes; sleep 3; picture console; "$desk" key Return
    finish $a; t "a key closes it" "$code" 4
    for entry in winmine:Minesweeper notepad:Notepad calc:Calculator; do
        name=${entry%:*}; file=$(original "$name.exe")
        if [ -z "$file" ]; then echo "SKIP $name.exe: not there"; continue; fi
        cp "$file" "$HOME/games/$name.exe"; start=$SECONDS
        axp98 "$HOME/games/$name.exe" </dev/null 2>"$err" & a=$!
        t "$name: its window" "$(window "${entry#*:}")" yes; echo "     after $((SECONDS - start)) s"
        sleep 2; [ $name = notepad ] && { "$desk" key a l p h a; sleep 1; }
        picture "$name"
        "$desk" key alt+F4; [ $name = notepad ] && { sleep 2; picture notepad-question; "$desk" key n; }
        finish $a; t "$name: closed by the keyboard" "$code" 0
    done
    own=$(original msvcrt.dll)
    if [ -f "$HOME/games/winmine.exe" ] && [ -n "$own" ]; then
        axp98 --debug +loaddll --own-library "$own" "$HOME/games/winmine.exe" </dev/null >"$HOME/loaded" 2>&1 & a=$!
        window Minesweeper >/dev/null; sleep 2; "$desk" key alt+F4; finish $a
        t "--own-library: winmine with your own msvcrt.dll" "$code" 0
        t "it was used" "$(grep -aiE 'own-[0-9a-f]+.*msvcrt.dll.*native' "$HOME/loaded" | wc -l | grep -c '^[1-9]')" 1
    else echo "SKIP your own msvcrt.dll: not there"; fi
fi

echo "== afterwards"
t "letters" "$(ls "$prefix/dosdevices" | tr '\n' ' ')" "c: "
t "left over in the Windows folder" "$(ls "$prefix/drive_c/windows/temp" | grep -c axp98)" 0
server -k; server -w
axp98 --reset-alpha 2>"$err"; t "--reset-alpha" "$?$(ls -d "$prefix"-old-* | wc -l)$(ls -d "$prefix" 2>/dev/null)" 01
echo "$AXP98_SESSION: $passed passed, $failed failed"
[ -n "$KEEP" ] || rm -rf "$HOME"
exit $((failed > 0))
