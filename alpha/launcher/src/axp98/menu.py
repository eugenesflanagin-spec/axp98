# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""The connection to the menu entries, which are made by the folder menu/.

Without that folder axp98 works as before and makes no entries.
"""

import os
import sys
from dataclasses import dataclass

from . import peinfo, result, ui
from .ui import Stop

HERE = os.path.dirname(os.path.abspath(__file__))
# beside the launcher when it is installed, or in the source code
PLACES = [os.path.normpath(os.path.join(HERE, *[os.pardir] * up, "menu"))
          for up in (3, 4)]
SOURCE = "alpha"                        # our Windows folder, in the records
UNINSTALLER = "C:\\windows\\system32\\uninstaller.exe"
LONG = 10                               # seconds


class Nothing:
    """Stands in for the entries when the folder menu/ is not there."""

    def __getattr__(self, _):
        return lambda *words, **more: None


def load(launcher, look_only=False):
    """`look_only`: for options that change nothing."""
    for place in PLACES:
        if os.path.isdir(os.path.join(place, "axp98menu")):
            sys.path.append(place)
            try:
                from axp98menu.safe import Entries
                return Entries("alpha", launcher, bool(
                    os.environ.get("AXP98_WINE")), look_only)
            except Exception:           # pylint: disable=broad-except
                break
    return Nothing()


@dataclass
class Plan:
    """What an entry starts."""
    ident: str
    path: str                           # the program, as a file of Linux
    arguments: str = ""                 # as the shortcut has them
    folder: str = ""                    # where it starts, a Windows path
    single: bool = False                # a program without a setup
    base: str = ""                      # the folder of its setup, a drive
    letter: str = ""                    # the letter that this drive had
    place: str = ""                     # where it starts, a folder of Linux


def page():
    """The code page of old texts, which Wine takes from the language."""
    return "cp932" if ui.language().startswith("ja") else "cp1252"


def words(prefix, drives, program):
    """What Entries.begin() wants to know about our Windows folder."""
    return (SOURCE, prefix.drive_c, dict(drives), program,
            lambda: bool(prefix.marker()), page())


def say(entries):
    for line in entries.news() or ():
        ui.note(line)


def is_ours(info, prefix, plan_=None):
    """A program on drive C: of axp98 was installed there, so it runs there,
    also when it is for Intel processors. So does one on another drive when a
    setup made its entry. Sets what kind of window it has."""
    base = os.path.realpath(prefix.drive_c) + os.sep
    if not info.path.startswith(base) and not (plan_ and not plan_.single):
        return False
    try:
        from axp98menu import programs
        found = programs.look(info.path)
    except (ImportError, OSError):
        return False
    info.subsystem = peinfo.CONSOLE if found.kind == programs.BATCH else \
        found.subsystem
    return found.windows or found.kind == programs.BATCH


def plan(entries, prefix, ident, uninstall):
    """What `--entry ID` starts. Ends with a message when that is not
    possible."""
    record = entries.find(ident)
    if not record and os.path.isdir(prefix.drive_c):
        entries.refresh(*words(prefix, {}, prefix.drive_c))
        record = entries.find(ident)    # its record was damaged
    if not record or record["half"] != "alpha" or record["want"] == "gone":
        gone(entries, ident, record)
    name = record.get("shown") or record["name"]
    if record["kind"] == "single":
        if uninstall:
            raise Stop("entry-single", name=name, file=record["path"])
        if not os.path.isfile(record["path"]):
            offer_removal(entries, ident, "entry-no-file", name=name,
                          file=record["path"])
        return Plan(ident, record["path"], single=True)
    if not prefix.marker():
        raise Stop("entry-no-folder", name=name, folder=prefix.folder)
    from axp98menu import winfolder
    folder = winfolder.WindowsFolder(prefix.drive_c, page=page())
    if uninstall:
        found = folder.look().shortcuts.get(record.get("uninstall"))
        if found:
            return Plan(ident, found.path, found.arguments,
                        folder.exact(found.folder))
        if prefix.running():
            prefix.finish(6)            # Wine writes the list when it ends
        if not folder.lists_programs() and not prefix.running():
            no_uninstaller(entries, folder, record, name)
        ui.note(ui.text("entry-list", name=name))
        return Plan(ident, folder.file(UNINSTALLER))
    if not record["path"]:
        choose(entries, folder, record, name)
    if not os.path.isfile(record["path"]):
        if record["program"][:2].upper() == "C:":
            gone(entries, ident, record)
        offer_removal(entries, ident, "entry-no-file", name=name,
                      file=record["path"])
    return Plan(ident, record["path"], record["arguments"],
                folder.exact(record["folder"]), **on_its_drive(record))


def on_its_drive(record):
    """A program that a setup left on another drive than C:. It gets the same
    drive again, because it may need files beside its own folder."""
    from axp98menu import winfolder
    base = record.get("base", "")
    if not base or not os.path.isdir(base) or \
            not record["path"].startswith(base.rstrip("/") + "/"):
        return {}
    # A link can lie where the folder was. Drives are always real folders.
    base = os.path.realpath(base)
    letter, folder = record["program"][:1].lower(), record["folder"]
    place = base if folder.rstrip("\\").lower() == letter + ":" else \
        winfolder.WindowsFolder("", {letter: base}).file(folder) \
        if folder[:2].lower() == letter + ":" else ""
    return {"base": base, "letter": letter,
            "place": os.path.realpath(place) if os.path.isdir(place) else ""}


def no_uninstaller(entries, folder, record, name):
    """Says where the files of a program are: in its folder, or only which
    file it is when other programs lie in the same folder, too. What lies on
    another drive than C: belongs to the user, such as his copy of a disc."""
    from axp98menu import winfolder
    files = list(filter(None, [record["path"], *map(
        folder.file, record.get("choices", []))]))
    if not any(map(os.path.isfile, files)):
        gone(entries, record["id"], record)
    place = os.path.dirname(files[0])
    start = record["program"] or record["choices"][0]
    if start[:2].upper() != "C:":
        raise Stop("entry-no-uninstaller-drive", name=name, file=files[0])
    if winfolder.is_shared(start.rpartition("\\")[0]) or \
            folder.holds_others(place, files):
        raise Stop("entry-no-uninstaller-shared", name=name, file=files[0])
    raise Stop("entry-no-uninstaller", name=name, place=place)


def choose(entries, folder, record, name):
    """A setup made no shortcut, and it was not clear what starts."""
    from axp98menu import dialog
    there = [one for one in record["choices"] if folder.file(one)]
    if not there:
        gone(entries, record["id"], record)
    if len(there) > 1 and (entries.look_only or not dialog.can_ask()):
        raise Stop("entry-cannot-ask", name=name,
                   command="axp98 --entry " + record["id"])
    answer = 0 if len(there) == 1 else dialog.choose(
        ui.text("entry-choose", name=name), there)
    if answer is None:
        raise SystemExit(0)
    path = folder.file(there[answer])
    record.update(path=path, program=there[answer], folder="")
    entries.choose_program(record, there[answer], path)


def gone(entries, ident, record):
    name = record and (record.get("shown") or record["name"])
    offer_removal(entries, ident, "entry-gone", name=name or ident)


def offer_removal(entries, ident, message, **values):
    """The entry cannot start anything. The user may want it away."""
    if entries.look_only:
        raise Stop(message, **values)
    if ui.offer("button-remove", message, **values):
        entries.forget(ident)
    raise SystemExit(result.REFUSED)


def add(entries, path):
    """`--add FILE`: an entry for one program, without starting it."""
    path, name = os.path.realpath(path), os.path.basename(path)
    try:
        info = peinfo.read(path)
    except FileNotFoundError:
        raise Stop("no-file", name=path) from None
    if info.kind != peinfo.PROGRAM:
        raise Stop("not-alpha", name=name, what=info.what)
    try:
        facts = entries.menu.single(path, peinfo.sha256(path))
    except AttributeError:
        raise Stop("entry-none") from None
    done = entries.add(facts, force=True)
    lines = entries.news()
    for line in lines:
        ui.note(line)
    if not done and not lines:
        raise Stop("entry-none")
    if not lines:
        ui.tell("entry-there", error=False, name=entries.shown_name(
            entries.menu.of_file(path) or facts))
    return 0


class Run:
    """The entries that one start of a program makes and removes."""

    def __init__(self, entries, plan_, info, digest):
        self.entries, self.plan, self.info = entries, plan_, info
        self.digest, self.seconds, self.alone = digest, 0, None

    def app_id(self):
        """The name that the desktop sees for every window of the program."""
        if self.plan:
            return self.plan.ident
        return self.entries.app_id(self.info.path, self.digest) or \
            "axp98-alpha-program-" + self.digest[:12]

    def begin(self, prefix, drives):
        self.entries.begin(*words(prefix, drives, self.info.path))

    def tick(self):
        self.entries.tick()

    def ended(self, end, seconds):
        """The program has ended well: it may get an entry itself, or its
        entry gets the name and the icon of a new version."""
        good = not end.error and not end.stopped and end.known and (
            not end.code or seconds >= LONG)
        if good and (not self.plan or self.plan.single) and \
                self.info.kind == peinfo.PROGRAM and not self.info.console:
            self.alone = self.entries.single(self.info.path, self.digest)

    def finish(self):
        """When everything that the program started has ended, too."""
        self.entries.finish(self.alone)
        say(self.entries)
