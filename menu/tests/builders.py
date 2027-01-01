# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Small made-up files for the tests: programs, icons and shortcuts. They hold
no real code and nothing of other makers."""

import struct

ALPHA, I386 = 0x184, 0x14C
WINDOWS, CONSOLE = 2, 3
RED, BLUE = b"\x00\x00\xc0", b"\xc0\x00\x00"        # blue, green, red


def picture(size=32, bits=4, colour=RED, mask=True):
    """One picture of an icon: a square of one colour, and its left half
    empty."""
    line = (size * bits + 31) // 32 * 4
    body = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, bits, 0, 0, 0,
                       0, 0, 0)
    if bits <= 8:
        body += (b"\0\0\0\0" + colour + b"\0").ljust(4 << bits, b"\0")
        one = int("".join(format(1, "0%db" % bits)
                          for _ in range(8 // bits)), 2)
        body += bytes([one]) * line * size
    elif bits == 24:
        body += (colour * size).ljust(line, b"\0") * size
    else:
        body += (colour + b"\x80") * size * size
    if mask:
        half = (b"\xff" * (size // 16)).ljust((size + 31) // 32 * 4, b"\0")
        body += half * size
    return body


def group(pictures, first=1):
    out = struct.pack("<HHH", 0, 1, len(pictures))
    for number, one in enumerate(pictures):
        size, bits = one[4], one[14]
        out += struct.pack("<BBBBHHIH", size, size, 0, 0, 1, bits, len(one),
                           first + number)
    return out


def ico(pictures):
    at, head, body = 6 + 16 * len(pictures), b"", b""
    for one in pictures:
        head += struct.pack("<BBBBHHII", one[4], one[4], 0, 0, 1, one[14],
                            len(one), at + len(body))
        body += one
    return struct.pack("<HHH", 0, 1, len(pictures)) + head + body


def version(description):
    text = "FileDescription\0".encode("utf-16le")
    block = b"\0" * 6 + text
    block = block.ljust(len(block) + -len(block) % 4, b"\0")
    return block + description.encode("utf-16le") + b"\0\0"


def _tree(resources, base):
    """The table of a PE file: {kind: [(number, contents)]}. The same object
    twice is in the file once, and two numbers mean it."""
    count = sum(map(len, resources.values()))
    kinds = 16 + 8 * len(resources)
    idents = sum(16 + 8 * len(one) for one in resources.values())
    leaves = kinds + idents + 24 * count
    first, second, third, places, body = b"", b"", b"", b"", b""
    body_at = leaves + 16 * count
    done, known = 0, {}
    for kind, items in resources.items():
        first += struct.pack("<II", kind, 0x80000000 | kinds + len(second))
        second += struct.pack("<IIHHHH", 0, 0, 0, 0, 0, len(items))
        for ident, data in items:
            second += struct.pack("<II", ident, 0x80000000 | kinds + idents +
                                  24 * done)
            third += struct.pack("<IIHHHHII", 0, 0, 0, 0, 0, 1, 1033,
                                 leaves + 16 * done)
            if id(data) not in known:
                known[id(data)] = base + body_at + len(body)
                body += data + bytes(-len(data) % 4)
            places += struct.pack("<IIII", known[id(data)], len(data), 0, 0)
            done += 1
    return struct.pack("<IIHHHH", 0, 0, 0, 0, 0, len(resources)) + first + \
        second + third + places + body


def pe(machine=ALPHA, subsystem=WINDOWS, pictures=(), description="",
       dll=False, wine=False, filler=b""):
    resources = {}
    if pictures:
        resources[3] = list(enumerate(pictures, 1))
        resources[14] = [(1, group(pictures))]
    if description:
        resources[16] = [(1, version(description))]
    base, raw = 0x1000, 0x400
    body = (_tree(resources, base) if resources else b"") + filler
    body = body.ljust(0x200, b"\0")
    optional = struct.pack("<HBB", 0x10B, 2, 60).ljust(68, b"\0")
    optional += struct.pack("<H", subsystem).ljust(24, b"\0")
    optional += struct.pack("<I", 16) + bytes(16)
    optional += struct.pack("<II", base if resources else 0, len(body))
    optional = optional.ljust(224, b"\0")
    head = b"MZ".ljust(0x3C, b"\0") + struct.pack("<I", 0x80)
    head = (head + (b"Wine builtin DLL" if wine else b"")).ljust(0x80, b"\0")
    head += b"PE\0\0" + struct.pack("<HHIIIHH", machine, 1, 0, 0, 0,
                                    len(optional), 0x2102 if dll else 0x102)
    head += optional + struct.pack(
        "<8sIIIIIIHHI", b".rsrc", len(body), base, len(body), raw, 0, 0, 0, 0,
        0x40000040)
    return head.ljust(raw, b"\0") + body


def ne(pictures=()):
    """A 16-bit Windows program."""
    data = [(0x8003, [(0x8000 | number, one) for number, one in
                      enumerate(pictures, 1)]),
            (0x800E, [(0x8001, group(pictures))])] if pictures else []
    table = struct.pack("<H", 4)
    size = 4 + sum(8 + 12 * len(items) for _, items in data)
    at, body = (0x80 + size + 15) // 16 * 16, b""
    start = at
    for kind, items in data:
        table += struct.pack("<HHI", kind, len(items), 0)
        for ident, one in items:
            one = one.ljust((len(one) + 15) // 16 * 16, b"\0")
            table += struct.pack("<HHHHI", (at + len(body)) >> 4,
                                 len(one) >> 4, 0, ident, 0)
            body += one
    table += b"\0\0"
    head = bytearray(b"MZ".ljust(0x80, b"\0"))
    head[0x3C:0x40] = struct.pack("<I", 0x40)
    head[0x40:0x42] = b"NE"
    head[0x64:0x66] = struct.pack("<H", 0x40)
    head[0x76] = 2
    return (bytes(head) + table).ljust(start, b"\0") + body


def dos():
    return b"MZ" + bytes(100)


def lnk(target, arguments="", folder="", icon="", index=0, listed=True,
        plain=None, description=""):
    """A shortcut as Wine writes it: C:\\..., with a list of items whose
    Unicode names lie behind the short ones, and a plain path."""
    flags = 2 | 128
    items = b""
    if listed:
        flags |= 1
        computer = b"\x1f\0"
        guid = bytes.fromhex("e04fd020ea3a6910a2d808002b30309d")
        items = struct.pack("<H", 20) + computer + guid
        items += struct.pack("<H", 25) + b"#" + \
            target[:3].encode("ascii").ljust(22, b"\0")
        for name in target[3:].split("\\"):
            narrow = name.encode("cp1252", "replace") + b"\0"
            narrow += b"\0" * (len(narrow) % 2)
            wide = bytes(20) + name.encode("utf-16le") + b"\0\0"
            size = 14 + len(narrow) + len(wide) + 2
            items += struct.pack("<HB", size, 0x32).ljust(14, b"\0") + \
                narrow + wide + struct.pack("<H", 14 + len(narrow))
        items += b"\0\0"
        items = struct.pack("<H", len(items)) + items
    path = (plain if plain is not None else target).encode(
        "cp1252", "replace") + b"\0"
    info = struct.pack("<7I", 28 + 17 + len(path) + 1, 28, 1, 28, 45, 0,
                       45 + len(path))
    info += bytes(17) + path + b"\0"
    texts = b""
    for bit, text in ((4, description), (16, folder), (32, arguments),
                      (64, icon)):
        if text:
            flags |= bit
            texts += struct.pack("<H", len(text)) + text.encode("utf-16le")
    head = struct.pack("<I", 76) + bytes.fromhex(
        "0114020000000000c000000000000046") + struct.pack("<I", flags)
    head = head.ljust(56, b"\0") + struct.pack("<i", index)
    return head.ljust(76, b"\0") + items + info + texts + bytes(4)
