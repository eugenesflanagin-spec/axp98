# wine-env.sh: settings for the desktop build of Wine in the test box; to be read with "source" by the scripts of this folder
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
build=${AXP98_BUILD:-/work/build}
export WINE=$build/wine WINESERVER=$build/server/wineserver WINEPREFIX=${WINEPREFIX:-/work/run/prefix}
# no menu entries and no question about Mono and Gecko
export WINEDLLOVERRIDES="winemenubuilder.exe=d;mscoree=;mshtml="
export WINEDEBUG=${WINEDEBUG:-fixme-all}

# driver: the display driver that belongs to the running session. use_driver tells Wine to use it and no other.
driver=wayland; case $AXP98_SESSION in x11 | xwayland) driver=x11 ;; esac
use_driver() {
    "$WINE" reg add 'HKCU\Software\Wine\Drivers' /v Graphics /d $driver /f >/dev/null 2>&1 || { echo "cannot set the display driver" >&2; return 1; }
    "$WINESERVER" -k; "$WINESERVER" -w  # the desktop process of Wine reads this only when it starts
}

# find_program NAME: the user's own Alpha program of this name in or below the folder ORIG (/orig, that is AXP98_PROGRAMS).
# If there are several, ORIG_PART, a part of the path, chooses one; then a program for another processor counts too.
pe_machine() {  # pe_machine FILE: number of the processor of a Windows program, as four digits
    local at; at=$(od -An -v -tu4 -j60 -N4 "$1" 2>/dev/null)
    [ -n "$at" ] && od -An -v -tx2 -j$((at + 4)) -N2 "$1" 2>/dev/null | tr -d ' '
}
find_program() {
    local file
    while IFS= read -r file; do
        if [ -n "$ORIG_PART" ] || [ "$(pe_machine "$file")" = 0184 ]; then echo "$file"; return 0; fi
    done < <(find -L "${ORIG:-/orig}" -type f -iname "$1" -path "*$ORIG_PART*" 2>/dev/null | sort)
    return 1
}
