#!/bin/bash
# inside wbox.sh: complete Wine for this PC (x86-64) with Alpha as an additional PE architecture
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
mkdir -p /work/build-wine && cd /work/build-wine || exit 1
exec /work/src/configure --enable-archs=x86_64,i386,alpha --disable-tests --without-wayland --without-opengl --without-vulkan \
  --without-alsa --without-capi --without-cups --without-dbus --without-ffmpeg --without-gettext \
  --without-gphoto --without-gnutls --without-gssapi --without-gstreamer --without-hwloc --without-inotify --without-krb5 \
  --without-netapi --without-opencl --without-oss --without-pcap --without-pulse \
  --without-sane --without-sdl --without-udev --without-usb --without-v4l2 \
  CROSSCFLAGS=-O2 CFLAGS=-O2
