#!/bin/bash
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# room.sh x11|wayland [TEST...]           runs the tests with real windows in a closed room
# room.sh x11|wayland -- COMMAND...       runs another command there
#
# The room has its own screen (Xvfb), its own home folder and its own message bus. It has no graphics card, no sound
# device, no network, and nothing of your desktop: tests can neither disturb you nor be disturbed. Drawing is done by
# the processor. For wayland, the desktop is wayfire inside that screen, with X11 as its "monitor".
#
# It needs bubblewrap, Xvfb, dbus, xdotool, xprop, xclip and ImageMagick; for x11 a window manager (openbox, metacity
# or marco); for wayland wayfire and wl-clipboard; for the test of all ways of drawing the software drivers of Mesa
# (llvmpipe and lavapipe).
# Environment: CARGO (default: cargo), ROOM_OUT (a folder that can be written; default: none), ROOM_TESTS (only tests
# with this in their name), ROOM_SCALE (the scaling of the wayland desktop, such as 1.5).
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
top=$(cd "$here/../.." && pwd)
fail() { echo "room.sh: $*" >&2; exit 1; }

# The second half of this file runs inside the room.
if [[ ${1-} == --inside ]]; then
    kind=$2; shift 2
    # No crash records. Where the system hands them to another program, 0 is not enough, but 1 byte is.
    prlimit --pid $$ --core=1:1 2>/dev/null || ulimit -c 0
    Xvfb :7 -screen 0 1600x1000x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &
    for _ in {1..200}; do [[ -S /tmp/.X11-unix/X7 ]] && break; sleep 0.05; done
    export AXP98_TEST_WINDOW=1 AXP98_TEST_SCREEN=:7
    if [[ $kind == x11 ]]; then
        export DISPLAY=:7 XDG_SESSION_TYPE=x11 GSETTINGS_BACKEND=memory
        for manager in openbox metacity marco; do
            command -v "$manager" >/dev/null || continue
            "$manager" >/tmp/manager.log 2>&1 &
            for _ in {1..200}; do
                xprop -root _NET_SUPPORTING_WM_CHECK 2>/dev/null | grep -q 'window id' && break
                sleep 0.05
            done
            break
        done
    else
        cat >/tmp/wayfire.ini <<'INI'
[core]
plugins = decoration command place wm-actions move resize
xwayland = false
close_top_view = <alt> KEY_F4
vwidth = 1
vheight = 1
[input]
xkb_layout = us
[output:X11-1]
mode = 1600x1000
INI
        echo "scale = ${ROOM_SCALE:-1}" >>/tmp/wayfire.ini
        env DISPLAY=:7 WLR_BACKENDS=x11 WLR_RENDERER=pixman WLR_X11_OUTPUTS=1 \
            wayfire -c /tmp/wayfire.ini >/tmp/wayfire.log 2>&1 &
        for _ in {1..200}; do [[ -S $XDG_RUNTIME_DIR/wayland-1 ]] && break; sleep 0.05; done
        [[ -S $XDG_RUNTIME_DIR/wayland-1 ]] || { tail -n 20 /tmp/wayfire.log >&2; fail "wayfire does not start"; }
        sleep 0.5
        export WAYLAND_DISPLAY=wayland-1 XDG_SESSION_TYPE=wayland
    fi
    status=0
    if [[ ${1-} == -- ]]; then
        shift
        "$@" || status=$?
    else
        for test in "$@"; do
            # Tests of a person need the whole screen for themselves.
            "$test" --include-ignored --test-threads=1 ${ROOM_TESTS-} || status=$?
        done
    fi
    exit "$status"
fi

kind=${1-}
[[ $kind == x11 || $kind == wayland ]] || fail "usage: room.sh x11|wayland [TEST...] or room.sh x11|wayland -- COMMAND..."
shift
for tool in bwrap Xvfb dbus-run-session xdotool import; do
    command -v "$tool" >/dev/null || fail "$tool is not installed"
done
if [[ $kind == wayland ]]; then
    command -v wayfire >/dev/null || fail "wayfire is not installed"
else
    command -v openbox metacity marco >/dev/null || fail "none of openbox, metacity and marco is installed"
fi

show=()
if [[ ${1-} != -- ]]; then
    [[ $# -gt 0 ]] || set -- control desktop
    wanted=()
    for test in "$@"; do wanted+=(--test "$test"); done
    mapfile -t programs < <(
        cd "$top" && "${CARGO:-cargo}" test --offline -p pc98play "${wanted[@]}" --no-run --message-format=json \
            | sed -n '/"kind":\["test"\]/s/.*"executable":"\([^"]*\)".*/\1/p')
    [[ ${#programs[@]} == "$#" ]] || fail "the tests cannot be built"
    set -- "${programs[@]}"
    # Beside the tests lies the program itself.
    target=${programs[0]%/debug/*}
    show+=(--ro-bind "$target" "$target")
fi
if [[ -n ${ROOM_OUT-} ]]; then
    show+=(--bind "$ROOM_OUT" "$ROOM_OUT" --setenv ROOM_OUT "$ROOM_OUT")
fi

setup=$(mktemp -d)
trap 'rm -rf "$setup"' EXIT
# A bus of its own that starts no services.
cat >"$setup/bus.conf" <<'XML'
<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:tmpdir=/tmp</listen>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
XML
lavapipe=$(compgen -G '/usr/share/vulkan/icd.d/lvp_icd*.json' | grep -v i686 | head -n 1 || true)
bwrap --clearenv --ro-bind / / --dev /dev --proc /proc --tmpfs /run/user --tmpfs /tmp --dir /tmp/.X11-unix --tmpfs /home \
    --ro-bind "$setup" "$setup" --ro-bind "$top" "$top" "${show[@]}" \
    --dir /home/test --dir /run/user/1000 --chmod 0700 /run/user/1000 \
    --unshare-net --unshare-pid --unshare-ipc --die-with-parent \
    --setenv PATH /usr/bin:/bin --setenv HOME /home/test --setenv XDG_RUNTIME_DIR /run/user/1000 \
    --setenv LANG C.UTF-8 --setenv LC_ALL C.UTF-8 \
    --setenv LIBGL_ALWAYS_SOFTWARE 1 --setenv VK_DRIVER_FILES "${lavapipe:-/nonexistent}" \
    --setenv SDL_AUDIO_DRIVER "${ROOM_SOUND-dummy}" --setenv AXP98_TEST_SOUND 1 --setenv ROOM_TESTS "${ROOM_TESTS-}" --setenv ROOM_SCALE "${ROOM_SCALE-}" \
    --chdir /home/test dbus-run-session --config-file="$setup/bus.conf" -- "$here/room.sh" --inside "$kind" "$@"
