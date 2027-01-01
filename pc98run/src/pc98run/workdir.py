# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Private working copies, so that saves never change the originals.

Everything is first planned and only then done, which is what lets
--dry-run show the plan without touching the disk.
"""

import contextlib
import errno
import fcntl
import json
import os
import re
import shutil
import stat
import time
from dataclasses import dataclass

from . import images, profiles

COPY_LIMIT = 512 * 1024 * 1024       # bigger folders get an overlay instead
COPY_FILES = 5000
_FICLONE = 0x40049409                # share blocks where the disk can do it
_UNFINISHED = re.compile(r"tmp[a-z0-9_]{8}\.new")   # by profiles.write_whole
NO_ROOM = (errno.ENOSPC, errno.EDQUOT)


class WorkError(Exception):
    """A working copy could not be made."""


class _NoRoom(Exception):
    """Ends the copying of a folder, which goes on after an OSError."""


@dataclass
class Item:
    """One disk image to put in the working folder."""
    source: str
    target: str
    offset: int = 0
    length: int = -1                 # -1: to the end
    convert: str = ""                # "raw": write the plain sectors
    disk: int = 0                    # which disk inside the file


def plan_images(opened, folder, original=False):
    """Plan the copies of the opened disks (manifest.Opened). Several disks
    in one D88 file become several files, and FIM, DIP and DCP images become
    plain sectors when that is possible."""
    items, notes = [], []
    for disk in opened:
        name = disk.line["file"]
        if original:
            if disk.index:
                continue
            if disk.count > 1:
                notes.append("%s holds %d disks; only the first can be used "
                             "with --saves original"
                             % (os.path.basename(disk.path), disk.count))
            # Only a link gets this name, with the ending of the original.
            name = os.path.splitext(name)[0] + \
                images.ENDINGS[disk.report.format]
        items.append(Item(disk.path, os.path.join(folder, name), disk.offset,
                          disk.length, disk.convert, disk.index))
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
    if item.offset == 0 and item.length < 0:
        copy_file(item.source, item.target)
        return
    with open(item.source, "rb") as src, open(item.target, "wb") as out:
        src.seek(item.offset)
        out.write(src.read(item.length))


def copy_file(source, target):
    """Copy a file, sharing its blocks where the disk can do that."""
    with open(source, "rb") as src, open(target, "wb") as out:
        try:
            fcntl.ioctl(out, _FICLONE, src.fileno())
        except OSError:
            shutil.copyfileobj(src, out, 1 << 20)


def _sources(paths):
    out = {}
    for path in paths:
        info = os.stat(path)
        out[path] = [info.st_size, info.st_mtime_ns]
    return out


def dated_name(folder, name, why="old"):
    """What something is called that is kept but not used. No other file has
    this name, because renaming would delete that file."""
    now = time.time()
    while True:
        end = time.strftime(".%s-%%Y%%m%%d-%%H%%M%%S" % why,
                            time.localtime(now))
        while len(os.fsencode(name + end)) > 255:
            name = name[:-1]
        if not os.path.lexists(os.path.join(folder, name + end)):
            return name + end
        now += 1


class Work:
    """The private folder of one title."""

    def __init__(self, folder):
        self.folder = folder
        self.media = os.path.join(folder, "media")
        self.record = os.path.join(folder, "copied-from.json")
        self._lock = None
        self._aside, self._recorded = [], None    # by put_aside()
        self.left_out = []                        # by copy_folder()

    def lock(self):
        """Two runs of one title would damage each other's saves."""
        if self._lock:
            return
        os.makedirs(self.folder, exist_ok=True)
        self._lock = open(os.path.join(self.folder, "lock"), "w",
                          encoding="ascii")
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            self._lock.close()
            self._lock = None
            if error.errno in (errno.EAGAIN, errno.EACCES):
                raise WorkError("this title is already running") from error
            raise
        if not self._is_player_gone():
            self._lock.close()
            self._lock = None
            raise WorkError("this title is already running")
        for name in os.listdir(self.folder):     # after a start that failed
            if _UNFINISHED.fullmatch(name):
                with contextlib.suppress(OSError):
                    os.unlink(os.path.join(self.folder, name))

    def unlock(self):
        """The title may be started again, also when the emulator has left a
        program behind that still has the file open."""
        if self._lock:
            with contextlib.suppress(OSError):
                fcntl.flock(self._lock, fcntl.LOCK_UN)
            self._lock.close()
            self._lock = None

    def held(self):
        """For the emulator. It holds the lock as well, so the title is not
        started twice when pc98run is ended by force and the emulator stays."""
        return (self._lock.fileno(),) if self._lock else ()

    def _is_player_gone(self):
        """pc98play goes on when pc98run was ended by force, and it still
        writes into the copies. It has a lock of its own."""
        try:
            handle = open(os.path.join(self.folder, "writer.lock"), "rb")
        except OSError:
            return True
        with handle:
            for _ in range(20):              # it may be ending right now
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return True
                except BlockingIOError:
                    time.sleep(0.05)
                except OSError:
                    return True
        return False

    def read(self, name):
        """A small text file of the title, or None."""
        with contextlib.suppress(OSError, ValueError):
            with open(os.path.join(self.folder, name),
                      encoding="utf-8") as handle:
                return handle.read()
        return None

    def discard(self):
        """Take a new folder away again when nothing was started. A folder
        that holds anything else stays."""
        if not self._lock:
            return
        own = ("manifest.json", "folder.json", "lock")
        with contextlib.suppress(OSError):
            os.rmdir(self.media)             # when it is empty
        with contextlib.suppress(OSError):
            names = os.listdir(self.folder)
            if all(name in own for name in names):
                for name in names:
                    os.remove(os.path.join(self.folder, name))
                os.rmdir(self.folder)

    def put_aside(self):
        """Keep the old working copy, saves included, under a dated name."""
        moved = self._aside = []
        self._recorded = self.read(os.path.basename(self.record))
        for name in ("media", "drive_c", "overlay"):
            path = os.path.join(self.folder, name)
            if os.path.lexists(path):
                target = os.path.join(self.folder, dated_name(self.folder,
                                                              name))
                os.rename(path, target)
                moved.append(target)
        if os.path.exists(self.record):
            os.remove(self.record)
        return moved

    def take_back(self):
        """The start failed after `put_aside()`: the title is again as it was
        before. Returns what could not be put back."""
        kept = []
        for target in self._aside:
            path = os.path.join(self.folder, os.path.basename(
                target).partition(".old-")[0])
            try:
                if os.path.isdir(path):
                    os.rmdir(path)           # only when it is empty
                os.rename(target, path)
            except OSError:
                kept.append(target)
        if self._recorded is not None:
            with contextlib.suppress(OSError):
                profiles.write_whole(self.record, self._recorded)
        return kept

    def _remember(self, paths):
        known = {}
        with contextlib.suppress(OSError, ValueError, TypeError):
            with open(self.record, encoding="utf-8") as handle:
                known = dict(json.load(handle))
        known.update(_sources(paths))
        profiles.write_whole(self.record, json.dumps(known, indent=1))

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
            except BaseException:
                with contextlib.suppress(OSError):
                    os.unlink(item.target)
                raise
            finally:
                item.target = final
            done.append(item.source)
        if done:
            self._remember(sorted(set(done)))

    def copy_folder(self, source, target):
        """Returns whether the copy was made now."""
        if os.path.exists(target):
            _allow_all(target)               # version 0.1 left this out
            return False
        partial = target + ".part"
        _remove_folder(partial)              # left by an interrupted copy

        def ignore(folder, names):
            found = _left_out(folder, names)
            self.left_out += [os.path.relpath(os.path.join(folder, name),
                                              source) for name in found]
            return found

        # A link to a file is copied as that file, because a link kept as a
        # link would lead saves back to the original.
        try:
            shutil.copytree(source, partial, symlinks=False,
                            ignore=ignore, copy_function=_copy_one)
            _allow_all(partial, below=True)
            os.replace(partial, target)
        except shutil.Error as error:
            _remove_folder(partial)
            why = error.args[0][0][2]
            for number in NO_ROOM:           # for a folder in it
                if why.startswith("[Errno %d]" % number):
                    raise OSError(number, why) from error
            raise WorkError("could not copy the folder: " + why) from error
        except _NoRoom as error:
            _remove_folder(partial)
            raise error.__cause__
        except BaseException:
            _remove_folder(partial)
            raise
        return True


def _copy_one(source, target):
    try:
        return shutil.copy2(source, target)
    except OSError as error:
        if error.errno in NO_ROOM:
            raise _NoRoom from error
        raise


def _allow_all(folder, below=False):
    """The user may read and write a private folder, and with `below` all in
    it. A copy from a CD has the rights of the CD."""
    def allow(path, rights):
        mode = os.stat(path).st_mode
        if mode & rights != rights:
            os.chmod(path, stat.S_IMODE(mode) | rights)

    allow(folder, stat.S_IRWXU)
    for root, folders, files in os.walk(folder) if below else ():
        for name in folders:
            allow(os.path.join(root, name), stat.S_IRWXU)
        for name in files:
            allow(os.path.join(root, name), stat.S_IRUSR | stat.S_IWUSR)


def _remove_folder(path):
    """An unfinished copy. It can have folders that nobody may write in."""
    if os.path.isdir(path):
        with contextlib.suppress(OSError):
            _allow_all(path, below=True)
        shutil.rmtree(path)


def _left_out(folder, names):
    """What of a folder is not copied. Links to folders can lead anywhere,
    even round in a circle, and some links lead nowhere. Reading from a pipe
    or a device may never end."""
    def is_wanted(path):
        try:
            mode = os.stat(path).st_mode
        except OSError as error:
            # A link to a place that cannot be reached is no link into
            # nowhere. The copying will say why.
            return not os.path.islink(path) or error.errno not in (
                errno.ENOENT, errno.ENOTDIR, errno.ELOOP)
        return stat.S_ISREG(mode) or stat.S_ISDIR(mode) and \
            not os.path.islink(path)

    return [name for name in names
            if not is_wanted(os.path.join(folder, name))]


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
