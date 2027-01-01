# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""What kind of file is this? Reads the header of a program or library.

Written from Microsoft's Portable Executable and Common Object File Format
Specification. Nothing in the file is trusted: every offset and length is
checked, and a file that breaks a rule is reported as damaged. The file is not
mapped into memory. When another program cuts it off while it is read, a part
is missing here, but axp98 does not end.
"""

import errno
import hashlib
import os
import stat
import struct
from dataclasses import dataclass, field

I386, ALPHA, ALPHA64, AMD64 = 0x14C, 0x184, 0x284, 0x8664
MACHINES = {
    I386: "32-bit Intel processors", ALPHA: "Alpha processors",
    ALPHA64: "64-bit Windows on Alpha", AMD64: "64-bit PC processors",
    0x160: "MIPS processors", 0x162: "MIPS processors",
    0x166: "MIPS processors", 0x168: "MIPS processors",
    0x169: "MIPS processors", 0x1A2: "SuperH processors",
    0x1C0: "ARM processors", 0x1C2: "ARM processors",
    0x1C4: "ARM processors", 0x1F0: "PowerPC processors",
    0x200: "Itanium processors", 0xAA64: "64-bit ARM processors"}

# Kinds of files
PROGRAM = "program"         # a 32-bit Alpha program that can be started
LIBRARY = "library"         # a 32-bit Alpha DLL
SYSTEM = "system"           # driver, native or POSIX program for Alpha
WIDE = "alpha64"            # anything for 64-bit Windows on Alpha
DAMAGED = "damaged"         # an Alpha file that is not complete
OTHER = "other"             # not for Alpha: somebody else's business

NATIVE, WINDOWS, CONSOLE, OS2, POSIX = 1, 2, 3, 5, 7
DLL = 0x2000
MAX_IMPORTS = 2000


class Damaged(Exception):
    """The file breaks a rule of its format."""


@dataclass
class File:
    path: str
    kind: str
    what: str                       # in words, for people
    machine: int = 0
    subsystem: int = 0
    is_dll: bool = False
    linker: str = ""
    size: int = 0
    imports: list = field(default_factory=list)

    @property
    def name(self):
        return os.path.basename(self.path)

    @property
    def console(self):
        return self.subsystem == CONSOLE

    @property
    def screen_saver(self):
        return self.kind == PROGRAM and self.path.lower().endswith(".scr")


def read(path):
    """Look at a file. Raises OSError when it cannot be read."""
    # Opening a pipe would wait until somebody writes into it.
    if not stat.S_ISREG(os.stat(path).st_mode):
        raise OSError(errno.EINVAL, "It is not an ordinary file.", path)
    with open(path, "rb") as handle:
        size = os.fstat(handle.fileno()).st_size
        if not size:
            return File(path, DAMAGED, "an empty file")
        try:
            return _look(path, Contents(handle.fileno()), size)
        except Damaged as problem:      # it was whole a moment ago
            return File(path, DAMAGED, "a program that is not complete: %s" %
                        problem, size=size)


class Contents:
    """The bytes of a file. Only the parts that are asked for are read."""

    def __init__(self, number):
        self.number = number

    def __getitem__(self, part):
        return os.pread(self.number, max(0, part.stop - part.start),
                        part.start)


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _get(form, data, offset):
    try:
        return struct.unpack("<" + form, data[offset:offset + struct.calcsize(
            "<" + form)])
    except struct.error:
        raise Damaged("the file ends too early") from None


def _look(path, data, size):
    if data[0:2] != b"MZ":
        return File(path, OTHER, "not a Windows program", size=size)
    if size < 0x40:
        return File(path, OTHER, "a DOS program", size=size)
    start = _get("I", data, 0x3C)[0]
    mark = data[start:start + 4]
    if mark[:2] in (b"NE", b"LE", b"LX"):
        return File(path, OTHER, "a 16-bit Windows, OS/2 or DOS program",
                    size=size)
    if mark != b"PE\0\0" or start + 6 > size:
        return File(path, OTHER, "a DOS program", size=size)
    machine = _get("H", data, start + 4)[0]
    if machine not in (ALPHA, ALPHA64):
        return File(path, OTHER, "a Windows program for %s" % MACHINES.get(
            machine, "another processor"), machine, size=size)
    if machine == ALPHA64:
        return File(path, WIDE, "a program for 64-bit Windows on Alpha",
                    machine, size=size)
    try:
        return _alpha(path, data, start, size)
    except Damaged as problem:
        return File(path, DAMAGED, "a damaged Alpha program: %s" % problem,
                    machine, size=size)


def _alpha(path, data, start, size):
    count, optional_size, flags = _get("H12xHH", data, start + 6)
    head = start + 24
    magic, major, minor = _get("HBB", data, head)
    if magic == 0x20B:
        return File(path, WIDE, "a program for 64-bit Windows on Alpha",
                    ALPHA, size=size)
    if magic != 0x10B or optional_size < 96:
        raise Damaged("its header is not valid")
    if not 0 < count <= 96:
        raise Damaged("it has no contents")
    subsystem, = _get("H", data, head + 68)
    directories, = _get("I", data, head + 92)
    sections = []
    for number in range(count):
        entry = _get("8sIIII", data, head + optional_size + 40 * number)
        sections.append(entry[1:])
        length, position = entry[3], entry[4]
        if length and position and position + length > size:
            raise Damaged("%d of its bytes are missing" %
                          (position + length - size))
    found = File(path, PROGRAM, "", ALPHA, subsystem, bool(flags & DLL),
                 "%d.%02d" % (major, minor), size)
    if directories > 1 and optional_size >= 112:
        address, = _get("I", data, head + 96 + 8)
        found.imports = _imports(data, sections, address)
    if found.is_dll:
        found.kind, found.what = LIBRARY, "a library for Alpha"
    elif subsystem == NATIVE:
        found.kind, found.what = SYSTEM, "a driver or native NT program"
    elif subsystem == POSIX:
        found.kind, found.what = SYSTEM, "a program for the POSIX part of NT"
    elif subsystem == CONSOLE:
        found.what = "a text program for Windows NT on Alpha"
    elif subsystem == WINDOWS:
        found.what = "a Windows NT program for Alpha"
    else:
        found.kind, found.what = SYSTEM, "a program for another NT subsystem"
    return found


def _offset(sections, address):
    for virtual, start, length, position in sections:
        if start <= address < start + max(virtual, length):
            if address - start >= length:
                break               # memory that the file does not hold
            return address - start + position
    raise Damaged("its list of libraries is not valid")


def _imports(data, sections, address):
    names = []
    if not address:
        return names
    position = _offset(sections, address)
    while len(names) < MAX_IMPORTS:
        name, thunk = _get("II", data, position + 12)
        if not name or not thunk:
            return names
        start = _offset(sections, name)
        text, end, _ = data[start:start + 260].partition(b"\0")
        if not text or not end:
            raise Damaged("its list of libraries is not valid")
        text = text.decode("latin-1").lower()
        if "." not in text:
            text += ".dll"
        if text not in names:
            names.append(text)
        position += 20
    raise Damaged("its list of libraries is not valid")
