#!/bin/bash
# desktop-run.sh [options] PROGRAM.EXE [arguments]: opens an Alpha program in the desktop session that is running now.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# WITHOUT --yes IT ONLY SHOWS WHAT IT WOULD DO. It is meant for the first tries on a real desktop, before axp98 has a launcher.
#   --yes          really start the program; its window opens on your screen
#   --x11          use the X11 driver (through Xwayland in a Wayland session). Without it: Wayland if there is one
#   --gpu          let OpenGL and Direct3D use the graphics card. Without it everything is drawn by the processor
#   --sound        let the program use the sound server (PulseAudio or PipeWire)
#   --wait-prefix  only make the Windows folder and stop
# The program runs closed in: no network, and none of your folders except that of the program itself. It can write there.
# It uses its own Windows folder ($AXP98_DESKTOP/run/desktop-prefix) and never your Wine, your Proton or ~/.wine.
#   AXP98_DESKTOP  work folder with build/ and src/ (the Wine of axp98). Needed.
: "${AXP98_DESKTOP:?set AXP98_DESKTOP to the work folder}"
here=$(dirname "$(readlink -f "$0")")
yes=; x11=; gpu=; sound=; only=
while :; do
    case $1 in
    --yes) yes=1 ;; --x11) x11=1 ;; --gpu) gpu=1 ;; --sound) sound=1 ;; --wait-prefix) only=1 ;;
    -*) echo "desktop-run.sh: unknown option $1" >&2; exit 2 ;;
    *) break ;;
    esac
    shift
done
work=$(realpath "$AXP98_DESKTOP") || exit 1
[ -x "$work/build/wine" ] || { echo "desktop-run.sh: no finished Wine in $work/build" >&2; exit 1; }
# Wine runs from its build folder, which knows its own place and that of the source. Both had these names in the box.
place=/work; run=${XDG_RUNTIME_DIR:?no desktop session}
if [ -z "$only" ]; then
    [ -f "$1" ] || { echo "usage: desktop-run.sh [options] PROGRAM.EXE [arguments]" >&2; exit 2; }
    program=$(realpath "$1"); shift
fi

opt=(--ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib /lib64 --symlink usr/bin /bin --symlink usr/bin /sbin
     --proc /proc --dev /dev --tmpfs /tmp --tmpfs /home --tmpfs /var --tmpfs /run --hostname axp98
     --ro-bind /etc/fonts /etc/fonts --ro-bind /etc/ld.so.cache /etc/ld.so.cache --bind "$work/run" "$place/run"
     --ro-bind "$work/build" "$place/build" --ro-bind "$work/src" "$place/src" --dir /tmp/run --clearenv
     --setenv PATH /usr/bin --setenv HOME /tmp --setenv USER axp98 --setenv LC_ALL "${LC_ALL:-${LANG:-C.UTF-8}}"
     --setenv XDG_RUNTIME_DIR /tmp/run --setenv WINEPREFIX "$place/run/desktop-prefix" --setenv WINEDEBUG "${AXP98_WINEDEBUG:--all}"
     --setenv WINEDLLOVERRIDES "winemenubuilder.exe=d;mscoree=;mshtml=")
if [ -z "$x11" ] && [ -n "$WAYLAND_DISPLAY" ]; then
    driver=wayland; socket=$WAYLAND_DISPLAY; [ "${socket#/}" = "$socket" ] && socket=$run/$socket
    opt+=(--ro-bind "$socket" /tmp/run/wayland-0 --setenv WAYLAND_DISPLAY wayland-0)
elif [ -n "$DISPLAY" ]; then
    driver=x11; number=${DISPLAY#*:}; number=${number%.*}
    opt+=(--ro-bind "/tmp/.X11-unix/X$number" "/tmp/.X11-unix/X$number" --setenv DISPLAY ":$number")
    [ -n "$XAUTHORITY" ] && opt+=(--ro-bind "$XAUTHORITY" /tmp/xauthority --setenv XAUTHORITY /tmp/xauthority)
else
    echo "desktop-run.sh: no Wayland and no X11 session here" >&2; exit 1
fi
if [ -n "$gpu" ]; then
    [ -d /dev/dri ] || { echo "desktop-run.sh: no graphics card" >&2; exit 1; }
    opt+=(--dev-bind /dev/dri /dev/dri --ro-bind /sys/dev/char /sys/dev/char --ro-bind /sys/devices /sys/devices)
    [ -d /sys/class/drm ] && opt+=(--ro-bind /sys/class/drm /sys/class/drm)
else
    opt+=(--setenv LIBGL_ALWAYS_SOFTWARE 1 --setenv VK_LOADER_DRIVERS_SELECT 'lvp_*')
fi
[ -n "$sound" ] && opt+=(--ro-bind "$run/pulse/native" /tmp/run/pulse --setenv PULSE_SERVER unix:/tmp/run/pulse)

# X11 programs share pictures with the X server through shared memory of the system, so that part stays common
apart=(--unshare-user --unshare-pid --unshare-net --unshare-uts --unshare-cgroup-try)
[ $driver = wayland ] && apart+=(--unshare-ipc)
# A core limit of 1 byte: a crash in the box is no matter for the crash reporter of the desktop
box=(prlimit --core=1:1 bwrap "${apart[@]}" --die-with-parent "${opt[@]}")
# The box ends with its first process. So this one waits until Wine's server has written the registry.
wine=(/bin/sh -c '"$0/wine" "$@"; rc=$?; "$0/server/wineserver" -w; exit $rc' "$place/build")
prepare=("${wine[@]}" reg add 'HKCU\Software\Wine\Drivers' /v Graphics /d "$driver" /f)
[ -z "$only" ] && start=("${box[@]}" --bind "$(dirname "$program")" /program --chdir /program "${wine[@]}" "$(basename "$program")" "$@")

echo "display driver:  $driver"
echo "drawing:         $([ -n "$gpu" ] && echo "graphics card" || echo "processor only")"
echo "sound:           $([ -n "$sound" ] && echo yes || echo no)"
echo "Windows folder:  $work/run/desktop-prefix$([ -s "$work/run/desktop-prefix/user.reg" ] || echo " (will be made, about a minute)")"
[ -z "$only" ] && echo "program:         $program"
if [ -z "$yes" ]; then
    echo "command:"; printf '  %q' "${start[@]:-${box[@]}}"; echo
    echo "Nothing was started. Add --yes to start it."
    exit 0
fi
# shellcheck disable=SC2206
capped=($AXP98_CAPPED)
# Wine writes user.reg at the very end, so a folder without it is not complete
[ -s "$work/run/desktop-prefix/user.reg" ] || "${capped[@]}" "${box[@]}" "${wine[@]}" wineboot -i || exit 1
"${capped[@]}" "${box[@]}" "${prepare[@]}" >/dev/null || exit 1
[ -n "$only" ] || "${capped[@]}" "${start[@]}"
