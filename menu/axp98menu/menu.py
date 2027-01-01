# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Which programs have an entry: the rules, for both launchers."""

import os
import re
import shlex

from . import entry, names, programs, records, winfolder
from .records import ASIDE, GONE, HIDDEN, SETUP, SHORTCUT, SHOWN, SINGLE, TITLE

TOOL = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), os.pardir, "bin",
    "axp98-menu"))
ALPHA = 0x184
COMMENTS = {
    "alpha": "Windows program for DEC Alpha",
    "other": "Windows program, started by axp98",
    "pc98-windows": "Windows program for NEC PC-98",
    "disks": "PC-98 title on disk images",
    "dos": "DOS program",
}
# Files do not stay in these folders, so a program there gets no entry. Drives
# that are put in lie in /run/media, and those count.
PASSING = ("/tmp", "/var/tmp", "/run")
# The Trash of a drive. That of the home folder is in the data folder.
_TRASH = re.compile(r"/\.Trash(?:-\d+|/\d+)/files/")
# What makes an entry out of date when it differs.
_FACTS = ("program", "arguments", "folder", "path", "file", "icon",
          "uninstall", "group", "folder_name", "comment", "stamp", "sha256",
          "choices", "mount", "drive", "base")


def installed_command(name, path):
    """The path that an entry holds: that of the package when we are the
    package, else our own place."""
    system = records.SYSTEM_FOLDER + name
    path = os.path.realpath(path)
    return system if os.path.realpath(system) == path and \
        records.runs(system) else path


class Menu:
    """`half` is alpha or pc98, `launcher` the program that starts its
    titles, `test` tells that a test build is in use."""

    def __init__(self, half, launcher, test=False):
        self.half = half
        self.store = records.Store()
        self.launcher = installed_command(
            {"alpha": "axp98", "pc98": "pc98run"}[half], launcher)
        self.tool = installed_command("axp98-menu", TOOL)
        self.setting = self.store.setting()
        self.active = self.setting != "off" and not (
            test and os.environ.get("AXP98_MENU", "").lower() != "on")
        self.added, self.removed, self.problems = [], [], []
        self.refused = ""               # why no entry can be made at all

    # ---- questions

    def find(self, ident):
        try:
            return self.store.load(ident)
        except records.LaterFormat:
            return None

    def of_file(self, path):
        """The entry that starts this file, or None."""
        found = [record for record in self.store.all()
                 if record["half"] == self.half and
                 record.get("path") == path and record["want"] != GONE]
        found.sort(key=lambda one: (one["want"] != SHOWN,
                                    bool(one.get("arguments"))))
        return found[0] if found else None

    def shown_name(self, facts):
        """The name of an entry in the menu, or the one that it would get."""
        old = self.find(facts["id"])
        if old and old["want"] != GONE and old.get("shown"):
            return self.store.shown_name(old)
        record = self._new(facts["id"], facts["kind"], **{
            key: facts[key] for key in facts if key not in ("id", "kind")})
        self.store.name_it(record)
        return record["shown"]

    # ---- writing

    def _put(self, record, is_new):
        try:
            if record.pop("back", False):
                done = self.store.bring_back(record, self.launcher, self.tool)
            else:
                done = self.store.put(record, self.launcher, self.tool)
        except entry.BadPath as error:
            self._refuse_path(str(error))
            return False
        if not done:
            self.problems.append(
                '"%s" gets no entry in the menu, because %s is there already '
                "and is not ours." % (record["name"], self.store.entry_path(
                    record["id"])))
            return False
        if is_new:
            self.added.append((record["shown"], record["category"]))
        return True

    def _refuse_path(self, path):
        """Said once for each path, and again in add() when it was asked for
        an entry."""
        self.refused = (
            "axp98 cannot put programs into the menu from the folder in "
            "which it lies: %s. Move axp98 to a folder without the signs "
            "= %% \" $ ` \\ and without a line break, a tab or a letter that "
            "is not in UTF-8 in its name." % " ".join(path.splitlines()))
        note = os.path.join(self.store.folder, "path-refused.txt")
        text = path.encode("utf-8", "surrogateescape")
        if records.read_file(note) == text:
            return
        records.write(note, text)
        self.problems.append(self.refused)

    def _take_out(self, record, want):
        was_there = record["want"] == SHOWN
        name, new = self.store.shown_name(record), len(self.added)
        self.store.take_out(record, want)
        self.added = [one for one in self.added if one[0] != name]
        if was_there and len(self.added) == new:
            self.removed.append(name)

    def _settle(self, facts, force=False, again=False):
        """Bring one entry up to date. `facts` is the record as it would be
        new, `again` tells that its program was just installed once more.
        Returns whether the entry is in the menu now."""
        try:
            old = self.store.load(facts["id"])
        except records.LaterFormat:
            return False
        if not old:
            return self._put(facts, True)
        changed = any(old.get(key) != facts.get(key) for key in _FACTS)
        again = again and facts.get("stamp", "") != old.get("stamp", "")
        if force or again:
            self.store.unhide(old)
        text = self.store.entry_text(facts["id"])
        if old["want"] == SHOWN and old["done"] and not force and not again:
            if old.get("foreign") and text is None:
                return False
            if text == "" and not old.get("foreign") and \
                    not self.store.new_folder:
                # Somebody has deleted the entry, so it is not wanted.
                old["want"] = HIDDEN
                self.store.save(old)
                return False
        if old["want"] == HIDDEN and not old.get("unasked") and \
                not force and not again:
            return False
        if old["want"] == SHOWN and old["done"] and text and not changed:
            return True
        record = {**old, **{key: facts[key] for key in _FACTS
                            if key in facts}}
        # A title is opened from other folders too, and keeps its first name.
        if old["named_by"] != "user" and old["name"] != facts["name"] and (
                old["kind"] != TITLE or old["want"] == GONE):
            record.update(name=facts["name"], named_by=facts["named_by"],
                          shown="")
        is_new = old["want"] != SHOWN or not text
        record["back"] = is_new
        return self._put(record, is_new)

    def _new(self, ident, kind, **facts):
        return {"format": records.FORMAT, "id": ident, "half": self.half,
                "kind": kind, "want": SHOWN, "done": False, "shown": "",
                "icons": {}, "launcher": self.launcher, "tool": self.tool,
                **facts}

    # ---- one title, or one program without a setup

    def add(self, facts, force=False, ask=None):
        """`facts`: id, kind and what the record holds. `ask` is called with
        the name when the user wants to be asked."""
        if not (self.active or force):
            return False
        facts = dict(facts)             # the caller still needs its own
        facts = self._new(facts.pop("id"), facts.pop("kind"), **facts)
        with self.store.lock():
            old = self.find(facts["id"])
            if old and old["kind"] == SINGLE and \
                    old.get("path") != facts.get("path") and \
                    os.path.isfile(old.get("path", "")) and not force:
                facts = {**facts, **{key: old.get(key) for key in _FACTS
                                     if key in old}}     # a second copy
        if not force and self.setting == "ask" and ask and (
                not old or old["want"] in (GONE, ASIDE) or
                old.get("unasked")):
            answer = ask(facts["name"])     # nothing is locked meanwhile
            if not answer:
                return self._not_wanted(facts, old, answer is None)
        with self.store.lock():
            if force and facts["kind"] == SINGLE:
                known = self.of_file(facts["path"])
                if known and known["kind"] != SINGLE and \
                        not known.get("arguments"):
                    facts = known           # a setup has made one for it
            done = self._settle(facts, force)
            if force and self.refused and self.refused not in self.problems:
                self.problems.append(self.refused)
            return done

    def _not_wanted(self, facts, old, unasked):
        """The answer was no, or nobody could be asked."""
        with self.store.lock():
            record = {**(old or {}), **facts, "want": HIDDEN, "done": True}
            record.pop("unasked", None)
            if unasked:
                record["unasked"] = True
            self.store.save(record)
        if unasked and not (old and old.get("unasked")):
            self.problems.append(
                '"%s" has no entry in your menu, because axp98 could not ask '
                "you. To make one, type: axp98-menu show %s" % (
                    facts["name"], facts["id"]))
        return False

    def not_sure(self, facts):
        """Two programs ran at once, and one of them has installed something.
        Nobody knows which one is the setup, so the user is told."""
        if self.of_file(facts["path"]):
            return
        self.problems.append(
            '"%s" has no entry in your menu yet. Another program ran at the '
            "same time, and one of the two has installed something. The next "
            "start makes the entry. To make it now, type: axp98-menu add %s"
            % (facts["name"], shlex.quote(facts["path"])))

    def ident_of(self, path, sha256):
        """The ID of a single program. It stays when a new version lies at
        the same place, and when the file was moved or got another name."""
        ours = [record for record in self.store.all()
                if record["half"] == self.half and record["kind"] == SINGLE]
        for record in sorted(ours, key=lambda one: one["want"] == GONE):
            if record.get("path") == path:
                return record["id"]
        for record in ours:
            if record.get("sha256") == sha256 and record["want"] != GONE and \
                    not os.path.isfile(record.get("path", "")):
                return record["id"]
        ident = names.id_for_file(self.half, os.path.basename(path), sha256)
        if any(record["id"] == ident and record.get("sha256") != sha256 and
               record["want"] != GONE for record in ours):
            # The entry of this ID has got a new version meanwhile.
            ident = names.id_for(self.half, os.path.splitext(
                os.path.basename(path))[0], sha256, path)
        return ident

    def single(self, path, sha256):
        """What the record of a single Alpha program holds."""
        name = os.path.basename(path)
        mount, drive = records.drive_of(path)
        return {
            "id": self.ident_of(path, sha256),
            "kind": SINGLE, "name": names.of_program(
                programs.description(path), path), "named_by": "program",
            "comment": COMMENTS["alpha"], "category": "Utility",
            "path": path, "file": name, "sha256": sha256, "drawing": "windows",
            "folder_name": os.path.basename(os.path.dirname(path)),
            "mount": mount, "drive": drive}

    def deleted(self):
        """IDs of the single programs whose file is gone while its drive is
        there. When the drive is away, nothing is known."""
        found = set()
        for record in self.store.all():
            if record["half"] == self.half and record["kind"] == SINGLE and \
                    record["want"] == SHOWN and records.is_connected(
                        record.get("mount", ""), record.get("drive", "")) and \
                    records.is_gone(record["path"]):
                found.add(record["id"])
        return found

    def remove_deleted(self, before):
        """`before` is what deleted() said some time ago."""
        if not before:
            return
        with self.store.lock():
            for ident in before & self.deleted():
                record = self.find(ident)
                if record:
                    self._take_out(record, GONE)

    def lasting(self, path, sha256):
        """single() for a program that has just run, or None when it is a
        setup, or lies in a place where files do not stay."""
        name = os.path.basename(path)
        if names.is_installer(name) or names.is_uninstaller(name) or \
                name.lower().endswith(".scr") or self._is_passing(path) or \
                os.statvfs(path).f_flag & os.ST_RDONLY:
            return None
        return self.single(path, sha256)

    @staticmethod
    def _is_passing(path):
        """Does a file lie in a temporary folder or in the Trash?"""
        if _TRASH.search(path):
            return True
        for folder in (*PASSING, os.environ.get("TMPDIR", ""),
                       records.home("XDG_CACHE_HOME", ".cache"),
                       records.home("XDG_DATA_HOME", ".local/share") +
                       "/Trash"):
            if folder and path.startswith(os.path.realpath(folder) + os.sep) \
                    and not (folder == "/run" and
                             path.startswith("/run/media/")):
                return True
        return False

    # ---- a Windows folder

    def _comment(self, kind):
        if self.half == "pc98":
            return COMMENTS["pc98-windows"]
        return COMMENTS["alpha" if kind.machine == ALPHA else "other"]

    def _from_shortcut(self, source, item, look, folder):
        parts = [item.place.lower()]
        if self.half != "alpha":
            parts.insert(0, source)
        return self._new(
            names.id_for(self.half, item.name, *parts), SHORTCUT,
            name=names.clean(item.name) or "Program", named_by="shortcut",
            comment=self._comment(folder.kind(item.path)), category="Utility",
            source=source, place=item.place,
            group=item.group.rpartition("/")[2],
            folder_name=os.path.basename(os.path.dirname(item.path)),
            program=item.program, arguments=item.arguments,
            folder=item.folder, path=item.path,
            file=os.path.basename(item.path), icon=item.icon,
            uninstall=look.uninstaller(item), stamp=item.stamp,
            drawing="windows", base="" if item.program[:2].upper() == "C:"
            else folder.drives.get(item.program[:1].lower(), ""))

    def _of_source(self, source, kinds=(SHORTCUT, SETUP)):
        return [record for record in self.store.all()
                if record["half"] == self.half and
                record.get("source") == source and
                record["kind"] in kinds and
                record["want"] in (SHOWN, HIDDEN)]

    @staticmethod
    def is_missing(record, look, folder):
        """Has the program gone from drive C:? A drive that is not there now
        says nothing."""
        if record["kind"] == SHORTCUT:
            if record["place"] in look.shortcuts:   # or is it known better?
                return look.shortcuts[record["place"]].uninstalls
            if record["place"] in look.unread:      # too many to read all
                return record.get("program", "")[:2].upper() == "C:" and \
                    not folder.file(record["program"])
            return record["place"] not in look.seen or \
                record.get("program", "")[:2].upper() == "C:"
        files = [record["program"]] if record.get("program") else \
            record.get("choices", [])
        return not any(folder.file(one) for one in files)

    def missing(self, source, look, folder):
        """IDs of the entries whose program is no longer there."""
        if not look.complete:
            return set()
        return {record["id"] for record in self._of_source(source)
                if self.is_missing(record, look, folder)}

    def _on_another_drive(self, facts, old, folder, fresh):
        """D: is another folder each time, so "D:\\START.EXE" can mean another
        program tomorrow. Only while a setup writes the shortcut is it sure
        what the letter means. Later the entry keeps its program, and follows
        it when the same file is there under this letter. None: no entry."""
        facts["sha256"] = ""
        if folder.is_ours(facts["path"]):
            if not fresh and facts["icon"] and \
                    not folder.is_ours(facts["icon"][0]):
                facts["icon"] = None
            if not fresh and old and old.get("icon") and \
                    not folder.is_ours(old["icon"][0]):
                facts["icon"] = old["icon"]
            return facts
        there = old and old["want"] != GONE
        if fresh or not (there and old["path"] == facts["path"]):
            facts["sha256"] = folder.digest(facts["path"])
            if fresh or old and facts["sha256"] and \
                    old.get("sha256") == facts["sha256"]:
                return facts
        return {**facts, **{key: old[key] for key in _FACTS
                            if key in old}} if there else None

    def _match_one(self, source, item, look, folder, fresh, again):
        facts = self._from_shortcut(source, item, look, folder)
        facts = self._on_another_drive(facts, self.find(facts["id"]), folder,
                                       item.place in fresh)
        if facts:
            self._settle(facts, again=again and item.place in fresh)

    def match(self, source, look, folder, steady, gone=(), fresh=(),
              again=False):
        """Make the entries of one Windows folder equal to its shortcuts.
        `steady` are the places that did not change between two looks, `gone`
        the entries to be removed. `fresh` are the shortcuts that were written
        while this program ran, and `again` tells that it can be a setup: then
        they bring back an entry that the user has hidden."""
        with self.store.lock():
            ours = {record.get("place"): record
                    for record in self._of_source(source)
                    if record["kind"] == SHORTCUT}
            paths = {one[0].path for one in look.programs()
                     if folder.is_ours(one[0].path)}
            # First, so that their names are free again.
            for record in self._of_source(source, (SHORTCUT, SETUP, SINGLE)):
                if record["id"] in gone or record["kind"] != SHORTCUT and \
                        record.get("path") in paths:
                    self._take_out(record, GONE)
            for same in look.programs():
                item = next((one for one in same if one.place in ours and
                             ours[one.place]["id"] not in gone), same[0])
                if item.place in steady and self.active:
                    self._match_one(source, item, look, folder, fresh, again)

    def too_many(self, source, look, folder):
        """Tells how many programs got no entry because there are more
        shortcuts than axp98 reads. The same number is said once."""
        note = os.path.join(self.store.folder, "too-many.txt")
        if not look.unread:
            return
        ours = {record.get("place") for record in self._of_source(source)}
        count = sum(not any(one.place in ours for one in same)
                    for same in folder.rest(look))
        said = (records.read_file(note) or b"0").strip()
        with self.store.lock():
            records.write(note, b"%d\n" % count)
        if count <= (int(said) if said.isdigit() else 0):
            return
        self.problems.append(
            "%s%d %s a shortcut but no entry in your menu, because axp98 "
            "reads only the newest %d shortcuts. To make an entry for one, "
            "type: axp98-menu add FILE. FILE is the program file. Installed "
            "programs are in %s" % (
                "At least " if len(look.unread) > winfolder.MOST_COUNTED
                else "", count, "program has" if count == 1 else
                "programs have", winfolder.MOST_LINKS, folder.drive_c))

    def add_installed(self, source, facts, folder, ask=None):
        """A program on drive C: that has no shortcut and was started by the
        user himself, as add() does it."""
        known = self.of_file(facts["path"])
        if known and known["kind"] != SINGLE or any(
                facts["path"] in map(folder.file, record.get("choices", []))
                for record in self._of_source(source)):
            return False
        return self.add({**facts, "source": source}, ask=ask)

    def add_setup(self, source, new, folder, look):
        """A program folder without a shortcut: it gets an entry all the
        same. When it is not clear what starts, the first click asks."""
        parts = ["folder", new.folder.lower()]
        if self.half != "alpha":
            parts.insert(0, source)

        def windows(path):
            return "C:\\" + path.replace("/", "\\")

        path = os.path.join(folder.drive_c, new.program) if new.program else ""
        first = path or os.path.join(folder.drive_c, new.choices[0])
        kind = folder.kind(first)
        ident = names.id_for(self.half, new.name, *parts)
        start = windows(new.program or new.choices[0])
        uninstall = look.uninstaller(winfolder.Shortcut(
            "", "", new.name, first, start, "", "", None, ""))
        with self.store.lock():
            facts = self._new(
                ident, SETUP,
                name=new.name, named_by="folder", comment=self._comment(kind),
                category="Utility", source=source, place="C:/" + new.folder,
                group="", folder_name=os.path.basename(new.folder),
                program=windows(new.program) if new.program else "",
                choices=[windows(one) for one in new.choices], arguments="",
                folder=windows(new.folder), path=path,
                file=os.path.basename(path), icon=None, uninstall=uninstall,
                stamp=str(os.stat(first).st_ctime_ns), drawing="windows")
            old = self.find(ident)
            if old and os.path.isfile(old.get("path", "")):
                # The user has said which program it is.
                facts.update({key: old[key] for key in (
                    "program", "path", "choices", "file", "folder")})
            inside = os.path.join(folder.drive_c, new.folder) + os.sep
            for record in self._of_source(source, (SINGLE,)):
                if new.folder and record["path"].startswith(inside):
                    self._take_out(record, GONE)    # started before by hand
            self._settle(facts, again=True)

    def choose_program(self, record, program, path):
        """The answer to "Which program starts ...?" is kept."""
        with self.store.lock():
            record.update(program=program, path=path, choices=[],
                          file=os.path.basename(path),
                          folder=program.rpartition("\\")[0] + "\\"
                          if program.count("\\") == 1 else
                          program.rpartition("\\")[0])
            self.store.put(record, self.launcher, self.tool)

    def set_aside(self, source):
        """Another Windows folder takes the place of this one."""
        with self.store.lock():
            found = [record for record in self._of_source(
                source, (SHORTCUT, SETUP, SINGLE)) if record["want"] == SHOWN]
            for record in found:
                self._take_out(record, ASIDE)
        return len(found)

    def title_gone(self, ident):
        with self.store.lock():
            record = self.find(ident)
            if record:
                self._take_out(record, GONE)

    def forget(self, ident):
        with self.store.lock():
            record = self.find(ident)
            if record:
                self.store.take_out(record, GONE)
            else:
                self.store.take_out_orphan(ident)

    # ---- at the start, and at the end

    def begin(self):
        """Finish what an earlier start could not."""
        if self.active:
            self.store.repair(self.launcher, self.tool)

    def news(self):
        """What the user is told: at most one line of each kind."""
        lines = list(self.problems)
        shown = sorted(name for name, _ in self.added)
        if len(shown) == 1:
            lines.append('"%s" is in your menu now, under %s.' % (
                shown[0], entry.CATEGORIES[self.added[0][1]]))
        elif shown:
            lines.append("%d programs are in your menu now: %s." % (
                len(shown), _list(shown)))
        there = set(map(names.same, shown))
        gone = sorted(name for name in self.removed
                      if names.same(name) not in there)
        if len(gone) == 1:
            lines.append('"%s" is no longer in your menu.' % gone[0])
        elif gone:
            lines.append("%d programs are no longer in your menu: %s." % (
                len(gone), _list(gone)))
        self.added, self.removed, self.problems = [], [], []
        return lines


def _list(shown):
    more = len(shown) - 5
    return ", ".join(shown[:5]) + (" and %d more" % more if more > 0 else "")


__all__ = ["Menu", "TITLE", "SINGLE", "SHORTCUT", "SETUP"]
