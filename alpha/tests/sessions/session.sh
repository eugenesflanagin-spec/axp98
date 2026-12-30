#!/bin/bash
# session.sh KIND COMMAND...: starts a private desktop session, runs the command in it and ends the session.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# Runs inside box.sh. Everything is drawn in software, on a screen that nobody sees.
#   wayland    KWin as a Wayland desktop, without any X11 server
#   x11        Xvfb as X11 server with KWin as window manager
#   xwayland   KWin as a Wayland desktop with Xwayland; X11 programs are shown through Xwayland
#   wayfire    Wayfire, a second Wayland desktop that shares no code with KWin
#   none       no display
# GEOM=WIDTHxHEIGHT is the size of the screen, SCALE its scale (wayland and xwayland only).
self=$(readlink -f "$0"); here=$(dirname "$self")
if [ -z "$AXP98_BUS" ]; then
    exec env AXP98_BUS=1 dbus-run-session --config-file="$here/bus.conf" -- "$self" "$@"
fi
kind=$1; shift
geom=${GEOM:-1280x800}; w=${geom%x*} h=${geom#*x}
unset DISPLAY WAYLAND_DISPLAY
export XDG_RUNTIME_DIR=/tmp/run XDG_CONFIG_HOME=/tmp/config XDG_CACHE_HOME=/tmp/cache XDG_DATA_HOME=/tmp/data
export XDG_CONFIG_DIRS=/etc/xdg XDG_DATA_DIRS=/usr/share LIBGL_ALWAYS_SOFTWARE=1 VK_LOADER_DRIVERS_SELECT='lvp_*'
export AXP98_SESSION=$kind QT_LOGGING_RULES='kwin_*.debug=false' NO_AT_BRIDGE=1 GSETTINGS_BACKEND=memory
mkdir -p "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME"
mkdir -p -m 700 "$XDG_RUNTIME_DIR"
mkdir -p -m 1777 /tmp/.X11-unix  # KWin starts Xwayland only when this folder has the usual permissions
log=${LOGDIR:-/tmp}; mkdir -p "$log"; pids=()

wait_for() {  # wait_for SECONDS COMMAND...: until the command succeeds
    local n=$(($1 * 10)); shift
    while ! "$@" >/dev/null 2>&1; do
        n=$((n - 1)); [ $n -gt 0 ] || return 1
        sleep 0.1
    done
}
stop() {  # only what this script has started
    local p
    for p in "${pids[@]}"; do kill "$p" 2>/dev/null; done
    for p in "${pids[@]}"; do wait_for 5 bash -c "! kill -0 $p" || kill -9 "$p"; done
}
die() { echo "session.sh: $1" >&2; tail -20 "$log"/desktop.log >&2; stop; exit 1; }

case $kind in
none) ;;
wayland | xwayland)
    # the permissions are for the test tools: pictures and simulated input
    export KWIN_COMPOSE=${KWIN_COMPOSE:-Q} KWIN_SCREENSHOT_NO_PERMISSION_CHECKS=1 KWIN_WAYLAND_NO_PERMISSION_CHECKS=1
    opt=(--virtual --width "$w" --height "$h" --scale "${SCALE:-1}" --socket wayland-axp98 --no-lockscreen --no-global-shortcuts --no-kactivities)
    [ $kind = xwayland ] && opt+=(--xwayland)
    # KWin joins the words of its command with spaces, so the command must be one file name
    printf '#!/bin/sh\necho "$DISPLAY" >/tmp/kwin-ready\n' >/tmp/ready.sh; chmod +x /tmp/ready.sh
    kwin_wayland "${opt[@]}" /tmp/ready.sh >"$log/desktop.log" 2>&1 & pids+=($!)
    wait_for 20 test -s /tmp/kwin-ready || die "KWin did not start"
    if [ $kind = xwayland ]; then
        DISPLAY=$(cat /tmp/kwin-ready); export DISPLAY
        [ -n "$DISPLAY" ] || die "no Xwayland"
    else
        export WAYLAND_DISPLAY=wayland-axp98
    fi
    export AXP98_WAYLAND=wayland-axp98 ;;
wayfire)
    export WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 WLR_RENDERER=${WLR_RENDERER:-pixman} WLR_HEADLESS_OUTPUTS=1
    printf '[core]\nplugins = move resize place decoration\nxwayland = false\n[output:HEADLESS-1]\nmode = %s\n' "$geom" >/tmp/wayfire.ini
    wayfire -c /tmp/wayfire.ini >"$log/desktop.log" 2>&1 & pids+=($!)
    # shellcheck disable=SC2016
    wait_for 20 sh -c 'ls $XDG_RUNTIME_DIR/wayland-?' || die "Wayfire did not start"
    WAYLAND_DISPLAY=$(basename "$(ls "$XDG_RUNTIME_DIR"/wayland-? | head -1)"); export WAYLAND_DISPLAY AXP98_WAYLAND=$WAYLAND_DISPLAY ;;
x11)
    Xvfb :7 -screen 0 "${w}x${h}x24" -nolisten tcp >"$log/xserver.log" 2>&1 & pids+=($!)
    export DISPLAY=:7
    wait_for 10 xprop -root || die "Xvfb did not start"
    KWIN_COMPOSE=N kwin_x11 --no-kactivities >"$log/desktop.log" 2>&1 & pids+=($!)
    wait_for 20 sh -c 'xprop -root _NET_SUPPORTING_WM_CHECK | grep -q "#"' || die "the window manager did not start" ;;
*) echo "usage: $0 wayland|x11|xwayland|wayfire|none COMMAND..." >&2; exit 2 ;;
esac

"$@"; rc=$?
[ -n "$WINESERVER" ] && { "$WINESERVER" -k; "$WINESERVER" -w; } 2>/dev/null
stop
exit $rc
