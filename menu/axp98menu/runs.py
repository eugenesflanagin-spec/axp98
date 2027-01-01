# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Programs that run at the same time know of each other.

When a shortcut appears while two programs run, one of them has made it: that
one is a setup, and the other one is not. Each run has a small file in
~/.local/share/axp98/menu/runs, which it keeps locked until it ends. The last
one that ends takes all of them away.
"""

import contextlib
import fcntl
import json
import os
import time

from . import records

FOLDER = "runs"


class Run:
    """`is_setup`: the program says by its name or its text that it is one."""

    def __init__(self, store, is_setup):
        self.store, self.is_setup = store, is_setup
        self.folder = os.path.join(store.folder, FOLDER)
        self.begin, self.path, self.handle = time.monotonic(), "", None
        with store.lock():
            os.makedirs(self.folder, exist_ok=True)
            self._clean(self._others())
            path = os.path.join(self.folder, "%d-%d.json" % (
                os.getpid(), time.monotonic_ns()))
            self.handle = open(path, "x+",      # pylint: disable=R1732
                               encoding="ascii")
            self.path = path
            try:
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self._write(None)
            except OSError:
                self.handle.close()
                raise

    def _write(self, end):
        self.handle.seek(0)
        self.handle.truncate()
        json.dump({"setup": self.is_setup, "begin": self.begin, "end": end},
                  self.handle)
        self.handle.flush()

    def _others(self):
        """{file: (is it a setup, when it began, when it ended)}. The end is
        None while it runs, and -1 when it was cut off."""
        found = {}
        for name in os.listdir(self.folder):
            path = os.path.join(self.folder, name)
            if path == self.path:
                continue
            with contextlib.suppress(FileNotFoundError), \
                    open(path, encoding="ascii",
                         opener=records.at_once) as handle:
                try:
                    fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    runs = False
                except BlockingIOError:
                    runs = True
                try:
                    data = json.load(handle)
                    begin, end = float(data["begin"]), data["end"]
                    found[path] = bool(data["setup"]), begin, None if runs \
                        else -1 if end is None else float(end)
                except (ValueError, TypeError, KeyError, RecursionError):
                    found[path] = False, 0, None if runs else -1
        return found

    @staticmethod
    def _clean(others):
        """Those that no running program has met are not needed any more."""
        first = min((begin for _, begin, end in others.values()
                     if end is None), default=float("inf"))
        for path, (_, _, end) in others.items():
            if end is not None and end < first:
                with contextlib.suppress(OSError):
                    os.unlink(path)

    def finish(self):
        """Is each program that ran during this one a setup? A list of yes
        and no."""
        if not self.handle:
            return []
        with self.store.lock():
            others = self._others()
            met = [is_setup for is_setup, _, end in others.values()
                   if end is None or end > self.begin]
            self._write(time.monotonic())
            self.handle.close()         # this opens the lock, too
            self.handle, self.path = None, ""
            self._clean(self._others())
            with contextlib.suppress(OSError):
                os.rmdir(self.folder)
        return met


def start(store, is_setup):
    """A Run, or None when this folder cannot be used."""
    try:
        return Run(store, is_setup)
    except (OSError, records.Later, records.NotHere):
        return None


def finish(run):
    try:
        return run.finish() if run else []
    except (OSError, records.Later):
        return []
