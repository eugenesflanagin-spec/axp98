# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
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
    match(manifest.is_same)
    match(lambda item, line: manifest.is_at(item, line) and (
        line.get("in_place") or not item.counts or
        not manifest.counts(line)))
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
        good = len(pairs) == len(opened) and all(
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


def _titles(notes):
    for title_id in _known_titles():
        folder = profiles.title_folder(title_id)
        try:
            found = manifest.load(title_id)
            if not found and not any(os.path.isdir(os.path.join(folder, name))
                                     for name in ("drive_c", "overlay")):
                found = manifest.from_old_folder(title_id,
                                                 profiles.Profile(title_id))
        except manifest.LaterVersion as error:
            notes.append("%s was written by a later version of pc98run and "
                         "is left alone. Saves in that folder are not used"
                         % error)
            continue
        except (OSError, configparser.Error) as error:
            notes.append("%s could not be read: %s" % (folder, error))
            continue
        if found and found.disks:
            yield found


def _name(title):
    return profiles.Profile(title.title_id).get("name", section="title") or \
        title.title_id


def _describe(title):
    changed = len(title.changed())
    return '"%s": %s, last written %s (folder %s)' % (
        _name(title), "%d disk%s with changes" % (
            changed, "" if changed == 1 else "s") if changed else
        "no changes", title.last_change(), title.title_id)


def _drop_others(fits):
    """Leave out titles that the user did not choose for these disks. The
    same disks count more than a part of them, and a later choice more than
    an earlier one."""
    def beats(one, other):
        mine = one.title.apart.get(other.title.title_id, "")
        theirs = other.title.apart.get(one.title.title_id, "")
        if not mine and not theirs:
            return False
        if one.rank != other.rank:
            return one.rank > other.rank
        return mine > theirs

    return [fit for fit in fits if not any(
        beats(other, fit) for other in fits if other is not fit)] or fits


def _ids(fits):
    return [fit.title.title_id for fit in fits]


def _others(fits, chosen):
    return [title_id for title_id in _ids(fits)
            if title_id != chosen.title.title_id]


def _choose(fits, answers, choose_again, notes):
    """The Fit for these disks, NEW or UNASKED."""
    sure = [fit for fit in fits if fit.rank > ASK]
    if choose_again:
        may_be_new = not any(fit.rank == SAME for fit in fits)
        if len(fits) + may_be_new > 1:
            return _ask(fits, answers, may_be_new,
                        "Which saves belong to these disks?")
        notes.append("there are no other saves for these disks")
    sure = _drop_others(sure)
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
        chosen.title.prefer_to(_others(sure, chosen))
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
    if answer >= len(fits):
        return NEW
    fits[answer].title.prefer_to(_others(fits, fits[answer]))
    return fits[answer]


def _ask_later(chosen, fits, answers, notes):
    """A title that was made while nobody could be asked: ask now."""
    choice = _ask(fits, answers, True, _maybe_text(fits), notes)
    if choice == UNASKED:
        return chosen
    chosen.title.data["not_asked"] = []
    if choice == NEW:
        chosen.title.prefer_to(_ids(fits))
        return chosen
    choice.title.prefer_to([chosen.title.title_id])
    return choice


# ------------------------------------------------------------- the decision

def find(name, opened, answers, choose_again=False):
    """The title for these disks, with an entry for every one of them."""
    notes = []
    fits = [fit for fit in (compare(title, opened)
                            for title in _titles(notes)) if fit]
    chosen = _choose(fits, answers, choose_again, notes)
    if chosen in (NEW, UNASKED):
        found = Found(manifest.Manifest(_new_id(name, opened)), True, notes)
        if chosen == UNASKED:
            found.title.data["not_asked"] = _ids(fits)
        else:
            found.title.prefer_to(_ids(fits))
        for item in opened:
            item.line = None
    else:
        found = Found(chosen.title, False, notes)
        _take(chosen, opened, notes)
    _settle_copies(found, answers)
    found.title.enter(opened)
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
        # The user said that this is the title, so the names decide now.
        for test in (_may_be, lambda item, line: item.label ==
                     line.get("label"), lambda item, line: len(left) == 1):
            for number, item in enumerate(opened):
                line = next((line for line in left if number not in pairs and
                             item.counts and manifest.counts(line) and
                             test(item, line)), None)
                if line:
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
    old = next((line for line in left if not manifest.counts(line)
                and not item.counts and line.get("label") == item.label), None)
    if old:
        notes.append("%s is another user disk than before. The earlier copy "
                     "with its saves is kept: %s" % (
                         item.path, title.path_of(old)))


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
                    ["%s, last written %s" % (name, time.strftime(
                        "%Y-%m-%d %H:%M", time.localtime(os.stat(os.path.join(
                            title.media, name)).st_mtime)))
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
