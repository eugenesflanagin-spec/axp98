#!/bin/bash
# inside wbox.sh and wsession.sh: message box, picture, then the Return key; WAIT = seconds for the window, default 180
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
WAIT=${WAIT:-180}; mkdir -p /work/run/shots; cd /work/run; rm -f shots/msgbox.png
$WINE wineboot >/dev/null 2>&1    # Wine itself starts here
timeout $((WAIT+60)) $WINE /work/run/bin/msgbox.exe & P=$!; end=$((SECONDS+WAIT))
while [ $SECONDS -lt $end ]; do W=$(xdotool search --name '^axp98: first' 2>/dev/null | head -1); [ -n "$W" ] && break; sleep 0.5; done
[ -n "$W" ] || { echo "no window within $WAIT seconds"; exit 1; }
echo "window $W"; sleep 2; import -window root shots/msgbox.png
xwininfo -id $W | grep -E 'geometry|Map State'; xprop -id $W WM_CLASS _NET_WM_PID WM_NAME
eval $(xdotool getwindowgeometry --shell $W); echo "$X $Y $WIDTH $HEIGHT"
xdotool key --window $W Return; wait $P; rc=$?; echo "rc=$rc (6 = Yes, 7 = No)"; [ $rc = 6 ]
