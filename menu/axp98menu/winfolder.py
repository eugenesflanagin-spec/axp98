# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""What is installed in a Windows folder of ours: reads, never writes.

A setup program leaves shortcuts in the Start Menu or on the Desktop. They are
found without starting Wine. A setup that leaves none is known by the new
programs on drive C:.
"""

import hashlib
import os
import re
import stat
import unicodedata
from dataclasses import dataclass, field

from . import lnk, names, programs

START = ("AppData/Roaming/Microsoft/Windows/Start Menu", "Desktop")
COMMON = "ProgramData/Microsoft/Windows/Start Menu"
NO_USERS = ("default", "all users", "default user")
MOST_LINKS, DEEPEST = 1000, 8   # shortcuts that are read, folders in folders
MOST_LISTED = 50000             # shortcuts whose time is looked at
MOST_COUNTED = 10000            # of the rest: how many of them are programs
MOST_FILES = 200000
_STARTUP = ("startup", "autostart", "スタートアップ")
_CONTAINERS = ("program files", "program files (x86)")
_TEMPORARY = re.compile(r"/(?:temp|tmp)(?:/|$)")
_HELPERS = re.compile(r"^(?:regsvr\w*|msiexec|readme|help|dos4gw|command|"
                      r"cwsdpmi|register|winhelp|hh)\.", re.IGNORECASE)
# Nothing but the name of a text: the shortcut opens a help file or a manual,
# whatever program shows it.
_TEXT = re.compile(r"""\s*"?[^"/]+\.(?:hlp|chm|mvb|txt|wri|doc|rtf|html?|pdf|
                   1st|me)"?\s*""", re.IGNORECASE | re.VERBOSE)
# A program in the registry that can be uninstalled, as Wine writes it.
_INSTALLED = re.compile(
    r"^\[Software\\\\(?:Wow6432Node\\\\)?Microsoft\\\\Windows\\\\"
    r"CurrentVersion\\\\Uninstall\\\\[^\n]*\](?:[^\n]*\n(?!\[))*?"
    r'"DisplayName"=', re.IGNORECASE | re.MULTILINE)
_UNINSTALL_KEY = re.compile(
    r"^\[Software\\\\(?:Wow6432Node\\\\)?Microsoft\\\\Windows\\\\"
    r"CurrentVersion\\\\Uninstall\\\\[^\n]*\][^\n]*\n((?:(?!\[)[^\n]*\n)*)",
    re.IGNORECASE | re.MULTILINE)
_UNINSTALL_LINE = re.compile(
    r'^"(?:Quiet)?UninstallString"=(?:str\(2\):)?"(.*)"$',
    re.IGNORECASE | re.MULTILINE)
_CMD = re.compile(r"\s*/[ck]\s+(?:start\s+)?(.*)", re.IGNORECASE | re.DOTALL)
_PATH = re.compile(r'[A-Za-z]:\\[^":<>|?*]+')
# Folders in which many products lie: they do not tell what belongs together.
_SHARED = re.compile(r"c:(?:\\(?:windows(?:\\.*)?|program files(?: \(x86\))?|"
                     r"program files(?: \(x86\))?\\common files))?")


@dataclass
class Shortcut:
    place: str                      # user/Programs/Group/Name.lnk
    group: str                      # Group, or Maker/Group
    name: str
    path: str                       # the program, as a file of Linux
    program: str                    # the same as Windows calls it
    arguments: str
    folder: str                     # where it starts, a Windows path
    icon: list                      # [file, number] or None
    stamp: str                      # changes when a setup writes it again
    uninstalls: bool = False
    about: tuple = ()               # an uninstaller: the folders it names
    doubtful: bool = False          # it is called "Remove ...", no more

    @property
    def home(self):
        """The Windows folder in which the program lies, in small letters."""
        return self.program.rpartition("\\")[0].lower()

    def nearness(self, other):
        """How many folders an uninstaller has in common with a program. One
        of the two must lie in the folder of the other one. 0: nothing."""
        found = 0
        for place in self.about:
            shorter, longer = sorted((place, other.home), key=len)
            if not _SHARED.fullmatch(shorter) and \
                    (longer + "\\").startswith(shorter + "\\"):
                found = max(found, shorter.count("\\"))
        return found

    def names(self, other):
        """Does "Uninstall Hearts" name the program Hearts?"""
        name = re.escape(names.same(other.name))
        return bool(name and re.search(
            "(?<![a-z0-9])%s(?![a-z0-9])" % name, names.same(self.name)))


@dataclass
class Look:
    """What one look has seen. `complete`: every place could be read."""
    shortcuts: dict = field(default_factory=dict)       # place -> Shortcut
    seen: dict = field(default_factory=dict)    # every .lnk file -> its stamp
    unread: dict = field(default_factory=dict)  # those of `seen` too many
    complete: bool = True

    def programs(self):
        """Those that become entries, each program once: the Start Menu
        counts more than the Desktop."""
        found = {}
        for place in sorted(self.shortcuts, key=lambda one: (
                one.split("/")[1] == "Desktop", one.startswith("common"),
                one)):
            one = self.shortcuts[place]
            if not one.uninstalls:
                found.setdefault((one.path, one.arguments), []).append(one)
        return list(found.values())

    def uninstaller(self, item):
        """The place of the uninstaller that belongs to a program, or "".
        Several products can share a group, so nothing is guessed: without an
        answer, the list of installed programs opens."""
        others = [one for one in self.shortcuts.values()
                  if not one.uninstalls and one.home != item.home]
        # The Desktop has no groups, so another shortcut can know more.
        same = [one for one in self.shortcuts.values()
                if not one.uninstalls and one.home == item.home and
                one.group != item.group]
        for one in [item, *same]:
            found = one.group and self._in_group(one, others)
            if found:
                return found
        return self._nearest(item, self.shortcuts.values(), others)

    @staticmethod
    def _nearest(item, choice, others):
        """The one whose folder is that of the program and of no other."""
        near = {}
        for one in choice:
            level = one.uninstalls and one.nearness(item)
            if level and not any(one.nearness(other) > level
                                 for other in others):
                near.setdefault(level, []).append(one)
        if not near:
            return ""
        return min(near[max(near)], key=lambda one: (
            not one.names(item), len(one.name), one.place)).place

    def _in_group(self, item, others):
        group = [one for one in self.shortcuts.values()
                 if one.group == item.group]
        others = [one for one in others if one.group == item.group]
        found = self._nearest(item, group, others)
        if found:
            return found
        choice = [one for one in group if one.uninstalls]
        # "Uninstall Quest 2" names Quest 2, not Quest.
        named = [one for one in choice if one.names(item) and not any(
            one.names(other) and len(other.name) > len(item.name)
            for other in others)]
        if named:
            return min(named, key=lambda one: (len(one.name), one.place)).place
        if len(choice) != 1 or any(
                choice[0].nearness(one) or choice[0].names(one)
                for one in others):
            return ""
        # It says nothing about itself. The group can be that of one product.
        common = "\\".join(os.path.commonprefix(
            [one.home.split("\\") for one in [item, *others]]))
        return "" if others and (not common or _SHARED.fullmatch(common)) \
            else choice[0].place


@dataclass
class New:
    """A program folder that a setup without shortcuts has made."""
    folder: str                     # below drive C:, with /
    name: str
    program: str = ""               # below drive C:; "" when it is not clear
    choices: list = field(default_factory=list)


def is_shared(folder):
    """Is this Windows folder one in which many programs lie?"""
    return bool(_SHARED.fullmatch(folder.rstrip("\\").lower()))


def windows_path(drive, names_):
    return drive.upper() + ":\\" + "\\".join(names_)


class WindowsFolder:
    def __init__(self, drive_c, drives=None, page="cp1252", dos=False):
        """`drives` are other letters that we gave: letter -> folder. `dos`:
        programs for DOS count too, as in a Windows folder for PC-98."""
        self.drive_c, self.page, self.dos = drive_c, page, dos
        self.drives = dict(drives or {})
        self.known = {}             # shortcut file -> (stamp, Link)
        self.kinds = {}             # program file -> (stamp, Program)
        self.sums = {}              # program file -> (stamp, checksum)
        self.startup = None
        self.listed = None, set()   # (stamps of the registry, commands)

    # ---- shortcuts

    def look(self):
        found = Look()
        try:
            os.listdir(self.drive_c)
        except OSError:
            found.complete = False
            return found
        places = [("common/Start Menu", COMMON, "")]
        try:
            users = sorted(os.scandir(os.path.join(self.drive_c, "users")),
                           key=lambda one: one.name)
        except FileNotFoundError:
            users = []
        except OSError:
            users, found.complete = [], False
        for user in users:
            name = user.name.lower()
            if name in NO_USERS or not user.is_dir(follow_symlinks=False):
                continue
            base = "users/" + user.name + "/"
            if name == "public":
                places.append(("common/Desktop", base + START[1], ""))
            else:
                places += [("user/Start Menu", base + START[0], ""),
                           ("user/Desktop", base + START[1], "")]
        files = []
        for word, folder, _ in places:
            self._list_place(found, files, word,
                             os.path.join(self.drive_c, folder))
        # When there are too many, those of a new program are read.
        files.sort(reverse=True)
        for _, place, path in files[:MOST_LINKS]:
            self._read(found, place, path)
        found.unread.update(one[1:] for one in files[MOST_LINKS:])
        for one in found.shortcuts.values():
            self._judge(one, found.shortcuts.values())
        return found

    def rest(self, look):
        """The programs behind the shortcuts that were too many, as
        Look.programs() gives them. This can take seconds."""
        more = Look(seen=look.seen)
        for place, path in list(look.unread.items())[:MOST_COUNTED]:
            self._read(more, place, path)
        everyone = [*look.shortcuts.values(), *more.shortcuts.values()]
        for one in more.shortcuts.values():
            self._judge(one, everyone)
        there = {(one.path, one.arguments) for one in look.shortcuts.values()}
        return [same for same in more.programs()
                if (same[0].path, same[0].arguments) not in there]

    def _judge(self, one, everyone):
        """"Remove Quest" can be an uninstaller or a game. What is known about
        the other shortcuts and about installed programs decides."""
        rest = names.taken_away(one.name)
        listed = (one.program.lower(), one.arguments.strip()) in \
            self._uninstallers()
        if one.uninstalls or not (rest or listed):
            return
        near = [other for other in everyone if other is not one and
                not other.uninstalls and not names.taken_away(other.name) and (
                    other.home == one.home or
                    one.group and other.group == one.group)]
        places = [one.group.rpartition("/")[2], one.home.rpartition("\\")[2],
                  *(_stem(other.path) for other in near)]
        one.uninstalls = bool(
            listed and (near or rest) or
            any(names.begins_with(other.name, rest) for other in near) or
            rest and names.same(rest) in map(names.same, places))
        one.doubtful = bool(rest) and not one.uninstalls
        if one.uninstalls:
            one.about = tuple(self._folders_in(one.arguments)) or (one.home,)

    @staticmethod
    def _list_place(found, files, word, top):
        """Adds (time, place, file) for every shortcut to `files`."""
        waiting = [("", 0)]
        while waiting:
            below, depth = waiting.pop()
            try:
                entries = list(os.scandir(os.path.join(top, below)))
            except (FileNotFoundError, NotADirectoryError):
                continue
            except OSError:
                found.complete = False
                continue
            for one in entries:
                path = below + one.name
                if one.is_dir(follow_symlinks=False):
                    if depth < DEEPEST:
                        waiting.append((path + "/", depth + 1))
                    continue
                if not one.name.lower().endswith(".lnk") or \
                        not one.is_file(follow_symlinks=False):
                    continue
                if len(files) >= MOST_LISTED:
                    found.complete = False
                    return
                place = word + "/" + path
                if word.endswith("/Start Menu") and \
                        path.lower().startswith("programs/"):
                    place = word[:-10] + "Programs/" + path[9:]
                try:
                    info = one.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                except OSError:
                    found.seen[place], found.complete = "", False
                    continue
                found.seen[place] = "%d-%d" % (info.st_mtime_ns, info.st_size)
                files.append((info.st_mtime_ns, place, one.path))

    def _read(self, found, place, path):
        stamp = found.seen[place]
        try:
            if self.known.get(path, ("",))[0] != stamp:
                with open(path, "rb") as handle:
                    data = handle.read(lnk.LARGEST + 1)
                try:
                    link = lnk.read(data, self.page)
                except lnk.Bad:
                    link = None
                self.known[path] = stamp, link
        except FileNotFoundError:
            found.seen.pop(place, None)
            return
        except OSError:
            found.complete = False
            return
        link = self.known[path][1]
        item = link and self._item(place, link, stamp)
        if item:
            found.shortcuts[place] = item

    def _group(self, place):
        """What lies between Programs and the name of the shortcut."""
        words = place.split("/")
        return "/".join(words[2:-1]) if words[1] == "Programs" else ""

    def _item(self, place, link, stamp):
        group = self._group(place)
        if self._starts_with_windows(place, group):
            return None
        path, windows = self._target(link)
        if not path:
            return None
        arguments = link.arguments
        kind = self.kind(path)
        name = os.path.splitext(place.rpartition("/")[2])[0]
        file = os.path.basename(path)
        if kind.is_wine:
            # Notepad with a text, WinHelp with a help file and the like are
            # documents. Only the command line can stand for a program.
            if file.lower() == "msiexec.exe" and re.search(
                    r"/x|/uninstall", arguments, re.IGNORECASE):
                return Shortcut(place, group, name, path, windows, arguments,
                                "", None, stamp, True, ())
            found = file.lower() == "cmd.exe" and _CMD.match(arguments)
            if not found:
                return None
            word, arguments = first_word(found.group(1))
            path, windows = self._target(lnk.Link(path=word))
            if not path:
                return None
            kind = self.kind(path)
        if kind.is_wine or not self._can_start(kind) or \
                _TEXT.fullmatch(arguments):
            return None
        icon = None
        if link.icon:
            picture = lnk.split(link.icon)
            picture = picture and self._file(*picture)[0]
            icon = [picture, link.icon_index] if picture else None
        found = Shortcut(place, group, name, path, windows, arguments,
                         link.folder, icon, stamp,
                         names.is_uninstaller(name, file, arguments))
        if found.uninstalls:
            found.about = tuple(self._folders_in(arguments)) or (found.home,)
        return found

    def _folders_in(self, arguments):
        """`-f"C:\\Quest\\DeIsL1.isu"` tells what an uninstaller removes."""
        for path in _PATH.findall(arguments)[:4]:
            exact, words = "", path.split(" ")[:20]
            while words and not exact:      # without quotation marks, words
                exact = self.exact(" ".join(words))     # of others follow
                words.pop()
            if exact:
                yield exact.rpartition("\\")[0].lower()

    def _can_start(self, kind):
        return kind.windows or kind.kind == programs.BATCH or \
            self.dos and kind.kind == programs.DOS

    def _file(self, drive, parts):
        """(file, its Windows name) on a drive that is ours, or ("", "")."""
        base = self.drive_c if drive == "c" else self.drives.get(drive, "")
        path = lnk.find(base, parts) if base and parts else ""
        if not path:
            return "", ""
        real = path[len(base.rstrip("/")) + 1:].split("/")
        return path, windows_path(drive, real)

    def _target(self, link):
        for drive, parts in link.targets():
            found = self._file(drive, parts)
            if found[0]:
                return found
        return "", ""

    def file(self, windows):
        """The file that a Windows path means, or ""."""
        found = lnk.split(windows)
        return self._file(*found)[0] if found else ""

    def exact(self, windows):
        """The same path as the files are really called, or "" when it is
        not there."""
        found = lnk.split(windows)
        return self._file(*found)[1] if found else ""

    def kind(self, path):
        try:
            info = os.stat(path)
            stamp = info.st_mtime_ns, info.st_size
            if self.kinds.get(path, (None,))[0] != stamp:
                self.kinds[path] = stamp, programs.look(path)
            return self.kinds[path][1]
        except OSError:
            return programs.Program(path)

    def digest(self, path):
        """The checksum of a program, or "" when it cannot be read."""
        try:
            info = os.stat(path)
            stamp = info.st_mtime_ns, info.st_size
            if self.sums.get(path, (None,))[0] != stamp:
                total = hashlib.sha256()
                with programs.opened(path) as data:
                    for at in range(0, len(data), 1 << 20):
                        total.update(data[at:at + (1 << 20)])
                self.sums[path] = stamp, total.hexdigest()
            return self.sums[path][1]
        except (OSError, programs.Bad):
            return ""

    def is_ours(self, path):
        """Does this file lie on drive C:?"""
        return (os.path.realpath(path) + os.sep).startswith(
            os.path.realpath(self.drive_c) + os.sep)

    def is_installed(self, path):
        """Does a program on drive C: belong to the user? Not when it came
        with Wine, or when a setup has only unpacked it for a moment."""
        low = os.path.realpath(path)[len(os.path.realpath(self.drive_c)):]
        return not self.kind(path).is_wine and \
            not _TEMPORARY.search(low.lower())

    def holds_others(self, top, own):
        """Do other programs lie in this folder or below it? Then nobody may
        be told to delete it. `own` are the files of one program. A setup, an
        uninstaller and a helper belong to some program and do not count."""
        left = MOST_FILES
        for root, _, files in os.walk(top):
            for name in files:
                left -= 1
                path = os.path.join(root, name)
                if left < 0:
                    return True
                if name.lower().endswith(programs.ENDINGS) and \
                        path not in own and self._is_main(name) and \
                        not self.kind(path).is_wine and \
                        self.kind(path).kind:
                    return True
        return False

    @staticmethod
    def _is_main(name):
        return not (names.is_uninstaller(name) or names.is_installer(name) or
                    _HELPERS.match(name))

    # ---- what Windows itself knows about installed programs

    def lists_programs(self):
        """Is there anything in the list of installed programs?"""
        for name in ("system.reg", "user.reg"):
            if _INSTALLED.search(self._registry(name)):
                return True
        return False

    def _registry(self, name):
        try:
            with open(os.path.join(self.drive_c, os.pardir, name),
                      encoding="utf-8", errors="replace") as handle:
                return handle.read(1 << 24)
        except OSError:
            return ""

    def _uninstallers(self):
        """{(program, arguments)} of the commands with which Windows would
        uninstall something. Wine writes the files when it ends, and they are
        read again only when they have changed."""
        files = [os.path.join(self.drive_c, os.pardir, name)
                 for name in ("system.reg", "user.reg")]
        stamp = tuple(map(_stamp, files))
        if stamp != self.listed[0]:
            found = set()
            for file in files:
                for key in _UNINSTALL_KEY.findall(
                        self._registry(os.path.basename(file))):
                    for line in _UNINSTALL_LINE.findall(key):
                        found.update(self._command(_unescaped(line)))
            self.listed = stamp, found
        return self.listed[1]

    def _command(self, line):
        """`C:\\A B\\X.EXE /y`, with or without quotation marks."""
        words = line.split(" ")
        for pair in [first_word(line)] if line.startswith('"') else [
                (" ".join(words[:count]), " ".join(words[count:]))
                for count in range(1, min(len(words), 20) + 1)]:
            if os.path.isfile(self.file(pair[0])):
                return [(self.exact(pair[0]).lower(), pair[1].strip())]
        return []

    # ---- programs that start with Windows

    def _starts_with_windows(self, place, group):
        first = unicodedata.normalize("NFKC", group.split("/")[0]).casefold()
        if not group or not place.split("/")[1] == "Programs":
            return False
        return first in _STARTUP or first in self._startup_folders()

    def _startup_folders(self):
        """What the registry calls them, in the language of a setup."""
        if self.startup is None:
            self.startup = set()
            for name in ("user.reg", "system.reg"):
                for value in re.findall(
                        r'^"(?:Common )?Start ?up"="(.*)"$',
                        self._registry(name), re.IGNORECASE | re.MULTILINE):
                    last = _unescaped(value).rpartition("\\")[2]
                    self.startup.add(unicodedata.normalize(
                        "NFKC", last).casefold())
        return self.startup

    # ---- a setup that left no shortcut

    def new_programs(self, since):
        """The program folders with programs that are newer than `since`. The
        time of the last change of a file is taken, which a setup cannot
        set."""
        found, icons, left = {}, {}, MOST_FILES
        waiting = [""]
        while waiting:
            below = waiting.pop()
            try:
                entries = list(os.scandir(os.path.join(self.drive_c, below)))
            except OSError:
                continue
            for one in entries:
                left -= 1
                if left < 0:
                    return []
                path = below + one.name
                low = "/" + path.lower()
                if one.is_dir(follow_symlinks=False):
                    if low != "/windows" and not _TEMPORARY.search(low):
                        waiting.append(path + "/")
                    continue
                ending = low[-4:]
                if ending not in programs.ENDINGS + (".pif", ".ico"):
                    continue
                try:
                    info = one.stat(follow_symlinks=False)
                except OSError:
                    continue
                if not stat.S_ISREG(info.st_mode) or info.st_ctime < since:
                    continue
                if ending in (".pif", ".ico"):
                    icons.setdefault(self._top(path), []).append(path)
                elif self._counts(one.path):
                    found.setdefault(self._top(path), []).append(path)
        groups = self._new_groups(since)
        return [self._folder(top, sorted(files), icons.get(top, []),
                             groups if len(found) == 1 else [])
                for top, files in sorted(found.items())]

    @staticmethod
    def _top(path):
        words = path.split("/")
        deep = 2 if words[0].lower() in _CONTAINERS else 1
        return "/".join(words[:deep]) if len(words) > deep else ""

    def _counts(self, path):
        kind = self.kind(path)
        if kind.kind == programs.BATCH:
            return self.dos
        return not kind.is_wine and self._can_start(kind)

    def _new_groups(self, since):
        """Groups in the Start Menu that were made and stayed empty."""
        found = []
        for base in [COMMON] + [
                "users/%s/%s" % (user, START[0]) for user in
                _names(os.path.join(self.drive_c, "users"))
                if user.lower() not in NO_USERS]:
            top = os.path.join(self.drive_c, base, "Programs")
            for name in _names(top):
                path = os.path.join(top, name)
                if os.path.islink(path) or not os.path.isdir(path):
                    continue
                if os.stat(path).st_ctime >= since and not any(
                        one.lower().endswith(".lnk") for one in _names(path)):
                    found.append(name)
        return found

    def _folder(self, top, files, extra, groups):
        good = [one for one in files
                if self._is_main(os.path.basename(one))] or files
        folder = os.path.commonpath([os.path.dirname(one) for one in good]) \
            if len({os.path.dirname(one) for one in good}) > 1 else \
            os.path.dirname(good[0])
        folder = folder or top
        titles = [self._pif_title(one) for one in extra
                  if one.lower().endswith(".pif")]
        named = [names.clean(text) for text in groups + titles +
                 [os.path.basename(folder)]]
        name = next(filter(None, named), "") or names.clean(_stem(good[0]))
        found = New(folder, name or "Program", choices=good)
        likely = {names.slug(text, 99) for text in named if text} | {
            names.slug(_stem(one), 99) for one in extra}
        level = min(one.count("/") for one in good)
        for test in (lambda one: True,
                     lambda one: names.slug(_stem(one), 99) in likely,
                     lambda one: one.count("/") == level):
            hits = [one for one in good if test(one)]
            if len(hits) == 1:
                found.program, found.choices = hits[0], []
                break
        return found

    def _pif_title(self, path):
        try:
            with open(os.path.join(self.drive_c, path), "rb") as handle:
                data = handle.read(32)
        except OSError:
            return ""
        return data[2:32].split(b"\0", 1)[0].decode(self.page,
                                                    "replace").strip()


def _stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def _stamp(path):
    try:
        info = os.stat(path)
        return info.st_mtime_ns, info.st_size
    except OSError:
        return None


def _unescaped(value):
    """A text of the registry as Wine writes it into its files."""
    return re.sub(r'\\(?:x([0-9a-f]{1,4})|(["\\]))', lambda one: one.group(
        2) or chr(int(one.group(1), 16)), value, flags=re.IGNORECASE)


def _names(folder):
    try:
        return sorted(os.listdir(folder))
    except OSError:
        return []


def first_word(line):
    """`"C:\\A B\\X.EXE" /y` -> ("C:\\A B\\X.EXE", "/y")"""
    line = line.strip()
    if line.startswith('"'):
        word, _, rest = line[1:].partition('"')
    else:
        word, _, rest = line.partition(" ")
    return word, rest.strip()
