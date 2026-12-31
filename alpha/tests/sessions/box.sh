#!/bin/bash
# box.sh COMMAND...: runs a command in a closed box for building and testing the desktop build of Wine.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# In the box there is no network, no home folder, no graphics card, no sound device, no message bus and no window system of
# the user. The PC and the user have neutral names, because Wine writes both into a new prefix.
#   AXP98_DESKTOP   work folder with src/ (Wine), build/ and run/, seen as /work. Needed.
#   AXP98_TOOLS     folder with bin/clang for Alpha, seen as /inst. Needed for building.
#   AXP98_PROGRAMS  folder with the user's own Alpha programs, read-only, seen as /orig. May be left out.
#   AXP98_CAPPED    a command that limits memory and time, put in front. May be left out.
: "${AXP98_DESKTOP:?set AXP98_DESKTOP to the work folder}"
here=$(cd "$(dirname "$0")/../../.." && pwd)
opt=()
[ -n "$AXP98_TOOLS" ] && opt+=(--ro-bind "$AXP98_TOOLS" /inst)
[ -n "$AXP98_PROGRAMS" ] && opt+=(--ro-bind "$AXP98_PROGRAMS" /orig)
for f in /etc/ld.so.cache /etc/fonts /etc/alternatives /etc/xdg/menus; do [ -e $f ] && opt+=(--ro-bind $f $f); done
names=$(mktemp -d) || exit 1
printf 'root:x:0:0:root:/root:/bin/sh\naxp98:x:%s:%s:axp98:/work/run/home:/bin/sh\n' "$(id -u)" "$(id -g)" >"$names/passwd"
printf 'root:x:0:\naxp98:x:%s:\n' "$(id -g)" >"$names/group"
printf '127.0.0.1 localhost axp98-test\n' >"$names/hosts"
printf 'hosts: files\npasswd: files\ngroup: files\n' >"$names/nsswitch.conf"
tr -dc a-f0-9 </dev/urandom | head -c 32 >"$names/machine-id"
for f in passwd group hosts nsswitch.conf machine-id; do opt+=(--ro-bind "$names/$f" /etc/$f); done
trap 'rm -rf "$names"' EXIT
mkdir -p "$AXP98_DESKTOP/run/home"
# A core limit of 1 byte tells the kernel to make no crash record at all. Otherwise the crash reporter of the user's own
# desktop would show a message when a program in the box crashes.
# shellcheck disable=SC2086
$AXP98_CAPPED prlimit --core=1:1 bwrap --unshare-all --die-with-parent --hostname axp98-test \
    --ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib /lib64 --symlink usr/bin /bin --symlink usr/bin /sbin \
    --proc /proc --dev /dev --tmpfs /tmp --tmpfs /home --tmpfs /var --tmpfs /run "${opt[@]}" \
    --bind "$AXP98_DESKTOP" /work --ro-bind "$here" /axp98 --chdir /work --clearenv \
    --setenv PATH /inst/bin:/usr/bin --setenv HOME /work/run/home --setenv USER axp98 --setenv LOGNAME axp98 \
    --setenv LC_ALL C.UTF-8 --setenv TERM dumb --setenv KDE_DEBUG 1 "$@"
