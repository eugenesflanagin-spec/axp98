# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
# Licensed under LGPL-2.1-or-later.
"""The list of a title's disks, kept beside its saves in `manifest.json`.

It remembers what was decided once: which disks belong to the title, what the
private copy of each one is called, and a check sum of the sectors that the
original had. A name in it stays as long as the copy does, so a save is
found again whatever disks are opened and in whatever order.

Version 0.1.0 had no such file. `from_old_folder()` makes the list from what
it left behind. Nothing in this module changes a disk image.
"""

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass

from . import detect, images, profiles, siblings, workdir

NAME, FORMAT = "manifest.json", 1
# What a disk is for. User disks and blank disks do not count when two sets
# are compared, because the same empty disk can belong to many titles.
SYSTEM, DATA, USER, BLANK, HARD_DISK = ("system", "data", "user", "blank",
                                        "hard-disk")
NOT_COUNTED = (USER, BLANK)
_FILLER = b"\0\xe5\xf6\xff\xfe\x4e"           # what formatting leaves behind
_FEW_BYTES = 256                              # a blank disk may have so many
_NUMBERED = re.compile(r"^Disk \d{2,} - ")
# Copies that are kept but not used, and unfinished ones.
_ASIDE = re.compile(r"\.(?:(?:old|before-\w+)-\d{8}-\d{6}|part)$")
_LONGEST = 200                                # bytes of a file name


class LaterVersion(Exception):
    """The file was written by a later version of pc98run."""


# --------------------------------------------------------------- check sums

def file_sum(path):
    total = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(1 << 20)
            if not block:
                return total.hexdigest()
            total.update(block)


def sector_sum(disk):
    """The same for one disk in every kind of image. Filler at the end does
    not count, because some kinds do not store empty tracks."""
    total = hashlib.sha256()
    if isinstance(disk, images.HardDisk):
        left, at = disk.sector_size * disk.sectors * disk.heads * \
            disk.cylinders, 0
        while left > 0:
            block = disk.read(at, min(left, 1 << 20))
            if not block:
                break
            total.update(block)
            left, at = left - len(block), at + len(block)
        return total.hexdigest()
    plain = workdir.raw_sectors(disk)
    total.update((disk.data if plain is None else plain).rstrip(
        b"\0\xe5\xf6"))
    return total.hexdigest()


def copy_sum(path):
    """The sectors of a private copy. A damaged one is unlike every other."""
    try:
        image = images.open_image(path)
    except images.ImageError:
        return "unreadable-" + file_sum(path)
    return sector_sum(image.hard_disk or image.disks[0])


# --------------------------------------------------------- the opened disks

@dataclass
class Opened:
    """One disk that the user opened now."""
    report: object                   # detect.ImageReport of its file
    index: int                       # which disk inside the file
    count: int                       # how many disks the file holds
    role: str
    label: str
    container: str                   # check sum of the whole file
    sectors: str                     # check sum of this disk
    ending: str                      # what the private copy ends with
    convert: str = ""
    offset: int = 0
    length: int = -1
    shape: tuple = ()                # hard disk: sector size, sectors, heads,
    #                                  cylinders
    line: dict = None                # its entry in the manifest

    @property
    def path(self):
        return self.report.path

    @property
    def counts(self):
        return self.role not in NOT_COUNTED


def plain_name(path):
    """What a private copy is called after its original."""
    stem = os.path.splitext(os.path.basename(path))[0]
    return re.sub(r"[\x00-\x1f/\\\"%]", "_", stem)[:80]


def date(seconds):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(seconds))


def _is_blank(disk, report):
    if report.names or report.start in (detect.DOS, detect.LOADER):
        return False
    if disk.boot.translate(None, _FILLER) and not images.find_fat(disk):
        return False              # FORMAT writes that with a file system only
    return len(disk.data[1024:].translate(None, _FILLER)) <= _FEW_BYTES


def look(reports):
    """Every disk in these files, with its check sums."""
    found = []
    for_saves = siblings.user_disks([report.path for report in reports
                                     if not report.hard_disk])
    for report in reports:
        image = images.open_image(report.path)
        container, name = file_sum(report.path), plain_name(report.path)
        disks = [image.hard_disk] if report.hard_disk else image.disks
        for index, disk in enumerate(disks):
            what = report.disks[index]
            item = Opened(
                report, index, len(disks), DATA, name if len(disks) == 1 else
                "%s (%d)" % (name, index + 1), container, sector_sum(disk),
                images.ENDINGS[report.format])
            if report.hard_disk:
                item.role = HARD_DISK
                item.shape = (disk.sector_size, disk.sectors, disk.heads,
                              disk.cylinders)
            elif _is_blank(disk, what):
                item.role = BLANK
            elif report.path in for_saves:
                item.role = USER
            elif what.start in (detect.DOS, detect.LOADER):
                item.role = SYSTEM
            if report.format == "D88" and len(disks) > 1:
                item.offset, item.length = disk.offset, disk.length
            elif report.format in ("FIM", "DCP") and \
                    workdir.raw_sectors(disk) is not None:
                item.convert, item.ending = "raw", images.ENDINGS["HDM"]
            found.append(item)
    return found


# ------------------------------------------------------------- the manifest

def is_same(item, line):
    """Do these two have the same sectors?"""
    return item.sectors in (line["sectors_sha256"],
                            line.get("in_place_sha256")) or \
        item.sectors in line.get("unsure_sha256", ())


def is_at(item, line):
    """Was this disk opened from the same place before?"""
    return any(item.path == place["source"] and item.index == place["index"]
               for place in [line] + line.get("also", []))


def _places(line):
    """Where the original was opened, in the order of the first time."""
    return [line["source"]] + [place["source"]
                               for place in line.get("also", [])]


def place_of(line, only_last=False):
    """Where the original is: at the place where it was opened last, or at an
    older one. `only_last`: the title saves into it, see own_place(), and
    another copy of it does not have these saves."""
    last, (source, *also) = line.get("last", ""), _places(line)
    places = [last, source] + also[::-1]
    return last if last and only_last else next(
        (path for path in places if path and os.path.isfile(path)),
        last or line["source"])


def own_place(line):
    """The disk of the user that the title saves into, or ""."""
    return (line.get("last") or line["source"]) if line.get(
        "in_place") or line.get("in_place_sha256") else ""


def is_own(item, line):
    """Is this the disk of the user that the title saves into? It is at its
    place, or it was moved and holds what the title has left in it. None: the
    title saves into no disk here, or nobody knows what it has left."""
    own, left = own_place(line), line.get("in_place_sha256")
    if own and (own == item.path or os.path.isfile(own)):
        return own == item.path or os.path.samefile(own, item.path)
    return item.sectors == left if own and left else None


def counts(line):
    return line.get("role") not in NOT_COUNTED


def is_other_version(item, line, disks):
    """By their names: the original and a translation of one disk?"""
    return siblings.are_versions(item.path, line["source"], [
        disk["source"] for disk in disks])


def is_unknown(line):
    """Nobody knows any more what the original held."""
    return not line["sectors_sha256"]


class Manifest:
    # For questions and messages, see library.py.
    PART, THESE, THEY = "disk", "these disks", "They get saves of their own"
    CLAUSE, origin = "These disks have got", ""

    def __init__(self, title_id, data=None):
        self.title_id = title_id
        self.folder = profiles.title_folder(title_id)
        self.media = os.path.join(self.folder, "media")
        self.data = data or {"format": FORMAT, "title": title_id, "disks": []}
        self.is_old = data is None       # there is no good file yet

    @property
    def disks(self):
        return self.data["disks"]

    def settle_places(self, profile):
        """Older versions did not note into which of several copies a title
        saves. It is the one in the folder where it was opened last."""
        lines = [line for line in self.disks if line["source"]]
        own = [line for line in lines if line.get("in_place")]
        if not profile or any(line.get("in_place_sha256") for line in lines) \
                or any(line.get("last") for line in own) or \
                not own and profile.get("saves") != "original":
            return
        folder = os.path.dirname(profile.get("source", section="title"))
        if own and {line["source"] for line in own} != {
                line["source"] for line in lines}:
            # The last start had only a part of the disks, and the profile
            # does not tell its place. It is the one that was new last.
            folder = os.path.dirname(_places(own[0])[-1])
        found = [(line, path) for line in lines for path in _places(line)
                 if os.path.dirname(path) == folder]
        for line in lines if found else ():
            line.pop("in_place", None)
        for line, path in found:
            line.update(in_place=True, last=path)

    def are_own(self, pairs):
        """Are these the disks that the title saves into, as (disk, its
        entry)? They were opened together, so one that is another copy decides
        for all, and so does a doubt: nothing is written into any of them."""
        pairs = [(item, line) for item, line in pairs if own_place(line)]
        if not pairs or not all(is_own(item, line) for item, line in pairs):
            return False
        opened = [line for _, line in pairs]
        gone = [line for line in self.disks if own_place(line) and
                not os.path.isfile(own_place(line))]
        moved = [line for line in opened if line in gone]
        # One that the title has not changed is like every copy of it. Alone
        # it does not show that the whole set was moved.
        return not moved or all(line in opened for line in gone) or any(
            line["in_place_sha256"] != line["sectors_sha256"]
            for line in moved)

    def choose_for(self, disks):
        """Remember that this title was chosen for exactly these disks."""
        self.data["chosen_for"] = [
            one for one in self.data.get("chosen_for", [])
            if one["disks"] != disks] + [{"disks": disks, "at": time.time()}]

    def chosen_for(self, disks):
        """When that was, or 0. The latest choice counts."""
        return max((one["at"] for one in self.data.get("chosen_for", [])
                    if one["disks"] == disks), default=0)

    def path_of(self, line):
        return os.path.join(self.media, line["file"])

    def save(self):
        """Only for the holder of the title's lock."""
        data = {key: value for key, value in self.data.items()
                if value or key not in ("chosen_for", "not_asked")}
        data["disks"] = [{key: value for key, value in line.items()
                          if not key.startswith("_")} for line in self.disks]
        os.makedirs(self.folder, exist_ok=True)
        path = os.path.join(self.folder, NAME)
        if self.is_old and os.path.lexists(path):
            os.rename(path, "%s.damaged-%s" % (
                path, time.strftime("%Y%m%d-%H%M%S")))
        profiles.write_whole(path, json.dumps(data, indent=1) + "\n")
        self.is_old = False

    # ---- names and numbers

    def remember_originals(self, opened):
        """The title has changed its own disks, not private copies. They are
        known again by what they hold now when they get another place."""
        for item in opened:
            image = images.open_image(item.path)
            disks = [image.hard_disk] if image.hard_disk else image.disks
            if item.index < len(disks):       # the file may be shorter now
                item.line["in_place_sha256"] = sector_sum(disks[item.index])
        self.save()

    def _free_name(self, name, ending):
        """A name that no copy has, so that nothing is taken for this disk
        that belongs to another."""
        while len(os.fsencode(name + ending)) > _LONGEST:
            name = name[:-1]
        taken = {line["file"] for line in self.disks}
        for number in range(1, 1000):
            wanted = name + (" (%d)" % number if number > 1 else "") + ending
            if wanted not in taken and not os.path.lexists(
                    os.path.join(self.media, wanted)):
                return wanted
        raise workdir.WorkError("too many copies called %s" % name)

    def enter(self, opened, fresh=False):
        """Enter the disks that are new here, and number all of them. The
        number follows the present order unless it is part of a name.
        `fresh`: every private copy is about to be made again."""
        taken = {line["n"] for line in self.disks
                 if _NUMBERED.match(line["file"])}

        def number(wanted):
            while wanted in taken:
                wanted += 1
            taken.add(wanted)
            return wanted

        known = {id(item.line) for item in opened}
        many = sum(item.role != HARD_DISK for item in opened) + sum(
            line.get("role") != HARD_DISK for line in self.disks
            if id(line) not in known) > 1
        for place, item in enumerate(opened, 1):
            if item.line is None:
                own = number(place)
                name = item.label
                if many and item.role != HARD_DISK:
                    name = "Disk %02d - %s" % (own, name)
                item.line = {
                    "n": own, "file": self._free_name(name, item.ending),
                    "label": item.label, "role": item.role,
                    "source": item.path, "index": item.index,
                    "container_sha256": item.container,
                    "sectors_sha256": item.sectors}
                self.disks.append(item.line)
                known.add(id(item.line))
            elif not _NUMBERED.match(item.line["file"]):
                item.line["n"] = number(place)
            line = item.line
            if not line["file"].endswith(item.ending) and (
                    fresh or not os.path.lexists(self.path_of(line))):
                # The copy is made now, and from another kind of image.
                line["file"] = self._free_name(os.path.splitext(
                    line["file"])[0], item.ending)
        for line in self.disks:
            if id(line) not in known and not _NUMBERED.match(line["file"]):
                line["n"] = number(line["n"])
        self.disks.sort(key=lambda line: line["n"])

    # ---- the private copies

    def added(self):
        """The disks that came to the title while it ran: a new save disk, or
        an image that was dropped on the window. The emulator has put them
        beside the other copies, and here they get their entries. One whose
        file is gone is forgotten."""
        self.data["disks"] = [
            line for line in self.disks if not line.get("added") or
            os.path.isfile(self.path_of(line))]
        known = {name for line in self.disks
                 for name in [line["file"]] + line.get("kept", [])}
        for name in _copies(self.media):
            if name in known or name[0] == ".":
                continue
            try:
                image = images.open_image(os.path.join(self.media, name))
            except (images.ImageError, OSError):
                continue
            if image.hard_disk or len(image.disks) != 1:
                continue
            self.disks.append({
                "n": max((line["n"] for line in self.disks), default=0) + 1,
                "file": name, "label": plain_name(name), "role": USER,
                "source": "", "index": 0, "container_sha256": "",
                "sectors_sha256": sector_sum(image.disks[0]), "added": True})
        return [line for line in self.disks if line.get("added")]

    def exchange(self, path, new, ending, keep_as):
        """Put `new` in the place of a private copy: the same disk in another
        form. The old file is kept as `keep_as`, or removed when that is
        empty. At every moment the list names a whole copy. Returns the path
        of the new one."""
        line = next(line for line in self.disks
                    if line["file"] == os.path.basename(path))
        stem, old = os.path.splitext(line["file"])
        if old.lower() == ending:
            if keep_as:
                workdir.copy_file(path, keep_as)
            os.replace(new, path)
            return path
        line["file"] = self._free_name(stem, ending)
        os.rename(new, self.path_of(line))
        self.save()
        if keep_as:
            os.rename(path, keep_as)
        else:
            os.remove(path)
        return self.path_of(line)

    def changed(self):
        """The disks whose private copy differs from the original: these
        copies hold saves. A disk without an original counts as well."""
        return [line for line in self.disks if line.get("added") or any(
            copy_sum(os.path.join(self.media, name)) != line["sectors_sha256"]
            for name in line.get("_copies") or [line["file"]]
            if os.path.isfile(os.path.join(self.media, name)))]

    def kept_saves(self, line):
        """Other private copies of this disk that hold saves and were put
        aside when the user chose between them."""
        def content(name):
            path = os.path.join(self.media, name)
            return copy_sum(path) if os.path.isfile(path) else ""

        known = ("", line["sectors_sha256"], content(line["file"]))
        return [name for name in line.get("kept", [])
                if content(name) not in known]

    def put_aside(self):
        """Folders with older copies that --reset-saves left here."""
        if not os.path.isdir(self.folder):
            return []
        return sorted(os.path.join(self.folder, name)
                      for name in os.listdir(self.folder)
                      if name.startswith("media.old-"))

    def written(self, name):
        """When one copy was last written, for a question."""
        try:
            return "last written " + date(os.stat(os.path.join(
                self.media, name)).st_mtime)
        except FileNotFoundError:
            return "missing"

    def last_written(self):
        """When a private copy was last written, or 0."""
        return max((os.stat(os.path.join(self.media, name)).st_mtime
                    for name in _copies(self.media)), default=0)


def _copies(media):
    """Names of the disk images in a title's folder."""
    if not os.path.isdir(media):
        return []
    return sorted(name for name in os.listdir(media) if not
                  _ASIDE.search(name) and
                  os.path.isfile(os.path.join(media, name)))


def _is_name(value):
    """Can this be a file in the folder of the copies?"""
    return isinstance(value, str) and "\0" not in value and \
        value == os.path.basename(value) and value not in ("", ".", "..")


def _is_place(value):
    return isinstance(value, dict) and \
        isinstance(value.get("source"), str) and \
        isinstance(value.get("index"), int)


def _is_text(value):
    return isinstance(value, str)


def _is_list(data, key, test):
    """A key that may be absent. A wrong one must not stop other titles,
    whose start reads this file too."""
    return key not in data or isinstance(data[key], list) and \
        all(map(test, data[key]))


def _is_disk(line):
    return _is_place(line) and isinstance(line.get("n"), int) and \
        _is_name(line.get("file")) and _is_text(line.get("sectors_sha256")) \
        and all(_is_text(line.get(key, "")) for key in (
            "label", "role", "container_sha256", "in_place_sha256",
            "last")) and \
        _is_list(line, "also", _is_place) and \
        _is_list(line, "unsure_sha256", _is_text) and \
        _is_list(line, "kept", _is_name)


def _is_choice(one):
    return isinstance(one, dict) and "disks" in one and \
        isinstance(one.get("at"), (int, float))


def _is_good(data):
    if not isinstance(data, dict) or "disks" not in data or not (
            _is_list(data, "disks", _is_disk) and
            _is_list(data, "not_asked", _is_text) and
            _is_list(data, "chosen_for", _is_choice)):
        return False
    files = [line["file"] for line in data["disks"]]
    return len(files) == len(set(files))     # no copy belongs to two disks


def load(title_id):
    """The manifest of a title, or None when there is no usable one."""
    path = os.path.join(profiles.title_folder(title_id), NAME)
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, RecursionError):
        return None
    if isinstance(data, dict) and isinstance(data.get("format"), int) and \
            data["format"] > FORMAT:
        raise LaterVersion(path)
    return Manifest(title_id, data) if _is_good(data) else None


# --------------------------------------------- title folders of version 0.1.0

def _record(folder):
    """copied-from.json: {original: [size, time]}"""
    try:
        with open(os.path.join(folder, "copied-from.json"),
                  encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _look_at_originals(paths):
    """{(path, index): Opened} for those that can still be read."""
    reports = []
    for path in paths:
        try:
            reports.append(detect.image(path))
        except detect.ImageError:
            continue
    return {(item.path, item.index): item for item in look(reports)}


def _origin(name, stems):
    """`Disk 02 - set (2).d88` -> ("set", 1)"""
    base = os.path.splitext(name)[0]
    for text in (base, _NUMBERED.sub("", base)):
        if text in stems:
            return text, 0
        match = re.fullmatch(r"(.*) \((\d{1,2})\)", text, re.DOTALL)
        if match and match.group(1) in stems:
            return match.group(1), int(match.group(2)) - 1
    return _NUMBERED.sub("", base), 0


def _stamp(path):
    try:
        info = os.stat(path)
    except OSError:
        return None
    return [info.st_size, info.st_mtime_ns]


def from_old_folder(title_id, profile):
    """The list of disks for a title without one, or None when it has none.
    `profile` is None when it cannot be read."""
    found = Manifest(title_id)
    record, copies = _record(found.folder), _copies(found.media)
    source = profile.get("source", section="title") if profile else ""
    if not record and not copies:
        # Only the first disk of a title that saves into the originals is
        # known: from the profile.
        if not siblings.is_image_name(source) or os.path.isdir(source):
            return None
        record = {source: _stamp(source)}
    elif profile and profile.get("saves") == "original" and \
            siblings.is_image_name(source):
        # It was opened there last, and no copies were made of these disks.
        for path in [source] + [os.path.join(os.path.dirname(
                source), os.path.basename(path)) for path in record]:
            if path == source or os.path.isfile(path):
                record.setdefault(path, None)
    now = _look_at_originals(record)
    stems, places = {}, {}
    for path in record:
        stems.setdefault(plain_name(path), []).append(path)
        for index in [i for p, i in now if p == path] or [0]:
            places.setdefault((plain_name(path), index), [])
    for name in copies:
        places.setdefault(_origin(name, stems), []).append(name)

    sums = {name: "" for name in copies}
    for (stem, index), names in places.items():
        for name in names:
            sums[name] = copy_sum(os.path.join(found.media, name))
        for original, paths, own in _by_original(
                [(path, index) for path in stems.get(stem, [])], names, sums,
                now, record):
            item = now.get((paths[0], index)) if paths else None
            line = {
                "n": 0, "file": own[0] if own else "",
                "label": item.label if item else stem,
                "role": item.role if item else _role_of_copy(
                    os.path.join(found.media, own[0])) if own else DATA,
                "source": paths[0] if paths else "", "index": index,
                "container_sha256": item.container
                if item and original else "", "sectors_sha256": original,
                "_copies": own}
            if len(paths) > 1:
                line["also"] = [{"source": path, "index": index}
                                for path in paths[1:]]
            if not original:
                line["unsure_sha256"] = sorted({sums[name] for name in own})
            if profile and profile.get("saves") == "original":
                line["in_place"] = True
            found.disks.append(line)
    _number_old(found, now)
    return found


def _by_original(sources, names, sums, now, record):
    """Divide the copies that have one name among their originals: usually
    one of each. Yields (check sum of the original or "", paths, copies)."""
    groups = {}
    for path, index in sources:
        item = now.get((path, index))
        # An original that was changed later tells what it was only when a
        # copy still looks like it.
        good = item and (record[path] == _stamp(path) or
                         item.sectors in [sums[name] for name in names])
        groups.setdefault(item.sectors if good else "", []).append(path)
    if len(groups) > 1 and "" in groups:
        lost = groups.pop("")
        groups[next(iter(groups))] += lost
    if len(groups) < 2:
        original, paths = next(iter(groups.items()), ("", []))
        yield original, paths, names
        return
    left = [name for name in names if sums[name] not in groups]
    for original, paths in groups.items():
        own = [name for name in names if sums[name] == original]
        yield original, paths, own or left[:1]
        left = left if own else left[1:]
    for name in left:
        yield "", [], [name]


def _role_of_copy(path):
    try:
        report = detect.image(path)
    except detect.ImageError:
        return DATA
    return look([report])[0].role


def is_clear(title):
    """Would this list of an old folder come out the same every time? Not
    when an original is out of reach or a disk has two copies."""
    return all(line["sectors_sha256"] and len(line["_copies"]) < 2
               for line in title.disks)


def _number_old(found, now):
    """Numbers and names, as far as the old copies do not have them."""
    used = set()

    def number(wanted):
        free = [n for n in wanted if n not in used] or \
            [n for n in range(1, 1000) if n not in used]
        used.add(free[0])
        return free[0]

    def numbers(line):
        return [int(re.search(r"\d+", name).group())
                for name in line["_copies"] if _NUMBERED.match(name)]

    for line in sorted(found.disks, key=lambda line: not numbers(line)):
        line["n"] = number(numbers(line))
        if not line["file"]:
            item = now.get((line["source"], line["index"]))
            line["file"] = found._free_name(
                line["label"], item.ending if item else ".hdm")
    found.disks.sort(key=lambda line: line["n"])
