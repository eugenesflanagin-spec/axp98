# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""What a launcher calls. No error of the menu part gets out of here, so it
can never stop a program or change its exit code. The last error is kept in
~/.local/share/axp98/menu/last-error.txt, and axp98-menu mentions it."""

import contextlib
import os
import time
import traceback

from . import dialog, entry, names, records
from .menu import Menu
from .watch import Watch

ERROR = "last-error.txt"


def question(name):
    return dialog.confirm('Put "%s" into your menu?' % name, "Yes", "No")


class Entries:
    """The menu entries of one launcher, for one start of it. `look_only`:
    nothing is written, because the launcher only shows something."""

    def __init__(self, half, launcher, test=False, look_only=False):
        self.half, self.menu, self.watch = half, None, None
        self.look_only = look_only
        self.trouble = ""       # what went wrong last, for the user
        self._do(self._begin, half, launcher, test)

    def _begin(self, half, launcher, test):
        self.menu = Menu(half, launcher, test)
        if not self.look_only:
            self.menu.begin()

    def _do(self, work, *words, **more):
        try:
            return work(*words, **more)
        except (records.Later, records.NotHere):
            return None
        except Exception as error:      # pylint: disable=broad-except
            if self.look_only:
                return None
            self.trouble = "%s in %s" % (
                error.strerror, os.path.dirname(error.filename)) \
                if isinstance(error, OSError) and error.strerror and \
                isinstance(error.filename, str) else \
                ("the path %s cannot stand in a menu entry" if isinstance(
                    error, entry.BadPath) else "%s") % " ".join(
                        str(error).split()) or type(error).__name__
            with contextlib.suppress(Exception):
                records.write(
                    os.path.join(records.Store().folder, ERROR),
                    (time.strftime("%Y-%m-%d %H:%M:%S\n") +
                     traceback.format_exc()).encode("utf-8", "replace"))
            return None

    def _ask(self, work, *words, **more):
        return self._do(getattr(self.menu, work), *words, **more) \
            if self.menu else None

    def _change(self, work, *words, **more):
        return None if self.look_only else self._ask(work, *words, **more)

    # ---- questions

    def find(self, ident):
        """The record of an entry, or None."""
        return self._ask("find", ident)

    def app_id(self, path, sha256):
        """What the window of a program is called: the ID of its entry, also
        when the program was started without the entry."""
        found = self._ask("of_file", path)
        return found["id"] if found else self._ask(
            "ident_of", path, sha256) or names.id_for_file(
                self.half, os.path.basename(path), sha256)

    def shown_name(self, facts):
        """The name that an entry has in the menu, or would get now. `facts`
        as for add()."""
        return self._ask("shown_name", facts) or facts["name"]

    def single(self, path, sha256):
        """For finish(): a program without a setup. None: no entry for it."""
        return self._ask("lasting", path, sha256)

    # ---- one run of a program

    def begin(self, *words, **more):
        """The same words as for Watch, without the menu."""
        if self.menu and not self.look_only:
            self.watch = self._do(Watch, self.menu, *words, **more)

    def tick(self):
        if self.watch:
            self._do(self.watch.tick)

    def finish(self, single=None):
        if self.watch:
            self._do(self.watch.finish, single, question)

    def refresh(self, *words, **more):
        """Make entries that are missing, without a program."""
        self.begin(*words, **more)
        self.finish()

    # ---- changes

    def add(self, facts, force=False):
        return self._change("add", facts, force, question)

    def set_aside(self, source):
        return self._change("set_aside", source) or 0

    def forget(self, ident):
        """The user wants an entry away whose program is gone."""
        self._change("forget", ident)

    def title_gone(self, ident):
        self._change("title_gone", ident)

    def choose_program(self, record, program, path):
        self._change("choose_program", record, program, path)

    def news(self):
        """Lines for the user."""
        return self._ask("news") or []
