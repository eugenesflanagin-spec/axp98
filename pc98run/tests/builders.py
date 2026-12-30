# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Tiny disk images and programs made in code. Nothing here is taken from a
real disk."""

import struct

LOADER = b"\xfa\x31\xc0\x8e\xd8\xb8\x00\x00" + bytes(range(1, 200)) \
    + b"\xcd\x1b\xeb\xfe"
NO_SYSTEM = b"\xeb\x3c\x90" + b"No system disk" + bytes(range(1, 120))


def fat_floppy(files, boot=b"", sector=1024, sectors=8, tracks=154):
    """A FAT12 floppy. `files` maps names such as "IO.SYS" or "DIR/A.EXE" to
    bytes. Returns plain sectors."""
    total = sectors * tracks
    entries, table, reserved, copies = 192, 2, 1, 2
    if sector == 512:
        entries, table = 224, 9
    first = reserved + copies * table + entries * 32 // sector
    fat = bytearray(table * sector)
    fat[:3] = b"\xfe\xff\xff"
    body = bytearray((total - first) * sector)
    state = {"next": 2}

    def put(number, value):
        at = number * 3 // 2
        old = struct.unpack_from("<H", fat, at)[0]
        new = (old & 0x000F) | value << 4 if number & 1 else \
            (old & 0xF000) | value
        struct.pack_into("<H", fat, at, new)

    def store(data):
        count = max(1, (len(data) + sector - 1) // sector)
        start = state["next"]
        state["next"] += count
        for number in range(start, start + count):
            put(number, number + 1 if number < start + count - 1 else 0xFFF)
        body[(start - 2) * sector:(start - 2) * sector + len(data)] = data
        return start

    def entry(name, kind, start, size):
        stem, _, ending = name.partition(".")
        return stem.encode("cp932").ljust(8) + ending.encode().ljust(3) + \
            bytes([kind]) + bytes(14) + struct.pack("<HI", start, size)

    folders, root = {}, b""
    for name, data in files.items():
        folder, _, base = name.rpartition("/")
        item = entry(base, 0x20, store(data), len(data))
        if folder:
            folders[folder] = folders.get(folder, b"") + item
        else:
            root += item
    for folder, content in folders.items():
        root += entry(folder, 0x10, store(content), 0)

    head = bytearray(sector)
    head[:len(boot)] = boot[:sector]
    head[:3] = boot[:3] if boot[:1] == b"\xeb" else b"\xeb\x3c\x90"
    head[3:11] = b"PC98TEST"
    head[62:62 + len(boot)] = boot[:sector - 62]
    struct.pack_into("<HBHBHHBHHH", head, 11, sector, 1, reserved, copies,
                     entries, total, 0xFE, table, sectors, 2)
    return bytes(head) + bytes(fat) * copies + \
        root.ljust(entries * 32, b"\0") + bytes(body)


def plain_floppy(boot=LOADER, size=1261568):
    return boot.ljust(size, b"\0")


def fdi(data, sector=1024, sectors=8, heads=2, cylinders=77):
    return struct.pack("<8I", 0, 0x90, 4096, len(data), sector, sectors,
                       heads, cylinders).ljust(4096, b"\0") + data


def d88(data, sector=1024, sectors=8, label=b"TEST", first=None):
    """`first`: size of the sectors on the first track, for BASIC disks."""
    size_code = {128: 0, 256: 1, 512: 2, 1024: 3}
    tracks, pointers, at, number = b"", [], 0, 0
    while at < len(data):
        size = first if first and number == 0 else sector
        pointers.append(0x2B0 + len(tracks))
        for index in range(sectors):
            tracks += struct.pack("<4BH3B5xH", number // 2, number % 2,
                                  index + 1, size_code[size], sectors, 0, 0,
                                  0, size)
            tracks += data[at:at + size].ljust(size, b"\0")
            at += size
        number += 1
    head = label.ljust(17, b"\0") + bytes(9) + b"\0\x20" + \
        struct.pack("<I", 0x2B0 + len(tracks))
    table = pointers + [0] * (164 - len(pointers))
    return head + struct.pack("<164I", *table) + tracks


def nfd0(data, sector=1024, sectors=8):
    header = bytearray(0x120 + 163 * 26 * 16 + 16)
    header[:14] = b"T98FDDIMAGE.R0"
    struct.pack_into("<IBB", header, 0x110, len(header), 0, 2)
    for at in range(0x120, len(header) - 16, 16):
        header[at] = 0xFF
    count = len(data) // sector
    for place in range(count):
        track, index = divmod(place, sectors)
        struct.pack_into("<5B", header, 0x120 + (track * 26 + index) * 16,
                         track // 2, track % 2, index + 1, 3, 1)
    return bytes(header) + data


def nfd1(data, sector=1024, sectors=8):
    tracks = len(data) // (sector * sectors)
    header = bytearray(0x120 + 164 * 4 + 16)
    header[:14] = b"T98FDDIMAGE.R1"
    for track in range(tracks):
        struct.pack_into("<I", header, 0x120 + 4 * track, len(header))
        header += struct.pack("<HH12x", sectors, 0)
        for index in range(sectors):
            header += struct.pack("<5B11x", track // 2, track % 2, index + 1,
                                  3, 1)
    struct.pack_into("<IBB", header, 0x110, len(header), 0, 2)
    return bytes(header) + data


def vfdd(data, sector=1024, sectors=8):
    header = bytearray(220 + 160 * 26 * 12 + 32)
    header[:8] = b"VFD1.00\0"
    for at in range(220, len(header) - 32, 12):
        header[at] = 0xFF
    for place in range(len(data) // sector):
        track, index = divmod(place, sectors)
        struct.pack_into("<8BI", header, 220 + (track * 26 + index) * 12,
                         track // 2, track % 2, index + 1, 3, 0, 0, 1, 1,
                         len(header) + place * sector)
    return bytes(header) + data


def dcp(data, media=1, track=8192, keep=None):
    """`keep`: how many tracks to store; the rest are marked as empty."""
    count = keep or len(data) // track
    flags = bytes(1 if number < count else 0 for number in range(160))
    return bytes([media]) + flags + b"\0" + data[:count * track]


def hard_disk_body(files, boot=LOADER, sector=512, heads=8, sectors=17,
                   cylinders=40):
    """A NEC partition table with one FAT partition on cylinder 1."""
    body = bytearray(sector * heads * sectors * cylinders)
    body[:len(boot)] = boot
    body[4:8] = b"IPL1"
    entry = struct.pack("<BBH", 0xA0, 0xA1, 0) + struct.pack(
        "<BBHBBHBBH", 0, 0, 1, 0, 0, 1, 0, 0, 30) + b"MS-DOS 5.00".ljust(16)
    body[sector:sector + 32] = entry
    start = heads * sectors * sector
    part = fat_floppy(files, LOADER)
    body[start:start + len(part)] = part
    return bytes(body)


def hdi(body, sector=512, heads=8, sectors=17, cylinders=40):
    return struct.pack("<8I", 0, 0, 4096, len(body), sector, sectors, heads,
                       cylinders).ljust(4096, b"\0") + body


def nhd(body, sector=512, heads=8, sectors=17, cylinders=40):
    head = bytearray(512)
    head[:15] = b"T98HDDIMAGE.R0\0"
    struct.pack_into("<IIHHH", head, 0x110, 512, cylinders, heads, sectors,
                     sector)
    return bytes(head) + body


def exe(code, size=0):
    """An MZ program with this code."""
    image = code.ljust(size, b"\x90")
    total = 32 + len(image)
    head = struct.pack("<2s13H", b"MZ", total % 512, (total + 511) // 512, 0,
                       2, 0, 0xFFFF, 0, 0x100, 0, 0, 0, 0x1C, 0)
    return head.ljust(32, b"\0") + image


# MOV AH,0Ch / INT 18h ; MOV AH,40h / INT 18h ; MOV DX,188h / IN AL,DX
PC98_CODE = b"\xb4\x0c\xcd\x18\xb4\x40\xcd\x18\xba\x88\x01\xec\xc3"
# MOV AX,13h / INT 10h ; MOV AH,0 / INT 16h ; MOV DX,3C8h / OUT DX,AL
IBMPC_CODE = b"\xb8\x13\x00\xcd\x10\xb4\x00\xcd\x16\xba\xc8\x03\xee\xc3"

SAVE_COM = (            # creates SAVE.DAT with the text PC98RUN, then ends
    b"\xb4\x3c\x31\xc9\xba\x20\x01\xcd\x21\x89\xc3\xb4\x40\xb9\x07\x00"
    b"\xba\x29\x01\xcd\x21\xb8\x00\x4c\xcd\x21").ljust(32, b"\x90") \
    + b"SAVE.DAT\0PC98RUN"
