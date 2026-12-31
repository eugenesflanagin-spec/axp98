#!/bin/sh
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# full_disk.sh FOLDER-OF-THE-PROGRAMS FOLDER    a disk with less and less room
#
# FOLDER is on a small file system of its own. The script fills it and leaves a little room, more in each round. A save
# then works or says that the disk is full. Either way both disks are whole, and after some room was made it works.
# It uses only what busybox has, because the test in the virtual machine (power_cut.py) runs it too.
#
# Without a second folder it makes a small tmpfs for itself, which needs no rights: full_disk.sh FOLDER-OF-THE-PROGRAMS
set -u
programs=$1
if [ $# -eq 1 ]; then
    exec unshare --user --map-root-user --mount sh -c \
        'mount -t tmpfs -o size=16M tmpfs /mnt && exec sh "$0" "$1" /mnt' "$0" "$(cd "$programs" && pwd)"
fi
title=$2/title size=1000000
fail() { echo "full_disk.sh: FAILED: $*"; exit 1; }
versions() { "$programs/pc98-practice" check "$title" >"/tmp/check.$$" || fail "$1: $(cat "/tmp/check.$$")"
             grep '^[0-9]' "/tmp/check.$$" | cut -d ' ' -f 2 | tr '\n' ' '; }

mkdir -p "$title/media"
"$programs/pc98-practice" run "$title" 2 $size 4 >/dev/null || fail "the title could not be prepared"
version=100 good=0 full=0
room=0
while [ $room -le 2400 ]; do
    before=$(versions "before room $room")
    version=$((version + 1))
    "$programs/pc98-practice" image 0 $version $size >"/tmp/image.$$"
    # Until nothing more fits, whatever the file system calls free. Then the end of the filler is given back.
    dd if=/dev/zero of="$2/filler" bs=65536 2>/dev/null
    dd if=/dev/zero of="$2/filler.2" bs=1024 2>/dev/null
    sync
    filled=$(wc -c <"$2/filler")
    truncate -s $((filled > room * 1024 ? filled - room * 1024 : 0)) "$2/filler"
    sync
    if message=$("$programs/pc98-store" save "$title" "$title/media/Disk 01 - Practice.hdm" <"/tmp/image.$$" 2>&1); then
        good=$((good + 1))
        after=$(versions "saved with room $room")
        [ "$after" = "$version ${before#* }" ] || fail "called good with room $room, but $before became $after"
    else
        full=$((full + 1))
        [ "$message" = "pc98-store: The disk is full." ] || fail "room $room: $message"
        after=$(versions "not saved with room $room")
        [ "$after" = "$before" ] || fail "room $room: $before became $after"
    fi
    rm "$2/filler" "$2/filler.2"
    sync
    "$programs/pc98-store" save "$title" "$title/media/Disk 01 - Practice.hdm" <"/tmp/image.$$" ||
        fail "it does not work after room was made"
    [ "$(versions "after room was made")" = "$version ${before#* }" ] || fail "wrong version after room was made"
    room=$((room + 60))
done
rm -f "/tmp/image.$$" "/tmp/check.$$"
echo "full disk: $full times refused, $good times saved, every disk whole"
[ $full -gt 0 ] && [ $good -gt 0 ] || fail "both cases are needed"
