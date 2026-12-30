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
