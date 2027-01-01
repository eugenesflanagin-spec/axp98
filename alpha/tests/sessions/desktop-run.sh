#!/bin/bash
# desktop-run.sh [options] PROGRAM.EXE [arguments]: opens an Alpha program in the desktop session that is running now.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# WITHOUT --yes IT ONLY SHOWS WHAT IT WOULD DO. It is for tests of a build that is not installed, and closes the program in more
# tightly than the launcher does. To use a program, take the command axp98 (alpha/docs/settings.md).
#   --yes          really start the program; its window opens on your screen
#   --write        let the program change its own folder. Without it the program can only read there
#   --x11          use the X11 driver (through Xwayland in a Wayland session). Without it: Wayland if there is one
#   --gpu          let OpenGL and Direct3D use the graphics card. Without it everything is drawn by the processor
#   --sound        let the program use the sound server (PulseAudio or PipeWire)
#   --wait-prefix  only make the Windows folder and stop
# The program runs closed in, without network. Of your files it sees only the folder that it lies in, with everything in it.
# It can also read /usr, the font settings and this Wine. It can write in its Windows folder ($AXP98_DESKTOP/run/desktop-prefix,
# never your Wine, your Proton or ~/.wine), which all programs started in this way share, and with --write in its own folder.
#   AXP98_DESKTOP   work folder with build/ and src/ (the Wine of axp98). Needed.
#   AXP98_PROGRAMS  folder with your original programs, if there is one: --write is refused there.
#   AXP98_CAPPED    a command that limits memory and time, put in front. May be left out.
: "${AXP98_DESKTOP:?set AXP98_DESKTOP to the work folder}"
fail() { echo "desktop-run.sh: $1" >&2; exit "${2:-1}"; }
inside() { case "${1%/}/" in "${2%/}/"*) return 0 ;; esac; return 1; }  # inside A B: is A the folder B, or below it?

yes=; write=; x11=; gpu=; sound=; only=
while :; do
    case $1 in
    --yes) yes=1 ;; --write) write=1 ;; --x11) x11=1 ;; --gpu) gpu=1 ;; --sound) sound=1 ;; --wait-prefix) only=1 ;;
    -*) fail "unknown option $1" 2 ;;
    *) break ;;
    esac
    shift
done
work=$(realpath "$AXP98_DESKTOP") || exit 1
[ -x "$work/build/wine" ] || fail "no finished Wine in $work/build"
# Wine runs from its build folder, which knows its own place and that of the source. Both had these names in the box.
place=/work; run=${XDG_RUNTIME_DIR:?no desktop session}; prefix=$work/run/desktop-prefix

if [ -z "$only" ]; then
    [ -f "$1" ] || fail "usage: desktop-run.sh [options] PROGRAM.EXE [arguments]" 2
    # The program gets the folder that was named and no other. A link would open a folder that nobody named.
    [ -L "$1" ] && fail "$1 is a link to $(realpath "$1"). Name the file itself: the program will see the folder that it lies in." 2
    folder=$(realpath "$(dirname "$1")"); name=$(basename "$1"); shift
    for large in "$(realpath "${HOME:-/}")" "$work"; do
        inside "$large" "$folder" &&
            fail "the program lies in $folder, so it would see everything there, and $large too. Put it into a folder of its own." 2
    done
    if [ -n "$write" ]; then
        for original in "$work/build" "$work/src" ${AXP98_PROGRAMS:+"$(realpath "$AXP98_PROGRAMS")"}; do
            inside "$folder" "$original" && fail "$original must not be changed. Leave out --write, or start a copy of the program." 2
        done
    fi
fi

opt=(--ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib /lib64 --symlink usr/bin /bin --symlink usr/bin /sbin
     --proc /proc --dev /dev --tmpfs /tmp --tmpfs /home --tmpfs /var --tmpfs /run --hostname axp98
     --ro-bind /etc/fonts /etc/fonts --ro-bind /etc/ld.so.cache /etc/ld.so.cache --ro-bind "$work/build" "$place/build"
     --ro-bind "$work/src/nls" "$place/src/nls" --ro-bind "$work/src/fonts" "$place/src/fonts"
     --bind "$prefix" "$place/prefix" --dir /tmp/run --clearenv
     --setenv PATH /usr/bin --setenv HOME /tmp --setenv USER axp98 --setenv LC_ALL "${LC_ALL:-${LANG:-C.UTF-8}}"
     --setenv XDG_RUNTIME_DIR /tmp/run --setenv WINEPREFIX "$place/prefix" --setenv WINEDEBUG "${AXP98_WINEDEBUG:--all}"
     --setenv WINEDLLOVERRIDES "winemenubuilder.exe=d;mscoree=;mshtml=")
if [ -z "$x11" ] && [ -n "$WAYLAND_DISPLAY" ]; then
    driver=wayland; socket=$WAYLAND_DISPLAY; [ "${socket#/}" = "$socket" ] && socket=$run/$socket
    [ -S "$socket" ] || fail "no Wayland session: $socket is not there"
    opt+=(--ro-bind "$socket" /tmp/run/wayland-0 --setenv WAYLAND_DISPLAY wayland-0)
elif [ -n "$DISPLAY" ]; then
    driver=x11
    [[ $DISPLAY =~ ^(unix)?:([0-9]+)(\.[0-9]+)?$ ]] ||
        fail "DISPLAY is '$DISPLAY'. Only a screen of this computer can be used, for example :0"
    number=${BASH_REMATCH[2]}; socket=/tmp/.X11-unix/X$number
    [ -S "$socket" ] || fail "no X11 session: $socket is not there"
    opt+=(--ro-bind "$socket" "$socket" --setenv DISPLAY ":$number")
    key=${XAUTHORITY:-$HOME/.Xauthority}
    if [ -f "$key" ]; then
        opt+=(--ro-bind "$key" /tmp/xauthority --setenv XAUTHORITY /tmp/xauthority)
    elif [ -n "$XAUTHORITY" ]; then
        fail "the key of the X11 session, XAUTHORITY=$XAUTHORITY, is not there"
    fi
else
    fail "no Wayland and no X11 session here"
fi
if [ -n "$gpu" ]; then
    [ -d /dev/dri ] || fail "no graphics card"
    opt+=(--dev-bind /dev/dri /dev/dri --ro-bind /sys/dev/char /sys/dev/char --ro-bind /sys/devices /sys/devices)
    [ -d /sys/class/drm ] && opt+=(--ro-bind /sys/class/drm /sys/class/drm)
else
    opt+=(--setenv LIBGL_ALWAYS_SOFTWARE 1 --setenv VK_LOADER_DRIVERS_SELECT 'lvp_*')
fi
if [ -n "$sound" ]; then
    [ -S "$run/pulse/native" ] || fail "no sound server: $run/pulse/native is not there"
    opt+=(--ro-bind "$run/pulse/native" /tmp/run/pulse --setenv PULSE_SERVER unix:/tmp/run/pulse)
fi

# X11 programs share pictures with the X server through shared memory of the system, so that part stays common
apart=(--unshare-user --unshare-pid --unshare-net --unshare-uts --unshare-cgroup-try)
[ $driver = wayland ] && apart+=(--unshare-ipc)
# A core limit of 1 byte: a crash in the box is no matter for the crash reporter of the desktop
box=(prlimit --core=1:1 bwrap "${apart[@]}" --die-with-parent "${opt[@]}")
# The box ends with its first process. So this one waits until Wine's server has written the registry.
# shellcheck disable=SC2016
wine=(--remount-ro / /bin/sh -c '"$0/wine" "$@"; rc=$?; "$0/server/wineserver" -w; exit $rc' "$place/build")
start=("${box[@]}" "${wine[@]}" wineboot -i)
if [ -z "$only" ]; then
    bind=--ro-bind; [ -n "$write" ] && bind=--bind
    start=("${box[@]}" "$bind" "$folder" /program --chdir /program "${wine[@]}" "$name" "$@")
fi

echo "display driver:  $driver"
echo "drawing:         $([ -n "$gpu" ] && echo "graphics card" || echo "processor only")"
echo "sound:           $([ -n "$sound" ] && echo yes || echo no)"
echo "Windows folder:  $prefix$([ -s "$prefix/user.reg" ] || echo " (will be made, about a minute)")"
if [ -z "$only" ]; then
    entries=$(find "$folder" -mindepth 1 -maxdepth 1 -printf . | wc -c)
    echo "program:         $name"
    echo "program folder:  $folder ($entries $([ "$entries" = 1 ] && echo entry || echo entries))"
    if [ -n "$write" ]; then
        echo "                 It can read, CHANGE AND DELETE everything in this folder."
    else
        echo "                 It can read all of this folder and change nothing in it."
    fi
fi
if [ -z "$yes" ]; then
    echo "command:"; printf ' %q' "${start[@]}"; echo
    echo "Nothing was started. Add --yes to start it."
    exit 0
fi

mkdir -p "$prefix" || exit 1
# Each box has a Wine server of its own, and two servers would overwrite each other's registry
exec 9>"$prefix.lock"
flock -n 9 || fail "another program is still running with this Windows folder. Close it first."
# shellcheck disable=SC2206
capped=($AXP98_CAPPED)
run() { "${capped[@]}" "$@" 9>&-; }
# Wine writes user.reg at the very end, so a folder without it is not complete
[ -s "$prefix/user.reg" ] || run "${box[@]}" "${wine[@]}" wineboot -i || exit 1
run "${box[@]}" "${wine[@]}" reg add 'HKCU\Software\Wine\Drivers' /v Graphics /d "$driver" /f >/dev/null || exit 1
[ -n "$only" ] || run "${start[@]}"
