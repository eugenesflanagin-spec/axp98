# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
# Licensed under LGPL-2.1-or-later.
"""Which title do these disks belong to? For folders see folders.py.

A title is known by its set of disks, not by one of them, because a patched
and an unpatched version of one game share the disks that the patch left
alone:

    the same disks                                    the same title
    one set contains the other, and a shared disk
        was opened from the same place before         the same title
    one set contains the other, from another place    ask
    a file at the same place has other contents now   ask
    each set has a disk that the other lacks          two titles
    only one set has two versions of one disk         two titles; ask when a
                                                      title has such saves
    the title saves into its own disks, and these
        are a second copy of them                     two titles

`find()` only reads. It returns what is to be done, or raises Question when a
person has to decide. No save is ever joined with another or deleted.
"""

import configparser
import contextlib
import fcntl
import os
import time
from dataclasses import dataclass, field

from . import manifest, profiles, siblings, workdir

ASK, PART, SAME = 1, 2, 3                 # how well a title fits
NEW, UNASKED = "new", "unasked"           # no title fits, or nobody could say
NOBODY = None                             # the answer when nobody can be asked
LATER = ("%s was written by a later version of pc98run and is left alone. "
         "Saves in that folder are not used")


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
    versions: tuple = ()                  # names of two versions of one disk,
    #                                       of which only one is open now
    for_now: bool = False                 # chosen, but not by the user
    is_own: bool = False                  # the title saves into these disks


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

def _pair(title, opened):
    """Find each opened disk in the list: by content, then by its place when
    the content may have changed."""
    pairs, left = {}, list(title.disks)

    def is_same(item, line):
        """A title without a private copy has nothing for a second copy of
        its disks: only what it saves into the first one."""
        return manifest.is_same(item, line) and not (
            item.counts and not manifest.is_at(item, line) and
            not os.path.isfile(title.path_of(line)) and
            manifest.is_own(item, line) is False)

    def match(test):
        for number, item in enumerate(opened):
            for line in left if number not in pairs else ():
                if test(item, line):
                    pairs[number] = line
                    left[:] = [other for other in left if other is not line]
                    break

    match(lambda item, line: manifest.is_same(item, line) and
          manifest.is_at(item, line))
    match(lambda item, line: is_same(item, line) and
          item.label == line.get("label"))
    # Two blank disks are equal, but they are not one disk.
    match(lambda item, line: is_same(item, line) and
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


def _versions(title, opened, left):
    """The names of an opened disk and of another version of it that the
    title has as well, or (). Version 0.1.0 took both for one set. Disks that
    are changed in place hold their own saves, so there it does no harm."""
    for item in opened:
        for line in left:
            if not line.get("in_place") and manifest.is_other_version(
                    item, line, title.disks):
                return item.label, line.get("label") or line["file"]
    return ()


def compare(title, opened):
    """How well these disks fit a title, or None when they are another one."""
    pairs, left = _pair(title, opened)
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
            return Fit(title, SAME, pairs, is_own=any(
                line.get("in_place") and manifest.is_at(item, line)
                for item, line in shared) and title.are_own(
                    (opened[n], line) for n, line in pairs.items()))
        if any(siblings.are_versions(item.path, other.path, [
                one.path for one in opened]) for item in new
                for other in opened):
            return None
        versions = _versions(title, opened, left)
        return Fit(title, PART if not versions and any(
            manifest.is_at(*both) for both in shared) else ASK, pairs,
                   versions=versions)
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
            if found:
                found.settle_places(_profile(title_id))
            elif not any(os.path.lexists(os.path.join(folder, name))
                         for name in ("drive_c", "overlay", "folder.json")):
                profile = _profile(title_id)
                found = manifest.from_old_folder(title_id, profile)
                if found:
                    found.settle_places(profile)
                if found and not dry and manifest.is_clear(found) and \
                        not os.path.lexists(os.path.join(folder,
                                                         manifest.NAME)):
                    found.save()           # reading them all takes seconds
        except manifest.LaterVersion as error:
            notes.append(LATER % error)
            continue
        except OSError as error:
            notes.append("%s could not be read: %s" % (folder, error))
            continue
        if found and found.disks:
            yield found


def _describe(title, others=()):
    """One line for a question. The disks that the others do not have tell
    the original from the translation."""
    changed, written = len(title.changed()), title.last_written()
    profile = _profile(title.title_id)
    known = {line["sectors_sha256"] for other in others if other is not title
             for line in other.disks}
    own = [line.get("label") or line["file"] for line in title.disks
           if manifest.counts(line) and line["sectors_sha256"] not in known]
    return '"%s"%s%s: %s%s (folder %s)' % (
        profile and profile.get("name", section="title") or title.title_id,
        title.origin, " with " + ", ".join(own[:2]) if known and own else "",
        "%d %s%s with changes" % (changed, title.PART,
                                  "" if changed == 1 else "s")
        if changed else "nothing saved",
        ", last written " + manifest.date(written) if written else "",
        title.title_id)


def _ids(fits):
    return [fit.title.title_id for fit in fits]


def _set_of(opened):
    """What is remembered when a title was chosen for these disks."""
    return sorted(item.sectors for item in opened if item.counts) or \
        sorted("%s %d" % (item.path, item.index) for item in opened)


def _are_two(first, second):
    """Has each of these titles a disk that the other lacks?"""
    one, two = ({line["sectors_sha256"] for line in title.disks
                 if manifest.counts(line)} for title in (first, second))
    return "" not in one | two and bool(one - two) and bool(two - one)


def _settled(fit, disks):
    """Is there no question about a title with two versions of one disk?
    The first version that is opened takes one without saves. None: that one
    was taken by another version, and nothing in it is missed."""
    if fit.title.chosen_for(disks):
        return True
    if fit.title.changed():
        return False
    return None if fit.title.data.get("chosen_for") else True


def _choose(fits, disks, answers, choose_again, notes):
    """The Fit for these disks, NEW or UNASKED."""
    fits = sorted(fits, key=lambda fit: -fit.title.last_written())
    if choose_again:
        may_be_new = not any(fit.rank == SAME for fit in fits)
        if len(fits) + may_be_new > 1:
            choice = _ask(fits, answers, may_be_new,
                          "Which saves belong to these disks?")
            if isinstance(choice, Fit):
                choice.title.data["not_asked"] = []       # that was asked now
            return choice
    settled = {id(fit): _settled(fit, disks) for fit in fits if fit.versions}
    fits = [fit for fit in fits if settled.get(id(fit), True) is not None]
    sure = [fit for fit in fits if fit.rank > ASK or settled.get(id(fit))]
    before = [fit for fit in sure if fit.title.chosen_for(disks)]
    if before:
        sure = [max(before, key=lambda fit: fit.title.chosen_for(disks))]
    sure = [fit for fit in sure if fit.is_own] or sure
    if len(sure) > 1:
        # Version 0.1.0 could make several titles from one set of disks. And
        # two versions of a game share the disks that a patch left alone.
        two = any(_are_two(one.title, other.title)
                  for one in sure for other in sure)
        saved = [fit for fit in sure if fit.title.changed()]
        if len(saved) > 1:
            return _ask(saved, answers, False, (
                "These disks belong to more than one title that you have "
                "started, and each has saves of its own. Which title do you "
                "want to open?" if two else "These disks were started as "
                "more than one title, and each has saves of its own. "
                "Which one is to be used?") + " The others are kept.")
        chosen = saved[0] if saved else max(sure, key=lambda fit: (
            fit.rank, len(fit.pairs)))
        chosen.for_now = two
        notes.append("these disks %s %d titles; %s is used, %s. The others "
                     "are kept%s" % (
                         "belong to" if two else "were known as", len(sure),
                         chosen.title.title_id, "because only this one has "
                         "saves" if saved else "none has saves",
                         ", and --choose-saves asks which one to use"
                         if two else ""))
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
    versions = next((fit.versions for fit in fits if fit.versions), ())
    if versions:
        return ("This title was started with two versions of one disk: %s "
                "and %s. Only the first of them is open now. Do the saves of "
                "that title belong to it?" % versions)
    replaced = next((fit.replaced for fit in fits if fit.replaced), "")
    if replaced:
        return ('"%s" is not the same file as before. Is this still the '
                "title that you started then? \"Yes\" goes on with its saves "
                "and its private copy of the disks." % replaced)
    return ("Is this the title that you have started before? Some of the "
            "disks are the same, but they were in another place.")


def _ask(fits, answers, may_be_new, text, notes=None, no=""):
    """Let the user choose one of these titles, or a new one."""
    titles = [fit.title for fit in fits]
    choices = [("Yes: " if notes is not None else "") + _describe(
        title, titles) for title in titles]
    if may_be_new:
        choices.append(no or "No, this is another title. It gets saves of "
                       "its own")
    key = ("title",) + tuple(_ids(fits))
    if key not in answers:
        raise Question(key, text, choices, can_wait=notes is not None)
    answer = answers[key]
    if answer is NOBODY:
        notes.append(
            "%s may belong to a title that was started before, but nobody "
            "could be asked. %s for now, and the earlier saves are kept: %s. "
            "Start pc98run in a terminal to choose" % (
                titles[0].THESE, titles[0].THEY,
                "; ".join(map(_describe, titles))))
        return UNASKED
    return fits[answer] if answer < len(fits) else NEW


def _ask_later(chosen, fits, answers, notes, text=""):
    """A title that was made while nobody could be asked: ask now."""
    text, no, own = text or _maybe_text(fits), "", ""
    if chosen.title.changed():
        own = _describe(chosen.title)
        text += (" %s other saves since then, when nobody could be asked. The "
                 "saves that you do not choose are kept."
                 % chosen.title.CLAUSE)
        no = "No, this is another title. It goes on with its own saves: " + own
    choice = _ask(fits, answers, True, text, notes, no)
    if choice == UNASKED:
        return chosen
    chosen.title.data["not_asked"] = []
    if choice == NEW:
        return chosen
    if own:
        notes.append("the saves that were made while nobody could be asked "
                     "are kept, but they are not used now: %s. "
                     "--choose-saves offers them again" % own)
    return choice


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
    if chosen != UNASKED and len(fits) > (chosen != NEW) or \
            isinstance(chosen, Fit) and chosen.versions:
        # There was another possibility.
        if not (isinstance(chosen, Fit) and chosen.for_now):
            found.title.choose_for(disks)
    _settle_copies(found, answers)
    if choose_again and not _choose_copies(found, opened, answers) and \
            not answers:
        older = found.title.put_aside()
        notes.append("there are no other saves for these disks" + (
            ", except those that --reset-saves put aside: " + ", ".join(older)
            if older else ""))
    found.title.enter(opened, fresh)
    return found


def _new_id(name, opened):
    parts = sorted(item.sectors for item in opened if item.counts) or \
        [part for item in opened for part in (item.path, item.index)]
    return free_id(profiles.make_id(name, "disks", *parts))


def free_id(wanted):
    """This id, or the same with a number when another title has it."""
    known = _known_titles()
    return next(title_id for title_id in [wanted] + [
        "%s-%d" % (wanted, number) for number in range(2, 1000)]
        if title_id not in known or _is_empty(title_id))


def _is_empty(title_id):
    """Version 0.1.1 and older could leave a folder that has only a lock."""
    folder = profiles.title_folder(title_id)
    return os.path.isdir(folder) and set(os.listdir(folder)) <= {"lock"} \
        and not os.path.exists(os.path.join(
            profiles.config_home(), "titles", title_id + ".ini"))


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
    are_own = title.are_own((opened[n], line) for n, line in pairs.items())
    has_own = any(map(manifest.own_place, title.disks))
    for number, item in enumerate(opened):
        item.line = line = pairs.get(number)
        if line is None:
            _tell_about_user_disk(title, item, left, notes)
            continue
        if not manifest.is_at(item, line):
            line.setdefault("also", []).append(
                {"source": item.path, "index": item.index})
        # The disks that a title saves into get a new place when it starts
        # with them there, all of them together: see Run.prepare_disks().
        if manifest.own_place(line):
            line["last"] = manifest.own_place(line)
        elif line.get("also") and (are_own or not has_own):
            line["last"] = item.path
        if item.counts and not manifest.is_same(item, line):
            if line.get("in_place"):      # it was changed after the last run
                if are_own:
                    line["in_place_sha256"] = item.sectors
                continue
            line["sectors_sha256"] = item.sectors
            line["container_sha256"] = item.container
        if item.sectors == line["sectors_sha256"]:
            line.pop("unsure_sha256", None)


def _tell_about_user_disk(title, item, left, notes):
    kept = [manifest.own_place(line) if line.get("in_place") else
            title.path_of(line) for line in left if not item.counts and
            not manifest.counts(line) and not line.get("added")]
    kept = list(filter(os.path.isfile, kept))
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
            key = ("copy", title.title_id, *saved)
            if key not in answers:
                raise Question(
                    key, "There are %d private copies of one disk, \"%s\", "
                    "and more than one holds saves. Which one is to be used? "
                    "The others are kept." % (len(names), line["label"]),
                    ["%s, %s" % (name, title.written(name))
                     for name in saved])
            keep = saved[answers[key]]
        line["file"] = keep
        for name in names:
            if name != keep:
                target = workdir.dated_name(title.media, name)
                if name in saved:
                    line.setdefault("kept", []).append(target)
                found.asides.append((os.path.join(title.media, name),
                                     os.path.join(title.media, target)))
                found.notes.append(
                    "there were two private copies of one disk. %s is used%s; "
                    "the other one is kept as %s" % (
                        keep, ", because it holds the save"
                        if len(saved) == 1 else "", target))


def _choose_copies(found, opened, answers):
    """Offer the copies that were not chosen in `_settle_copies()`. The name
    of the copy in use stays; the files change places. Returns whether there
    was something to choose."""
    title, asked = found.title, False
    for line in [item.line for item in opened if item.line]:
        kept = title.kept_saves(line)
        if not kept:
            continue
        asked, names = True, [line["file"]] + kept
        key = ("kept", title.title_id, *names)
        if key not in answers:
            raise Question(
                key, "There are %d private copies of one disk, \"%s\", with "
                "other saves. Which one is to be used? The others are kept."
                % (len(names), line.get("label") or line["file"]),
                ["%s, %s%s" % (name, title.written(name),
                               "" if number else " (in use)")
                 for number, name in enumerate(names)])
        chosen = names[answers[key]]
        if chosen == line["file"]:
            continue
        line["kept"] = [name for name in line["kept"] if name != chosen]
        if os.path.lexists(title.path_of(line)):
            aside = workdir.dated_name(title.media, line["file"])
            line["kept"].append(aside)
            found.asides.append((title.path_of(line),
                                 os.path.join(title.media, aside)))
            found.notes.append("the other private copy of this disk is used "
                               "now. The one before is kept as " + aside)
        found.asides.append((os.path.join(title.media, chosen),
                             title.path_of(line)))
    return asked
