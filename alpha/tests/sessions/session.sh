#!/bin/bash
# session.sh KIND COMMAND...: starts a private desktop session, runs the command in it and ends the session.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# Runs inside box.sh. Everything is drawn in software, on a screen that nobody sees.
#   wayland    Wayfire as a Wayland desktop, without any X11 server
#   xwayland   Wayfire with Xwayland: a Wayland desktop that shows X11 programs
#   x11        Xvfb as X11 server with KWin as window manager
#   kwin       KWin as a Wayland desktop. Windows and input can be checked, but there are no pictures: since version 6.8
#              KWin draws only with a graphics device, and the box has none.
#   none       no display
# SOUND=1 adds a private sound server (PipeWire) whose only output is a silent one, so nothing can be heard. Its name is
# axp98-null; what is played can be recorded from axp98-null.monitor.
# GEOM=WIDTHxHEIGHT is the size of the screen, SCALE its scale (only wayland, xwayland and kwin).
self=$(readlink -f "$0"); here=$(dirname "$self")
if [ -z "$AXP98_BUS" ]; then
    exec env AXP98_BUS=1 dbus-run-session --config-file="$here/bus.conf" -- "$self" "$@"
fi
kind=$1; shift
geom=${GEOM:-1280x800}; w=${geom%x*} h=${geom#*x}
unset DISPLAY WAYLAND_DISPLAY
export XDG_RUNTIME_DIR=/tmp/run XDG_CONFIG_HOME=/tmp/config XDG_CACHE_HOME=/tmp/cache XDG_DATA_HOME=/tmp/data
export XDG_CONFIG_DIRS=/etc/xdg XDG_DATA_DIRS=/usr/share LIBGL_ALWAYS_SOFTWARE=1 VK_LOADER_DRIVERS_SELECT='lvp_*'
export AXP98_SESSION=$kind QT_FORCE_STDERR_LOGGING=1 QT_LOGGING_RULES='kf.service.*=false;kwin_xkbcommon=false' NO_AT_BRIDGE=1 GSETTINGS_BACKEND=memory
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
    x=false; [ $kind = xwayland ] && x=true
    printf '[core]\nplugins = move resize place decoration ipc ipc-rules stipc xdg-activation\nxwayland = %s\n[output:HEADLESS-1]\nmode = %s\nscale = %s\n' \
        $x "$geom" "${SCALE:-1}" >/tmp/wayfire.ini
    env WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 WLR_RENDERER=pixman WLR_HEADLESS_OUTPUTS=1 \
        wayfire -c /tmp/wayfire.ini >"$log/desktop.log" 2>&1 & pids+=($!)
    # shellcheck disable=SC2016
    wait_for 20 sh -c 'ls "$XDG_RUNTIME_DIR"/wayland-? && ls "$XDG_RUNTIME_DIR"/wayfire-*socket /tmp/wayfire-*socket | grep -q .' ||
        die "Wayfire did not start"
    AXP98_WAYLAND=$(basename "$(ls "$XDG_RUNTIME_DIR"/wayland-? | head -1)")
    WAYFIRE_SOCKET=$(ls "$XDG_RUNTIME_DIR"/wayfire-*socket /tmp/wayfire-*socket 2>/dev/null | head -1)
    export AXP98_WAYLAND WAYFIRE_SOCKET
    if [ $kind = xwayland ]; then
        wait_for 10 sh -c 'ls /tmp/.X11-unix/X*' || die "no Xwayland"
        DISPLAY=:$(ls /tmp/.X11-unix | head -1 | tr -d X); export DISPLAY
    else
        export WAYLAND_DISPLAY=$AXP98_WAYLAND
    fi ;;
kwin)
    export KWIN_WAYLAND_NO_PERMISSION_CHECKS=1  # for the simulated input
    # KWin joins the words of its command with spaces, so the command must be one file name
    printf '#!/bin/sh\n: >/tmp/kwin-ready\n' >/tmp/ready.sh; chmod +x /tmp/ready.sh
    kwin_wayland --virtual --width "$w" --height "$h" --scale "${SCALE:-1}" --socket wayland-axp98 --no-lockscreen \
        --no-global-shortcuts --no-kactivities /tmp/ready.sh >"$log/desktop.log" 2>&1 & pids+=($!)
    wait_for 20 test -e /tmp/kwin-ready || die "KWin did not start"
    export WAYLAND_DISPLAY=wayland-axp98 AXP98_WAYLAND=wayland-axp98 ;;
x11)
    Xvfb :7 -screen 0 "${w}x${h}x24" -nolisten tcp >"$log/xserver.log" 2>&1 & pids+=($!)
    export DISPLAY=:7
    wait_for 10 xprop -root || die "Xvfb did not start"
    KWIN_COMPOSE=N kwin_x11 --no-kactivities >"$log/desktop.log" 2>&1 & pids+=($!)
    wait_for 20 sh -c 'xprop -root _NET_SUPPORTING_WM_CHECK | grep -q "#"' || die "the window manager did not start" ;;
*) echo "usage: $0 wayland|xwayland|x11|kwin|none COMMAND..." >&2; exit 2 ;;
esac

if [ -n "$SOUND" ]; then
    mkdir -p "$XDG_CONFIG_HOME/pipewire/pipewire.conf.d"
    cat >"$XDG_CONFIG_HOME/pipewire/pipewire.conf.d/null.conf" <<'EOC'
context.objects = [ { factory = adapter args = { factory.name = support.null-audio-sink node.name = axp98-null
    media.class = Audio/Sink audio.position = [ FL FR ] monitor.channel-volumes = true } } ]
EOC
    for p in pipewire wireplumber pipewire-pulse; do
        $p >"$log/$p.log" 2>&1 & pids+=($!)
        sleep 0.3
    done
    wait_for 10 sh -c 'pactl list short sinks | grep -q axp98-null' || die "the sound server did not start"
fi

"$@"; rc=$?
[ -n "$WINESERVER" ] && { "$WINESERVER" -k; "$WINESERVER" -w; } 2>/dev/null
stop
exit $rc
