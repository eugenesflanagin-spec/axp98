#!/bin/bash
# inside wbox.sh and wsession.sh: create the prefix. wine.inf also installs and registers the Alpha DLLs, in
# sysalpha, with the Alpha rundll32.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
$WINE wineboot -i; echo "wineboot rc=$?"
$WINESERVER -w
for d in system32 syswow64 sysalpha; do echo "$d $(ls $WINEPREFIX/drive_c/windows/$d | wc -l) files"; done
