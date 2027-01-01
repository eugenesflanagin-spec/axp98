# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Our entries in the user's menu, and what we remember about them.

    ~/.local/share/axp98/menu/ID.json                   one record per entry
    ~/.local/share/applications/ID.desktop              the entry
    ~/.local/share/icons/hicolor/SIZE/apps/ID.png       its icons

A file is changed or removed only when a record names it, it is an ordinary
file and it carries our ID. The record says `done: false` while files are
being written, so the next start can finish what was cut off.
"""

import configparser
import contextlib
import errno
import fcntl
import hashlib
import io
import json
import os
import re
import stat
import time

from . import entry, icons, names

FORMAT = 1
SHOWN, HIDDEN, ASIDE, GONE = "shown", "hidden", "aside", "gone"
SHORTCUT, SETUP, SINGLE, TITLE = "shortcut", "setup", "single", "title"
WAIT = 5                            # seconds for the lock
TRIES = 2                           # starts that one icon may end
AGAIN = 24 * 3600                   # seconds before such an icon is read again
SETTINGS = ("on", "off", "ask")
SYSTEM_FOLDER = "/usr/bin/"         # the commands of an installed package
_NETWORK = re.compile(r"nfs|cifs|smb|ncp|9p|afs|ceph|gluster|davfs|autofs|"
                      r"fuse(?!blk)")


class Later(Exception):
    """Another program is writing. The next start does the work."""


class NotHere(Exception):
    """Nothing may be written for this user."""


def home(variable, default):
    value = os.environ.get(variable, "")
    if not os.path.isabs(value):
        value = os.path.join(os.path.expanduser("~"), default)
    return value


def unfinished(path):
    """The name of a file while it is written. No desktop reads it."""
    return os.path.join(os.path.dirname(path),
                        "." + os.path.basename(path) + ".axp98-new")


def write(path, data):
    """The file is whole or the old one, also after a power failure."""
    new = unfinished(path)
    with contextlib.suppress(FileNotFoundError):
        os.unlink(new)              # a crash has left it
    handle = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                     os.O_NOFOLLOW, 0o644)
    try:
        with open(handle, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(new, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(new)
        raise


def read_file(path, limit=1 << 20):
    """The contents of an ordinary file, or None. No links."""
    try:
        number = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    if not stat.S_ISREG(os.fstat(number).st_mode):  # open() takes no folder
        os.close(number)
        return None
    with open(number, "rb") as handle:
        return handle.read(limit)


def at_once(path, flags):
    """For open(): a pipe would wait for somebody at its other end."""
    return os.open(path, flags | os.O_NONBLOCK)


def open_lock(path):
    """An empty file that is only there to be locked. No link is followed, and
    a pipe is refused, because opening it can take for ever."""
    number = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW |
                     os.O_NONBLOCK, 0o644)
    handle = open(number, "rb")         # pylint: disable=R1732
    if not stat.S_ISREG(os.fstat(number).st_mode):
        handle.close()
        raise OSError(errno.EINVAL, "It is not an ordinary file.", path)
    return handle


def is_gone(path):
    """Only a clear "no" counts: a folder that may not be read says nothing."""
    try:
        os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except (OSError, ValueError):
        pass
    return False


def mounts():
    """{folder: file system} of all drives that are connected. The list of
    the kernel is read, because a look into a folder of the network can take
    minutes."""
    found = {}
    try:
        with open("/proc/self/mountinfo", "rb") as handle:
            lines = handle.read().split(b"\n")
    except OSError:
        return found
    for line in lines:
        words, _, more = line.partition(b" - ")
        if more and words.count(b" ") >= 4:
            place = re.sub(rb"\\([0-3][0-7]{2})", lambda one: bytes(
                [int(one.group(1), 8)]), words.split(b" ")[4])
            found[os.fsdecode(place)] = more.split(b" ")[0].decode("latin-1")
    return found


def drive_of(path):
    """(folder where the drive of this file begins, what tells it from
    another drive at the same place)"""
    places, folder = mounts(), os.path.dirname(path)
    while folder not in places:
        if folder == os.path.dirname(folder):
            return "", ""
        folder = os.path.dirname(folder)
    try:
        return folder, "%x" % os.statvfs(folder).f_fsid
    except OSError:
        return "", ""


def is_connected(mount, drive):
    """Is this drive there now? A drive in the network is never asked."""
    kind = mounts().get(mount, "")
    try:
        return bool(kind) and not _NETWORK.match(kind) and \
            "%x" % os.statvfs(mount).f_fsid == drive
    except OSError:
        return False


def runs(path):
    return os.path.isfile(path) and os.access(path, os.X_OK)


class Store:
    def __init__(self):
        self.data = home("XDG_DATA_HOME", ".local/share")
        self.folder = os.path.join(self.data, "axp98", "menu")
        self.entries = os.path.join(self.data, "applications")
        self.icons = os.path.join(self.data, "icons", "hicolor")
        self.settings = os.path.join(home("XDG_CONFIG_HOME", ".config"),
                                     "axp98", "menu.ini")
        self.locked = False
        self.new_folder = False     # the folder of the entries was missing

    # ---- may we write, and does the user want it?

    def setting(self):
        value = os.environ.get("AXP98_MENU", "").lower()
        if value in SETTINGS:
            return value
        value = self._settings().get("menu", "entries", fallback="on").lower()
        return value if value in SETTINGS else "on"

    def _settings(self):
        parser = configparser.ConfigParser(interpolation=None)
        with contextlib.suppress(configparser.Error, OSError,
                                 UnicodeDecodeError), \
                open(self.settings, encoding="utf-8",
                     opener=at_once) as handle:
            parser.read_file(handle)
        return parser

    def choose(self, value):
        out = io.StringIO()
        out.write("# axp98: entries in the menu of the desktop. "
                  "on, off or ask\n")
        with self.lock():
            parser = self._settings()
            if not parser.has_section("menu"):
                parser.add_section("menu")
            parser.set("menu", "entries", value)
            parser.write(out)
            os.makedirs(os.path.dirname(self.settings), exist_ok=True)
            write(os.path.realpath(self.settings),
                  out.getvalue().encode("utf-8"))

    def check_owner(self):
        """With sudo the home folder can be that of another user."""
        place = self.data
        while not os.path.isdir(place):
            place = os.path.dirname(place)
        if os.stat(place).st_uid != os.geteuid():
            raise NotHere("%s belongs to another user" % place)

    @contextlib.contextmanager
    def lock(self):
        """One lock for both launchers and for axp98-menu."""
        if self.locked:
            yield
            return
        self.check_owner()
        self.new_folder = self.new_folder or not os.path.isdir(self.entries)
        for folder in (self.folder, self.entries):
            os.makedirs(folder, exist_ok=True)
        with open_lock(os.path.join(self.folder, ".lock")) as handle:
            end = time.monotonic() + WAIT
            while True:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() > end:
                        raise Later() from None
                    time.sleep(0.05)
            self.locked = True
            try:
                yield
            finally:
                self.locked = False

    # ---- records

    def place(self, ident):
        return os.path.join(self.folder, ident + ".json")

    def load(self, ident):
        """The record, or None. Raises ValueError for one that a later
        version wrote: that is left alone."""
        if not names.is_id(ident):
            return None
        place = self.place(ident)
        data = read_file(place)
        if data is None and (os.path.islink(place) or
                             not os.path.isdir(place)):
            return None
        try:
            found = json.loads(data or b"")     # a folder is damage, too
            if isinstance(found, dict) and \
                    isinstance(found.get("format"), int) and \
                    found["format"] > FORMAT:
                raise LaterFormat(ident)
            if _is_good(found, ident):
                return found
        except (RecursionError, UnicodeDecodeError, json.JSONDecodeError):
            pass
        if self.locked:         # the next look makes it again
            os.replace(place, "%s.damaged-%s" % (
                place, time.strftime("%Y%m%d-%H%M%S")))
        return None

    def all(self):
        found = []
        with contextlib.suppress(FileNotFoundError):
            for name in sorted(os.listdir(self.folder)):
                if name.endswith(".json"):
                    with contextlib.suppress(LaterFormat):
                        record = self.load(name[:-5])
                        if record:
                            found.append(record)
        return found

    def save(self, record):
        # A name can hold bytes that are no text. ASCII keeps them.
        write(self.place(record["id"]), json.dumps(
            record, indent=1, sort_keys=True).encode("ascii") + b"\n")

    # ---- the files of one entry

    def entry_path(self, ident):
        return os.path.join(self.entries, ident + ".desktop")

    def entry_text(self, ident):
        """The text of our entry, "" when there is no file, None when the
        file is somebody else's."""
        path = self.entry_path(ident)
        if not os.path.lexists(path):
            return ""
        data = read_file(path)
        text = None if data is None else data.decode("utf-8", "replace")
        return text if text and entry.is_ours(text, ident) else None

    def shown_name(self, record):
        """What the menu shows. A menu editor can have changed it."""
        text = self.entry_text(record["id"])
        return text and entry.name(text) or record.get("shown") or \
            record["name"]

    def is_hidden(self, record):
        """Has a menu editor hidden the entry, or somebody deleted it?"""
        text = self.entry_text(record["id"])
        return text == "" or bool(text and entry.is_hidden(text))

    def unhide(self, record):
        """Take out what a menu editor wrote to hide the entry."""
        if record.get("edited_text"):
            record["edited_text"] = entry.unhidden(record["edited_text"])
        with self.lock():
            text = self.entry_text(record["id"])
            if text and entry.is_hidden(text):
                write(self.entry_path(record["id"]),
                      entry.unhidden(text).encode("utf-8"))

    def icon_path(self, ident, size):
        return os.path.join(self.icons, size, "apps", ident + ".png")

    def is_in_menu(self, record):
        return record["want"] == SHOWN and record["done"] and \
            not record.get("foreign") and not self.is_hidden(record)

    # ---- adding, changing and removing

    def _others(self, ident):
        """(names in the menu that are not ours, names of ours)"""
        ours = [record for record in self.all()
                if record["id"] != ident and record["want"] == SHOWN]
        folders = [self.entries] + [
            os.path.join(folder, "applications") for folder in
            (os.environ.get("XDG_DATA_DIRS") or
             "/usr/local/share:/usr/share").split(":") if folder]
        files = {record["id"] + ".desktop" for record in ours}
        return entry.visible_names(folders, files | {ident + ".desktop"}), \
            {record["shown"] for record in ours}

    def name_it(self, record):
        """The name in the menu: unlike every other one there."""
        if record["named_by"] == "user":
            record["shown"] = record["name"]
            return
        others, ours = self._others(record["id"])
        hints = (record.get("group", ""), record.get("folder_name", ""))
        if record["kind"] == TITLE:
            hints = [names.hint_of(text) for text in (
                os.path.splitext(record.get("file", ""))[0], hints[1])]
        shown = record["name"]
        if names.same(shown) in {names.same(name) for name in ours}:
            # Two of ours differ by their group, not by their computer.
            for hint in hints:
                hint = names.clean(hint, 40)
                trial = "%s (%s)" % (shown, hint)
                if hint and names.same(hint) != names.same(shown) and \
                        names.same(trial) not in {
                            names.same(name) for name in ours | others}:
                    shown = trial
                    break
        record["shown"] = names.unlike(shown, others | ours, record["half"],
                                       *hints)

    def put(self, record, launcher, tool):
        """Write or change an entry. Returns False when a file of somebody
        else has its name."""
        ident = record["id"]
        with self.lock():
            old = self.entry_text(ident)
            if old is None:
                record.update(want=SHOWN, done=True, foreign=True)
                self.save(record)
                return False
            if not record.get("shown"):
                self.name_it(record)
            record.update(want=SHOWN, launcher=launcher, tool=tool)
            record.pop("foreign", None)
            record.pop("unasked", None)
            fresh = entry.text(record, launcher, tool)     # may refuse a path
            record["done"] = False
            self._put_icons(record)
            text, before = fresh, record.get("entry_text_sha256", "")
            if old and (record.get("edited") or before != _sum(old)):
                # The user, or his menu editor, has changed it. The same goes
                # for an entry whose record was lost.
                text = entry.renewed(old, fresh,
                                     record["named_by"] == "user")
                record["edited"] = text != fresh
            write(self.entry_path(ident), text.encode("utf-8"))
            record.update(done=True, entry_text_sha256=_sum(text))
            self.save(record)
        return True

    def _read_icons(self, record):
        """{size: PNG file}. The record counts the starts that ended while
        the icon was being read, and nothing else. After two of them the icon
        is read by a process of its own, which cannot end axp98. When that
        fails, the entry gets a drawing of ours, and the next day the icon is
        tried once more."""
        words = record.get("icon"), record.get("path", ""), \
            record.get("drawing", "windows"), record["id"]
        tries = record.get("tries", 0)
        if tries < TRIES and "failed" not in record:
            record["tries"] = tries + 1
            self.save(record)
            found = icons.files(*words)
        else:
            self.save(record)
            found = icons.files_apart(*words)
            record.pop("failed", None)
            if not found:
                record["failed"] = int(time.time())
                found = icons.files(None, "", *words[2:])
        record.pop("tries", None)
        self.save(record)
        return found

    def _put_icons(self, record):
        ident, had = record["id"], record.get("icons", {})
        icon, path = record.get("icon"), record.get("path", "")
        if had and not os.path.exists(icon[0] if icon else path) and all(
                os.path.isfile(self.icon_path(ident, size)) for size in had):
            self.save(record)           # its drive is away, and so is its icon
            return
        files, record["icons"] = self._read_icons(record), {}
        for size, data in files.items():
            path = self.icon_path(ident, size)
            if os.path.lexists(path):
                there = read_file(path)
                if there == data:
                    record["icons"][size] = hashlib.sha256(data).hexdigest()
                    continue
                if there is None or not icons.is_ours(there, ident):
                    continue                    # the user's own picture
            os.makedirs(os.path.dirname(path), exist_ok=True)
            write(path, data)
            record["icons"][size] = hashlib.sha256(data).hexdigest()
        for size in set(had) - set(record["icons"]):
            if size in icons.FOLDERS:
                self._drop_icon(ident, size)
        # Desktops with a list of icons look at the time of this folder.
        if os.path.isdir(self.icons):
            os.utime(self.icons)

    def _drop_icon(self, ident, size):
        path = self.icon_path(ident, size)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(unfinished(path))
        data = read_file(path)
        if data and icons.is_ours(data, ident):
            os.unlink(path)

    def take_out(self, record, want):
        """The entry and its icons go, the record stays."""
        ident = record["id"]
        with self.lock():
            record.update(want=want, done=False)
            record.pop("unasked", None)
            self.save(record)
            text = self.entry_text(ident)
            if text:
                if record.get("edited") or \
                        _sum(text) != record.get("entry_text_sha256"):
                    # What the user wrote comes back with the entry.
                    record["edited_text"] = text[:20000]
                os.unlink(self.entry_path(ident))
            with contextlib.suppress(FileNotFoundError):
                os.unlink(unfinished(self.entry_path(ident)))
            for size in icons.FOLDERS:  # a crash can leave more than we know
                self._drop_icon(ident, size)
            record.update(done=True, icons={}, entry_text_sha256="")
            record.pop("tries", None)
            self.save(record)

    def take_out_orphan(self, ident):
        """An entry with our mark whose record is lost. Only when the user
        asks for it."""
        with self.lock():
            if names.is_id(ident) and self.entry_text(ident):
                os.unlink(self.entry_path(ident))
                for size in icons.FOLDERS:
                    self._drop_icon(ident, size)

    def bring_back(self, record, launcher, tool):
        """put() for an entry that was away: with the user's changes."""
        text = record.pop("edited_text", "")
        with self.lock():
            path = self.entry_path(record["id"])
            if text and entry.is_ours(text, record["id"]) and \
                    not os.path.lexists(path):
                record["edited"] = True
                fresh = entry.text({**record, "shown": record.get("shown") or
                                    record["name"]}, launcher, tool)
                write(path, entry.renewed(text, fresh).encode("utf-8"))
            return self.put(record, launcher, tool)

    # ---- at each start

    def repair(self, launcher, tool):
        """Finish what was cut off, and follow axp98 when it has moved.
        `launcher` belongs to the half that is starting now."""
        with self.lock():
            for record in self.all():
                if not record["done"]:
                    if record["want"] == SHOWN:
                        self.put(record, record.get("launcher") or launcher,
                                 record.get("tool") or tool)
                    else:
                        self.take_out(record, record["want"])
                    continue
                if record["want"] != SHOWN or record.get("foreign"):
                    continue
                if self.new_folder or self._tries_again(record):
                    # nobody deletes single entries so
                    self.put(record, record["launcher"], record["tool"])
                if os.path.basename(record["launcher"]) == \
                        os.path.basename(launcher) and self.better(
                            launcher, record["launcher"]) and \
                        self.entry_text(record["id"]):
                    self.put(record, launcher, tool)

    def _tries_again(self, record):
        """Is it time to read an icon again that has ended axp98?"""
        return "failed" in record and \
            abs(time.time() - record["failed"]) > AGAIN and \
            bool(self.entry_text(record["id"]))

    @staticmethod
    def better(new, old):
        """Two copies of axp98 must not change the entries back and forth:
        the installed package wins, then the one that is there."""
        if new == old:
            return False
        if new.startswith(SYSTEM_FOLDER):
            return True
        return not runs(old)


class LaterFormat(ValueError):
    """A later version of axp98 wrote this record."""


def _sum(text):
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def _is_good(data, ident):
    """Only a record in which every field is of the right kind is used."""
    if not isinstance(data, dict) or data.get("id") != ident:
        return False
    texts = ("half", "kind", "want", "name", "named_by", "comment",
             "category")
    more = ("shown", "source", "place", "group", "folder_name", "program",
            "arguments", "folder", "path", "file", "uninstall", "sha256",
            "drawing", "launcher", "tool", "entry_text_sha256", "stamp",
            "edited_text", "mount", "drive", "base")
    icon, choices = data.get("icon"), data.get("choices", [])
    pictures = data.get("icons", {})
    return all(isinstance(data.get(key), str) for key in texts) and \
        all(isinstance(data.get(key, ""), str) for key in more) and \
        isinstance(data.get("done"), bool) and \
        type(data.get("tries", 0)) is int and \
        type(data.get("failed", 0)) is int and \
        isinstance(data.get("unasked", False), bool) and \
        data["half"] == ident.split("-")[1] and \
        data["kind"] in (SHORTCUT, SETUP, SINGLE, TITLE) and \
        data["want"] in (SHOWN, HIDDEN, ASIDE, GONE) and \
        data["category"] in entry.CATEGORIES and bool(data["name"]) and \
        "\n" not in data["name"] + data["comment"] + data.get("shown", "") \
        and (icon is None or isinstance(icon, list) and len(icon) == 2 and
             isinstance(icon[0], str) and isinstance(icon[1], int)) and \
        isinstance(pictures, dict) and \
        isinstance(choices, list) and all(
            isinstance(one, str) for one in choices)
