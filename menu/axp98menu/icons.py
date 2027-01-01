# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Icons for the menu, made from the pictures in old programs.

Reads icons in 32-bit and 16-bit programs and in ICO files, and writes PNG
files. Only points and colours are taken over, never a file as it is. An icon
of 32 x 32 points is enlarged without smoothing, so that it stays sharp.
Written from Microsoft's public descriptions of icons and bitmaps and from the
PNG specification of W3C.
"""

import base64
import contextlib
import ctypes
import json
import os
import resource
import struct
import subprocess
import sys
import zlib

from . import programs
from .programs import Bad, contents, get

SIZES = (16, 22, 24, 32, 36, 48, 64, 72, 96, 128, 192, 256)
FOLDERS = tuple("%dx%d" % (size, size) for size in SIZES)
ENLARGED = (48, 64, 96, 128, 192, 256)
LARGEST = 256
MOST = 64                       # pictures of one icon that are looked at
MOST_POINTS = 4 * LARGEST * LARGEST     # points of one icon that are read
# The longest picture that _bitmap() accepts: head, colours, points and mask.
LONGEST = 124 + 4 * 256 + LARGEST * LARGEST * 4 + LARGEST * LARGEST // 8
DRAWINGS = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), os.pardir, "icons"))
_COMMENT = b"axp98-entry\0"
# What the process gets that reads an icon which has ended axp98: seconds, and
# bytes of memory.
TIME, MEMORY = 5, 1 << 29
PR_SET_DUMPABLE = 4             # prctl() of Linux


class Picture:
    """`points` holds four bytes for each point: red, green, blue, alpha."""

    def __init__(self, width, height, points):
        self.width, self.height, self.points = width, height, points

    def enlarged(self, times):
        rows, line = [], self.width * 4
        for y in range(self.height):
            row = self.points[y * line:(y + 1) * line]
            wide = b"".join(row[x:x + 4] * times for x in range(0, line, 4))
            rows.append(wide * times)
        return Picture(self.width * times, self.height * times,
                       b"".join(rows))

    def centred(self, size):
        """The same picture in a square with an empty border."""
        left = (size - self.width) // 2
        top = (size - self.height) // 2
        line, empty = self.width * 4, bytes(size * 4)
        rows = [bytes(left * 4) + self.points[y * line:(y + 1) * line] +
                bytes((size - left - self.width) * 4)
                for y in range(self.height)]
        return Picture(size, size, empty * top + b"".join(rows) +
                       empty * (size - top - self.height))


# ------------------------------------------------------------------ reading

def _head(data):
    """(size of the head, width, height, bits for each point, colours in the
    table, bytes for each colour)"""
    size, = get("I", data, 0)
    if size == 12:
        width, height, _, bits = get("HHHH", data, 4)
        entry, count, packed = 3, 0, 0
    elif 40 <= size <= 124:
        width, height, _, bits, packed = get("iiHHI", data, 4)
        count, = get("I", data, 32)
        entry = 4
    else:
        raise Bad("not a bitmap")       # also PNG, which old programs lack
    height //= 2
    if packed or not (0 < width <= LARGEST and 0 < height <= LARGEST) or \
            bits not in (1, 4, 8, 16, 24, 32):
        raise Bad("this kind of picture is not known")
    return size, width, height, bits, count, entry


def _bitmap(data):
    """One picture of an icon: the colours, then the mask."""
    size, width, height, bits, count, entry = _head(data)
    colours = []
    if bits <= 8:
        count = min(count or 1 << bits, 1 << bits)
        table = data[size:size + count * entry]
        colours = [bytes((table[at + 2], table[at + 1], table[at]))
                   for at in range(0, len(table) - entry + 1, entry)]
        size += count * entry
    line = (width * bits + 31) // 32 * 4
    mask_line = (width + 31) // 32 * 4
    mask = size + line * height
    if len(data) < mask:
        raise Bad("the picture is cut off")
    has_mask = len(data) >= mask + mask_line * height
    rows = []
    for y in range(height):
        row = data[size + line * y:size + line * (y + 1)]
        holes = data[mask + mask_line * y:mask + mask_line * (y + 1)] \
            if has_mask else b""
        rows.append(_line(row, holes, width, bits, colours))
    picture = b"".join(reversed(rows))
    if bits == 32 and any(data[size + 3:mask:4]):
        # It has real transparency, so the mask does not count.
        picture = b"".join(
            bytes((data[at + 2], data[at + 1], data[at], data[at + 3]))
            for y in reversed(range(height))
            for at in range(size + line * y, size + line * y + width * 4, 4))
    return Picture(width, height, picture)


def _line(row, holes, width, bits, colours):
    out = bytearray()
    for x in range(width):
        if bits <= 8:
            number = row[x * bits // 8] >> (8 - bits - x * bits % 8) & \
                (1 << bits) - 1
            colour = colours[number] if number < len(colours) else b"\0\0\0"
        elif bits == 16:
            value, = get("H", row, x * 2)
            colour = bytes((value >> shift & 31) * 255 // 31
                           for shift in (10, 5, 0))
        else:
            at = x * bits // 8
            colour = bytes((row[at + 2], row[at + 1], row[at]))
        hole = holes and holes[x // 8] >> (7 - x % 8) & 1
        out += colour + (b"\0" if hole else b"\xff")
    return bytes(out)


def _best(data, places):
    """The one with most colours of each size: {size: Picture}. `places` are
    (begin, length) in `data`. Of each picture only the head is read before
    it is chosen, because reading the points takes time."""
    heads = {}
    for place in dict.fromkeys(places[:MOST]):
        try:
            _, width, height, bits, _, _ = _head(contents(data, place, 124))
        except Bad:
            continue
        heads.setdefault(max(width, height), []).append(
            (bits, width * height, place))
    found, left = {}, MOST_POINTS
    for size, same in sorted(heads.items()):
        for _, points, place in sorted(same, key=lambda one: -one[0]):
            left -= points
            if left < 0:
                return found
            try:
                picture = _bitmap(contents(data, place, LONGEST))
            except (Bad, IndexError):
                continue
            if any(picture.points[3::4]):       # there is something to see
                found[size] = picture
                break
    return found


def from_program(path, index=0):
    """Icon number `index`, or the one with the ID -`index`."""
    with programs.opened(path) as data:
        groups = programs.resources(data, programs.ICON_GROUP)
        if index < 0:
            groups = [one for one in groups if one[0] == -index]
        elif index < len(groups):
            groups = groups[index:]
        if not groups:
            return {}
        group = contents(data, groups[0][1], 6 + 14 * MOST)
        singles = dict(programs.resources(data, programs.ICON))
        wanted = [get("H", group, 6 + 14 * number + 12)[0]
                  for number in range(min(get("H", group, 4)[0], MOST))]
        return _best(data, [singles[one] for one in wanted if one in singles])


def from_ico(path):
    with programs.opened(path) as data:
        zero, kind, count = get("HHH", data, 0)
        if zero or kind != 1:
            raise Bad("not an icon")
        return _best(data, [
            get("8xII", data, 6 + 16 * number)[::-1]
            for number in range(min(count, MOST))])


def from_file(path, index=0):
    try:
        if path.lower().endswith(".ico"):
            return from_ico(path)
        return from_program(path, index)
    except (Bad, OSError, IndexError, MemoryError):
        return {}


def drawing(name):
    """One of our own, kept as text: colours, then one letter per point."""
    colours, rows = {".": bytes(4)}, []
    with open(os.path.join(DRAWINGS, name + ".txt"),
              encoding="ascii") as handle:
        for line in handle.read().splitlines():
            if line.startswith("#") or not line:
                continue
            if line[1:3] == " #":
                colours[line[0]] = bytes.fromhex(line[3:]) + b"\xff"
            else:
                rows.append(b"".join(colours[sign] for sign in line))
    return {len(rows): Picture(len(rows[0]) // 4, len(rows), b"".join(rows))}


# --------------------------------------------------------------- choosing

def beside(path):
    """An ICO file in the folder of the program: the one with its name, or
    the only one."""
    folder, name = os.path.split(path)
    try:
        files = sorted(one for one in os.listdir(folder)
                       if one.lower().endswith(".ico"))
    except OSError:
        return ""
    stem = os.path.splitext(name)[0].lower()
    good = [one for one in files if os.path.splitext(one)[0].lower() == stem]
    good = good or (files if len(files) == 1 else [])
    return os.path.join(folder, good[0]) if good else ""


def sizes(pictures):
    """The sizes that a desktop looks for, from those that are there."""
    found = {}
    for size, picture in sorted(pictures.items()):
        fits = next((one for one in SIZES if one >= size), 0)
        if fits and fits not in found or fits == size:
            found[fits] = picture if (picture.width, picture.height) == \
                (fits, fits) else picture.centred(fits)
    if not found:
        return {}
    largest = max(found)
    for size in ENLARGED:
        if size > largest and size % largest == 0:
            found[size] = found[largest].enlarged(size // largest)
    return found


def of(icon, path, own):
    """{size: Picture} for an entry. `icon` is [file, number] or None."""
    pictures = from_file(*icon) if icon else {}
    if not pictures and path:
        pictures = from_file(path)
        if not pictures:
            other = beside(path)
            pictures = from_file(other) if other else {}
    return sizes(pictures or drawing(own))


# ------------------------------------------------------------------ writing

def png(picture, ident):
    """A PNG file with our ID in it, by which we know it again."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(
            ">I", zlib.crc32(kind + data))

    line = picture.width * 4
    rows = b"".join(b"\0" + picture.points[at:at + line]
                    for at in range(0, len(picture.points), line))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(
        ">IIBBBBB", picture.width, picture.height, 8, 6, 0, 0, 0)) + \
        chunk(b"tEXt", _COMMENT + ident.encode("ascii")) + \
        chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b"")


def is_ours(data, ident):
    mark = _COMMENT + ident.encode("ascii")
    return data[33:41] == struct.pack(">I", len(mark)) + b"tEXt" and \
        data[41:41 + len(mark)] == mark


def files(icon, path, own, ident):
    """{"32x32": PNG file} for an entry. The words are those of of()."""
    return {"%dx%d" % (size, size): png(picture, ident)
            for size, picture in of(icon, path, own).items()}


# ------------------------------------------------- an icon that ended axp98

def files_apart(icon, path, own, ident):
    """files(), read by another process with limits. {} when it fails."""
    place = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-B", "-c", "import sys; "
             "sys.path.insert(0, sys.argv[1]); from axp98menu import icons; "
             "icons.answer()", place],
            input=json.dumps([icon, path, own, ident]).encode("ascii"),
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=TIME,
            check=True)
        found = {size: base64.b64decode(data, validate=True)
                 for size, data in json.loads(done.stdout).items()}
    except (OSError, ValueError, AttributeError, TypeError,
            subprocess.SubprocessError):
        return {}
    return found if all(size in FOLDERS and is_ours(data, ident)
                        for size, data in found.items()) else {}


def no_crash_record():
    """The system keeps no record when this process crashes. Where it hands
    records to another program, a limit of one byte does what zero does not.
    When the limit is zero already it cannot be raised, and the kernel is told
    that this process has nothing to keep."""
    try:
        resource.setrlimit(resource.RLIMIT_CORE, (1, 1))
    except (ValueError, OSError):
        with contextlib.suppress(AttributeError, OSError):
            ctypes.CDLL(None).prctl(PR_SET_DUMPABLE, 0, 0, 0, 0)


def answer():
    """The other process."""
    no_crash_record()
    for kind, limit in ((resource.RLIMIT_CPU, TIME),
                        (resource.RLIMIT_AS, MEMORY)):
        with contextlib.suppress(ValueError, OSError):
            resource.setrlimit(kind, (limit, limit))
    found = files(*json.load(sys.stdin))
    json.dump({size: base64.b64encode(data).decode("ascii")
               for size, data in found.items()}, sys.stdout)
