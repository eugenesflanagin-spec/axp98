# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Read-only access to PC-98 disk images.

Formats are recognised by what is in the file. The name is used only for the
two kinds that carry no usable signature: raw sector images (HDM) and DCP.
Nothing in this module writes to a file.

The layout of the D88, NFD, VFDD, DCP and Anex86 formats was learned from the
source of Neko Project II kai (MIT licence, Copyright (c) 2017 AZO). See
CREDITS.md.
"""

import os
import stat
import struct
from dataclasses import dataclass, field


class ImageError(Exception):
    """The file is not a disk image that this module understands."""


def u16(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


# Raw images: total size -> (sector size, sectors per track, heads, cylinders)
RAW_SIZES = {
    1261568: (1024, 8, 2, 77),
    1228800: (512, 15, 2, 80),
    1474560: (512, 18, 2, 80),
    737280: (512, 9, 2, 80),
    655360: (512, 8, 2, 80),
}
RAW_NAMES = {".hdm", ".xdf", ".tfd", ".dup", ".2hd", ".bin", ".img",
             ".ima", ".flp", ".fdi", ".fdd", ".dsk"}
FIM_NAMES = {".fim", ".dip"}               # raw sectors after 256 bytes
FIM_HEADER = 256
DCP_NAMES = {".dcp", ".dcu"}
# DCP media byte -> (sector size, sectors per track)
DCP_MEDIA = {0x01: (1024, 8), 0x02: (512, 15), 0x03: (512, 18),
             0x04: (512, 8), 0x05: (512, 9), 0x08: (1024, 9),
             0x11: (256, 26), 0x19: (256, 16), 0x21: (256, 26)}
DCP_BASIC = 0x11            # its first track has sectors of half the size
BASIC_TRACK = 26 * 256
BASIC_SIZE = 154 * BASIC_TRACK - BASIC_TRACK // 2     # 2HD disk of N88-BASIC

FLOPPY_FORMATS = {"D88", "FDI", "HDM", "NFD", "VFDD", "DCP", "FIM", "HDB"}
HARD_DISK_FORMATS = {"HDI", "NHD", "THD"}
# Formats that exist but that nothing here can read.
OTHER_FORMATS = {
    ".fix": "a FIX packed floppy", ".vfl": "a VFL packed floppy",
    ".slf": "an SLF packed floppy", ".iso": "a CD image",
    ".cue": "a CD image", ".ccd": "a CD image", ".mds": "a CD image",
    ".chd": "a CHD image", ".hdd": "a Virtual98 SCSI hard disk",
    ".hdn": "a SCSI hard disk", ".fcd": "a packed CD image",
    ".2hd": "a 2HD index file", ".zip": "an archive; unpack it first",
    ".lzh": "an archive; unpack it first",
    ".rar": "an archive; unpack it first",
    ".7z": "an archive; unpack it first"}
# The file ending that emulators expect for each format.
ENDINGS = {"D88": ".d88", "FDI": ".fdi", "HDM": ".hdm", "NFD": ".nfd",
           "VFDD": ".fdd", "DCP": ".dcp", "FIM": ".fim",
           "HDB": ".hdb", "HDI": ".hdi", "NHD": ".nhd", "THD": ".thd"}
BY_ENDING = {ending: name for name, ending in ENDINGS.items()}
MAX_FLOPPY_FILE = 64 * 1024 * 1024
# Limits that no real disk reaches. A damaged image can claim anything, for
# example folders that contain each other or a million sectors on a track.
MAX_DISKS = 64              # disks in one D88 file
MAX_SECTORS = 64            # sectors on a track
MAX_TRACK = 32 * 1024       # bytes on a track
MAX_ENTRIES = 5000          # files listed from one file system
MAX_FOLDER = 1 << 17        # bytes of one folder


@dataclass
class Disk:
    """One floppy disk, as sectors in reading order."""
    label: str = ""
    sector_size: int = 0
    data: bytes = b""          # all tracks, each padded to the usual length
    boot: bytes = b""          # first sector (or first 1024 bytes of track 0)
    offset: int = 0            # where this disk starts in the file
    length: int = 0            # how many bytes of the file belong to it
    first_sector: int = 0      # sector size of the first track
    track_sectors: int = 0     # sectors on an ordinary track

    def read(self, offset, count):
        return self.data[offset:offset + count]


@dataclass
class HardDisk:
    path: str
    header: int
    sector_size: int
    sectors: int
    heads: int
    cylinders: int
    boot: bytes = b""

    def read(self, offset, count):
        with open(self.path, "rb") as handle:
            handle.seek(self.header + offset)
            return handle.read(count)


@dataclass
class Image:
    path: str
    format: str                       # one of the names above
    certain: bool                     # False when only size and name matched
    disks: list = field(default_factory=list)
    hard_disk: HardDisk = None

    @property
    def is_floppy(self):
        return self.format in FLOPPY_FORMATS


# ------------------------------------------------------------------ floppies

def _from_tracks(tracks, **extra):
    """Build a Disk from {track number: [(sector number, bytes), ...]}."""
    for number, sectors in tracks.items():
        kept, room = [], MAX_TRACK
        for sector, body in sectors[:MAX_SECTORS]:
            room -= len(body)
            if room < 0:
                break
            kept.append((sector, body))
        tracks[number] = kept
    lengths = [sum(len(d) for _, d in v) for v in tracks.values() if v]
    if not lengths:
        return Disk(**extra)
    usual = max(set(lengths), key=lengths.count)
    sizes = [len(d) for v in tracks.values() for _, d in v]
    counts = [len(v) for v in tracks.values() if v]
    out = bytearray()
    for number in range(max(tracks) + 1):
        sectors = sorted(tracks.get(number, []), key=lambda item: item[0])
        out += b"".join(d for _, d in sectors)[:usual].ljust(usual, b"\0")
    track0 = sorted(tracks.get(0, []), key=lambda item: item[0])
    first = b"".join(d for _, d in track0)
    return Disk(sector_size=max(set(sizes), key=sizes.count), data=bytes(out),
                boot=first[:1024],
                track_sectors=max(set(counts), key=counts.count),
                first_sector=len(track0[0][1]) if track0 else 0, **extra)


def _d88_disk_ok(data, pos, total):
    if pos + 0x2A0 > total:
        return False
    size = u32(data, pos + 0x1C)
    if data[pos + 0x1A] not in (0, 0x10) or \
            data[pos + 0x1B] not in (0, 0x10, 0x20, 0x30, 0x40):
        return False
    if size < 0x2A0 or pos + size > total:
        return False
    pointers = [u32(data, pos + 0x20 + 4 * i) for i in range(160)]
    used = [p for p in pointers if p]
    if not used:
        return size in (0x2A0, 0x2B0)      # an unformatted disk
    return min(used) in (0x2A0, 0x2B0) and max(used) < size


def _read_d88(data):
    disks, pos = [], 0
    while len(disks) < MAX_DISKS and _d88_disk_ok(data, pos, len(data)):
        size = u32(data, pos + 0x1C)
        pointers = [u32(data, pos + 0x20 + 4 * i) for i in range(164)]
        first = min([p for p in pointers[:160] if p], default=0x2B0)
        tracks = {}
        for number, start in enumerate(pointers[:(first - 0x20) // 4]):
            if not start or start + 16 > size:
                continue
            at, found, seen = pos + start, [], set()
            for _ in range(min(u16(data, at + 4), MAX_SECTORS)):
                if at + 16 > pos + size:
                    break
                sector, count = data[at + 2], u16(data, at + 14)
                if sector not in seen:
                    found.append((sector, data[at + 16:at + 16 + count]))
                    seen.add(sector)
                at += 16 + count
            tracks[number] = found
        label = data[pos:pos + 17].split(b"\0")[0].decode("cp932", "replace")
        disks.append(_from_tracks(tracks, label=label, offset=pos,
                                  length=size))
        pos += size
    return disks


def _anex86_geometry(data, total):
    """The header shared by FDI and HDI, or None."""
    if len(data) < 32 or u32(data, 0):
        return None
    _, kind, header, size, sector, sectors, heads, cylinders = \
        struct.unpack_from("<8I", data, 0)
    if sector not in (128, 256, 512, 1024, 2048) or not 0 < sectors <= 255:
        return None
    if not 0 < heads <= 255 or not 0 < cylinders <= 65535:
        return None
    if not 32 <= header <= 65536 or header >= total:
        return None
    if size != sector * sectors * heads * cylinders:
        return None
    return kind, header, sector, sectors, heads, cylinders


def _read_nfd(data):
    """T98-Next floppies, revisions 0 and 1."""
    header = u32(data, 0x110)
    tracks, at = {}, header
    if data[:14] == b"T98FDDIMAGE.R0":
        for number in range(163):
            for index in range(26):
                entry = data[0x120 + (number * 26 + index) * 16:][:16]
                if len(entry) < 16 or entry[0] == 0xFF:
                    continue
                count = 128 << (entry[3] & 7)
                tracks.setdefault(number, []).append(
                    (entry[2], data[at:at + count]))
                at += count
    else:
        for number in range(164):
            where = u32(data, 0x120 + 4 * number)
            if not where or where + 16 > len(data):
                continue
            sectors, extra = u16(data, where), u16(data, where + 2)
            if sectors > 256 or extra > 256:
                raise ImageError("damaged NFD track table")
            for index in range(sectors):
                entry = data[where + 16 + 16 * index:][:16]
                if len(entry) < 16:
                    break
                count = 128 << (entry[3] & 7)
                tracks.setdefault(number, []).append(
                    (entry[2], data[at:at + count]))
                at += count * (1 + entry[10])     # repeated reads follow
            for index in range(extra):
                entry = data[where + 16 + 16 * (sectors + index):][:16]
                if len(entry) == 16:
                    at += u32(entry, 10) * (1 + entry[9])
    return _from_tracks(tracks, length=len(data))


def _read_vfdd(data):
    """Virtual98 floppies: 'VFD1.' and a table of 160 x 26 sectors."""
    tracks = {}
    for number in range(160):
        for index in range(26):
            entry = data[0xDC + (number * 26 + index) * 12:][:12]
            if len(entry) < 12 or entry[0] == 0xFF:
                continue
            _, _, sector, size, fill = struct.unpack_from("<5B", entry)
            where, count = u32(entry, 8), 128 << (size & 7)
            if where == 0xFFFFFFFF:
                body = bytes([fill]) * count
            else:
                body = data[where:where + count]
            tracks.setdefault(number, []).append((sector, body))
    return _from_tracks(tracks, length=len(data))


def _read_dcp(data):
    if len(data) < 162 or data[0] not in DCP_MEDIA:
        return None
    if any(flag not in (0, 1) for flag in data[1:162]):
        return None
    size, sectors = DCP_MEDIA[data[0]]
    length, at = size * sectors, 162
    present = [n for n in range(160) if data[1 + n]]
    if data[161] and len(data) - at >= 153 * length:   # every track is stored
        present = list(range(160))
    tracks = {}
    for number in present:
        half = 2 if number == 0 and data[0] == DCP_BASIC else 1
        step = size // half
        chunk = data[at:at + step * sectors]
        if len(chunk) < step * sectors:
            break
        at += len(chunk)
        tracks[number] = [(i + 1, chunk[i * step:(i + 1) * step])
                          for i in range(sectors)]
    if not tracks:
        return None
    return _from_tracks(tracks, length=len(data))


def _read_basic(data):
    """Plain sectors of a 2HD N88-BASIC disk: a short first track, then 26
    sectors of 256 bytes."""
    half = BASIC_TRACK // 2
    tracks = {0: [(i + 1, data[i * 128:(i + 1) * 128]) for i in range(26)]}
    for number in range(1, 154):
        at = half + (number - 1) * BASIC_TRACK
        tracks[number] = [(i + 1, data[at + i * 256:at + (i + 1) * 256])
                          for i in range(26)]
    return _from_tracks(tracks, length=len(data))


def _raw_disk(data, sector):
    return Disk(first_sector=sector,
                track_sectors=RAW_SIZES.get(len(data), (0, 0))[1],
                sector_size=sector, data=data, boot=data[:1024],
                length=len(data))


# ------------------------------------------------------------------- opening

def open_image(path):
    """Recognise and open an image. Raises ImageError when it is not one."""
    path = os.fspath(path)
    try:
        info = os.stat(path)
        if not stat.S_ISREG(info.st_mode):   # a pipe or a device never ends
            raise ImageError("this is not a normal file")
        total = info.st_size
        with open(path, "rb") as handle:
            head = handle.read(4096)
    except OSError as error:
        raise ImageError(str(error)) from error
    ending = os.path.splitext(path)[1].lower()

    if head[:12] == b"T98HDDIMAGE." and len(head) >= 0x120:
        disk = HardDisk(path, u32(head, 0x110), u16(head, 0x11C),
                        u16(head, 0x11A), u16(head, 0x118), u32(head, 0x114))
        if disk.sector_size not in (256, 512, 1024, 2048) or \
                not disk.sectors or not disk.heads or disk.header >= total:
            raise ImageError("damaged NHD header")
        disk.boot = disk.read(0, 1024)
        return Image(path, "NHD", True, hard_disk=disk)

    if ending == ".thd" and total > 256:       # no signature: check the size
        cylinders = u16(head, 0)
        if cylinders and total == 256 + cylinders * 8 * 33 * 256:
            disk = HardDisk(path, 256, 256, 33, 8, cylinders)
            disk.boot = disk.read(0, 1024)
            return Image(path, "THD", False, hard_disk=disk)

    shape = _anex86_geometry(head, total)
    if shape:
        _, header, sector, sectors, heads, cylinders = shape
        body = sector * sectors * heads * cylinders
        if heads <= 2 and cylinders <= 86 and body <= 3 * 1024 * 1024:
            with open(path, "rb") as handle:
                handle.seek(header)
                data = handle.read(body)
            disk = _raw_disk(data, sector)
            disk.length = total
            return Image(path, "FDI", True, [disk])
        disk = HardDisk(path, header, sector, sectors, heads, cylinders)
        disk.boot = disk.read(0, 1024)
        return Image(path, "HDI", True, hard_disk=disk)

    if ending in OTHER_FORMATS and total > MAX_FLOPPY_FILE:
        raise ImageError("this is %s, which pc98run cannot read"
                         % OTHER_FORMATS[ending])
    if total > MAX_FLOPPY_FILE:
        raise ImageError("not a PC-98 disk image")
    with open(path, "rb") as handle:
        data = handle.read()
    try:
        if data[:12] == b"T98FDDIMAGE.":
            return Image(path, "NFD", True, [_read_nfd(data)])
        if data[:5] == b"VFD1.":
            return Image(path, "VFDD", True, [_read_vfdd(data)])
        disks = _read_d88(data)
        if disks:
            return Image(path, "D88", True, disks)
        if ending in DCP_NAMES:
            disk = _read_dcp(data)
            if disk:
                return Image(path, "DCP", False, [disk])
        if ending in FIM_NAMES:
            body = data[FIM_HEADER:]
            if len(body) in RAW_SIZES:
                disk = _raw_disk(body, RAW_SIZES[len(body)][0])
            elif len(body) == BASIC_SIZE:
                disk = _read_basic(body)
            elif len(body) == 154 * BASIC_TRACK:
                disk = _raw_disk(body, 256)
            else:
                raise ImageError("an unusual FIM or DIP image")
            disk.offset, disk.length = FIM_HEADER, len(body)
            return Image(path, "FIM", False, [disk])
        if total == BASIC_SIZE:
            return Image(path, "HDB", False, [_read_basic(data)])
    except (struct.error, IndexError) as error:
        raise ImageError("damaged disk image: %s" % error) from error
    if total in RAW_SIZES:
        disk = _raw_disk(data, RAW_SIZES[total][0])
        certain = find_fat(disk) is not None
        if certain or ending in RAW_NAMES:
            return Image(path, "HDM", certain, [disk])
    if ending in OTHER_FORMATS:
        raise ImageError("this is %s, which pc98run cannot read"
                         % OTHER_FORMATS[ending])
    raise ImageError("not a PC-98 disk image")


# ----------------------------------------------------------------- FAT files

class Fat:
    """Just enough of FAT12 and FAT16 to list directories and read files."""

    def __init__(self, disk, base, sector, cluster, reserved, copies, entries,
                 total, table):
        self.disk, self.base, self.sector = disk, base, sector
        self.cluster = cluster
        self.root = reserved + copies * table
        self.root_size = entries * 32
        self.first = self.root + (self.root_size + sector - 1) // sector
        clusters = (total - self.first) // cluster
        self.wide = clusters > 4085
        self.table = disk.read(base + reserved * sector, table * sector)

    def _next(self, number):
        if self.wide:
            at = number * 2
            return u16(self.table, at) if at + 2 <= len(self.table) else 0xFFFF
        at = number * 3 // 2
        if at + 2 > len(self.table):
            return 0xFFFF
        value = u16(self.table, at)
        value = value >> 4 if number & 1 else value & 0xFFF
        return value | 0xF000 if value >= 0xFF7 else value

    def _chain(self, number, limit):
        out, seen, size = bytearray(), set(), self.cluster * self.sector
        while 2 <= number < 0xFFF0 and number not in seen and len(out) < limit:
            seen.add(number)
            out += self.disk.read(self.base + self.sector * (
                self.first + (number - 2) * self.cluster), size)
            number = self._next(number)
        return bytes(out)

    def _entries(self, data):
        for at in range(0, len(data) - 31, 32):
            entry = data[at:at + 32]
            if entry[0] == 0:
                return
            if entry[0] == 0xE5 or entry[11] & 0x08 or entry[0] == 0x2E:
                continue
            name = entry[:8].decode("cp932", "replace").rstrip()
            kind = entry[8:11].decode("cp932", "replace").rstrip()
            yield (name + "." + kind if kind else name, bool(entry[11] & 0x10),
                   u16(entry, 26), u32(entry, 28))

    def walk(self, depth=2):
        """Yield (path with /, start cluster, size) for every file."""
        seen, left_over = set(), MAX_ENTRIES
        root = self.disk.read(self.base + self.root * self.sector,
                              self.root_size)
        todo = [("", root, depth)]
        while todo:
            prefix, data, left = todo.pop(0)
            for name, is_dir, start, size in self._entries(data):
                left_over -= 1
                if left_over < 0:
                    return
                if is_dir:
                    if left and start not in seen:
                        seen.add(start)
                        todo.append((prefix + name + "/",
                                     self._chain(start, MAX_FOLDER), left - 1))
                else:
                    yield prefix + name, start, size

    def names(self, depth=0):
        return [path for path, _, _ in self.walk(depth)]

    def read_file(self, wanted, limit=1 << 20):
        for path, start, size in self.walk():
            if path.upper() == wanted.upper():
                return self._chain(start, min(size, limit))[:min(size, limit)]
        return None


def find_fat(disk, base=0):
    """Return a Fat for the file system at `base`, or None."""
    block = disk.read(base, 1024)
    if len(block) < 64:
        return None
    sector, cluster, reserved, copies, entries, total, media, table = \
        struct.unpack_from("<HBHBHHBH", block, 11)
    if not total:
        total = u32(block, 32)
    good = (sector in (128, 256, 512, 1024, 2048)
            and cluster in (1, 2, 4, 8, 16, 32, 64, 128)
            and 1 <= reserved <= 64 and copies in (1, 2)
            and 16 <= entries <= 4096 and media >= 0xF0
            and 1 <= table <= 256 and total > 16)
    if not good:
        # Early DOS floppies carry no parameter table, only the FAT itself.
        if getattr(disk, "sector_size", 0) == 1024 and not base and \
                disk.read(1024, 3) == b"\xfe\xff\xff":
            sector, cluster, reserved, copies = 1024, 1, 1, 2
            entries, total, table = 192, 1232, 2
        else:
            return None
    try:
        return Fat(disk, base, sector, cluster, reserved, copies, entries,
                   total, table)
    except (struct.error, ZeroDivisionError):
        return None


def partitions(disk):
    """Yield (name, can start, byte offset) from a NEC partition table."""
    size = disk.sector_size
    table = disk.read(size, max(size, 512))
    for at in range(0, len(table) - 31, 32):
        entry = table[at:at + 32]
        if not entry[0] & 0x7F and not entry[1] & 0x7F:
            continue
        place = ((u16(entry, 10) * disk.heads + entry[9]) * disk.sectors
                 + entry[8]) * size
        name = entry[16:32].decode("cp932", "replace").strip("\0 ")
        yield name, bool(entry[0] & 0x80), place
