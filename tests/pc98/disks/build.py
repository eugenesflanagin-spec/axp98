#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Make the free test disks of axp98 from their source.

    build.py FOLDER            all of them
    build.py FOLDER NAME ...   only these
    build.py --list            what there is

Needs nasm. The same source always gives the same bytes. Nothing on these
disks is taken from another program or disk. The images stay out of the
repository: build them where you need them.
"""

import argparse
import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FLOPPY = 77 * 2 * 8 * 1024          # 1.25 MB, the format of NEC's DOS
BODY = 0x400                        # common.inc has the same number
CODE = 0x2000
MARK = b"axp98 hard disk\0"
FAULTS = ("halt", "reset", "black", "message", "still", "back")

# name of the image: (source, defines, what it is for)
FLOPPIES = {
    "text": ("text", {}, "text in all colours; every key changes it"),
    "colour": ("colour", {}, "planes, GRCG, 8 colours, EGC; a key leads on"),
    "input": ("input", {}, "keys, Japanese characters, joysticks, mouse"),
    "sound": ("sound", {}, "440 Hz three times, and a count of the pictures"),
    "drives-a": ("drives", {}, "disk A: tells what is in the two drives"),
    "drives-b": ("drives", {}, "disk B of the same"),
    "drives-c": ("drives", {}, "disk C of the same"),
    "blank": (None, {}, "an empty disk; a machine cannot start it"),
}
FLOPPIES.update({"fault-" + name: (
    "fault", {"FAULT": number}, "fails on purpose, see fault.asm")
    for number, name in enumerate(FAULTS, 1)})

# name: (bytes in a sector, cylinders, heads, sectors, what it is for)
HARD_DISKS = {
    "hard-310": (256, 310, 4, 33, "a size that every machine knows"),
    "hard-320": (256, 320, 4, 33, "a size that only patch E8 accepts"),
    "hard-4-17": (512, 615, 4, 17, "must keep its layout: patch E9"),
    "hard-8-17": (512, 308, 8, 17, "the layout of the PC-9821 itself"),
}


def assemble(source, defines):
    with tempfile.TemporaryDirectory() as folder:
        target = os.path.join(folder, "code")
        subprocess.run(
            ["nasm", "-f", "bin", "-Werror", "-I", HERE + "/", "-o", target,
             *("-D%s=%s" % pair for pair in sorted(defines.items())),
             os.path.join(HERE, source + ".asm")], check=True)
        with open(target, "rb") as code:
            return code.read()


def floppy(name):
    source, defines, _ = FLOPPIES[name]
    image = bytearray(FLOPPY)
    if source:
        code = assemble(source, defines)
        image[:len(code)] = code
    if source == "drives":              # cylinder 1, head 0, sector 1
        letter = name[-1].upper().encode()
        struct.pack_into("<12s4sH", image, 2 * 8 * 1024, b"axp98 disk ",
                         letter, 0)
    return bytes(image)


def fat_volume(size, sector, heads, sectors, hidden):
    """An empty FAT volume as NEC's DOS makes it on a hard disk: logical
    sectors of 1,024 bytes when the disk has 256, FAT12 below 4,085 clusters.
    It holds three small text files. Two of them have the names of DOS files:
    pc98run starts a hard disk only when it finds these."""
    logical = 1024 if sector == 256 else sector
    count, cluster, entries = size // logical, 4096 // logical, 512
    fat = 1
    while True:
        first = 1 + 2 * fat + entries * 32 // logical
        clusters = (count - first) // cluster
        bits = 12 if clusters < 4085 else 16
        need = -(-(clusters + 2) * bits // 8 // logical) + 1
        if need <= fat:
            break
        fat = need
    head = bytearray(logical)
    head[:11] = b"\xeb\x3c\x90AXP98   "
    struct.pack_into("<HBHBHHBHHHI", head, 11, logical, cluster, 1, 2, entries,
                     count if count < 65536 else 0, 0xF8, fat, sectors, heads,
                     hidden)
    struct.pack_into("<I", head, 32, 0 if count < 65536 else count)
    head[62:64] = b"\xeb\xfe"
    head[logical - 2:] = b"\x55\xaa"
    table = b"\xf8\xff\xff" if bits == 12 else b"\xf8\xff\xff\xff"
    text = b"This disk was made for the tests of axp98. It holds no DOS.\r\n"
    root = files = b""
    for number, file in enumerate((b"IO      SYS", b"MSDOS   SYS",
                                   b"READ_ME TXT")):
        place = 2 + number                      # each has a cluster of its own
        table = _end_of_file(table, place, bits)
        root += file + b"\x20" + bytes(14) + struct.pack(
            "<HI", place, len(text))
        files += text.ljust(cluster * logical, b"\0")
    return (bytes(head) + table.ljust(fat * logical, b"\0") * 2 +
            root.ljust(entries * 32, b"\0") + files).ljust(size, b"\0")


def _end_of_file(table, place, bits):
    """The FAT with the mark "last cluster of a file" for one more cluster."""
    value = int.from_bytes(table, "little")
    value |= (1 << bits) - 1 << place * bits
    return value.to_bytes((place + 1) * bits // 8 + 1, "little")


def hard_disk(name):
    sector, cylinders, heads, sectors, _ = HARD_DISKS[name]
    cylinder = sector * heads * sectors
    image = bytearray(cylinder * cylinders)
    code = assemble("hard", {})
    image[:256] = code[:256]
    image[2 * sector:2 * sector + CODE - BODY] = code[BODY:CODE]
    if sector == 512:
        image[510:512] = b"\x55\xaa"
        image[1022:1024] = b"\x55\xaa"
    # One DOS partition from cylinder 1 to the last but one.
    end = cylinders - 2
    struct.pack_into("<BBHBBHBBHBBH16s", image, sector, 0xA0,
                     0x91 if sector == 256 else 0xA1, 0,    # kind, no use
                     0, 0, 1,                               # start code
                     0, 0, 1,                               # first sector
                     sectors - 1, heads - 1, end,           # last sector
                     b"MS-DOS 5.00".ljust(16))
    volume = fat_volume(cylinder * end, sector, heads, sectors,
                        heads * sectors)
    image[cylinder:cylinder + len(volume)] = volume
    # The mark lies in cylinder 0, last head, last sector.
    image[cylinder - sector:cylinder - sector + 18] = MARK + b"\0\0"
    header = struct.pack("<8I", 0, 0, 4096, len(image), sector, sectors, heads,
                         cylinders)
    return header.ljust(4096, b"\0") + bytes(image)


def file_name(name):
    return name + (".hdi" if name in HARD_DISKS else ".hdm")


def build(folder, names=()):
    """{name: path} of the images that were written."""
    os.makedirs(folder, exist_ok=True)
    made = {}
    for name in names or [*FLOPPIES, *HARD_DISKS]:
        data = hard_disk(name) if name in HARD_DISKS else floppy(name)
        made[name] = os.path.join(folder, file_name(name))
        with open(made[name], "wb") as out:
            out.write(data)
    return made


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("folder", nargs="?")
    parser.add_argument("names", nargs="*", metavar="NAME")
    args = parser.parse_args()
    if args.list or not args.folder:
        for name, entry in {**FLOPPIES, **HARD_DISKS}.items():
            print("%-14s %s" % (file_name(name), entry[-1]))
        return 0 if args.list else 2
    unknown = set(args.names) - set(FLOPPIES) - set(HARD_DISKS)
    if unknown:
        parser.error("no such disk: %s" % ", ".join(sorted(unknown)))
    try:
        for path in build(args.folder, args.names).values():
            print(path)
    except (OSError, subprocess.CalledProcessError) as error:
        print("build.py:", error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
