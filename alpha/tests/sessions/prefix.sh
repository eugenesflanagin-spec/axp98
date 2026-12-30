#!/bin/bash
# prefix.sh: makes a fresh Windows folder for the tests. Runs in box.sh, inside "session.sh none".
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
. "$(dirname "$(readlink -f "$0")")/wine-env.sh"
[ -e "$WINEPREFIX" ] && { echo "prefix.sh: $WINEPREFIX exists, move it away first" >&2; exit 1; }
mkdir -p "$(dirname "$WINEPREFIX")"
start=$SECONDS
"$WINE" wineboot -i; rc=$?
"$WINESERVER" -w
echo "wineboot: exit code $rc, $((SECONDS - start)) s"
for d in system32 syswow64 sysalpha; do echo "$d: $(find "$WINEPREFIX/drive_c/windows/$d" -maxdepth 1 -type f 2>/dev/null | wc -l) files"; done
[ $rc = 0 ] && [ -s "$WINEPREFIX/drive_c/windows/system32/wow64axp.dll" ] ||
    { echo "prefix.sh: the prefix is not complete" >&2; exit 1; }
