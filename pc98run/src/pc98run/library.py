# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
# Licensed under LGPL-2.1-or-later.
"""Which title do these disks belong to?

A title is known by its set of disks, not by one of them, because a patched
and an unpatched version of one game share the disks that the patch left
alone:

    the same disks                                    the same title
    one set contains the other, and a shared disk
        was opened from the same place before         the same title
    one set contains the other, from another place    ask
    a file at the same place has other contents now   ask
    each set has a disk that the other lacks          two titles

`find()` only reads. It returns what is to be done, or raises Question when a
person has to decide. No save is ever joined with another or deleted.
"""

import configparser
import contextlib
import fcntl
import os
import time
from dataclasses import dataclass, field

from . import manifest, profiles, workdir

ASK, PART, SAME = 1, 2, 3                 # how well a title fits
NEW, UNASKED = "new", "unasked"           # no title fits, or nobody could say
NOBODY = None                             # the answer when nobody can be asked


class Question(Exception):
    """A person has to choose. `find()` is called again with the answer."""

    def __init__(self, key, text, choices, can_wait=False):
        super().__init__(text)
        self.key, self.text, self.choices = key, text, choices
        self.can_wait = can_wait          # there is a safe way without answer


@dataclass
class Fit:
    title: manifest.Manifest
    rank: int
    pairs: dict                           # place in `opened` -> disk
    replaced: str = ""                    # name of a file with other contents


@dataclass
class Found:
    title: manifest.Manifest
    is_new: bool = False
    notes: list = field(default_factory=list)
    asides: list = field(default_factory=list)      # (from, to), to rename


@contextlib.contextmanager
def short_lock():
    """Held while a title is searched and its folder is made, so that two
    starts at the same moment cannot make two folders for one title."""
    folder = os.path.dirname(profiles.title_folder("x"))
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, ".lock"), "a", encoding="ascii") as handle:
        end = time.monotonic() + 60
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > end:
                    raise workdir.WorkError(
                        "another start of pc98run does not end") from None
                time.sleep(0.05)
        yield


# --------------------------------------------------------------- comparing

def _pair(disks, opened):
    """Find each opened disk in the list: by content, then by its place when
    the content may have changed."""
    pairs, left = {}, list(disks)

    def match(test):
        for number, item in enumerate(opened):
            for line in left if number not in pairs else ():
                if test(item, line):
                    pairs[number] = line
                    left[:] = [other for other in left if other is not line]
                    break

    match(lambda item, line: manifest.is_same(item, line) and
          manifest.is_at(item, line))
    match(lambda item, line: manifest.is_same(item, line) and
          item.label == line.get("label"))
    # Two blank disks are equal, but they are not one disk.
    match(lambda item, line: manifest.is_same(item, line) and
          item.counts and manifest.counts(line))
    match(lambda item, line: manifest.is_at(item, line) and (
        line.get("in_place") or line.get("same_place") or
        not item.counts or not manifest.counts(line)))
    return pairs, left


def _may_be(item, line):
    """Other contents at the same place, or an unknown original of the same
    name."""
    return manifest.is_at(item, line) or manifest.is_unknown(line) and \
        item.index == line["index"] and \
        item.label in (line.get("label"), manifest.plain_name(line["source"]))


def compare(title, opened):
    """How well these disks fit a title, or None when they are another one."""
    pairs, left = _pair(title.disks, opened)
    for number, line in pairs.items():
        if manifest.is_unknown(line):         # now it is known again
            line["sectors_sha256"] = opened[number].sectors
            line["container_sha256"] = opened[number].container
    if not any(item.counts for item in opened):
        # Only blank or user disks: nothing but the place tells the title.
        good = pairs and (len(pairs) == len(opened) or not left) and all(
            manifest.is_at(opened[n], line) for n, line in pairs.items())
        return Fit(title, PART, pairs) if good else None
    left = [line for line in left if manifest.counts(line)]
    new = [item for number, item in enumerate(opened)
           if number not in pairs and item.counts]
    shared = [(opened[n], line) for n, line in pairs.items()
              if manifest.BLANK not in (opened[n].role, line.get("role")) and
              (opened[n].counts or manifest.counts(line))]
    if shared and not (left and new):
        if not left and not new:
            return Fit(title, SAME, pairs)
        return Fit(title, PART if any(manifest.is_at(*both) for both in shared)
                   else ASK, pairs)
    maybe = [(item, line) for item in new for line in left
             if _may_be(item, line)]
    if maybe and (all(any(item is one for one, _ in maybe) for item in new) or
                  all(any(line is one for _, one in maybe) for line in left)):
        return Fit(title, ASK, pairs, os.path.basename(maybe[0][0].path)
                   if manifest.is_at(*maybe[0]) else "")
    return None


# --------------------------------------------------------------- searching

def _known_titles():
    """Every title id that has a folder or a profile."""
    found = set()
    for folder, ending in (
            (os.path.dirname(profiles.title_folder("x")), ""),
            (os.path.join(profiles.config_home(), "titles"), ".ini")):
        with contextlib.suppress(OSError):
            found |= {name[:len(name) - len(ending)]
                      for name in os.listdir(folder)
                      if name.endswith(ending) and name[0] != "."}
    return sorted(found)


def _profile(title_id):
    """None when the file is damaged. That is only told when the title is
    started."""
    try:
        return profiles.Profile(title_id)
    except configparser.Error:
        return None


def _titles(notes, dry):
    for title_id in _known_titles():
        folder = profiles.title_folder(title_id)
        try:
            found = manifest.load(title_id)
            if not found and not any(os.path.isdir(os.path.join(folder, name))
                                     for name in ("drive_c", "overlay")):
                found = manifest.from_old_folder(title_id, _profile(title_id))
                if found and not dry and manifest.is_clear(found) and \
                        not os.path.lexists(os.path.join(folder,
                                                         manifest.NAME)):
                    found.save()           # reading them all takes seconds
        except manifest.LaterVersion as error:
            notes.append("%s was written by a later version of pc98run and "
                         "is left alone. Saves in that folder are not used"
                         % error)
            continue
        except OSError as error:
            notes.append("%s could not be read: %s" % (folder, error))
            continue
        if found and found.disks:
            yield found


def _date(seconds):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(seconds))


def _describe(title):
    changed, written = len(title.changed()), title.last_written()
    profile = _profile(title.title_id)
    return '"%s": %s%s (folder %s)' % (
        profile and profile.get("name", section="title") or title.title_id,
        "%d disk%s with changes" % (changed, "" if changed == 1 else "s")
        if changed else "nothing saved",
        ", last written " + _date(written) if written else "", title.title_id)


def _ids(fits):
    return [fit.title.title_id for fit in fits]


def _set_of(opened):
    """What is remembered when a title was chosen for these disks."""
    return sorted(item.sectors for item in opened if item.counts) or \
        sorted("%s %d" % (item.path, item.index) for item in opened)


def _choose(fits, disks, answers, choose_again, notes):
    """The Fit for these disks, NEW or UNASKED."""
    fits = sorted(fits, key=lambda fit: -fit.title.last_written())
    sure = [fit for fit in fits if fit.rank > ASK]
    if choose_again:
        may_be_new = not any(fit.rank == SAME for fit in fits)
        if len(fits) + may_be_new > 1:
            return _ask(fits, answers, may_be_new,
                        "Which saves belong to these disks?")
        notes.append("there are no other saves for these disks")
    before = [fit for fit in sure if fit.title.chosen_for(disks)]
    if before:
        sure = [max(before, key=lambda fit: fit.title.chosen_for(disks))]
    if len(sure) > 1:
        # Version 0.1.0 could make several titles from one set of disks.
        saved = [fit for fit in sure if fit.title.changed()]
        if len(saved) > 1:
            return _ask(saved, answers, False, "These disks were started as "
                        "more than one title, and each has saves of its own. "
                        "Which one is to be used? The others are kept.")
        chosen = saved[0] if saved else max(sure, key=lambda fit: (
            fit.rank, len(fit.pairs)))
        notes.append("these disks were known as %d titles; %s is used, %s. "
                     "The others are kept" % (
                         len(sure), chosen.title.title_id, "because only "
                         "this one has saves" if saved else "none has saves"))
        return chosen
    if sure:
        chosen = sure[0]
        open_ = [fit for fit in fits if fit.title.title_id in
                 chosen.title.data.get("not_asked", [])]
        return _ask_later(chosen, open_, answers, notes) if open_ else chosen
    maybe = [fit for fit in fits if fit.rank == ASK]
    return _ask(maybe, answers, True, _maybe_text(maybe), notes) \
        if maybe else NEW


def _maybe_text(fits):
    replaced = next((fit.replaced for fit in fits if fit.replaced), "")
    if replaced:
        return ('"%s" is not the same file as before. Is this still the '
                "title that you started then? \"Yes\" goes on with its saves "
                "and its private copy of the disks." % replaced)
    return ("Is this the title that you have started before? Some of the "
            "disks are the same, but they were in another place.")


def _ask(fits, answers, may_be_new, text, notes=None):
    """Let the user choose one of these titles, or a new one."""
    choices = [("Yes: " if notes is not None else "") + _describe(fit.title)
               for fit in fits]
    if may_be_new:
        choices.append("No, this is another title. It gets saves of its own")
    key = ("title",) + tuple(_ids(fits))
    if key not in answers:
        raise Question(key, text, choices, can_wait=notes is not None)
    answer = answers[key]
    if answer is NOBODY:
        notes.append(
            "these disks may belong to a title that was started before, but "
            "nobody could be asked. They get saves of their own for now, and "
            "the earlier saves are kept: %s. Start pc98run in a terminal to "
            "choose" % "; ".join(_describe(fit.title) for fit in fits))
        return UNASKED
    return fits[answer] if answer < len(fits) else NEW


def _ask_later(chosen, fits, answers, notes):
    """A title that was made while nobody could be asked: ask now."""
    choice = _ask(fits, answers, True, _maybe_text(fits), notes)
    if choice == UNASKED:
        return chosen
    chosen.title.data["not_asked"] = []
    return chosen if choice == NEW else choice


# ------------------------------------------------------------- the decision

def find(name, opened, answers, choose_again=False, fresh=False, dry=False):
    """The title for these disks, with an entry for every one of them.
    `fresh`: its private copies are about to be made again. `dry`: write
    nothing. Otherwise the caller holds the short lock."""
    notes, disks = [], _set_of(opened)
    fits = [fit for fit in (compare(title, opened)
                            for title in _titles(notes, dry)) if fit]
    chosen = _choose(fits, disks, answers, choose_again, notes)
    if chosen in (NEW, UNASKED):
        found = Found(manifest.Manifest(_new_id(name, opened)), True, notes)
        if chosen == UNASKED:
            found.title.data["not_asked"] = _ids(fits)
        for item in opened:
            item.line = None
    else:
        found = Found(chosen.title, False, notes)
        _take(chosen, opened, notes)
    if len(fits) > (chosen not in (NEW, UNASKED)) and chosen != UNASKED:
        found.title.choose_for(disks)       # there was another possibility
    _settle_copies(found, answers)
    found.title.enter(opened, fresh)
    return found


def _new_id(name, opened):
    parts = sorted(item.sectors for item in opened if item.counts) or \
        [part for item in opened for part in (item.path, item.index)]
    wanted, known = profiles.make_id(name, "disks", *parts), _known_titles()
    return next(title_id for title_id in [wanted] + [
        "%s-%d" % (wanted, number) for number in range(2, 1000)]
        if title_id not in known)


def _take(fit, opened, notes):
    """Give each opened disk its entry, and bring the entries up to date."""
    pairs, title = dict(fit.pairs), fit.title
    left = [line for line in title.disks
            if not any(line is other for other in pairs.values())]
    if fit.rank == ASK:
        # The user said that this is the title, so these are its disks.
        for number, item in enumerate(opened):
            line = next((line for line in left if number not in pairs and
                         item.counts and manifest.counts(line) and
                         _may_be(item, line)), None)
            if line:
                if manifest.is_at(item, line):
                    line["same_place"] = True      # do not ask every time
                pairs[number] = line
                left = [other for other in left if other is not line]
    for number, item in enumerate(opened):
        item.line = line = pairs.get(number)
        if line is None:
            _tell_about_user_disk(title, item, left, notes)
            continue
        if not manifest.is_at(item, line):
            line.setdefault("also", []).append(
                {"source": item.path, "index": item.index})
        if item.counts and not manifest.is_same(item, line):
            line["sectors_sha256"] = item.sectors
            line["container_sha256"] = item.container
        if item.sectors == line["sectors_sha256"]:
            line.pop("unsure_sha256", None)


def _tell_about_user_disk(title, item, left, notes):
    kept = [title.path_of(line) for line in left if not item.counts and
            not manifest.counts(line)]
    if kept:
        notes.append("%s is another user disk than before. The earlier one "
                     "is kept with its saves: %s" % (
                         item.path, ", ".join(kept)))


def _settle_copies(found, answers):
    """Version 0.1.0 made two copies of a disk that was opened alone and with
    its set. The one that differs from the original holds the save. The other
    is kept under another name."""
    title = found.title
    for line in title.disks:
        names = line.get("_copies", [])
        if len(names) < 2:
            continue
        sums = {name: manifest.copy_sum(os.path.join(title.media, name))
                for name in names}
        saved = [name for name in names
                 if sums[name] != line["sectors_sha256"]]
        keep = (saved or names)[0]
        if len({sums[name] for name in saved}) > 1:
            key = ("copy", title.title_id, line["n"])
            if key not in answers:
                raise Question(
                    key, "There are %d private copies of one disk, \"%s\", "
                    "and more than one holds saves. Which one is to be used? "
                    "The others are kept." % (len(names), line["label"]),
                    ["%s, last written %s" % (name, _date(os.stat(
                        os.path.join(title.media, name)).st_mtime))
                     for name in saved])
            keep = saved[answers[key]]
        line["file"] = keep
        for name in names:
            if name != keep:
                target = manifest.aside_name(name)
                found.asides.append((os.path.join(title.media, name),
                                     os.path.join(title.media, target)))
                found.notes.append(
                    "there were two private copies of one disk. %s is used%s; "
                    "the other one is kept as %s" % (
                        keep, ", because it holds the save"
                        if len(saved) == 1 else "", target))
