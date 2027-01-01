#!/bin/bash
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# emulators.sh x11|xwayland [TEST...]   pc98run with the emulators that are installed here, in the closed box
#
# The free test disks are opened, changed, saved to, closed and started again, also from the entry in the menu. Nothing
# appears on your desktop, and your own titles, settings, saves and menu are neither used nor changed: the box of
# alpha/tests/sessions has no home folder, no network, no graphics card and no sound device. xwayland is a Wayland
# desktop (Wayfire) that shows X11 programs, as the usual desktops do; the emulators are X11 programs.
# It needs bubblewrap, nasm, Python 3, xdotool, xprop, glib2 (gio), desktop-file-utils and kdialog or zenity; for x11
# Xvfb, KWin for X11 and ImageMagick; for xwayland Wayfire and grim.
# Environment: ROOM_OUT, a folder that gets pictures of the screen; default: none are kept.
# Exit code: 0 when all tests passed, 77 when a program that it needs is not installed.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
sessions=$(cd "$here/../../alpha/tests/sessions" && pwd)
kind=${1-}
[[ $kind == x11 || $kind == xwayland ]] || { echo "usage: emulators.sh x11|xwayland [TEST...]" >&2; exit 1; }
shift
needed=(bwrap nasm xdotool xprop gio desktop-file-validate)
if [[ $kind == x11 ]]; then needed+=(Xvfb kwin_x11 import); else needed+=(wayfire Xwayland grim); fi
for tool in "${needed[@]}"; do
    command -v "$tool" >/dev/null || { echo "emulators.sh: $tool is not installed" >&2; exit 77; }
done

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/pictures"
status=0
AXP98_DESKTOP=$work AXP98_TOOLS='' AXP98_PROGRAMS='' "$sessions/box.sh" \
    env SDL_AUDIODRIVER=dummy SDL_AUDIO_DRIVER=dummy /axp98/alpha/tests/sessions/session.sh "$kind" \
    python3 -B /axp98/pc98run/tests/room_emulators.py "$@" || status=$?
[[ -z ${ROOM_OUT-} ]] || cp "$work"/pictures/* "$ROOM_OUT"/ 2>/dev/null || true
exit "$status"
