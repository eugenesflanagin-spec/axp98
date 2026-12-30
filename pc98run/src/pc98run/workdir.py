# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Private working copies, so that saves never change the originals.

Everything is first planned and only then done, which is what lets
--dry-run show the plan without touching the disk.
"""

import errno
import fcntl
import json
import os
import re
import shutil
import stat
import time
from dataclasses import dataclass

from . import images

COPY_LIMIT = 512 * 1024 * 1024       # bigger folders get an overlay instead
COPY_FILES = 5000
_FICLONE = 0x40049409                # share blocks where the disk can do it


class WorkError(Exception):
    """A working copy could not be made."""


@dataclass
class Item:
    """One disk image to put in the working folder."""
    source: str
    target: str
    offset: int = 0
    length: int = -1                 # -1: to the end
    convert: str = ""                # "raw": write the plain sectors
    disk: int = 0                    # which disk inside the file


def plan_images(reports, folder, original=False):
    """Plan the copies. Several disks in one D88 file become several files,
    and FIM, DIP and DCP images become plain sectors when that is possible."""
    items, notes, number = [], [], 0
    many = sum(1 if r.hard_disk else len(r.disks) for r in reports) > 1
    for report in reports:
        stem, own = os.path.splitext(os.path.basename(report.path))
        stem = re.sub(r"[\x00-\x1f/\\\"%]", "_", stem)[:80]
        ending = images.ENDINGS[report.format]
        count = 1 if report.hard_disk else len(report.disks)
        if count > 1 and original:
            notes.append("%s holds %d disks; only the first can be used "
                         "with --saves original" % (stem, count))
            count = 1
        for index in range(count):
            number += 1
            name = stem if count == 1 else "%s (%d)" % (stem, index + 1)
            if many and not report.hard_disk:
                name = "Disk %02d - %s" % (number, name)
            item = Item(report.path, "", disk=index)
            if report.format == "D88" and count > 1:
                disk = images.open_image(report.path).disks[index]
                item.offset, item.length = disk.offset, disk.length
            elif report.format in ("FIM", "DCP") and not original:
                disk = images.open_image(report.path).disks[0]
                if raw_sectors(disk) is not None:
                    item.convert, ending = "raw", ".hdm"
            item.target = os.path.join(folder, name + ending)
            items.append(item)
    return items, notes


def raw_sectors(disk):
    """The disk as a plain sector image, or None when it is not a standard
    one. Tracks missing at the end are filled as a formatted disk has them."""
    if disk.first_sector != disk.sector_size:
        return None
    for size, (sector, sectors, _, _) in images.RAW_SIZES.items():
        if (sector, sectors) != (disk.sector_size, disk.track_sectors):
            continue
        if disk.data[size:].strip(b"\0\xe5\xf6"):
            return None                      # real data beyond the usual end
        return disk.data[:size].ljust(size, b"\xe5")
    return None


def _copy_bytes(item):
    if item.convert == "raw":
        data = raw_sectors(images.open_image(item.source).disks[item.disk])
        with open(item.target, "wb") as out:
            out.write(data)
        return
    with open(item.source, "rb") as src, open(item.target, "wb") as out:
        if item.offset == 0 and item.length < 0:
            try:
                fcntl.ioctl(out, _FICLONE, src.fileno())
                return
            except OSError:
                shutil.copyfileobj(src, out, 1 << 20)
                return
        src.seek(item.offset)
        out.write(src.read(item.length))


def _sources(paths):
    out = {}
    for path in paths:
        info = os.stat(path)
        out[path] = [info.st_size, info.st_mtime_ns]
    return out


class Work:
    """The private folder of one title."""

    def __init__(self, folder):
        self.folder = folder
        self.media = os.path.join(folder, "media")
        self.record = os.path.join(folder, "copied-from.json")
        self._lock = None

    def lock(self):
        """Two runs of one title would damage each other's saves."""
        os.makedirs(self.folder, exist_ok=True)
        self._lock = open(os.path.join(self.folder, "lock"), "w",
                          encoding="ascii")
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            if error.errno in (errno.EAGAIN, errno.EACCES):
                raise WorkError("this title is already running") from error
            raise

    def put_aside(self):
        """Keep the old working copy, saves included, under a dated name."""
        moved = []
        for name in ("media", "drive_c", "overlay"):
            path = os.path.join(self.folder, name)
            if os.path.lexists(path):
                target = "%s.old-%s" % (path, time.strftime("%Y%m%d-%H%M%S"))
                os.rename(path, target)
                moved.append(target)
        if os.path.exists(self.record):
            os.remove(self.record)
        return moved

    def _remember(self, paths):
        known = {}
        if os.path.exists(self.record):
            with open(self.record, encoding="utf-8") as handle:
                known = json.load(handle)
        known.update(_sources(paths))
        with open(self.record, "w", encoding="utf-8") as out:
            json.dump(known, out, indent=1)

    def changed_sources(self, paths):
        """Originals that changed after the working copy was made."""
        try:
            with open(self.record, encoding="utf-8") as handle:
                known = json.load(handle)
            now = _sources(paths)
        except (OSError, ValueError):
            return []
        return [path for path in paths
                if path in known and known[path] != now[path]]

    def copy_images(self, items):
        """Copy what is not there yet. Existing copies hold the saves."""
        os.makedirs(self.media, exist_ok=True)
        done = []
        for item in items:
            if os.path.exists(item.target):
                continue
            final, item.target = item.target, item.target + ".part"
            try:
                _copy_bytes(item)
                os.chmod(item.target, 0o644)
                os.replace(item.target, final)
            finally:
                item.target = final
            done.append(item.source)
        if done:
            self._remember(sorted(set(done)))

    def copy_folder(self, source, target):
        if os.path.exists(target):
            return
        partial = target + ".part"
        if os.path.exists(partial):          # left by an interrupted copy
            shutil.rmtree(partial)
        # A link to a file is copied as that file, because a link kept as a
        # link would lead saves back to the original. Links to folders are
        # left out: they can lead anywhere, even round in a circle.
        try:
            shutil.copytree(source, partial, symlinks=False,
                            ignore=_folder_links,
                            ignore_dangling_symlinks=True)
        except shutil.Error as error:
            raise WorkError("could not copy the folder: %s"
                            % error.args[0][0][2]) from error
        for root, folders, files in os.walk(partial):
            for name in folders + files:
                path = os.path.join(root, name)
                os.chmod(path, os.stat(path).st_mode | stat.S_IWUSR |
                         stat.S_IRUSR)
        os.replace(partial, target)


def _folder_links(folder, names):
    return [name for name in names
            if os.path.islink(os.path.join(folder, name))
            and os.path.isdir(os.path.join(folder, name))]


def folder_size(path):
    """(bytes, files), counting no further than the copy limits."""
    size = count = 0
    for root, _, files in os.walk(path):
        for name in files:
            try:
                size += os.path.getsize(os.path.join(root, name))
            except OSError:
                continue
            count += 1
            if size > COPY_LIMIT or count > COPY_FILES:
                return size, count
    return size, count


def fits_copy(path):
    size, count = folder_size(path)
    return size <= COPY_LIMIT and count <= COPY_FILES
