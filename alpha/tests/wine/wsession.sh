#!/bin/bash
# inside wbox.sh: wsession.sh COMMAND...: private screen and own prefix for the command. At the end only the own Wine
# server is stopped.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
# NOX=1: no screen. WM=1: with a window manager (metacity). GEOM: size of the screen. WINEPREFIX: other prefix.
export WINEPREFIX=${WINEPREFIX:-/work/run/prefix} XDG_RUNTIME_DIR=/tmp/run
export WINEDLLOVERRIDES="winemenubuilder.exe=d;mscoree=;mshtml=" WINEDEBUG=${WINEDEBUG:--all,err+all}
export WINE=/work/build-wine/wine WINESERVER=/work/build-wine/server/wineserver
unset WAYLAND_DISPLAY; mkdir -p -m 700 $XDG_RUNTIME_DIR /tmp/.X11-unix
if [ -z "$NOX" ]; then
  Xvfb :7 -screen 0 ${GEOM:-1024x768x24} -nolisten tcp >/tmp/xvfb.log 2>&1 & X=$!
  export DISPLAY=:7
  for i in $(seq 50); do [ -S /tmp/.X11-unix/X7 ] && break; sleep 0.1; done
  if [ -n "$WM" ]; then
    GSETTINGS_BACKEND=memory GDK_BACKEND=x11 NO_AT_BRIDGE=1 metacity --sm-disable --no-composite >/tmp/wm.log 2>&1 & M=$!
    for i in $(seq 50); do xprop -root _NET_SUPPORTING_WM_CHECK 2>/dev/null | grep -q '#' && break; sleep 0.1; done
  fi
fi
"$@"; rc=$?
$WINESERVER -k 2>/dev/null; $WINESERVER -w 2>/dev/null
[ -n "$M" ] && kill $M
[ -n "$X" ] && kill $X
exit $rc
