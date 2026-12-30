# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Read files out of PC-98 disk images. Nothing here writes.

Floppies: sector images (HDM and others), FDI, D88, NFD (r0 and r1), DCP,
FDD of the kind VFD1. Hard disks: HDI, NHD, THD. File systems: FAT12, FAT16.

A floppy becomes one flat run of sectors in the order of their numbers. That
is right for reading files and wrong for copy protection, so these functions
must not be used to convert an image. Damaged images give fewer files or none,
never an endless loop.
"""

import collections
import struct

FLOPPY_NAMES = {"fdi", "d88", "88d", "d98", "98d", "hdm", "nfd", "dcp", "dcu",
                "fim", "dip", "xdf", "dup", "2hd", "tfd", "hdb", "fdd"}
HARD_DISK_NAMES = {"hdi", "nhd", "thd"}
IMAGE_NAMES = FLOPPY_NAMES | HARD_DISK_NAMES
LARGEST_FLOPPY = 8 << 20

# Size of a plain sector image -> bytes in a sector.
PLAIN = {1261568: 1024, 1228800: 512, 1474560: 512, 737280: 512, 655360: 512,
         327680: 512, 368640: 512, 1025024: 256}
# DCP media byte -> sectors on a track, bytes in a sector.
DCP = {1: (8, 1024), 2: (15, 512), 3: (18, 512), 4: (8, 512), 8: (9, 512),
       9: (26, 256), 0x11: (26, 256), 0x19: (16, 256), 0x21: (26, 256)}
# File systems of disks without a parameter block in the boot sector:
# bytes, sectors in a cluster, reserved, FATs, names, sectors, FAT size.
COMMON = ((1024, 1, 1, 2, 192, 1232, 2), (512, 2, 1, 2, 112, 1280, 2),
          (512, 2, 1, 2, 112, 1440, 3), (512, 1, 1, 2, 224, 2400, 7),
          (512, 1, 1, 2, 224, 2880, 9), (512, 2, 1, 2, 112, 1280, 1))


def extension(name):
    last = name.rsplit("/", 1)[-1]
    return last.rsplit(".", 1)[-1].lower() if "." in last else ""


def _u16(data, at):
    return struct.unpack_from("<H", data, at)[0]


def _u32(data, at):
    return struct.unpack_from("<I", data, at)[0]


def _flatten(tracks):
    """{track: [(sector number, bytes)]} -> all sectors, tracks of one size."""
    sizes = [sum(len(data) for _, data in sectors)
             for sectors in tracks.values() if sectors]
    if not sizes:
        return b""
    usual = collections.Counter(sizes).most_common(1)[0][0]
    flat = bytearray()
    for track in range(max(tracks) + 1):
        sectors = sorted(tracks.get(track, []), key=lambda item: item[0])
        joined = b"".join(data for _, data in sectors)
        flat += joined[:usual].ljust(usual, b"\0")
    return bytes(flat)


def _d88(data):
    """One file may hold several disks, one after another."""
    disks, begin = [], 0
    while begin + 0x2b0 <= len(data):
        size = _u32(data, begin + 0x1c)
        if size < 0x2a0 or begin + size > len(data) + 4096:
            break
        count = 160 if _u32(data, begin + 0x20) == 0x2a0 else 164
        tracks = collections.defaultdict(list)
        for track in range(count):
            offset = _u32(data, begin + 0x20 + 4 * track)
            if not offset or offset + 16 > size:
                continue
            at, sectors = begin + offset, 1
            while sectors > 0 and at + 16 <= len(data):
                cylinder, head, number = data[at:at + 3]
                if at == begin + offset:
                    sectors = min(_u16(data, at + 4), 64)
                length = _u16(data, at + 14)
                if cylinder * 2 + head == track:
                    tracks[track].append((number,
                                          data[at + 16:at + 16 + length]))
                at += 16 + length
                sectors -= 1
        disks.append(_flatten(tracks))
        begin += size
    return disks


def _nfd(data):
    tracks, at = collections.defaultdict(list), _u32(data, 0x110)
    if data[:14] == b"T98FDDIMAGE.R0":
        for index in range(163 * 26):
            head = data[0x120 + index * 16:0x130 + index * 16]
            if len(head) < 16 or head[0] == 0xff:
                continue
            length = 128 << (head[3] & 7)
            if head[0] * 2 + head[1] == index // 26:
                tracks[index // 26].append((head[2], data[at:at + length]))
            at += length
    elif data[:14] == b"T98FDDIMAGE.R1":
        for track in range(164):
            table = _u32(data, 0x120 + 4 * track)
            if not table or table + 16 > len(data):
                continue
            normal, special = _u16(data, table), _u16(data, table + 2)
            for index in range(min(normal, 64)):
                head = data[table + 16 * (index + 1):table + 16 * (index + 2)]
                if len(head) < 16:
                    break
                length = 128 << (head[3] & 7)
                tracks[track].append((head[2], data[at:at + length]))
                at += length * (1 + head[10])
            for index in range(normal, min(normal + special, 128)):
                head = data[table + 16 * (index + 1):table + 16 * (index + 2)]
                if len(head) == 16:
                    at += _u32(head, 10) * (1 + head[9])
    return [_flatten(tracks)]


def _dcp(data):
    if not data or data[0] not in DCP:
        return []
    count, size = DCP[data[0]]
    whole = len(data) - 162 >= count * size * 153 and data[161]
    tracks, at = {}, 162
    for track in range(160):
        # The first track of these two kinds is in single density.
        half = 2 if track == 0 and data[0] in (9, 0x11) else 1
        if not (whole or data[1 + track:2 + track].strip(b"\0")):
            continue
        body = data[at:at + count * size // half]
        if len(body) < count * size // half:
            break
        tracks[track] = [(1, body)]
        at += len(body)
    return [_flatten(tracks)]


def _vfd(data):
    tracks = collections.defaultdict(list)
    for index in range(160 * 26):
        item = data[0xdc + index * 12:0xe8 + index * 12]
        if len(item) < 12:
            break
        cylinder, head, number, code, fill = item[:5]
        if cylinder == 0xff or cylinder * 2 + head != index // 26:
            continue
        length, at = 128 << (code & 7), _u32(item, 8)
        tracks[index // 26].append((number, bytes((fill,)) * length
                                    if at == 0xffffffff
                                    else data[at:at + length]))
    return [_flatten(tracks)]


def floppies(name, data):
    """The flat content of every disk in a floppy image."""
    kind, size = extension(name), len(data)
    if data[:12] == b"T98FDDIMAGE." and size > 0x120:
        return _nfd(data)
    if data[:4] == b"VFD1":
        return _vfd(data)
    if kind in ("d88", "88d", "d98", "98d"):
        return _d88(data)
    if kind in ("dcp", "dcu"):
        return _dcp(data)
    if size > 4096 and _u32(data, 0) == 0 and _u32(data, 24) == 2 and \
            32 <= _u32(data, 8) <= 65536 and \
            _u32(data, 16) in (128, 256, 512, 1024, 2048):
        return [data[_u32(data, 8):]]                                   # FDI
    if size in PLAIN:
        return [data]
    if size == 1021696:         # BASIC disk, track 0 in sectors of 128 bytes
        return [data[:3328].ljust(6656, b"\0") + data[3328:]]
    if size - 256 in PLAIN:
        return [data[256:]]
    if size > 0x2b0 and _u32(data, 0x1c) == size:
        return _d88(data)
    return []


class Fat:
    """A FAT12 or FAT16 file system. read_at(offset, count) reads the disk."""

    def __init__(self, read_at, base, size, per_cluster, reserved, copies,
                 names, sectors, fat_size):
        self._read_at, self._base = read_at, base
        self._cluster = size * per_cluster
        self._root = (reserved + copies * fat_size) * size
        self._names = names
        self._data = self._root + (names * 32 + size - 1) // size * size
        self._count = max(0, (sectors * size - self._data) // self._cluster)
        self._wide = self._count >= 4085
        self._table = read_at(base + reserved * size, fat_size * size)

    def _next(self, cluster):
        at = cluster * 2 if self._wide else cluster * 3 // 2
        if at + 2 > len(self._table):
            return 0
        value = _u16(self._table, at)
        if not self._wide:
            value = value >> 4 if cluster & 1 else value & 0xfff
        return value if value < (0xfff0 if self._wide else 0xff0) else 0

    def read(self, cluster, size):
        content, steps = bytearray(), 0
        while 2 <= cluster <= self._count + 1 and len(content) < size and \
                steps <= self._count:
            content += self._read_at(self._base + self._data +
                                     (cluster - 2) * self._cluster,
                                     self._cluster)
            cluster, steps = self._next(cluster), steps + 1
        return bytes(content[:size])

    @staticmethod
    def _entries(folder):
        for at in range(0, len(folder) - 31, 32):
            item = folder[at:at + 32]
            if item[0] == 0:
                return
            if item[0] == 0xe5 or item[11] & 8 or min(item[:11]) < 5:
                continue
            stem = (b"\xe5" + item[1:8] if item[0] == 5 else item[:8])
            stem = stem.decode("cp932", "replace").rstrip()
            tail = item[8:11].decode("cp932", "replace").rstrip()
            yield (stem + "." + tail if tail else stem, item[11],
                   _u16(item, 26), _u32(item, 28))

    def walk(self, most=8000):
        """Yield (path, size, first cluster) of every file."""
        folders = collections.deque(
            [("", self._read_at(self._base + self._root, self._names * 32))])
        seen, found = set(), 0
        while folders:
            above, content = folders.popleft()
            for name, flags, cluster, size in self._entries(content):
                if name in (".", ".."):
                    continue
                if flags & 0x10:
                    if cluster not in seen and len(seen) < most:
                        seen.add(cluster)
                        folders.append((above + name + "/",
                                        self.read(cluster, 1 << 17)))
                    continue
                found += 1
                if found > most:
                    return
                yield above + name, size, cluster


def _parameters(boot):
    """The parameter block of a boot sector, or None."""
    if len(boot) < 36:
        return None
    size, per_cluster, reserved, copies, names, sectors, media, fat_size = \
        struct.unpack_from("<HBHBHHBH", boot, 11)
    if size not in (128, 256, 512, 1024, 2048, 4096) or \
            per_cluster not in (1, 2, 4, 8, 16, 32, 64, 128) or \
            not 1 <= reserved <= 64 or copies not in (1, 2) or \
            not 16 <= names <= 4096 or media < 0xf0 or not fat_size:
        return None
    sectors = sectors or _u32(boot, 32)
    if sectors < 16:
        return None
    return size, per_cluster, reserved, copies, names, sectors, fat_size


def _floppy_fat(flat):
    def read_at(offset, count):
        return flat[offset:offset + count].ljust(count, b"\0")

    block = _parameters(flat[:1024])
    if block:
        at = block[0] * block[2]
        if at + 1 < len(flat) and flat[at] >= 0xf0 and flat[at + 1] == 0xff:
            return Fat(read_at, 0, *block)
    for block in COMMON:
        size = block[0]
        if len(flat) > size * block[5] * 0.8 and flat[size] >= 0xf0 and \
                flat[size + 1:size + 3] == b"\xff\xff":
            disk = Fat(read_at, 0, *block)
            if next(disk.walk(), None):
                return disk
    return None


def _hard_disk(name, source):
    """The FAT partitions of a hard disk image, by the partition table of NEC."""
    def raw(offset, count):
        source.seek(offset)
        return source.read(count)

    head = raw(0, 0x130)
    if len(head) < 0x130:
        return
    if head[:12] == b"T98HDDIMAGE.":
        begin, heads = _u32(head, 0x110), _u16(head, 0x118)
        sectors, size = _u16(head, 0x11a), _u16(head, 0x11c)
    elif extension(name) == "thd":
        begin, heads, sectors, size = 256, 8, 33, 256
    else:
        begin, size, sectors, heads = (_u32(head, at)
                                       for at in (8, 16, 20, 24))
    if size not in (256, 512, 1024, 2048) or not 0 < sectors < 256 or \
            not 0 < heads < 256:
        return

    def read_at(offset, count):
        return raw(begin + offset, count).ljust(count, b"\0")

    table = read_at(size, max(size, 512))
    found = False
    for at in range(0, len(table) - 31, 32):
        item = table[at:at + 32]
        if not item[0] & 0x7f and not item[1] & 0x7f:
            continue
        start = ((_u16(item, 10) * heads + item[9]) * sectors + item[8]) * size
        block = _parameters(read_at(start, 1024))
        if block:
            found = True
            yield Fat(read_at, start, *block)
    block = None if found else _parameters(read_at(0, 1024))
    if block:
        yield Fat(read_at, 0, *block)


def disks(name, source):
    """Every disk or partition in the image that is open as `source`, as pairs
    (all sectors, file system). Sectors are None for a hard disk; the file
    system is None if there is no readable one."""
    if extension(name) in HARD_DISK_NAMES:
        return [(None, part) for part in _hard_disk(name, source)]
    data = source.read(LARGEST_FLOPPY + 1)
    if len(data) > LARGEST_FLOPPY:
        return []
    return [(flat, _floppy_fat(flat)) for flat in floppies(name, data)]


def file_systems(name, source):
    return [part for _, part in disks(name, source) if part]
