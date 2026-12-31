#!/bin/bash
# prepare.sh [STEP...]: builds what the milestone scripts judge, from commits only, in a folder of its own
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# Steps, in this order when none is named: export configure make cpu tests engine
# Settings (environment):
#   AXP98_JUDGE       folder for sources and builds, about 4 GB (needed)
#   AXP98_WINE_GIT    git tree of Wine, for example a clone of the version that alpha/wine/WINE_VERSION names (needed). The
#                     patches in alpha/wine of the judged axp98 commit are applied to a copy of that version.
#   AXP98_WINE_REF    only for people who develop the patches in a git tree of Wine: judge this commit as it is
#   AXP98_GIT         git tree of axp98 (default: this one), AXP98_REF the commit (default HEAD)
#   AXP98_TOOLCHAIN   the Alpha compiler
#   AXP98_CAPPED      program that limits memory and time; AXP98_LOCK a lock file for heavy commands
#   JOBS              compile jobs (default 2); SLICE seconds of one build slice (default 480)
# The build is done in slices, and the lock is free between them, so that other builds on the PC are not held up.
set -u
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); box=$here/../box/box.sh
: "${AXP98_JUDGE:?folder for the judge}" "${AXP98_TOOLCHAIN:?folder of the Alpha compiler}"
J=$AXP98_JUDGE; GIT=${AXP98_GIT:-$here}; mkdir -p "$J"
say() { echo "prepare: $*"; }
die() { echo "prepare: $*" >&2; exit 1; }
heavy() { if [ -n "${AXP98_LOCK:-}" ]; then flock "$AXP98_LOCK" "$@"; else "$@"; fi; }
inbox() { "$box" --work "$J" "$@"; }

step_export() {
  : "${AXP98_WINE_GIT:?git tree of Wine}"
  local w a tag number want
  a=$(git -C "$GIT" rev-parse "${AXP98_REF:-HEAD}^{commit}") || die "no such axp98 commit"
  if [ "$(cat "$J/AXP_COMMIT" 2>/dev/null)" != "$a" ]; then
    rm -rf "$J/axp98"; mkdir -p "$J/axp98"; git -C "$(git -C "$GIT" rev-parse --show-toplevel)" archive "$a" | tar -x -C "$J/axp98" || die "export of axp98 failed"
    echo "$a" >| "$J/AXP_COMMIT"
  fi
  if [ -n "${AXP98_WINE_REF:-}" ]; then
    w=$(git -C "$AXP98_WINE_GIT" rev-parse "$AXP98_WINE_REF^{commit}") || die "no such Wine commit"
    want=$w
  else
    read -r tag number < "$J/axp98/alpha/wine/WINE_VERSION"
    w=$(git -C "$AXP98_WINE_GIT" rev-parse "$number^{commit}") || die "$AXP98_WINE_GIT does not have $tag, commit $number"
    # the second number stands for the contents of alpha/wine/patches in the judged commit
    want="$w with the patches $(git -C "$GIT" rev-parse "$a:alpha/wine/patches")"
  fi
  if [ "$(cat "$J/WINE_COMMIT" 2>/dev/null)" != "$want" ]; then
    # the build goes too: files from git carry old dates, so make would not see what has changed
    rm -rf "$J/src" "$J/build-wine" "$J/WINE_COMMIT"; mkdir -p "$J/src"; git -C "$AXP98_WINE_GIT" archive "$w" | tar -x -C "$J/src" || die "export of Wine failed"
    if [ "$want" != "$w" ]; then
      inbox bash axp98/alpha/wine/apply.sh src >| "$J/log-patches" 2>&1 || die "the patches do not fit, see log-patches"
    fi
    echo "$want" >| "$J/WINE_COMMIT"
  fi
  say "Wine $want, axp98 $a"
}

step_configure() {
  mkdir -p "$J/build-wine"
  [ -f "$J/build-wine/Makefile" ] && { say "already configured"; return; }
  # no driver for the desktop: this build is for the closed box. i386 is the reference.
  heavy "$box" --work "$J" sh -c 'cd build-wine && ../src/configure --enable-archs=x86_64,i386,alpha --disable-tests \
    --without-wayland --without-opengl --without-vulkan --without-alsa --without-capi --without-cups --without-dbus \
    --without-ffmpeg --without-gettext --without-gphoto --without-gnutls --without-gssapi --without-gstreamer \
    --without-hwloc --without-inotify --without-krb5 --without-netapi --without-opencl --without-oss --without-pcap \
    --without-pcsclite --without-pulse --without-sane --without-sdl --without-udev --without-usb --without-v4l2 \
    CROSSCFLAGS=-O2 CFLAGS=-O2' >| "$J/log-configure" 2>&1 || die "configure failed, see log-configure"
}

step_make() {
  local i rc
  for i in $(seq 1 40); do
    # SIGINT lets make remove a file that is only half written
    CAP_TIME=$((${SLICE:-480} + 120)) heavy "$box" --work "$J" timeout --signal=INT "${SLICE:-480}" \
      make -C build-wine -k -j"${JOBS:-2}" ${TARGETS:-} >| "$J/log-make-$i" 2>&1; rc=$?
    say "slice $i ended with $rc, $(grep -c ' -c -o ' "$J/log-make-$i") objects"
    [ $rc = 124 ] || break
    sleep 2
  done
  grep -E '^make(\[[0-9]+\])?: \*\*\*' "$J/log-make-$i" | grep -v 'not remade' >| "$J/failed-targets"
  say "$(wc -l < "$J/failed-targets") targets failed, see failed-targets"
}

step_cpu() {
  inbox bash axp98/alpha/wow64axp/build.sh src build-wine build-wine/dlls/wow64axp/x86_64-windows >| "$J/log-cpu" 2>&1 || die "the CPU module failed, see log-cpu"
  say "CPU module built"
}

step_tests() {
  # the builder's test programs, from the exported commit
  inbox bash axp98/alpha/tests/wine/build.sh >| "$J/log-tests" 2>&1 || die "the test programs failed, see log-tests"
  say "test programs: $(cd "$J/run/bin" && echo *.exe)"
  # the judge's own
  "$box" --work "$J" --ro "$here:/accept" bash /accept/src/build.sh /accept/src /work/own >| "$J/log-own" 2>&1 || die "the judge's programs failed, see log-own"
  say "own programs: $(cd "$J/own" && echo */*.exe)"
}

step_engine() {
  inbox make -C axp98/alpha B=/work/engine all >| "$J/log-engine" 2>&1 || die "the engine failed, see log-engine"
  say "engine and axprun built"
}

for s in ${*:-export configure make cpu tests engine}; do
  case $s in export|configure|make|cpu|tests|engine) step_$s || exit 1;; *) die "unknown step $s";; esac
done
