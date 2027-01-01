# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Titles in the menu of the desktop.

The entries are made by the folder menu/. Without it pc98run works as before
and makes none. An entry starts `pc98run --entry ID`. The title is then opened
from its private copy, so it also starts when the original files are gone.
"""

import contextlib
import os
import re
import subprocess
import sys

from . import (ask, detect, folders, images, manifest, player, profiles,
               siblings, titles, workdir)

HERE = os.path.dirname(os.path.abspath(__file__))
LAUNCHER = os.path.normpath(os.path.join(HERE, "..", "..", "bin", "pc98run"))
# beside pc98run when it is installed, or in the source code
PLACES = [os.path.normpath(os.path.join(HERE, *[os.pardir] * up, "menu"))
          for up in (2, 3)]
PREFIX = "axp98-pc98-"
LONG = 10                       # seconds: a title that ran so long is no error
STATE = "state"                 # section of the profile
MANY = 50                       # folders in the folder of one title


def load(options):
    """The part that writes the entries, or None."""
    if options.dry_run:
        return None
    for place in PLACES:
        if os.path.isdir(os.path.join(place, "axp98menu")):
            sys.path.append(place)
            try:
                from axp98menu.safe import Entries
                # A player that was named by hand is one that is being tested.
                return Entries("pc98", LAUNCHER, test=bool(
                    os.environ.get("AXP98_PC98PLAY") and player.find()))
            except Exception:           # pylint: disable=broad-except
                break
    return None


def name_of(title, program=""):
    """What the entry of a new title is called."""
    from axp98menu import names

    def stem(path):
        name = os.path.splitext(os.path.basename(path))[0]
        return names.repaired(name)[0]      # first, while it is still whole

    if title.root:                          # it has the name of its folder
        meant = not names.says_nothing(title.name) and \
            not names.is_general(title.name)
        above = _above(title.source, [program])
        if not above and (meant or names.says_nothing(stem(program))):
            return names.of_disks(title.name)
        return names.of_disks(stem(program), title.name, alone=True,
                              above=above)
    paths = [report.path for report in title.floppies or title.reports]
    if title.source not in paths:           # the private copy
        return names.of_disks(title.name)
    own = siblings.common_name([stem(path) + ".x" for path in paths]) or \
        stem(title.source)
    folder = os.path.dirname(title.source)
    if _names_no_title(folder):
        return names.of_disks(own)
    others = _others(folder, paths)
    alone = not others and not _holds_disks_below(folder)
    return names.of_disks(own, os.path.basename(folder), [
        stem(path) for path in others], alone, _above(
            folder, paths) if alone else "")


def _names_no_title(folder):
    """It is named after a person or a disk."""
    return folder in ("", "/", os.path.expanduser("~")) or \
        os.path.ismount(folder)


def _above(folder, paths):
    """The name of the next folder when this one holds one of several
    versions of a title, such as "Star Saga/Patched". Otherwise ""."""
    from axp98menu import names
    above, name = os.path.split(folder)
    if _names_no_title(folder) or _names_no_title(above):
        return ""
    if not names.is_version(name) and not any(
            names.is_version(other) and any(os.path.isfile(os.path.join(
                above, other, os.path.basename(path))) for path in paths)
            for other in _names_in(above)):
        return ""
    return os.path.basename(above)


def _names_in(folder):
    try:
        return os.listdir(folder)[:siblings.MAX_FILES]
    except OSError:
        return []


def _holds_disks_below(folder):
    """Do disk images lie in the folders of this folder? One with many
    folders is no folder of a single title, so they are not looked at."""
    below = [path for path in (os.path.join(folder, name)
                               for name in _names_in(folder))
             if os.path.isdir(path)]
    return len(below) > MANY or any(
        siblings.is_image_name(name) for path in below
        for name in _names_in(path))


def _others(folder, paths):
    """The disk images beside a title that belong to other titles."""
    try:
        found = [os.path.join(folder, name) for name in os.listdir(folder)
                 if siblings.is_image_name(name)]
    except OSError:
        return []
    sets = {siblings.split_name(path)[0] for path in paths} - {""}
    if len(found) > siblings.MAX_FILES:
        return found[:siblings.MAX_FILES]
    return [path for path in found if path not in paths and
            siblings.split_name(path)[0] not in sets and
            not any(siblings.are_versions(path, one) for one in paths)]


# ------------------------------------------------------- starting an entry

def title_id_of(ident):
    if not re.fullmatch(PREFIX + r"[a-z0-9-]+", ident):
        raise titles.TitleError("%s is not the ID of a PC-98 title" % ident)
    return ident[len(PREFIX):]


def open_title(options):
    """(title, its manifest or folders.Folder, its disks) as if the user had
    opened the files. A manifest of None: look for the title as usual."""
    title_id = title_id_of(options.entry)
    folder, profile = profiles.title_folder(title_id), \
        profiles.Profile(title_id)
    if not os.path.isdir(folder):
        raise LookupError(options.entry)
    saves = options.saves or profile.get("saves") or \
        profiles.common().get("saves", "auto")
    if not options.start and not profile.get("start"):
        options.start = profile.get("menu_start", section=STATE) or None
    try:
        known = manifest.load(title_id)
        kept = None if known and known.disks else \
            folders.load(title_id) or folders.Folder(title_id)
    except manifest.LaterVersion as error:
        raise titles.TitleError("%s was written by a later version of "
                                "pc98run" % error) from None
    name = profile.get("name", section="title") or title_id
    if not kept:
        return _from_disks(name, known, options, saves == "original")
    return _from_folder(name, kept, profile, saves, options), kept, []


def _from_disks(name, known, options, in_place):
    """`in_place`: the title saves into files of the user. When nobody knows
    into which, see Run.may_change_originals(), it uses its private copy."""
    lines = sorted((line for line in known.disks if not line.get("added")),
                   key=lambda line: (line.get("role") == manifest.HARD_DISK,
                                     line["n"]))
    has_copies = all(os.path.isfile(known.path_of(line)) for line in lines)
    in_place = in_place and bool(known.own or not has_copies or
                                 profiles.wants_originals(options))
    sources, notes = _own_files(name, known, manifest.only_places(lines), {
        path for line in lines if manifest.counts(line)
        for path in manifest.places(line)}) if in_place else (
        list(dict.fromkeys(map(manifest.place_of, lines))), [])
    if options.reset_saves or in_place or not has_copies:
        _must_be_there(name, sources)
        title = titles.from_paths(sources, False)
        title.name = name
        title.notes += notes
        return title, None, []
    opened = []
    for line in lines:
        path = known.path_of(line)
        report, image = detect.image(path), images.open_image(path)
        disk = image.hard_disk
        opened.append(manifest.Opened(
            report, 0, 1, line.get("role", manifest.DATA),
            line.get("label", name), line.get("container_sha256", ""),
            line["sectors_sha256"], os.path.splitext(path)[1],
            shape=(disk.sector_size, disk.sectors, disk.heads, disk.cylinders)
            if disk else (), line=line))
    title = titles.Title(name, sources[0], known.title_id,
                         reports=[disk.report for disk in opened])
    return title, known, opened


def _own_files(name, known, places, needed=()):
    """What the title saves into, or the only `places` where it was opened,
    and notes. It starts without a disk for saves that is gone, so one that
    is not `needed`, and the user may have another."""
    own, words = known.own or places, {**known.WORDS, "name": name}
    if not own:
        raise titles.TitleError(
            'pc98run does not know into which %(disks)s "%(name)s" saves. '
            "Open the %(disks)s, not the entry, once with --saves original"
            % words)
    there = list(filter(os.path.exists, own))
    gone = [path for path in own if path not in there]
    lost = [path for path in gone if path in needed or not there]
    if lost:
        raise titles.TitleError((
            '"%(name)s" saves into its own %(disks)s, and %(path)s is not '
            "there. Connect its drive, or open the %(disks)s once " + (
                "with --saves original. Then the entry works again"
                if there or not known.own else
                'at %(their)s new place and answer "Yes". Then the entry '
                "works again. If nothing is asked there, another program has "
                "written into %(them)s. Then start %(them)s once with --saves "
                "original --remember, which makes a new entry")) % {
                    **words, "path": lost[0]})
    has_user_disk = any(path not in needed for path in there)
    return there, [] if has_user_disk else [
        "%s is not there, so the title starts without this user disk" % path
        for path in gone]


def _from_folder(name, kept, profile, saves, options):
    source, root = profile.get("source", section="title"), kept.copy
    if saves == "original" and not kept.own and \
            not profiles.wants_originals(options):
        saves = "auto"                       # as in _from_disks()
    if saves == "auto" and os.path.isdir(kept.overlay):
        saves = profile.get("saves", section=STATE)      # see Run.own_saves()
    if saves == "original":
        (source,), _ = _own_files(name, kept, kept.only_places())
        root = source
    elif options.reset_saves or saves == "overlay" or \
            not os.path.isdir(root):
        _must_be_there(name, [source])
        root = source
    program = "" if profile.get("start") else \
        profile.get("menu_program", section=STATE)
    return titles.Title(name, source or root, kept.title_id, root=root,
                        program=program)


def _must_be_there(name, paths):
    for path in paths:
        if not path or not os.path.exists(path):
            raise titles.TitleError(
                '"%s" needs its original files, and %s is not there. Connect '
                "its drive, or open the file once at its new place. Then the "
                "entry works again" % (name, path or "one of them"))


# ----------------------------------------------------------- one start

class Entry:
    """The entry of the title that is started now."""

    def __init__(self, options):
        self.options, self.entries = options, load(options)
        self.facts = None
        if options.add and not options.dry_run and not self.entries:
            raise titles.TitleError(
                'the part of axp98 that makes menu entries is missing. It is '
                'the folder "menu", which has to lie beside the folder '
                '"pc98run". Take the whole folder of axp98')

    def settle(self, title, job):
        """Which name do the windows get, and will there be an entry?"""
        ident = PREFIX + job.title_id
        self.facts = self._facts(ident, title, job) if self.entries else None
        if self.facts and not self.options.add:
            if not self.entries.menu or not self.entries.menu.active:
                self.facts = None
        found = self.entries.find(ident) if self.entries else None
        if found and found["want"] == "shown" or self.facts and (
                not found or found["want"] == "gone"):
            job.app_id = ident
            # The window has the same name as the entry.
            job.name = self.entries.shown_name(self.facts or found)

    def _facts(self, ident, title, job):
        own = {"id": ident, "kind": "title", "named_by": "disk",
               "category": "Game", "path": title.source,
               "folder_name": os.path.basename(os.path.dirname(title.source))}
        if title.root:
            name = os.path.basename(job.program)
            if not self.options.add and (detect.HELPERS.match(name) or
                                         detect.is_installer(name)):
                return None
            own.update(drawing="dos", comment="DOS program", file=name)
        else:
            if not self.options.add and (
                    job.starts == detect.DATA or
                    detect.install_note(title.reports)):
                return None
            hard = any(report.hard_disk for report in title.reports)
            own.update(drawing="harddisk" if hard else "floppy",
                       comment="PC-98 title on disk images",
                       file=os.path.basename(title.source))
        own["name"] = name_of(title, job.program)
        own["start"] = [(STATE, "menu_start", self.options.start),
                        (STATE, "menu_program", title.program)]
        if title.root:
            # --platform answers a question, and the entry must not ask it.
            own["start"].append(("programs", job.program, job.platform))
        return own

    def wait(self, process, stopped):
        """Wait for the end. A title that has run for ten seconds, or that
        ended earlier without an error, gets its entry."""
        if self.facts:
            try:
                code = process.wait(LONG)
            except subprocess.TimeoutExpired:
                self.add()
            else:
                if not code and not stopped:
                    self.add()
                return code
        return process.wait()

    def add(self):
        facts, self.facts = dict(self.facts), None
        start = facts.pop("start")
        with contextlib.suppress(OSError, ValueError):
            # What the entry starts stays the same when another program of the
            # same folder is opened later.
            profile = profiles.Profile(facts["id"][len(PREFIX):])
            if not any(profile.get(key, section=STATE)
                       for section, key, _ in start if section == STATE):
                for section, key, value in start:
                    if value and not profile.get(key, section=section):
                        profile.set(key, value, section)
                profile.save()
        done = self.entries.add(facts, force=self.options.add)
        lines = self.entries.news()
        for line in lines:
            ask.tell(line)
        if not done and self.entries.trouble:
            # The title runs, so this is no reason to disturb anybody.
            ask.tell('"%s" got no entry in the menu: %s' % (
                facts["name"], self.entries.trouble),
                only_print=not self.options.add)
        elif self.options.add and not lines:
            ask.tell('"%s" is in your menu already.' %
                     self.entries.shown_name(facts) if done
                     else "the entry could not be made")
        return done


# --------------------------------------------------------------- the end

def gone(options):
    """The user clicked an entry whose title is not there any more."""
    entries = load(options)
    record = entries.find(options.entry) if entries else None
    name = record and (record.get("shown") or record["name"])
    text = "%s is no longer installed." % (
        '"%s"' % name if name else "This program")
    if options.no_ask or options.dry_run:
        raise titles.TitleError(text)
    ask.choose("pc98run", text, ["Remove from Menu"])
    if entries:
        entries.forget(options.entry)


def uninstall(options):
    """Take a title away. Its saves are kept in another folder."""
    title_id = title_id_of(options.entry)
    folder, profile = profiles.title_folder(title_id), \
        profiles.Profile(title_id)
    if not os.path.isdir(folder):
        gone(options)
        return
    entries = load(options)
    record = entries.find(options.entry) if entries else None
    name = entries.shown_name(record) if record else \
        profile.get("name", section="title") or title_id
    titles_ = os.path.dirname(folder)
    target = os.path.join(titles_, workdir.dated_name(titles_, "", "removed"))
    if not options.no_ask and ask.choose(
            name, 'Uninstall "%s"? Its entry goes away. The private copy '
            "with your saves is moved to %s. Your original files are not "
            "touched." % (name, target), ["Uninstall", "Cancel"]):
        raise ask.Cancelled("cancelled")
    work = workdir.Work(folder)
    work.lock()
    try:
        os.makedirs(target)
        os.rename(folder, os.path.join(target, title_id))
        if os.path.exists(profile.path):
            os.rename(profile.path, os.path.join(target, title_id + ".ini"))
    finally:
        work.unlock()
    if entries:
        entries.title_gone(options.entry)
        for line in entries.news():
            ask.tell(line)
