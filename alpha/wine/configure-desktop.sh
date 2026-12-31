#!/bin/bash
# configure-desktop.sh WINE_SOURCE BUILD_DIR [more configure options]
# Configures the Wine of axp98 with every part that a Linux desktop needs: Wayland, X11, OpenGL, Vulkan, sound, printing,
# game controllers, and with Wine's own tests.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# --with-NAME makes a missing library an error. Without it Wine only leaves the part out, and nobody would notice before a
# program has no sound or no window. Nothing is downloaded and nothing is installed.
[ $# -ge 2 ] || { echo "usage: $0 WINE_SOURCE BUILD_DIR [configure options]" >&2; exit 2; }
src=$(realpath "$1") || exit 2
mkdir -p "$2" && cd "$2" || exit 2
shift 2

# What a window program needs from the desktop. All of these must be there.
needed=(x xcomposite xcursor xfixes xinerama xinput xinput2 xrandr xrender xshape xshm xxf86vm
        wayland opengl vulkan freetype fontconfig pulse alsa cups sdl udev dbus inotify gnutls gettext)
# Not part of the desktop requirement: telephone cards, cameras, scanners, codecs, other sound systems, network extras.
# A program that asks for one of them gets the same answer as from a Wine without that library.
unused=(capi ffmpeg gettextpo gphoto gssapi gstreamer hwloc krb5 netapi opencl oss pcap sane usb v4l2 va)

exec "$src/configure" --enable-archs=x86_64,i386,alpha --enable-tests \
    "${needed[@]/#/--with-}" "${unused[@]/#/--without-}" CFLAGS=-O2 CROSSCFLAGS=-O2 "$@"
