# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Small made-up program files for the tests. They hold no real code."""

import struct

I386, ALPHA, ALPHA64, AMD64 = 0x14C, 0x184, 0x284, 0x8664
NATIVE, WINDOWS, CONSOLE, POSIX = 1, 2, 3, 7


def pe(machine=ALPHA, subsystem=WINDOWS, imports=(), dll=False, header=0x80,
       magic=0x10B, mark=b""):
    """A program with one section that holds only its import table. `mark` is
    what Wine writes into its own libraries."""
    base, raw = 0x1000, 0x400
    table, names = b"", b""
    start = base + 20 * (len(imports) + 1)
    for name in imports:
        table += struct.pack("<IIIII", 0, 0, 0, start + len(names), 0x2000)
        names += name.encode() + b"\0"
    body = (table + bytes(20) + names).ljust(0x200, b"\0")
    optional = struct.pack("<HBB", magic, 2, 60).ljust(68, b"\0")
    optional += struct.pack("<H", subsystem).ljust(24, b"\0")
    optional += struct.pack("<I", 16)
    optional += struct.pack("<II", 0, 0)
    optional += struct.pack("<II", base if imports else 0, len(table))
    optional = optional.ljust(224, b"\0")
    flags = 0x102 | (0x2000 if dll else 0)
    head = b"MZ".ljust(0x3C, b"\0") + struct.pack("<I", header) + mark
    head = head.ljust(header, b"\0") + b"PE\0\0"
    head += struct.pack("<HHIIIHH", machine, 1, 0, 0, 0, len(optional), flags)
    head += optional
    head += struct.pack("<8sIIIIIIHHI", b".idata", len(body), base, len(body),
                        raw, 0, 0, 0, 0, 0x40000040)
    return head.ljust(raw, b"\0") + body


def dos():
    return b"MZ" + bytes(0x3A) + struct.pack("<I", 0) + bytes(100)


def ne():
    return b"MZ" + bytes(0x3A) + struct.pack("<I", 0x40) + b"NE" + bytes(99)
