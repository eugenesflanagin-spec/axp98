#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""The power fails: on real file systems, with the kernel of this computer in a small virtual machine.

1. The virtual machine starts a title several times on a new disk, saves, and goes back to an earlier session. QEMU
   writes down every write to the disk and every flush, in their order.
2. For many moments the disk is made again as a power failure would have left it. What was flushed is there. Of what was
   written later, nothing, a random part or everything is there, because a drive keeps it in its own memory.
3. The virtual machine starts with these disks. The kernel repairs each file system, and then every disk image has to be
   whole and at least as new as the last save that had been reported, and the title has to work again.
4. The same file systems are filled up (full_disk.sh).

FAT and exFAT are for memory sticks with the user's own disk images. So the title with its history is not on them: it
is in the memory of the virtual machine and lost. They have no journal. After a power failure their own lists can be damaged, and as soon as Linux finds that, it
allows no more writing. There the disk images have to be whole at once, before any repair, and the title has to work
again after the repair program of that file system.

    power_cut.py FOLDER-OF-THE-PROGRAMS FOLDER [--cuts 200] [--systems ext4,btrfs,xfs,vfat,exfat] [--seed 1]

It needs qemu-system-x86_64, /dev/kvm, a busybox that is one static file, cpio, zstd and the mkfs programs. It needs no
rights, shows no window, has no network, and writes only to a new folder in FOLDER.
"""

import argparse
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time

SIZES = {"ext4": 64, "btrfs": 256, "xfs": 320, "vfat": 64, "exfat": 64}          # MiB
MAKE = {"ext4": ["mkfs.ext4", "-q", "-F"], "btrfs": ["mkfs.btrfs", "-q"], "xfs": ["mkfs.xfs", "-q"],
        "vfat": ["mkfs.vfat", "-F", "32"], "exfat": ["mkfs.exfat", "-q"]}
REPAIR = {"vfat": ["fsck.vfat", "-a"], "exfat": ["fsck.exfat", "-y"]}
OPTIONS = {"vfat": "iocharset=cp437"}
MODULES = {"xfs": ["xfs/xfs"], "vfat": ["fat/fat", "fat/vfat"], "exfat": ["exfat/exfat"]}
DISKS, SIZE = 3, 300_000
TOGETHER = 10                                                                    # disks in one start
FLUSH, DISCARD = 1, 4
KERNEL = re.compile(r"\[ *\d+\.\d+\] ")                                          # "[    4.288988] reboot: Power down"

INIT = r"""#!/bin/busybox sh
/bin/busybox --install -s /bin
export PATH=/bin LD_LIBRARY_PATH=/usr/lib
mount -t proc none /proc; mount -t sysfs none /sys; mount -t devtmpfs none /dev 2>/dev/null
for word in $(cat /proc/cmdline); do case $word in axp98.*) eval "${word#axp98.}";; esac; done
for module in /modules/*.ko; do [ -e "$module" ] && insmod "$module"; done
title=/d/title disks=/d/title/media originals=
if [ "$journal" = no ]; then
    title=/title disks=/d/disks originals=--originals
    export AXP98_PRACTICE_ORIGINALS=$disks
fi
practice() { pc98-practice run $title DISKS SIZE "$@"; }
case $act in
run)
    mount -t "$kind" ${options:+-o $options} /dev/vda /d || echo NOT MOUNTED
    mkdir -p $title/media $disks
    for start in 1 2 3 4 5 6 7 8; do practice 7; done
    echo going back
    pc98-store go-back $originals $title "$(ls $title/history | head -n 1)" >/dev/null && pc98-practice check $title |
        grep '^[0-9]' | sed 's/^/saved /'
    echo gone back
    for start in 1 2 3; do practice 7; done ;;
check)
    for disk in /dev/vd*; do
        echo "disk $disk"
        if ! mount -t "$kind" ${options:+-o $options} "$disk" /d; then echo NOT MOUNTED; continue; fi
        [ "$journal" = no ] && rm -rf $title && mkdir -p $title/media
        if [ -d $disks ]; then
            # The first disks may not be there yet.
            pc98-practice check $title
            practice 3 | grep -c saved | sed 's/^/again /'
            if grep -q ' /d .* ro[, ]' /proc/mounts; then echo needs repair
            else pc98-practice check $title >/dev/null || echo BROKEN LATER; fi
        else
            echo no title yet
        fi
        umount /d || echo NOT UNMOUNTED
    done ;;
full)
    unset AXP98_PRACTICE_ORIGINALS
    mount -t "$kind" ${options:+-o $options} /dev/vda /d && sh /full_disk.sh /bin /d ;;
esac
echo the end
sync; umount /d 2>/dev/null; poweroff -f
"""


class Broken(Exception):
    pass


def tool(*words):
    subprocess.run(words, check=True, stdout=subprocess.DEVNULL)


def make_start_files(programs, work):
    """The files in the memory of the virtual machine."""
    root = os.path.join(work, "root")
    for folder in ("bin", "usr/lib", "proc", "sys", "dev", "d", "tmp", "modules"):
        os.makedirs(os.path.join(root, folder))
    for link in ("lib", "lib64"):
        os.symlink("usr/lib", os.path.join(root, link))
    shutil.copy(shutil.which("busybox"), os.path.join(root, "bin/busybox"))
    libraries = set()
    for name in ("pc98-practice", "pc98-store"):
        shutil.copy(os.path.join(programs, name), os.path.join(root, "bin", name))
        told = subprocess.run(["ldd", os.path.join(programs, name)], check=True, capture_output=True, text=True).stdout
        libraries |= set(re.findall(r"(/\S+) \(0x", told))
    for library in libraries:
        shutil.copy(library, os.path.join(root, "usr/lib"))
    shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "full_disk.sh"), root)
    init = os.path.join(root, "init")
    with open(init, "w", encoding="ascii") as out:
        out.write(INIT.replace("DISKS", str(DISKS)).replace("SIZE", str(SIZE)))
    os.chmod(init, 0o755)
    return root


def pack(root, work, kind, modules):
    """One file for each kind of file system, because the drivers differ."""
    folder = os.path.join(root, "modules")
    shutil.rmtree(folder)
    os.makedirs(folder)
    for number, name in enumerate(MODULES.get(kind, [])):
        for ending in (".ko.zst", ".ko"):
            source = os.path.join(modules, "kernel/fs", name + ending)
            if os.path.exists(source):
                target = os.path.join(folder, "%d.ko" % number)
                tool("zstd", "-q", "-d", source, "-o", target) if ending == ".ko.zst" else shutil.copy(source, target)
                break
    out = os.path.join(work, "start-%s.cpio" % kind)
    with open(out, "wb") as handle:
        names = subprocess.run(["find", ".", "-print0"], cwd=root, check=True, capture_output=True).stdout
        subprocess.run(["cpio", "--null", "--create", "--format=newc", "--quiet"], cwd=root, input=names, stdout=handle,
                       check=True)
    return out


class Machine:
    def __init__(self, kernel, start_files, kind):
        self.base = ["qemu-system-x86_64", "-accel", "kvm", "-cpu", "host", "-smp", "2", "-m", "640", "-nodefaults",
                     "-display", "none", "-serial", "stdio", "-no-reboot", "-kernel", kernel, "-initrd", start_files]
        self.words = ("console=ttyS0 quiet loglevel=1 panic=-1 axp98.kind=%s axp98.options=%s axp98.journal=%s "
                      "axp98.act=") % (kind, OPTIONS.get(kind, ""), "no" if kind in REPAIR else "yes")

    def run(self, act, images, log=None):
        """Yields each line of the virtual machine."""
        words = [*self.base, "-append", self.words + act]
        for number, image in enumerate(images):
            drive = "driver=raw,node-name=d%d,file.driver=file,file.filename=%s" % (number, image)
            if log:
                drive = ("driver=raw,node-name=d%d,file.driver=blklogwrites,file.file.driver=file,file.file.filename=%s,"
                         "file.log.driver=file,file.log.filename=%s" % (number, image, log))
            words += ["-blockdev", drive, "-device", "virtio-blk-pci,drive=d%d" % number]
        with subprocess.Popen(words, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL) as machine:
            seen, limit = [], threading.Timer(120, machine.kill)
            limit.start()
            try:
                for line in machine.stdout:
                    line = line.decode("utf-8", "replace").strip()
                    seen.append(line)
                    yield line
            finally:
                limit.cancel()
                machine.kill()
        if "the end" not in seen:
            raise Broken("the virtual machine stopped early:\n" + "\n".join(seen[-30:]))


def read_log(path):
    """[(end in the log, flags, first byte on the disk, data)] in the form of the kernel's dm-log-writes."""
    entries = []
    with open(path, "rb") as log:
        magic, _, _, sector = struct.unpack("<QQQI", log.read(28))
        if magic != 0x6A736677736872:
            raise Broken("QEMU has written no log")
        at, size = sector, os.path.getsize(path)
        while at + sector <= size:
            log.seek(at)
            where, count, flags, length = struct.unpack("<QQQQ", log.read(32))
            at += sector
            data = b""
            if not flags & DISCARD:
                data = log.read(0) if not count else (log.seek(at), log.read(count * sector))[1]
                at += count * sector
            if not count and not flags:
                break
            entries.append((at, flags, where * sector, data))
    return entries


def after_power_failure(new, target, entries, cut, chance, dice):
    """Makes the disk as it is when the power fails after the first `cut` entries."""
    tool("cp", "--sparse=always", new, target)
    flushed = max((number + 1 for number, entry in enumerate(entries[:cut]) if entry[1] & FLUSH), default=0)
    with open(target, "r+b") as disk:
        for number, (_, _, where, data) in enumerate(entries[:cut]):
            if data and (number < flushed or dice.random() < chance):
                disk.seek(where)
                disk.write(data)
    return cut - flushed


class Story:
    """What the virtual machine told, and how long the log was at that moment."""

    def __init__(self):
        self.lines = []

    def add(self, line, at):
        self.lines.append((line.split(), at))

    def allowed(self, disk, at):
        """The versions that this disk may have when the power fails at this place in the log."""
        certain, possible = None, set()
        for words, when in self.lines:
            if words[0] == "saved" and int(words[1]) == disk:
                if when <= at:
                    certain, possible = int(words[2]), set()
                possible.add(int(words[2]))
            elif words[0] == "wrote" and int(words[1]) == disk:
                possible.add(int(words[2]))
        return ({certain} | possible) if certain is not None else ({0, None} | possible)

    def way_back(self):
        """Where going back began and ended, with the versions before and after."""
        now, before, begin, inside = {}, None, 0, False
        for words, when in self.lines:
            if words == ["going", "back"]:
                before, begin, inside = dict(now), last, True
            elif words[0] == "saved":
                now[int(words[1])] = int(words[2])
            elif words == ["gone", "back"]:
                return begin, when, before, now
            last = when
        raise Broken("the virtual machine did not go back")


def judge(lines, story, at, what, is_title_lost):
    versions, unfinished, again, damaged = {}, False, 0, "needs repair" in lines
    for line in lines:
        words = line.split()
        # On a damaged file system, tidying up ends with an error. The disks are looked at all the same.
        if words[0] in ("BROKEN", "NOT") or (words[0] == "error" and not damaged):
            raise Broken("%s: %s" % (what, "\n".join(lines)))
        if words[0].isdigit():
            versions[int(words[0])] = int(words[1])
        elif words[0] == "again":
            again = int(words[1])
        unfinished |= words[0] == "unfinished"
    for disk in range(DISKS):
        if versions.get(disk) not in story.allowed(disk, at):
            raise Broken("%s: disk %d has version %s, allowed are %s\n%s" % (
                what, disk, versions.get(disk), story.allowed(disk, at), "\n".join(lines)))
    if again == 0 and lines != ["no title yet"] and not damaged:
        raise Broken("%s: the title does not work any more\n%s" % (what, "\n".join(lines)))
    begin, end, before, after = story.way_back()
    if begin < at < end and not is_title_lost and not unfinished and versions not in (before, after):
        raise Broken("%s: disks of two days, and nobody is told\n%s" % (what, "\n".join(lines)))
    return unfinished, damaged


def look_at(machine, kind, images, about, story):
    found, lines = [], None
    for line in machine.run("check", images):
        if line.startswith("disk /dev/"):
            lines = []
            found.append(lines)
        elif line == "the end":
            # What comes now is about the end of the virtual machine and not about the last disk.
            lines = None
        elif line and lines is not None and not KERNEL.match(line):
            lines.append(line)
    if len(found) != len(images):
        raise Broken("%s: %d disks of %d were looked at" % (kind, len(found), len(images)))
    judged = [judge(lines, story, at, what, kind in REPAIR) for (at, what), lines in zip(about, found)]
    unfinished, damaged = (sum(column) for column in zip(*judged))
    broken = [number for number, (_, is_damaged) in enumerate(judged) if is_damaged]
    if broken and kind not in REPAIR:
        raise Broken("%s: %s: the file system allows no writing" % (kind, about[broken[0]][1]))
    for number in broken:
        # 0: nothing was wrong, 1: repaired.
        code = subprocess.run([*REPAIR[kind], images[number]], stdout=subprocess.DEVNULL).returncode
        if code not in (0, 1):
            raise Broken("%s: the repair program ended with %d" % (kind, code))
    if broken:
        again = [(at, what + ", after the repair") for at, what in (about[number] for number in broken)]
        if look_at(machine, kind, [images[number] for number in broken], again, story)[2]:
            raise Broken("%s: the repair did not help" % kind)
    return unfinished, sum(lines == ["no title yet"] for lines in found), damaged


def test(kind, machine, work, cuts, dice):
    new, disk, log = (os.path.join(work, name) for name in ("new.img", "disk.img", "log.img"))
    for path in (new, disk, log):
        if os.path.exists(path):
            os.remove(path)
    with open(new, "wb") as out:
        out.truncate(SIZES[kind] << 20)
    tool(*MAKE[kind], new)
    tool("cp", "--sparse=always", new, disk)
    open(log, "wb").close()
    story, start = Story(), time.monotonic()
    for line in machine.run("run", [disk], log):
        if line.startswith(("NOT", "failed", "error", "broken", "busy")):
            raise Broken("%s: %s" % (kind, line))
        if line:
            story.add(line, os.path.getsize(log))
    entries = read_log(log)
    saves = sum(words[0] == "saved" for words, _ in story.lines)
    begin, end, _, _ = story.way_back()
    inside = [number for number, entry in enumerate(entries) if begin < entry[0] < end]
    print("%s: %d saves, %d writes and flushes, %.1f s" % (kind, saves, len(entries), time.monotonic() - start),
          flush=True)

    # A quarter of the moments lie in the way back, which is short.
    moments = [dice.choice(inside) if number % 4 == 0 and inside else dice.randrange(1, len(entries) + 1)
               for number in range(cuts)]
    unflushed = unfinished = without = damaged = 0
    for first in range(0, cuts, TOGETHER):
        images, about = [], []
        for number, cut in list(enumerate(moments))[first:first + TOGETHER]:
            image, chance = os.path.join(work, "cut-%d.img" % (number - first)), (0, 0.5, 0.5, 1)[number // 4 % 4]
            lost = after_power_failure(new, image, entries, cut, chance, dice)
            unflushed += lost > 0
            images.append(image)
            about.append((entries[cut - 1][0], "%s, power failure after %d of %d, %d unflushed, %d %% of them there"
                          % (kind, cut, len(entries), lost, 100 * chance)))
        counts = look_at(machine, kind, images, about, story)
        unfinished, without, damaged = unfinished + counts[0], without + counts[1], damaged + counts[2]
        for image in images:
            os.remove(image)
    print("%s: %d power failures, %d of them with writes that were not flushed, %d in the middle of going back, %d "
          "before the title was there. Every disk whole, no reported save lost.%s" % (
              kind, cuts, unflushed, unfinished, without,
              " %d times the file system needed its repair program first." % damaged if kind in REPAIR else ""),
          flush=True)
    tool("cp", "--sparse=always", new, disk)
    said = [line for line in machine.run("full", [disk]) if "full" in line]
    if len(said) != 1 or "every disk whole" not in said[0]:
        raise Broken("%s: %s" % (kind, said))
    print("%s: %s" % (kind, said[0]), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("programs")
    parser.add_argument("folder")
    parser.add_argument("--cuts", type=int, default=200)
    parser.add_argument("--systems", default=",".join(SIZES))
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--kernel", default="/usr/lib/modules/%s/vmlinuz" % os.uname().release)
    options = parser.parse_args()
    systems = options.systems.split(",")
    needed = ["qemu-system-x86_64", "busybox", "cpio", "zstd", "ldd", *(MAKE[kind][0] for kind in systems),
              *(REPAIR[kind][0] for kind in systems if kind in REPAIR)]
    missing = [name for name in needed if not shutil.which(name)]
    missing += [path for path in ("/dev/kvm", options.kernel) if not os.access(path, os.R_OK)]
    if missing:
        print("power_cut.py: NOT TESTED, missing: " + ", ".join(missing))
        return 0
    dice, work = random.Random(options.seed), tempfile.mkdtemp(prefix="power-cut-", dir=options.folder)
    root = make_start_files(os.path.abspath(options.programs), work)
    for kind in systems:
        start_files = pack(root, work, kind, os.path.dirname(options.kernel))
        test(kind, Machine(options.kernel, start_files, kind), work, options.cuts, dice)
    shutil.rmtree(work)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Broken as broken:
        sys.exit("power_cut.py: FAILED\n%s" % broken)
