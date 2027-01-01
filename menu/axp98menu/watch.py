# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Looks into a Windows folder while a program runs in it.

A setup program can end long before its helpers write the shortcuts, so there
is a look every three seconds and one after the last process has ended.
"""

import os
import time

from . import names, programs, runs
from .winfolder import WindowsFolder

EVERY = 3                       # seconds between two looks
APART = 2                       # seconds before something counts as gone


class Watch:
    """One run of one program. `is_good()` tells whether the Windows folder
    is there and ours."""

    def __init__(self, menu, source, drive_c, drives, program, is_good,
                 page="cp1252", dos=False):
        self.menu, self.source, self.is_good = menu, source, is_good
        self.folder = WindowsFolder(drive_c, drives, page, dos)
        inside = os.path.realpath(drive_c) + os.sep
        self.from_outside = not (os.path.realpath(program) + os.sep
                                 ).startswith(inside)
        self.since = time.time() - 0.01     # clocks of files are coarse
        self.first = self.last = self.folder.look()
        self.deleted = menu.deleted()
        self.matched = None
        self.changed = False        # has a shortcut come or gone?
        self.installed = False      # has one of a program come or gone?
        self.next = time.monotonic() + EVERY
        # A look at the folder alone is no program.
        self.met = []               # is each one that ran meanwhile a setup?
        self.run = runs.start(menu.store, self._is_setup(program)) \
            if menu.active and not os.path.isdir(program) else None

    @staticmethod
    def _is_setup(program):
        return names.is_installer(os.path.basename(program)) or \
            names.is_setup_text(programs.description(program))

    @staticmethod
    def _programs(look):
        return {place: one for place, one in look.shortcuts.items()
                if not one.uninstalls}

    def _look(self):
        look = self.folder.look()
        self.changed = self.changed or look.seen != self.first.seen or \
            look.shortcuts != self.first.shortcuts
        self.installed = self.installed or \
            self._programs(look) != self._programs(self.first)
        return look

    def _steady(self, look):
        return {place for place, one in look.shortcuts.items()
                if self.last.shortcuts.get(place) == one}

    def _match(self, look, steady, gone=()):
        # What could not be seen before the start is not new.
        fresh = {place for place, stamp in look.seen.items()
                 if self.first.seen.get(place) != stamp} \
            if self.first.complete else set()
        self.menu.match(self.source, look, self.folder, steady, gone, fresh,
                        self.from_outside)

    def tick(self):
        """May be called often."""
        if time.monotonic() < self.next:
            return
        look = self._look()
        # What may be an uninstaller waits: the setup can still tell more.
        steady = {place for place in self._steady(look)
                  if not look.shortcuts[place].doubtful}
        state = look.shortcuts, steady
        if self.is_good() and state != self.matched:
            self._match(look, steady)
            self.matched = state
        self.last = look
        self.next = time.monotonic() + EVERY

    def finish(self, single=None, ask=None):
        """After the last process has ended. `single` is what the record of
        the program holds when it runs without a setup, or None."""
        self.met, self.run = runs.finish(self.run), None
        if self.is_good():
            self._finish(single, ask)
        self.menu.remove_deleted(self.deleted)

    def _finish(self, single, ask):
        look = self._look()
        steady = self._steady(look)
        gone = self.menu.missing(self.source, look, self.folder)
        if gone or len(steady) < len(look.shortcuts):
            time.sleep(APART)
            self.last, look = look, self._look()
            steady = self._steady(look)
            gone &= self.menu.missing(self.source, look, self.folder)
        self._match(look, steady, gone)
        if not self.menu.active:
            return
        if self.menu.added or any(self.first.seen.get(place) !=
                                  look.seen[place] for place in look.unread):
            self.menu.too_many(self.source, look, self.folder)
        if not self.from_outside:
            if single and self.folder.is_installed(single["path"]) and \
                    self._is_apart(single, self.changed):
                self.menu.add_installed(self.source, single, self.folder, ask)
            return
        new = [] if self.installed else self.folder.new_programs(self.since)
        paths = [one.path for one in self._programs(look).values()]
        for one in new:
            top = os.path.join(self.folder.drive_c, one.folder) + os.sep
            if not any(path.startswith(top) for path in paths):
                self.menu.add_setup(self.source, one, self.folder, look)
        if single and self._is_apart(single, self.changed or new):
            self.menu.add(single, ask=ask)

    def _is_apart(self, single, installed):
        """Did this program not install anything itself? When something was
        installed while it ran, that is sure only if a setup ran, too."""
        if not installed:
            return True
        if not self.met or self._is_setup(single["path"]):
            return False
        if not any(self.met):
            self.menu.not_sure(single)
        return any(self.met)
