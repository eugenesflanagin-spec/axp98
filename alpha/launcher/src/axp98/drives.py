# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Drive letters: what a program can see of the user's files.

A program gets drive C: of our prefix and the folder in which it lies, nothing
else. The folder gets a letter while programs from it are running. The same
folder gets the same letter again next time, because programs write file names
with drive letters into their settings.

This keeps old programs away from the user's files. It is no protection against
a program that wants to do harm and knows Wine.
"""

import fcntl
import json
import os

from .ui import Stop
from .wine import lock

LETTERS = "defghijklmnopqrstuvwxy"
BAD_SIGNS = set('\\:*?"<>|')


def windows_name(name):
    """Can Windows use this file name as it is?"""
    return not (BAD_SIGNS & set(name) or name[-1:] in " ." or
                any(ord(sign) < 32 for sign in name) or
                any(0xD800 <= ord(sign) < 0xE000 for sign in name))


class Drives:
    """The letters that this start of a program uses."""

    def __init__(self, prefix):
        self.prefix = prefix
        self.base = os.path.join(prefix.data, "drives")
        self.used = {}              # letter -> open lock file
        self.folders = {}           # letter -> folder

    def _table(self):
        try:
            with open(os.path.join(self.base, "letters.json"),
                      encoding="utf-8") as handle:
                found = json.load(handle)
            return {key: value for key, value in found.items()
                    if key in LETTERS and isinstance(value, str)}
        except (OSError, ValueError, AttributeError):
            return {}

    def _link(self, letter):
        return os.path.join(self.prefix.dosdevices, letter + ":")

    def _free(self, letter):
        """Remove a letter if no running program has it. True: it is free."""
        with open(os.path.join(self.base, letter), "a",
                  encoding="utf-8") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
            for name in (letter + ":", letter + "::"):
                path = os.path.join(self.prefix.dosdevices, name)
                if os.path.islink(path):
                    os.unlink(path)
        return True

    def give(self, folders):
        """Let the program see these folders."""
        with lock(os.path.join(self.base, "lock")):
            table = self._table()
            free = [letter for letter in LETTERS if self._free(letter)]
            for folder in folders:
                if self.inside(folder):
                    continue
                self._give(folder, table, free)
            path = os.path.join(self.base, "letters.json")
            with open(path + ".new", "w", encoding="utf-8") as handle:
                json.dump(table, handle, indent=1)
            os.replace(path + ".new", path)

    def _give(self, folder, table, free):
        known = [letter for letter, place in table.items() if place == folder]
        letter = known[0] if known else ""
        if letter and letter not in free and \
                os.path.realpath(self._link(letter)) != folder:
            letter = ""             # taken by another folder in the meantime
        if not letter:
            # one that was never used, or else the one unused for longest
            letters = [name for name in free if name not in table] + \
                [name for name in table if name in free]
            letter = letters[0] if letters else ""
        if not letter:
            raise Stop("no-letter")
        handle = open(os.path.join(self.base, letter), "a", encoding="utf-8")
        fcntl.flock(handle, fcntl.LOCK_SH)
        if letter in free:
            free.remove(letter)
            os.symlink(folder, self._link(letter))
        table.pop(letter, None)
        table[letter] = folder      # the last one was used last
        self.used[letter], self.folders[letter] = handle, folder

    def announcement(self):
        """What the helper tells Wine's drive manager, see axpcon.c."""
        return b"".join(letter.encode("ascii") + os.fsencode(folder) + b"\0"
                        for letter, folder in self.folders.items())

    def release(self):
        """The program has ended. Another one may still use the letter."""
        with lock(os.path.join(self.base, "lock")):
            for handle in self.used.values():
                handle.close()
            for letter in self.used:
                self._free(letter)
            self.used = {}

    def path(self, path):
        """The Windows name of a file, or "" if the program can't see it."""
        places = [("c", os.path.realpath(self.prefix.drive_c)),
                  *self.folders.items()]
        for letter, folder in sorted(places, key=lambda one: -len(one[1])):
            if path == folder:
                return letter.upper() + ":\\"
            start = folder.rstrip("/") + "/"
            if path.startswith(start):
                rest = path[len(start):].split("/")
                if not all(map(windows_name, rest)):
                    return ""
                return letter.upper() + ":\\" + "\\".join(rest)
        return ""

    def inside(self, folder):
        return bool(self.path(folder))
