# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Reads Windows shortcuts (.lnk) and finds the files that they mean.

Written from [MS-SHLLINK], the public description of the format by Microsoft.
A shortcut names its target twice. The list of items comes first here: Wine
writes the plain path in the code page of the Windows folder, so a Japanese
name is lost there, but the list has every name in Unicode.
"""

import os
import re
import struct
from dataclasses import dataclass

LARGEST = 65536
_CLASS = bytes.fromhex("0114020000000000c000000000000046")
_COMPUTER = bytes.fromhex("e04fd020ea3a6910a2d808002b30309d")
_LINKS = 40                             # folders in a path
# The places that a setup can name by a variable.
_VARIABLES = {
    "systemroot": "C:\\windows", "windir": "C:\\windows",
    "systemdrive": "C:", "programfiles": "C:\\Program Files",
    "commonprogramfiles": "C:\\Program Files\\Common Files"}


class Bad(Exception):
    """The file is no shortcut, or a damaged one."""


@dataclass
class Link:
    items: tuple = ()               # drive and names, or ()
    path: str = ""                  # the plain path
    arguments: str = ""
    folder: str = ""
    icon: str = ""
    icon_index: int = 0

    def targets(self):
        """The places to look at, the best one first: (drive, names)."""
        if self.items:
            yield self.items[0], self.items[1:]
        found = split(self.path)
        if found:
            yield found


def split(path):
    """`C:\\A\\B` -> ("c", ("A", "B")), or None"""
    path = re.sub(r"%(\w+)%", lambda found: _VARIABLES.get(
        found.group(1).lower(), found.group(0)), path)
    if not re.match(r"[A-Za-z]:[\\/]", path):
        return None
    return path[0].lower(), tuple(
        part for part in re.split(r"[\\/]", path[3:]) if part)


def read(data, page="cp1252"):
    """`page` is the code page of texts that are not Unicode."""
    try:
        return _read(data, page)
    except (struct.error, ValueError, IndexError) as error:
        raise Bad(str(error)) from None


def _read(data, page):
    if not 76 <= len(data) <= LARGEST or data[4:20] != _CLASS or \
            struct.unpack_from("<I", data)[0] != 76:
        raise Bad("no shortcut")
    flags, = struct.unpack_from("<I", data, 20)
    found, at = Link(), 76
    found.icon_index, = struct.unpack_from("<i", data, 56)
    if flags & 1:
        size, = struct.unpack_from("<H", data, at)
        found.items = _items(data[at + 2:at + 2 + size], page)
        at += 2 + size
    if flags & 2:
        size, = struct.unpack_from("<I", data, at)
        found.path = _plain_path(data[at:at + size], size, page)
        at += size
    for bit, name in ((4, ""), (8, ""), (16, "folder"), (32, "arguments"),
                      (64, "icon")):
        if not flags & bit:
            continue
        size, = struct.unpack_from("<H", data, at)
        size *= 2 if flags & 128 else 1
        raw = data[at + 2:at + 2 + size]
        if len(raw) != size:
            raise Bad("a text is cut off")
        if name:
            setattr(found, name, raw.decode(
                "utf-16le" if flags & 128 else page,
                "replace").split("\0", 1)[0])
        at += 2 + size
    if not found.path and not found.items:
        found.path = _by_variable(data, at)
    return found


def _items(data, page):
    """(drive, name, name, ...) when the list begins at the computer."""
    at, out = 0, []
    while at + 2 <= len(data) and len(out) < _LINKS + 2:
        size, = struct.unpack_from("<H", data, at)
        if size < 3:
            break
        item = data[at:at + size]
        if len(item) != size:
            raise Bad("the list is cut off")
        out.append(item)
        at += size
    if len(out) < 3 or out[0][4:20] != _COMPUTER or \
            out[1][2] & 0x70 != 0x20 or not out[1][3:4].isalpha():
        return ()
    names = [_item_name(item, page) for item in out[2:]]
    return (chr(out[1][3]).lower(), *names) if all(names) else ()


def _item_name(item, page):
    if item[2] & 0x70 != 0x30:
        return ""
    end = len(item) - 2
    more, = struct.unpack_from("<H", item, end)
    # Windows puts a mark there, Wine leaves it empty.
    if 14 <= more <= end - 22 and item[more + 4:more + 8] in (
            b"\x04\0\xef\xbe", bytes(4)):
        name = item[more + 20:end].decode("utf-16le", "replace")
        name = name.split("\0", 1)[0]
        if name:
            return name
    if item[2] & 4:
        return item[14:].decode("utf-16le", "replace").split("\0", 1)[0]
    return item[14:].split(b"\0", 1)[0].decode(page, "replace")


def _plain_path(block, size, page):
    if size < 28 or len(block) != size:
        raise Bad("the path is cut off")
    head, flags, _, base, _, tail = struct.unpack_from("<6I", block, 4)
    if not flags & 1:
        return ""                       # on a server

    def text(at, first):
        if not first <= at < size:
            raise Bad("offset")
        return block[at:block.index(0, at)].decode(page, "replace")

    def wide(at):
        if not 36 <= at < size:
            raise Bad("offset")
        return block[at:].decode("utf-16le", "replace").split("\0", 1)[0]

    if head >= 36:
        base, tail = struct.unpack_from("<2I", block, 28)
        return wide(base) + wide(tail)
    return text(base, 28) + text(tail, 28)


def _by_variable(data, at):
    """A target such as `%ProgramFiles%\\Quest\\QUEST.EXE`."""
    while at + 8 <= len(data):
        size, kind = struct.unpack_from("<II", data, at)
        if size < 8:
            break
        if kind == 0xA0000001 and size == 0x314:
            return data[at + 268:at + 788].decode(
                "utf-16le", "replace").split("\0", 1)[0]
        at += size
    return ""


# ----------------------------------------------------------- finding files

_SIGNS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ012345"
_NOT_SHORT = set("*?<>|\"+=,;[] \x7f") | {chr(code) for code in range(32)}


def short(name):
    """The short name that Wine makes for a long one, such as PROG~FBU.

    This follows hash_short_file_name() in dlls/ntdll/unix/file.c of Wine,
    written again in Python. Copyright 1993 Erik Bos, 2003 Eric Pouech,
    1996, 2004 Alexandre Julliard; LGPL-2.1-or-later."""
    data = name.encode("utf-16le", "surrogatepass")
    units = [ord(low) if len(low := chr(unit).lower()) == 1 else unit
             for unit in struct.unpack("<%dH" % (len(data) // 2), data)]
    total = 0xBEEF
    for number, unit in enumerate(units):
        follows = units[number + 1] << 8 if number + 1 < len(units) else 0
        total = ((total << 3) ^ (total >> 5) ^ unit ^ follows) & 0xFFFF
    begin = len(name) - len(name.lstrip("."))
    dot = name.rfind(".", begin + 1, len(name) - 1)

    def plain(text):
        return "".join("_" if sign in _NOT_SHORT else sign for sign in text)

    stem = (name if dot < 0 else name[:dot]).replace(".", "")[:4]
    out = plain(stem).ljust(5, "~") + "".join(
        _SIGNS[total >> shift & 31] for shift in (10, 5, 0))
    if dot >= 0:
        out += "." + plain(name[dot + 1:dot + 4])
    return out.upper()


def find(folder, names):
    """The real file below a folder, without regard to case, or "". No link
    is followed, so nothing outside the folder is found."""
    here = folder
    if len(names) > _LINKS:
        return ""
    for name in names:
        if name in (".", "..") or "/" in name or "\0" in name:
            return ""
        try:
            there = os.listdir(here)
        except OSError:
            return ""
        lower = name.lower()
        fits = [one for one in there if one == name] or \
            [one for one in there if one.lower() == lower] or \
            ([one for one in there if short(one) == name.upper()]
             if "~" in name else [])
        if len(fits) != 1:
            return ""
        here = os.path.join(here, fits[0])
        if os.path.islink(here):
            return ""
    return here
