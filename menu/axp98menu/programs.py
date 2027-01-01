# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""What a program file tells: for which system it is, its icons, its text.

Written from Microsoft's Portable Executable and Common Object File Format
Specification and from public descriptions of the older NE format. Nothing in
a file is trusted: every offset is checked, every list has a limit.
"""

import contextlib
import os
import stat
import struct
from dataclasses import dataclass

PE, NE, DOS, BATCH = "pe", "ne", "dos", "batch"
ENDINGS = (".exe", ".com", ".bat", ".scr")
WINDOWS, CONSOLE = 2, 3
ICON, ICON_GROUP, VERSION = 3, 14, 16
MOST = 4000                     # entries of a resource table that are read
LARGEST_TEXT = 65536            # the version information counts in 16 bits
# Wine marks its own programs with one of these at byte 64.
_WINE = (b"Wine builtin DLL", b"Wine placeholder DLL")


class Bad(Exception):
    """The file breaks a rule of its format."""


@dataclass
class Program:
    path: str
    kind: str = ""                  # "": no program
    machine: int = 0
    subsystem: int = 0
    is_dll: bool = False
    is_wine: bool = False           # belongs to Wine itself

    @property
    def windows(self):
        """Can Wine start it?"""
        return self.kind in (PE, NE) and not self.is_dll


def get(form, data, at):
    """Numbers from a file, or from a part of it that was read before."""
    if at < 0:
        raise Bad("offset")
    form = "<" + form
    size = struct.calcsize(form)
    part = data[at:at + size]
    if len(part) != size:
        raise Bad("the file ends too early")
    return struct.unpack(form, part)


class Contents:
    """The bytes of a file. Only what is asked for is read, so a small file
    that names one big block a thousand times costs nothing. The file is not
    mapped into memory: when another program cuts it off meanwhile, a part is
    missing here, and axp98 does not end."""

    def __init__(self, number, size):
        self.number, self.size = number, size

    def __len__(self):
        return self.size

    def __getitem__(self, part):
        return os.pread(self.number, max(0, part.stop - part.start),
                        part.start)


@contextlib.contextmanager
def opened(path):
    """The Contents of an ordinary file."""
    # Opening a pipe would wait until somebody writes into it.
    number = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    with open(number, "rb"):
        info = os.fstat(number)
        if not stat.S_ISREG(info.st_mode) or not info.st_size:
            raise Bad("no ordinary file")
        yield Contents(number, info.st_size)


def look(path):
    """Raises OSError when the file cannot be read."""
    found = Program(path)
    try:
        with opened(path) as data:
            _look(found, data)
    except (Bad, IndexError):
        pass
    return found


def _look(found, data):
    ending = found.path.lower()[-4:]
    if ending == ".bat":
        found.kind = BATCH
        return
    if data[0:2] != b"MZ":
        if ending == ".com":
            found.kind = DOS
        return
    found.kind = DOS
    if len(data) < 0x40:
        return
    start, = get("I", data, 0x3C)
    if data[start:start + 2] == b"NE":
        flags, = get("H", data, start + 0x0C)
        system, = get("B", data, start + 0x36)
        if system in (0, 2, 4):
            found.kind, found.is_dll = NE, bool(flags & 0x8000)
            found.subsystem = WINDOWS
        return
    if data[start:start + 4] != b"PE\0\0":
        return
    found.kind = PE
    found.is_wine = data[64:96].startswith(_WINE)
    found.machine, = get("H", data, start + 4)
    flags, = get("H", data, start + 22)
    found.is_dll = bool(flags & 0x2000)
    found.subsystem, = get("H", data, start + 24 + 68)


# --------------------------------------------------------------- resources

def resources(data, kind):
    """[(number, (begin, length))] of one kind, in the order of the file. The
    number is None when the program has a name in its place. Many entries can
    mean the same bytes, so nothing is read here: see contents()."""
    if data[0:2] != b"MZ":
        return []
    start, = get("I", data, 0x3C)
    if data[start:start + 4] == b"PE\0\0":
        return _pe(data, start, kind)
    if data[start:start + 2] == b"NE":
        return _ne(data, start, kind)
    return []


def _pe(data, start, kind):
    count, size = get("H12xH", data, start + 6)
    head = start + 24
    magic, = get("H", data, head)
    tables = head + (112 if magic == 0x20B else 96)
    if get("I", data, tables - 4)[0] < 3:
        return []
    root, = get("I", data, tables + 16)
    if not root:
        return []
    sections = [get("8xIIII", data, head + size + 40 * number)
                for number in range(min(count, 96))]

    def offset(address):
        for virtual, begin, length, position in sections:
            if begin <= address < begin + max(virtual, length) and \
                    address - begin < length:
                return address - begin + position
        raise Bad("an address without contents")

    base, left = offset(root), [MOST]

    def table(at):
        named, numbered = get("HH", data, at + 12)
        for number in range(named + numbered):
            left[0] -= 1
            if left[0] < 0:
                raise Bad("too many resources")
            yield get("II", data, at + 16 + 8 * number)

    found = []
    for name, place in table(base):
        if name != kind or not place & 0x80000000:
            continue
        for ident, below in table(base + (place & 0x7FFFFFFF)):
            if not below & 0x80000000:
                continue
            for _, leaf in table(base + (below & 0x7FFFFFFF)):
                if not leaf & 0x80000000:
                    address, length = get("II", data, base + leaf)
                    found.append((None if ident & 0x80000000 else ident,
                                  (offset(address), length)))
                break                       # the first language is enough
    return found


def contents(data, place, most):
    """The bytes of a resource, but never more than `most`."""
    at, length = place
    return data[at:at + min(length, most)]


def _ne(data, start, kind):
    at = start + get("H", data, start + 0x24)[0]
    shift, = get("H", data, at)
    if shift > 15:
        raise Bad("not valid")
    at, found, left = at + 2, [], MOST
    while True:
        number, count = get("HH", data, at)
        left -= 1                   # a kind without entries counts as one
        if not number or left < 0:
            return found
        at += 8
        for _ in range(count):
            left -= 1
            if left < 0:
                raise Bad("too many resources")
            place, length, _, ident = get("HHHH", data, at)
            at += 12
            if number == kind | 0x8000:
                found.append((ident & 0x7FFF if ident & 0x8000 else None,
                              (place << shift, length << shift)))


# ------------------------------------------------------------------- texts

def description(path):
    """The FileDescription in the version information of a program, or ""."""
    try:
        with opened(path) as data:
            for _, place in resources(data, VERSION)[:1]:
                return _text(contents(data, place, LARGEST_TEXT),
                             "FileDescription")
    except (Bad, OSError):
        pass
    return ""


def _text(block, wanted):
    mark = (wanted + "\0").encode("utf-16le")
    at = block.find(mark)
    if at < 0 or at % 2:
        return ""
    at += len(mark)
    at += -at % 4
    text = block[at:at + 512].decode("utf-16le", "replace")
    return text.split("\0", 1)[0]
