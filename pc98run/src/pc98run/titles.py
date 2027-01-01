# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Turn what the user opened into one title: a set of disks or a folder."""

import itertools
import os
import re
from dataclasses import dataclass, field

from . import detect, profiles, siblings

PROGRAMS = (".bat", ".exe", ".com")
_LIKELY = re.compile(r"^(?:GAME|START|GO|MAIN|PLAY|RUN|OP|OPEN)\.",
                     re.IGNORECASE)


class TitleError(Exception):
    """The files cannot be opened as a title. The text says why."""


@dataclass
class Title:
    name: str
    source: str                                   # shown and remembered
    title_id: str = ""                            # of disks: see library.py
    reports: list = field(default_factory=list)   # disk images, in order
    root: str = ""                                # or a folder
    program: str = ""                             # relative to root
    notes: list = field(default_factory=list)

    @property
    def floppies(self):
        return [report for report in self.reports if not report.hard_disk]

    @property
    def starts(self):
        for kind in (detect.DOS, detect.LOADER, detect.NEEDS_DOS):
            if any(report.starts == kind for report in self.reports):
                return kind
        return detect.DATA


def from_paths(paths, with_siblings=True):
    paths = [os.path.abspath(path) for path in paths]
    for path in paths:
        if not os.path.exists(path):
            raise TitleError("%s does not exist" % path)
        if not os.path.isfile(path) and not os.path.isdir(path):
            raise TitleError("%s is not a normal file" % path)
    if len(paths) == 1 and os.path.isdir(paths[0]):
        return _from_folder(paths[0], with_siblings)
    if any(os.path.isdir(path) for path in paths):
        raise TitleError("open one folder at a time")
    programs = [path for path in paths if path.lower().endswith(PROGRAMS)]
    if programs:
        if len(paths) > 1:
            raise TitleError("open one program at a time, or several disks")
        return _from_program(programs[0])
    return _from_images(paths, with_siblings)


# ------------------------------------------------------------------- disks

def _from_images(paths, with_siblings):
    cache, notes = {}, []

    def report(path):
        if path not in cache:
            try:
                cache[path] = detect.image(path)
            except detect.ImageError as error:
                cache[path] = error
        return cache[path]

    def kind(path):
        found = report(path)
        return "" if isinstance(found, Exception) else found.starts

    chosen = []
    for path in paths:
        found = report(path)
        if isinstance(found, Exception):
            raise TitleError("%s: %s" % (os.path.basename(path), found))
        if path not in chosen:
            chosen.append(path)
    floppies = [path for path in chosen if not report(path).hard_disk]
    notes += _versions_together(floppies)
    if with_siblings and floppies:
        extra, left_out = [], []
        for path in floppies:
            found = siblings.find(path, lambda p: kind(p) == detect.DOS,
                                  left_out)
            extra += [p for p in found if p not in chosen + extra
                      and not isinstance(report(p), Exception)
                      and not report(p).hard_disk]
        extra = siblings.one_version(floppies, extra, left_out)
        if extra and len(floppies) == 1:
            # One disk was opened: put the whole set in its natural order.
            floppies = siblings.order(floppies + extra)
        else:
            floppies += extra               # keep the user's own order first
        if extra:
            notes.append("found %d more disk%s of this title"
                         % (len(extra), "" if len(extra) == 1 else "s"))
        notes += _left_out([p for p in left_out if p not in chosen + extra])
        if len(paths) == 1:
            floppies = siblings.bootable_first(
                floppies, lambda p: kind(p) in (detect.DOS, detect.LOADER))
    ordered = floppies + [p for p in chosen if report(p).hard_disk]
    reports = [report(path) for path in ordered]
    first = ordered[0]
    name = siblings.common_name(floppies or ordered)
    if len(name) < 4:
        name = os.path.basename(os.path.dirname(first)) or name
    return Title(name, first, reports=reports, notes=notes)


def _versions_together(paths):
    """The user named two versions of one disk. That is allowed."""
    for first, second in itertools.combinations(paths, 2):
        if siblings.are_versions(first, second, paths):
            return ["%s and %s look like two versions of one disk. Opened "
                    "together they are a title of their own, with its own "
                    "saves" % (os.path.basename(first),
                               os.path.basename(second))]
    return []


def _left_out(paths):
    if not paths:
        return []
    more = len(paths) - 1
    return ["left out: %s%s, because it looks like another version of a disk "
            "in this set. To use it, open that file instead" % (
                os.path.basename(paths[0]),
                " and %d more" % more if more else "")]


# ----------------------------------------------------------------- folders

def program_files(root, depth=3):
    """Programs below a folder, shallow ones first, as paths with /."""
    found, level = [], [""]
    for _ in range(depth + 1):
        deeper = []
        for prefix in level:
            try:
                entries = sorted(os.scandir(os.path.join(root, prefix)),
                                 key=lambda entry: entry.name.lower())
            except OSError:
                continue
            for entry in entries:
                name = prefix + entry.name
                # Not entry.is_dir(), which fails at a link to itself.
                if os.path.isdir(entry.path):
                    deeper.append(name + "/")
                elif entry.name.lower().endswith(PROGRAMS) and \
                        os.path.isfile(entry.path):
                    found.append(name)
        level = deeper[:200]
    return found


def _from_folder(folder, with_siblings):
    found = program_files(folder)
    disks = [os.path.join(folder, name) for name in sorted(os.listdir(folder))
             if siblings.is_image_name(name)]
    if disks and not any("/" not in name for name in found):
        readable = []
        for path in disks:
            try:
                readable.append(detect.image(path))
            except detect.ImageError:
                continue
        if readable:
            rank = {detect.DOS: 0, detect.LOADER: 1}
            # A hard disk image is an installed copy: no disk changes needed.
            best = min(readable, key=lambda r: (
                rank.get(r.starts, 2), not r.hard_disk))
            return _with_unused(_from_images([best.path], with_siblings),
                                readable, with_siblings)
    if not found:
        raise TitleError("no DOS program and no disk image was found in %s"
                         % folder)
    top = min(name.count("/") for name in found)
    first = [name for name in found if name.count("/") == top]
    places = {name.rpartition("/")[0] for name in first}
    if len(places) == 1:
        # Everything is in one folder: make that the root, as on the disk.
        below = places.pop()
        root = os.path.join(folder, below) if below else folder
        return _folder_title(root, os.path.basename(folder), "")
    return _folder_title(folder, os.path.basename(folder), "")


def _with_unused(title, readable, with_siblings):
    """Tell about disk images in the folder that are not in the title."""
    known = [report.path for report in title.reports]
    other = [report for report in readable if report.path not in known and
             not any(siblings.are_versions(report.path, path)
                     for path in known)]
    names = [os.path.basename(report.path) for report in other]
    if names and with_siblings:
        title.notes.append(
            "not used from this folder: %s%s. The names do not show that they "
            "belong to %s. To use several disks, name all of them" % (
                ", ".join(names[:5]), " and %d more" % (len(names) - 5)
                if len(names) > 5 else "", os.path.basename(title.source)))
    return title


def _from_program(path):
    folder, name = os.path.split(path)
    return _folder_title(folder, os.path.splitext(name)[0]
                         if len(os.path.basename(folder)) < 2
                         else os.path.basename(folder), name)


def _folder_title(root, name, program):
    parts = []
    for item in program_files(root):
        try:
            parts += [item, os.path.getsize(os.path.join(root, item))]
        except OSError:
            continue
    return Title(name, root, profiles.make_id(name, *parts), root=root,
                 program=program)


# ----------------------------------------------------- choosing what to run

def _split_command(command):
    """`A:\\GAME\\X.EXE /P` -> ("GAME/X.EXE", "/P")"""
    words = command.replace("\\", "/").split(None, 1)
    if not words:
        return "", ""
    return re.sub(r"^\w:", "", words[0]).lstrip("/"), \
        words[1] if len(words) > 1 else ""


def _look_up(name, names):
    """Find a program the way DOS does: any case, .COM then .EXE then .BAT."""
    upper = {item.upper(): item for item in names}
    for ending in ("", ".COM", ".EXE", ".BAT"):
        if name.upper() + ending in upper:
            found = upper[name.upper() + ending]
            if found.lower().endswith(PROGRAMS):
                return found
    return ""


def suggest(names, command="", title=""):
    """Choose the program to start.

    Returns (program, arguments, reason) or ("", "", candidates) when a
    person has to choose."""
    programs = [name for name in names if name.lower().endswith(PROGRAMS)]
    name, arguments = _split_command(command)
    found = _look_up(name, programs) if name else ""
    if found:
        return found, arguments, "the title's own start-up files say so"

    def base(path):
        return path.rpartition("/")[2]

    usable = [name for name in programs if not detect.HELPERS.match(base(name))
              and not detect.is_installer(name)
              and base(name).upper() != "AUTOEXEC.BAT"]
    level = min((name.count("/") for name in usable), default=0)
    near = [name for name in usable if name.count("/") == level]
    if len(near) == 1:
        return near[0], "", "it is the only program"
    batches = [name for name in near if name.lower().endswith(".bat")]
    if len(batches) == 1:
        return batches[0], "", "it is the only batch file"
    plain = re.sub(r"[^A-Z0-9]", "", title.upper())
    for test in (lambda n: _LIKELY.match(base(n)),
                 lambda n: len(plain) > 2 and
                 plain.startswith(os.path.splitext(base(n))[0].upper()) and
                 len(base(n)) > 6):
        hits = [name for name in near if test(name)]
        if len(hits) == 1:
            return hits[0], "", "its name fits"
    return "", "", near or programs


def folder_command(root):
    """What CONFIG.SYS and AUTOEXEC.BAT in a folder would start."""
    texts = {}
    for name in os.listdir(root):
        if name.upper() in ("CONFIG.SYS", "AUTOEXEC.BAT") and \
                os.path.isfile(os.path.join(root, name)):
            try:
                with open(os.path.join(root, name), "rb") as handle:
                    texts[name.upper()] = handle.read(65536).split(
                        b"\x1a")[0].decode("cp932", "replace")
            except OSError:
                continue
    return detect.start_command(texts.get("CONFIG.SYS", ""),
                                texts.get("AUTOEXEC.BAT", ""))
