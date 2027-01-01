# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
# Licensed under LGPL-2.1-or-later.
"""Which title does a folder with a program belong to?

A folder is known by its files and by its place. Its name and its programs
are not enough: an original and its translation often differ only in their
data files, and nothing of a Japanese name is left in an id.

    the same place                                    the same title
    the same place, but most files are gone, and
        the program that was started is gone or
        changed as well                               ask
    the same files, under any name in any place       the same title
    some files differ, and the known folder
        is still there                                two titles
        is not there                                  ask

What the original held when the private copy was made is kept beside the saves
in `folder.json`. Titles of older versions have no such file. Of them only the
place and the names and sizes of the programs are known, so pc98run asks when
such a title may be meant and is not at its old place.

`find()` only reads, like the one in library.py, and uses its questions.
"""

import contextlib
import hashlib
import json
import os
import re
import stat
import time
from dataclasses import dataclass

from . import library, manifest, profiles, siblings, workdir

NAME, FORMAT = "folder.json", 1
PROGRAMS = (".bat", ".exe", ".com")
ASK, SAME, HERE = library.ASK, library.SAME, library.SAME + 1
_SUM = re.compile(r"-([0-9a-f]{12})(?:-\d+)?$")     # in an id: the programs
_SAME_TIME = 2 * 10 ** 9                      # some drives count in 2 seconds
EQUAL, OTHER, UNSURE = "equal", "other", "unsure"


class Look:
    """The files that are in a folder now: {name: [size, time, check sum]}.
    The check sum is empty until somebody needs it. Of a very large folder
    only the first files are looked at."""

    def __init__(self, root):
        self.root = os.path.realpath(root)
        self.files = _files(root)
        self.is_small = len(self.files) <= workdir.COPY_FILES and \
            sum(entry[0] for entry in self.files.values()) <= \
            workdir.COPY_LIMIT

    def sum(self, name):
        """Empty when the file cannot be read."""
        entry = self.files[name]
        if not entry[2]:
            with contextlib.suppress(OSError):
                entry[2] = manifest.file_sum(os.path.join(self.root, name))
        return entry[2]

    @property
    def mark(self):
        """A short sign for these names and sizes."""
        return hashlib.sha256("\0".join(
            "%s\0%d" % (name, entry[0]) for name, entry in
            sorted(self.files.items())).encode(
                "utf-8", "surrogateescape")).hexdigest()[:16]

    @property
    def total(self):
        """The same with check sums, or empty when that takes too long."""
        return self.mark + hashlib.sha256(json.dumps(sorted(
            (name, self.sum(name)) for name in self.files)).encode()
                                          ).hexdigest() \
            if self.is_small else ""

    def summed(self):
        """All files, with check sums unless reading them takes too long."""
        if self.is_small:
            for name in self.files:
                self.sum(name)
        return {name: list(entry) for name, entry in self.files.items()}

    def compare(self, name, known, by_time=False):
        """One file with what was known of it. `by_time`: a file with the same
        size and time was not changed."""
        now = self.files[name]
        if now[0] != known[0]:
            return OTHER
        if by_time and now[1] == known[1]:
            return EQUAL
        if known[2]:
            found = self.sum(name)
            return UNSURE if not found else \
                EQUAL if found == known[2] else OTHER
        return EQUAL if abs(now[1] - known[1]) <= _SAME_TIME else UNSURE


def _files(root):
    """What `Work.copy_folder()` copies, in an order that is always equal."""
    found, open_ = {}, [""]
    while open_ and len(found) <= workdir.COPY_FILES:
        folder = open_.pop()
        try:
            entries = sorted(os.scandir(os.path.join(root, folder)),
                             key=lambda entry: entry.name)
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir():
                    if not entry.is_symlink():
                        open_.append(folder + entry.name + "/")
                    continue
                info = entry.stat()
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                found[folder + entry.name] = [info.st_size, info.st_mtime_ns,
                                              ""]
    return found


# --------------------------------------------------------------- the titles

class Folder(manifest.OwnFiles):
    """A title that is a folder, and what is known about its original."""
    # For questions and messages, see library.py.
    PART, THESE, THEY = "file", "this folder", "It gets saves of its own"
    CLAUSE = "This folder has got"
    WORDS = {"disks": "folder", "one": "the folder", "are": "is",
             "yours": "this folder is not", "They": "It is",
             "them": "it", "their": "its", "copy": "a private folder"}
    disks = ()

    def __init__(self, title_id, data=None):
        self.title_id = title_id
        self.folder = profiles.title_folder(title_id)
        self.copy = os.path.join(self.folder, "drive_c")
        self.overlay = os.path.join(self.folder, "overlay")
        self.data = data or {"format": FORMAT, "title": title_id,
                             "own": [], "places": [], "files": {}}
        self.is_old = data is None           # there is no good file yet

    @property
    def files(self):
        return self.data["files"]

    @property
    def programs(self):
        """A check sum of the names and sizes of the programs."""
        found = _SUM.search(self.title_id)
        return found.group(1) if found else ""

    @property
    def place(self):
        """Where the original was the last time."""
        return max(self.data["places"], key=lambda place: place["at"],
                   default={"path": ""})["path"]

    @property
    def origin(self):
        return " from " + self.place if self.place else ""

    def save(self):
        """Only for the holder of the title's lock. A start that changes
        nothing here needs no room on the drive."""
        path = os.path.join(self.folder, NAME)
        text = json.dumps({key: value for key, value in self.data.items()
                           if value or key not in ("unsure", "not_asked")},
                          indent=1) + "\n"
        if self.is_old and os.path.lexists(path):
            os.rename(path, os.path.join(self.folder, workdir.dated_name(
                self.folder, NAME, "damaged")))
        elif workdir.Work(self.folder).read(NAME) == text:
            return
        profiles.write_whole(path, text)
        self.is_old = False

    def settle_own(self):
        """Once, for a list of an older version. When the folder was opened at
        several places, or a private one may hold saves too, nobody knows."""
        profile = library._profile(self.title_id)
        self.data["own"] = self.only_places() if profile and \
            profile.get("saves") == "original" and not any(
                map(os.path.isdir, (self.copy, self.overlay))) else []
        return self

    # ---- places

    def only_places(self):
        """The folder, or [] when it was opened at several places."""
        places = [place["path"] for place in self.data["places"]]
        return places if len(places) == 1 else []

    def claim(self, root):
        """When this title was last chosen for this place, or None."""
        return next((place["at"] for place in self.data["places"]
                     if place["path"] == root), None)

    def is_sure(self, root):
        """Is the place enough to know the title, also when files change?"""
        return any(place["path"] == root and place.get("sure")
                   for place in self.data["places"])

    def was_told(self, look):
        """The user said that these files, in this place, are the title."""
        return any(place["path"] == look.root and
                   place.get("told") == look.mark
                   for place in self.data["places"])

    def take_place(self, root, sure, told=""):
        """`sure`: this place was not found by its files. A place that the
        folder has left is forgotten, but a drive can also be unplugged."""
        self.data["places"] = [
            place for place in self.data["places"] if place["path"] != root
            and (os.path.isdir(place["path"]) or
                 not os.path.isdir(os.path.dirname(place["path"])))] + [
            {"path": root, "at": time.time(), "sure": sure}]
        if told:
            self.data["places"][-1]["told"] = told

    def others(self, root):
        """Other places where the original still is."""
        programs = [name for name in self.files
                    if name.lower().endswith(PROGRAMS)]
        return [place["path"] for place in self.data["places"]
                if place["path"] != root and os.path.isdir(place["path"]) and
                (not programs or any(os.path.isfile(os.path.join(
                    place["path"], name)) for name in programs))]

    # ---- the original, and what became of it

    def start_from(self, look):
        """The private copy was made of these files just now, or there is
        none and the title uses them where they are."""
        if self.claim(look.root) is not None:
            for name in self.files.keys() & look.files.keys():
                if self.files[name][:2] == look.files[name][:2]:
                    look.files[name][2] = self.files[name][2]
        self.data["files"] = look.summed()
        self.data.pop("unsure", None)

    def complete(self, look):
        """Add check sums that an interrupted start has not made."""
        for name, known in self.files.items() if look.is_small else ():
            if not known[2] and name in look.files and \
                    look.files[name][:2] == known[:2]:
                known[2] = look.sum(name)

    def compared(self, look):
        """{name: OTHER or UNSURE} for every file that is new, changed, gone
        or cannot be compared since `start_from()`."""
        by_time = self.claim(look.root) is not None
        found = {name: OTHER for name in self.files.keys() ^
                 look.files.keys()}
        for name in self.files.keys() & look.files.keys():
            how = look.compare(name, self.files[name], by_time)
            if how != EQUAL:
                found[name] = how
        return found

    def is_like(self, look, differ, here):
        """Is it probable that this is only a changed form of the original?
        Drivers for sound are the same in many titles, so one equal program
        says nothing, unless it is the one that was started here."""
        if not self.files:
            return self.programs == look.programs
        both = self.files.keys() & look.files.keys()
        started = self.data.get("program")
        if here:
            return 2 * len(both) >= len(self.files) or \
                started in both and started not in differ
        kept = [name for name in both if name not in differ or
                self.files[name][0] == look.files[name][0]]
        return 2 * len(kept) >= len(self.files) or \
            self.programs == look.programs

    def changed(self):
        """What the title has changed, made or deleted: these are saves."""
        return self.changed_copy() + self.changed_overlay()

    def changed_overlay(self):
        return list(_files(self.overlay))

    def changed_copy(self):
        if not os.path.isdir(self.copy):
            return []
        now = Look(self.copy)
        return [name for name in self.files.keys() | now.files.keys()
                if name not in now.files or name not in self.files or
                now.compare(name, self.files[name], True) != EQUAL]

    def last_written(self):
        """When a save was last written, or 0."""
        return max((os.stat(path).st_mtime for path in (
            os.path.join(folder, name) for name in self.changed()
            for folder in (self.copy, self.overlay)) if os.path.isfile(path)),
            default=0)

    def put_aside(self):
        """Folders with older copies that --reset-saves left here."""
        if not os.path.isdir(self.folder):
            return []
        return sorted(os.path.join(self.folder, name)
                      for name in os.listdir(self.folder)
                      if name.startswith(("drive_c.old-", "overlay.old-")))


def _is_good(data):
    def is_entry(entry):
        return isinstance(entry, list) and len(entry) == 3 and \
            isinstance(entry[0], int) and isinstance(entry[1], int) and \
            isinstance(entry[2], str)

    def is_place(place):
        return isinstance(place, dict) and \
            isinstance(place.get("path"), str) and \
            isinstance(place.get("at"), (int, float))

    return isinstance(data, dict) and \
        isinstance(data.get("places"), list) and \
        isinstance(data.get("files"), dict) and \
        isinstance(data.get("not_asked", []), list) and \
        manifest._is_list(data, "own", manifest._is_text) and \
        isinstance(data.get("program", ""), str) and \
        isinstance(data.get("own_files", ""), str) and \
        all(map(is_place, data["places"])) and \
        all(map(is_entry, data["files"].values()))


def load(title_id):
    """The title, or None when it is no folder. manifest.LaterVersion when
    this version cannot read it."""
    found, data = Folder(title_id), None
    path = os.path.join(found.folder, NAME)
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        if os.path.exists(os.path.join(found.folder, manifest.NAME)):
            return None
    except (OSError, ValueError, RecursionError):
        pass
    if isinstance(data, dict) and isinstance(data.get("format"), int) and \
            data["format"] > FORMAT:
        raise manifest.LaterVersion(path)
    if _is_good(data):
        found = Folder(title_id, data)
        return found if "own" in data else found.settle_own()
    # A title of an older version, or the file is damaged.
    profile = library._profile(title_id)
    source = profile.get("source", section="title") if profile else ""
    if not os.path.isdir(found.copy) and not os.path.isdir(found.overlay) \
            and not os.path.isdir(source) and (
                not source or siblings.is_image_name(source) or
                os.path.isdir(os.path.join(found.folder, "media"))):
        return None
    if source:
        found.data["places"] = [{"path": os.path.realpath(source), "at": 0,
                                 "sure": True}]
    return found if os.path.lexists(path) else found.settle_own()


# ---------------------------------------------------------------- comparing

@dataclass
class Fit:
    title: Folder
    rank: int                                # ASK, SAME or HERE
    text: str = ""                           # the question
    note: str = ""                           # a message when it is chosen


def _question(title):
    return ("Is this the title that you have started before%s? The folders "
            "are like each other, but some files are not the same%s." % (
                title.origin, "" if os.path.isdir(title.place) else
                ", and that folder is not there now"))


def _compare_old(title, look, here):
    """A title without a list of its original files. It gets one now, and it
    is saved when the title is started."""
    if not here and title.programs != look.programs:
        return None
    if not title.data["places"]:
        return Fit(title, SAME)              # its profile is damaged, and the
        #                                      start will say that
    if not here and os.path.isdir(title.place):
        title.data["files"] = Look(title.place).summed()
        return Fit(title, ASK, _question(title)) if title.compared(look) \
            else Fit(title, SAME)
    # Only the private copy is left. What differs there can be a save, or the
    # copy was made from another version of the title.
    title.data["files"], differ = look.summed(), []
    if os.path.isdir(title.copy):
        copy = Look(title.copy)
        differ = [name for name, known in look.files.items()
                  if name not in copy.files or
                  copy.compare(name, known) != EQUAL]
        title.data["unsure"] = bool(differ)
    if not here:
        return Fit(title, ASK, _question(title)) if differ or \
            not os.path.isdir(title.copy) else Fit(title, SAME)
    return Fit(title, HERE, note="%s differ%s from the private copy of this "
               "title. The title itself can have changed them. If this folder "
               "is another version of the title, --choose-saves can give it "
               "saves of its own" % (count(differ, look.root), "s" if len(
                   differ) == 1 else "") if differ else "")


def count(names, root):
    """`3 files in /games/saga, such as STORY.DAT,`"""
    return "%d file%s in %s, %s%s," % (
        len(names), "" if len(names) == 1 else "s", root,
        "" if len(names) == 1 else "such as ", min(names))


def compare(title, look, here):
    """How well a folder fits a title, or None when it is another one.
    `here`: this title was the last one that was chosen for this place."""
    if not title.files:
        return _compare_old(title, look, here)
    differ, others = title.compared(look), title.others(look.root)
    left = title.data.get("own_files", "")       # in its own folder
    if not differ or left.startswith(look.mark) and left == look.total:
        return Fit(title, HERE if here else SAME)
    is_like = title.is_like(look, differ, here)
    if here:
        if title.was_told(look) or is_like and (
                title.is_sure(look.root) or title.owns(look.root) or
                not others):
            return Fit(title, HERE)
        return Fit(title, ASK, "The files in %s are not the same as before. "
                   "Is this still the title that you started then? \"Yes\" "
                   "goes on with its saves and its private copy of the "
                   "folder." % look.root)
    if OTHER not in differ.values() or is_like and not others or \
            title.data.get("unsure") and title.programs == look.programs:
        return Fit(title, ASK, _question(title))
    return None


def _offer(title, look):
    """--choose-saves also offers a title that looks like another version."""
    return Fit(title, ASK) if title.is_like(
        look, title.compared(look), False) else None


# ------------------------------------------------------------- the decision

def _titles(notes):
    for title_id in library._known_titles():
        try:
            found = load(title_id)
        except manifest.LaterVersion as error:
            notes.append(library.LATER % error)
            continue
        if found:
            yield found


def find(title, look, answers, choose_again=False):
    """The title for this folder, as library.Found. The caller holds the
    short lock, or writes nothing."""
    look.programs = _SUM.search(title.title_id).group(1)
    notes, root = [], look.root
    known = list(_titles(notes))
    owner = max((one for one in known if one.claim(root) is not None),
                key=lambda one: (one.claim(root),
                                 one.title_id == title.title_id),
                default=None)
    fits = [fit for fit in (compare(one, look, one is owner) or
                            choose_again and _offer(one, look)
                            for one in known) if fit]
    chosen = _choose(fits, known, root, answers, choose_again, notes)
    if isinstance(chosen, Fit):
        was_asked = choose_again or chosen.rank == ASK
        if chosen.title is not owner or was_asked:
            chosen.title.take_place(root, was_asked,
                                    look.mark if was_asked else "")
        if choose_again:
            chosen.title.data["not_asked"] = []            # it was asked now
        if chosen.note:
            notes.append(chosen.note)
        return library.Found(chosen.title, False, notes)
    new = Folder(library.free_id(title.title_id))
    new.take_place(root, True)
    new.data["files"] = {name: list(entry)
                         for name, entry in look.files.items()}
    if chosen == library.UNASKED:
        new.data["not_asked"] = [fit.title.title_id for fit in fits
                                 if fit.rank == ASK]
    return library.Found(new, True, notes)


def _choose(fits, known, root, answers, choose_again, notes):
    """The Fit for this folder, NEW or UNASKED."""
    fits = sorted(fits, key=lambda fit: -fit.title.last_written())
    if choose_again:
        if fits:
            return library._ask(fits, answers, True,
                                "Which saves belong to this folder?")
        notes.append("there are no other saves for this folder")
        return library.NEW
    here = next((fit for fit in fits if fit.rank == HERE), None)
    if here:
        open_ = [Fit(one, ASK, _question(one)) for one in known
                 if one.title_id in here.title.data.get("not_asked", [])]
        return library._ask_later(here, open_, answers, notes,
                                  open_[0].text) if open_ else here
    same = [fit for fit in fits if fit.rank == SAME]
    if len(same) > 1:
        saved = [fit for fit in same if fit.title.changed()]
        if len(saved) > 1:
            return library._ask(saved, answers, False, (
                "This folder was started as more than one title, and each "
                "has saves of its own. Which one is to be used? The others "
                "are kept."))
        same = saved or same
        notes.append("this folder was known as more than one title; %s is "
                     "used, because %s. The others are kept" % (
                         same[0].title.title_id, "only this one has saves"
                         if saved else "none has saves"))
    if same:
        others = same[0].title.others(root)
        if others:
            notes.append("the files are the same as in %s, so this is the "
                         "same title. --choose-saves can give this folder "
                         "saves of its own" % others[-1])
        return same[0]
    maybe = [fit for fit in fits if fit.rank == ASK]
    return library._ask(maybe, answers, True, maybe[0].text, notes) \
        if maybe else library.NEW
