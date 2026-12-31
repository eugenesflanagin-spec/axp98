# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""One small question, and short messages.

In a terminal both are plain text. Without one, PySide6 is used for the
question when it is installed, and the desktop's notifications for messages.
"""

import os
import shutil
import subprocess
import sys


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
        except ImportError:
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
    from PySide6.QtWidgets import QApplication, QDialog
    app = QApplication.instance() or QApplication([APP_NAME])
    app.setDesktopFileName(APP_NAME)
    window, choices = _window(title, text, options)
    if window.exec() != QDialog.DialogCode.Accepted:
        raise Cancelled("cancelled")
    return choices.currentRow()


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
