# wine-env.sh: settings for the desktop build of Wine in the test box; to be read with "source" by the scripts of this folder
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
build=${AXP98_BUILD:-/work/build}
export WINE=$build/wine WINESERVER=$build/server/wineserver WINEPREFIX=${WINEPREFIX:-/work/run/prefix}
# no menu entries and no question about Mono and Gecko
export WINEDLLOVERRIDES="winemenubuilder.exe=d;mscoree=;mshtml="
export WINEDEBUG=${WINEDEBUG:-fixme-all}
