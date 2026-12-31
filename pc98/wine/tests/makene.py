#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
"""makene.py SOURCE.S PROGRAM.EXE: assembles SOURCE.S (see ne.inc) and makes a 16-bit Windows program of it.

MinGW's assembler knows 16-bit instructions, but its linker cannot write the "NE" files of Windows 3. The layout of such a
file is described in Microsoft's text "Executable-File Header Format". The program has one code and one data segment, and one
picture as a resource: a black square, the icon with the number 1."""

import os
import struct
import subprocess
import sys
import tempfile

CROSS = os.environ.get("CROSS32", "i686-w64-mingw32-")
SECTOR = 512
STACK, HEAP = 8192, 1024


def assemble(source):
    """The three parts of the source: code, data, and a list of (place in the data, number, module)."""
    with tempfile.TemporaryDirectory() as folder:
        obj, raw = os.path.join(folder, "o.o"), os.path.join(folder, "o.bin")
        subprocess.run([CROSS + "gcc", "-c", "-x", "assembler-with-cpp", "-o", obj, source], check=True)
        if b".text" in subprocess.run([CROSS + "objdump", "-r", obj], check=True, stdout=subprocess.PIPE).stdout:
            raise SystemExit(f"{source}: a name is used without D(...)")
        subprocess.run([CROSS + "objcopy", "-O", "binary", "-j", ".text", obj, raw], check=True)
        with open(raw, "rb") as file:
            blob = file.read()
    code, data, count = struct.unpack_from("<3H", blob)
    table = 6 + code + data
    imports = [struct.unpack_from("<HH8s", blob, table + 12 * i) for i in range(count)]
    return blob[6:6 + code], blob[6 + code:table], [(at, number, name.rstrip(b"\0")) for at, number, name in imports]


def text(name):
    return bytes([len(name)]) + name


def icon():
    """An icon with 32 x 32 points in black and white, and the list of icons that belongs to it."""
    picture = struct.pack("<IiiHHIIiiII", 40, 32, 64, 1, 1, 0, 256, 0, 0, 2, 0) + bytes(4) + b"\xff\xff\xff\0" + bytes(256)
    return picture, struct.pack("<3H4B2HIH", 0, 1, 1, 32, 32, 2, 0, 1, 1, len(picture), 1)


def sectors(data):
    return -(-len(data) // SECTOR)


def resource_table(place, picture, group):
    """Where the picture (type 3) and the list (type 14) are in the file, both with the number 1."""
    table = struct.pack("<H", 9)                        # 9: places and lengths count in units of 512 bytes
    for kind, data in ((3, picture), (14, group)):
        table += struct.pack("<2HI6H", 0x8000 | kind, 1, 0, place, sectors(data), 0x1C30, 0x8001, 0, 0)
        place += sectors(data)
    return table + b"\0\0" + b"\0"


def ne_file(name, code, data, imports):
    modules = sorted({module for _, _, module in imports})
    names, places = b"\0", []                           # imported names: an empty one, then the modules
    for module in modules:
        places.append(len(names))
        names += text(module)
    resident = text(name) + b"\0\0" + b"\0"
    header = 0x80
    segments = header + 0x40
    resources = segments + 2 * 8
    picture, group = icon()
    residents = resources + len(resource_table(0, picture, group))
    references = residents + len(resident)
    imported = references + 2 * len(modules)
    entries = imported + len(names)
    others = entries + 2
    end = others + len(text(name)) + 3

    code_at = -(-end // SECTOR)
    icon_at = code_at + sectors(code)
    data_at = icon_at + sectors(picture) + sectors(group)
    fixups = struct.pack("<H", len(imports))
    for at, number, module in imports:                  # 3 = far address, 1 = function known by its number
        fixups += struct.pack("<BBHHH", 3, 1, at, modules.index(module) + 1, number)

    mz = bytearray(header)
    struct.pack_into("<14H", mz, 0, 0x5A4D, 0x80, 1, 0, 4, 0, 0xFFFF, 0, 0xB8, 0, 0, 0, 0x40, 0)
    struct.pack_into("<I", mz, 0x3C, header)
    ne = struct.pack("<2sBBHHIHHHHHHHHHHHHHHHHIHHHBBHHHH", b"NE", 5, 10,
                     entries - header, 2, 0,
                     0x0302, 2,                         # uses the Windows API, one data segment for each instance
                     HEAP, STACK, 0, 1, 0, 2,           # CS:IP = 1:0, SS = 2 with the stack above the data
                     2, len(modules), len(text(name)) + 3,
                     segments - header, resources - header, residents - header, references - header, imported - header,
                     others, 0, 9, 0,                   # 9: places in the file count in units of 512 bytes
                     2, 0, 0, 0, 0, 0x030A)             # 2 = Windows, version 3.10
    assert len(ne) == 0x40
    out = bytes(mz) + ne
    out += struct.pack("<4H", code_at, len(code), 0x0010, len(code))
    out += struct.pack("<4H", data_at, len(data), 0x0001 | 0x0010 | (0x0100 if imports else 0), len(data))
    out += resource_table(icon_at, picture, group)
    out += resident + b"".join(struct.pack("<H", place) for place in places) + names + b"\0\0" + text(name) + b"\0\0\0"
    out = out.ljust(code_at * SECTOR, b"\0") + code
    out = out.ljust(icon_at * SECTOR, b"\0") + picture
    out = out.ljust((icon_at + sectors(picture)) * SECTOR, b"\0") + group
    return out.ljust(data_at * SECTOR, b"\0") + data + (fixups if imports else b"")


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    source, target = sys.argv[1:]
    name = os.path.splitext(os.path.basename(target))[0].upper().encode("ascii")
    with open(target, "wb") as file:
        file.write(ne_file(name, *assemble(source)))


if __name__ == "__main__":
    main()
