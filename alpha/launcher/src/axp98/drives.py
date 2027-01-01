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

from . import files
from .ui import Stop

LETTERS = "defghijklmnopqrstuvwxy"
BAD_SIGNS = set('\\:*?"<>|')
# Windows takes these names for a printer and the like, whatever ending follows
DEVICES = {"con", "prn", "aux", "nul", "conin$", "conout$",
           *("com%d" % n for n in range(1, 10)),
           *("lpt%d" % n for n in range(1, 10))}
# Letters in the Windows name of the current folder. With one more, a program
# starts but crashes (measured with the Wine of axp98).
LONGEST_FOLDER = 258


def windows_name(name):
    """Can Windows use this file name as it is?"""
    return not (BAD_SIGNS & set(name) or name[-1:] in " ." or
                any(ord(sign) < 32 for sign in name) or
                any(0xD800 <= ord(sign) < 0xE000 for sign in name))


def device_name(name):
    """Is this what Windows calls a device? A program or a current folder
    cannot have such a name."""
    return name.split(".")[0].rstrip(" ").lower() in DEVICES


class Drives:
    """The letters that this start of a program uses."""

    def __init__(self, prefix):
        self.prefix = prefix
        self.base = os.path.join(prefix.data, "drives")
        self.used = {}              # letter -> open lock file
        self.folders = {}           # letter -> folder

    def _table(self):
        try:
            found = json.loads(files.read(
                os.path.join(self.base, "letters.json")))
            return {key: value for key, value in found.items()
                    if key in LETTERS and isinstance(value, str)}
        except (OSError, ValueError, AttributeError, RecursionError):
            return {}

    def _link(self, letter):
        return os.path.join(self.prefix.dosdevices, letter + ":")

    def _free(self, letter):
        """Remove a letter if no running program has it. True: it is free."""
        with files.open_lock(os.path.join(self.base, letter)) as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
            for name in (letter + ":", letter + "::"):
                path = os.path.join(self.prefix.dosdevices, name)
                if os.path.islink(path):
                    os.unlink(path)
        return True

    def give(self, folders, wish=""):
        """Let the program see these folders. `wish` is the letter that the
        first one should have, because a shortcut names it."""
        with files.lock(os.path.join(self.base, "lock")):
            table = self._table()
            free = [letter for letter in LETTERS if self._free(letter)]
            for folder in folders:
                if self.inside(folder):
                    continue
                self._give(folder, table, free, wish)
                wish = ""
            files.write(os.path.join(self.base, "letters.json"),
                        json.dumps(table, indent=1))

    def _give(self, folder, table, free, wish):
        known = [letter for letter, place in table.items() if place == folder]
        if wish and (wish in free or
                     os.path.realpath(self._link(wish)) == folder):
            known = [wish]          # another folder can have had it meanwhile
            for name in [name for name in table if table[name] == folder]:
                table.pop(name)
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
        handle = files.open_lock(os.path.join(self.base, letter))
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
        with files.lock(os.path.join(self.base, "lock")):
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
