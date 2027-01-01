# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""One small question, and short messages.

In a terminal both are plain text. Without one, PySide6 is used for the
question when it is installed, and the desktop's notifications for messages.
"""

import contextlib
import ctypes
import json
import os
import resource
import shutil
import subprocess
import sys


_CANCELLED = 3                      # the exit code of answer()
_PR_SET_DUMPABLE = 4                # prctl() of Linux
_ANSWER = ("import json, sys; words = json.load(sys.stdin); "
           "sys.path[:] = words[0]; from pc98run import ask; "
           "ask.answer(*words[1:])")


class NoAnswer(Exception):
    """Nobody could be asked, or the question was cancelled."""


class Cancelled(NoAnswer):
    """A person closed the question without an answer."""


def _terminal():
    return sys.stdin is not None and sys.stdin.isatty()


def _screen():
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def choose(title, text, options):
    """Return the number of the chosen option."""
    if _terminal():
        return _choose_terminal(text, options)
    if _screen():
        try:
            return _choose_window(title, text, options)
        except (ImportError, OSError):
            pass
    raise NoAnswer(text)


def _choose_terminal(text, options):
    print(text, file=sys.stderr)
    for number, option in enumerate(options, 1):
        print("  %d) %s" % (number, option), file=sys.stderr)
    while True:
        print("Number (empty to cancel): ", end="", file=sys.stderr,
              flush=True)
        answer = sys.stdin.readline().strip()
        if not answer:
            raise Cancelled("cancelled")
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return int(answer) - 1


def _choose_window(title, text, options):
    """PySide6 ends its whole process when the display does not work. So the
    window gets a process of its own. OSError: nothing could be shown."""
    done = subprocess.run(
        [sys.executable, "-I", *["-B"] * sys.dont_write_bytecode, "-c",
         _ANSWER], input=json.dumps([sys.path, title, text, list(options)]),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        check=False)
    if done.returncode == _CANCELLED:
        raise Cancelled("cancelled")
    answer = done.stdout.strip()
    if done.returncode or not answer.isdecimal() or \
            int(answer) >= len(options):
        raise OSError("the question could not be shown")
    return int(answer)


def _no_crash_record():
    """The system keeps no record when PySide6 crashes. Where it hands records
    to another program, a limit of one byte does what zero does not. When the
    limit is zero already it cannot be raised, and the kernel is told that
    this process has nothing to keep."""
    try:
        resource.setrlimit(resource.RLIMIT_CORE, (1, 1))
    except (ValueError, OSError):
        with contextlib.suppress(AttributeError, OSError):
            ctypes.CDLL(None).prctl(_PR_SET_DUMPABLE, 0, 0, 0, 0)


def answer(title, text, options):
    """The other process: shows the window and prints the number."""
    _no_crash_record()
    from PySide6.QtWidgets import QApplication, QDialog
    app = QApplication([APP_NAME])
    app.setDesktopFileName(APP_NAME)
    window, choices = _window(title, text, options)
    if window.exec() != QDialog.DialogCode.Accepted:
        sys.exit(_CANCELLED)
    print(choices.currentRow())


def _window(title, text, options):
    """The window and its list of choices."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QLabel,
                                   QListWidget, QVBoxLayout)
    window = QDialog()
    window.setWindowTitle(title)
    label = QLabel(text)
    label.setWordWrap(True)
    choices = QListWidget()
    choices.addItems(options)
    # Long choices are broken into lines and never cut off.
    choices.setWordWrap(True)
    choices.setTextElideMode(Qt.TextElideMode.ElideNone)
    choices.setHorizontalScrollBarPolicy(
        Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    choices.setResizeMode(QListWidget.ResizeMode.Adjust)
    choices.setCurrentRow(0)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                               QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(window.accept)
    buttons.rejected.connect(window.reject)
    choices.itemDoubleClicked.connect(lambda _item: window.accept())
    layout = QVBoxLayout(window)
    for widget in (label, choices, buttons):
        layout.addWidget(widget)
    window.resize(620, 340)
    return window, choices


APP_NAME = "pc98run"


def tell(text):
    """Show a message. It never waits for an answer."""
    print("pc98run: " + text, file=sys.stderr)
    if not _terminal() and _screen() and shutil.which("notify-send"):
        subprocess.run(["notify-send", "--app-name=pc98run", "pc98run", text],
                       check=False, timeout=5, stderr=subprocess.DEVNULL)
