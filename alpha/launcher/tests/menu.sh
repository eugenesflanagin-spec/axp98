#!/bin/bash
# menu.sh FOLDER PROBES: tests the menu entries with the real Wine, in a private session that nobody sees.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# Runs in alpha/tests/sessions/box.sh, inside session.sh, like real.sh. Both are folders as they are called in the box:
#   FOLDER    what alpha/wine/install.py has made. Its Wine needs the patch L3-axp98-app-id
#   PROBES    setup.exe, made by guest/build.sh. It is a setup program, its uninstaller and the installed program in one
# It installs, starts through the entry as a desktop does (gio launch), looks at the name of the window, uninstalls, and
# installs again. The home folder is a new one in /work/run. It is deleted at the end; KEEP=1 keeps it. SHOTS names a
# folder for pictures.
[ $# = 2 ] || { sed -n '2,11s/^# \?//p' "$0" >&2; exit 2; }
folder=$(realpath "$1") probes=$(realpath "$2")
here=$(dirname "$(readlink -f "$0")"); desk=$here/../../tests/sessions/desk.py
mkdir -p /work/run; HOME=$(mktemp -d /work/run/menu.XXXXXX); export HOME PYTHONDONTWRITEBYTECODE=1 TMPDIR=/tmp
unset XDG_CONFIG_HOME XDG_DATA_HOME XDG_CONFIG_DIRS AXP98_WINE AXP98_MENU; export XDG_DATA_DIRS=/usr/share
shots=${SHOTS:+$SHOTS/$AXP98_SESSION}; [ -z "$shots" ] || mkdir -p "$shots"
mkdir -p "$HOME/.local/bin" "$HOME/disc" "$HOME/plain" "$HOME/.local/share/applications"
PATH=$HOME/.local/bin:$PATH
ln -s "$folder/launcher/bin/axp98" "$HOME/.local/bin/axp98"; ln -s "$folder/menu/bin/axp98-menu" "$HOME/.local/bin/axp98-menu"
cp "$probes/setup.exe" "$HOME/disc/SETUP.EXE"; mkdir "$HOME/disc/TOOLS" "$HOME/disc/DATA"
cp "$probes/setup.exe" "$HOME/disc/TOOLS/TOOL.EXE"; echo level >"$HOME/disc/DATA/LEVEL.DAT"
cp "$probes/setup.exe" "$HOME/plain/PLAIN.EXE"
apps=$HOME/.local/share/applications icons=$HOME/.local/share/icons/hicolor
drive=$HOME/.local/share/axp98/alpha/prefix/drive_c err=$HOME/messages.txt passed=0 failed=0
# what the desktop of the user has already: it must stay as it is
printf '[Desktop Entry]\nType=Application\nName=Quest Two\nExec=true\n' >"$apps/axp98-alpha-mine.desktop"
sum=$(sha256sum <"$apps/axp98-alpha-mine.desktop")
# no message window may wait for an answer
printf '#!/bin/sh\necho "$@" >>"$HOME/dialogs"\nexit 1\n' >"$HOME/.local/bin/kdialog"
cp "$HOME/.local/bin/kdialog" "$HOME/.local/bin/notify-send"; chmod +x "$HOME/.local/bin/"{kdialog,notify-send}

t() {  # t NAME GOT WANTED
    if [ "$2" = "$3" ]; then echo "PASS $1"; passed=$((passed + 1)); else echo "FAIL $1: '$2', not '$3'"; failed=$((failed + 1)); fi
}
key() { sed -n "s/^$2=//p" "$1" | head -1; }                    # key FILE NAME: a value of the entry, not of its actions
list() { for f in "$apps"/*.desktop; do [ "$f" = "$apps/axp98-alpha-mine.desktop" ] || key "$f" Name; done 2>/dev/null | sort | paste -sd,; }
entry() { for f in "$apps"/*.desktop; do [ "$(key "$f" Name)" != "$1" ] || echo "$f"; done; }
until_list() { local _; for _ in $(seq 300); do [ "$(list)" != "$1" ] || break; sleep 0.2; done; list; }
run() { timeout -k 5 300 axp98 "$@" </dev/null >"$HOME/out.txt" 2>"$err"; }
quiet() { local _; for _ in $(seq 300); do pgrep -f "$folder/launcher/bin/axp98" >/dev/null || return 0; sleep 0.2; done; return 1; }
# xprop writes \ before every \ and ", and desk.py passes that on for X11 windows
title() { if [ "$AXP98_SESSION" = x11 ]; then sed 's/[\\"]/\\&/g' <<<"$1"; else echo "$1"; fi; }
class() { "$desk" wait "$(title "$1")" 90 | python3 -c 'import json, sys; print(json.load(sys.stdin)["class"].split("\0")[-1].split(", ")[-1].strip("\""))' 2>/dev/null; }
picture() { [ -z "$shots" ] || "$desk" shot "$shots/$1.png" 2>/dev/null; }
# action FILE NAME: starts an action of the entry by the rules of the Desktop Entry Specification for Exec
action() {
    python3 - "$1" "$2" <<'EOP'
import re, subprocess, sys
text = open(sys.argv[1], encoding="utf-8").read().split("[Desktop Action %s]" % sys.argv[2])[1]
line = re.search("^Exec=(.*)$", text, re.M).group(1)
words = ["".join(pair) for pair in re.findall(r'"([^"]*)"|(\S+)', line)]
sys.exit(subprocess.run(words, stdin=subprocess.DEVNULL, check=False).returncode)
EOP
}
check_entry() {  # check_entry NAME: is the entry complete?
    local f; f=$(entry "$1")
    t "$1: accepted by desktop-file-validate" "$(desktop-file-validate "$f" 2>&1)" ""
    t "$1: Exec holds nothing but our command and the ID" "$(key "$f" Exec)" "$folder/launcher/bin/axp98 --entry $(basename "$f" .desktop)"
    t "$1: icons" "$(find "$icons" -name "$(key "$f" Icon).png" -path '*/32x32/*' -size +50c | wc -l)" 1
}
# start_entry NAME TITLE [WHOLE]: opens it as a desktop does, compares the name of the window, closes it. WHOLE is empty
# when TITLE is only a part of the title
start_entry() {
    local f id; f=$(entry "$1"); id=$(basename "$f" .desktop)
    (cd / && gio launch "$f" >/dev/null 2>&1)
    t "$1: gio launch opens '$2', and the window belongs to the entry" "$(class "${3-=}$2")" "$id"
    picture "$1"
    "$desk" key alt+F4; t "$1: closed" "$("$desk" gone "$(title "${3-=}$2")" 30 >/dev/null && quiet && echo yes)" yes
}

echo "== a setup program"
run "$HOME/disc/SETUP.EXE"; quiet
t "only the program gets an entry" "$(list)" Quest
t "message" "$(grep -c '"Quest" is in your menu now, under Utilities.' "$HOME/dialogs")" 1
check_entry Quest; id=$(basename "$(entry Quest)" .desktop)
t "a line break in a shortcut adds nothing to the entry" "$(grep -c Second "$apps/$id.desktop")" 0
start_entry Quest 'Quest [/a "b c" \"d] in C:\Quest'
axp98 "$drive/Quest/QUEST.EXE" </dev/null >/dev/null 2>&1 &
t "opened without the entry: the same name" "$(class '=Quest [] in C:\Quest')" "$id"
"$desk" key alt+F4; quiet; wait
echo "== removing it"
action "$(entry Quest)" uninstall; until_list "" >/dev/null; quiet
t "the uninstaller removes the entry" "$(list)" ""
t "nothing of it is left" "$(find "$apps" "$icons" -name "$id*" | wc -l)$(ls -d "$drive/Quest" 2>/dev/null)" 0

echo "== a setup that ends before its second program makes the shortcuts"
run "$HOME/disc/SETUP.EXE" late; t "axp98 has ended already" "$(list)" ""
t "the entry comes, with the same ID" "$(until_list Quest):$(basename "$(entry Quest)" .desktop)" "Quest:$id"; quiet
action "$(entry Quest)" uninstall; until_list "" >/dev/null; quiet

echo "== a program group"
run "$HOME/disc/SETUP.EXE" group; until_list Quest >/dev/null
t "entry" "$(list)" Quest; check_entry Quest
WINEPREFIX=${drive%/*} "$folder/wine/bin/wineserver" -k; quiet
start_entry Quest 'Quest [one two] in C:\Quest'
action "$(entry Quest)" uninstall; until_list "" >/dev/null; quiet
t "removed" "$(list)" ""

echo "== a program that stays on the drive of its setup and needs a file beside its own folder"
run "$HOME/disc/SETUP.EXE" disc; quiet
t "entry" "$(list)" "Disc Tool"; check_entry "Disc Tool"
letter=$(sed -n 's/^ "program": "\(.\):.*/\1/p' "$HOME/.local/share/axp98/menu/$(basename "$(entry "Disc Tool")" .desktop).json")
start_entry "Disc Tool" "Quest [] in $letter:\\TOOLS, with its level"
mv "$HOME/disc" "$HOME/moved"; ln -s moved "$HOME/disc"; echo "the folder is moved, and a link is in its place:"
start_entry "Disc Tool" "Quest [] in $letter:\\TOOLS, with its level"
action "$(entry "Disc Tool")" uninstall
t "no uninstaller: axp98 names the file" "$?:$(grep -c "was: $HOME/moved/TOOLS/TOOL.EXE" "$HOME/dialogs")" 120:1
rm "$HOME/disc"; mv "$HOME/moved" "$HOME/disc"
find "$drive/users" -name 'Disc Tool.lnk' -delete

echo "== a setup without a shortcut"
run "$HOME/disc/SETUP.EXE" bare; quiet
t "entry" "$(list)" Bare; check_entry Bare; start_entry Bare 'Quest [] in C:\Bare'
action "$(entry Bare)" uninstall
t "no uninstaller: axp98 names the folder" "$?:$(grep -c 'Bare has no uninstaller' "$HOME/dialogs"):$(grep -c "$drive/Bare" "$HOME/dialogs")" 120:1:1
rm -r "$drive/Bare"; run "$HOME/disc/SETUP.EXE" twins; quiet
t "two programs, one entry" "$(list)" Bare
printf '#!/bin/sh\necho 2\n' >"$HOME/.local/bin/kdialog"
start_entry Bare 'Quest [] in C:\Bare'; rm "$HOME/.local/bin/kdialog"
start_entry Bare 'Quest [] in C:\Bare'
rm -r "$drive/Bare"; run "$HOME/disc/SETUP.EXE" bare; rm -r "$drive/Bare"

echo "== one program without a setup"
axp98 "$HOME/plain/PLAIN.EXE" </dev/null >/dev/null 2>&1 &
"$desk" wait 'Quest [] in ' 60 >/dev/null || picture missing-plain
"$desk" key alt+F4; wait; quiet
t "entry, with the name from the program" "$(entry "The Plain Quest" | wc -l)" 1
check_entry "The Plain Quest"; start_entry "The Plain Quest" 'Quest [] in ' ''
f=$(entry "The Plain Quest"); action "$f" hide; t "Remove from Menu" "$(entry "The Plain Quest")$(ls "$HOME/plain")" PLAIN.EXE
axp98-menu show "The Plain Quest"; t "put back" "$(entry "The Plain Quest")" "$f"
rm "$HOME/plain/PLAIN.EXE"; run "$HOME/disc/SETUP.EXE" bare; quiet
t "its file is deleted: the next start of axp98 removes the entry" "$(list)" Bare

echo "== everything else"
t "an entry of somebody else is unchanged" "$(sha256sum <"$apps/axp98-alpha-mine.desktop")" "$sum"
t "no error in the menu part" "$(cat "$HOME/.local/share/axp98/menu/last-error.txt" 2>/dev/null)" ""
t "no file is left half written" "$(find "$HOME/.local/share" -name '*-new' | wc -l)" 0
axp98-menu
for how in -k -w; do WINEPREFIX=${drive%/*} "$folder/wine/bin/wineserver" $how 2>/dev/null; done
echo "$passed passed, $failed failed"
cd /; [ -n "$KEEP" ] || rm -rf "$HOME"
[ $failed = 0 ]
