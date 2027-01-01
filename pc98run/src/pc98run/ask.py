# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""One small question, and short messages.

In a terminal both are plain text. Without one, a question gets a window, made
by what is there: pc98play, PySide6, kdialog or zenity. A message goes to the
desktop's notifications, and one that says why nothing runs gets a window.
"""

import contextlib
import ctypes
import html
import json
import os
import re
import resource
import shutil
import subprocess
import sys

from . import player

_CANCELLED, _MISSING = 3, 4         # exit codes of answer()
_PR_SET_DUMPABLE = 4                # prctl() of Linux
PATIENCE = 5                        # seconds for a notification
_silent = set()                     # the desktop took none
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
        for way in (_choose_player, _choose_window, _choose_tool):
            try:
                return way(title, text, options)
            except (ImportError, OSError, player.PlayerError):
                continue                      # it is not installed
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


def _choose_player(title, text, options):
    options = list(options)
    if len(options) == 1:                     # one answer is no choice
        options.append("Start nothing")
        if player.ask(title, text, options) == 0:
            return 0
        raise Cancelled("cancelled")
    number = player.ask(title, text, options)
    if number is None:
        raise Cancelled("cancelled")
    return number


def _choose_window(title, text, options):
    """PySide6 ends its whole process when the display does not work. So the
    window gets a process of its own. Without options it shows a message.
    ImportError: there is no PySide6. NoAnswer: the display does not work, so
    nothing else can show a window either."""
    done = subprocess.run(
        [sys.executable, "-I", *["-B"] * sys.dont_write_bytecode, "-c",
         _ANSWER], input=json.dumps([sys.path, title, text, list(options)]),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        check=False)
    if done.returncode == _CANCELLED:
        raise Cancelled("cancelled")
    if done.returncode == _MISSING:
        raise ImportError("PySide6")
    answer = done.stdout.strip()
    if done.returncode or not answer.isdecimal() or \
            int(answer) >= max(1, len(options)):
        raise NoAnswer(text)
    return int(answer)


def _is_yes_or_no(options):
    """Then a button for the one thing to do is enough, and no list."""
    return len(options) == 1 or options[1:] == ["Cancel"]


def _tool():
    """A small program of the desktop that shows questions, or ImportError."""
    for name in ("kdialog", "zenity"):
        if shutil.which(name):
            return name
    raise ImportError("kdialog, zenity")


def _rich(text):
    """kdialog reads tags and signs such as \\n in a text. Names of files can
    hold them, and they are shown as they are."""
    text = html.escape(text, quote=False).replace("\\", "\\\\")
    return '<p style="white-space: pre-wrap">%s</p>' % text.replace(
        "\n", "<br>")


def _choose_tool(title, text, options):
    """The same with kdialog or zenity, which most desktops have."""
    tool, options = _tool(), list(options)
    if _is_yes_or_no(options):
        _run_tool(text, ["kdialog", "--title", title, "--yesno", _rich(text),
                         "--yes-label", options[0], "--no-label", "Cancel"]
                  if tool == "kdialog" else
                  ["zenity", "--question", "--title=" + title, "--no-markup",
                   "--width=420", "--text=" + text,
                   "--ok-label=" + options[0], "--cancel-label=Cancel"])
        return 0
    if tool == "zenity":
        # It shows a "--" as a row when another row begins with a dash.
        options = [" " * option.startswith("-") + option for option in options]
    rows = [part for number, option in enumerate(options, 1)
            for part in (str(number), option)]
    answer = _run_tool(text, ["kdialog", "--title", title, "--menu",
                              _rich(text), "--", *rows]
                       if tool == "kdialog" else
                       ["zenity", "--list", "--title=" + title, "--text=" +
                        html.escape(text, quote=False), "--column=",
                        "--column=", "--hide-column=1", "--hide-header",
                        "--width=620", "--height=340", *rows])
    if not answer:                            # OK without a choice
        raise Cancelled("cancelled")
    if not answer.isdecimal() or not 1 <= int(answer) <= len(options):
        raise NoAnswer(text)
    return int(answer) - 1


def _run_tool(text, command):
    """What it prints. Cancelled: somebody closed the window. NoAnswer: there
    was none, because the display does not work."""
    done = subprocess.run(command, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, errors="replace",
                          check=False, preexec_fn=_no_crash_record)
    if done.returncode in (1, 2) and not (
            command[0] == "zenity" and "display" in done.stderr.lower()):
        raise Cancelled("cancelled")
    if done.returncode:
        raise NoAnswer(text)
    return done.stdout.strip()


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
    try:
        from PySide6.QtWidgets import QApplication, QDialog
    except ImportError:
        sys.exit(_MISSING)
    app = QApplication([APP_NAME])
    app.setDesktopFileName(APP_NAME)
    window, choices = _window(title, text, options)
    if window.exec() != QDialog.DialogCode.Accepted:
        sys.exit(_CANCELLED)
    print(max(0, choices.currentRow()))


def _window(title, text, options):
    """The window and its list of choices. The list is not shown when a
    button is enough."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QLabel,
                                   QListWidget, QVBoxLayout)
    window = QDialog()
    window.setWindowTitle(title)
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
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
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
    if options:
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
    has_list = bool(options) and not _is_yes_or_no(options)
    if options and not has_list:
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(options[0])
    buttons.accepted.connect(window.accept)
    buttons.rejected.connect(window.reject)
    choices.itemDoubleClicked.connect(lambda _item: window.accept())
    layout = QVBoxLayout(window)
    for widget in (label, choices, buttons):
        layout.addWidget(widget)
    choices.setVisible(has_list)
    window.resize(620, 340 if has_list else 140)
    return window, choices


APP_NAME = "pc98run"


def tell(text, only_print=False):
    """Show a message. It never waits for an answer, and a desktop that takes
    no notifications costs some seconds once."""
    print("pc98run: " + text, file=sys.stderr)
    if only_print or _silent or _terminal() or not _screen() or \
            not shutil.which("notify-send"):
        return
    try:
        # Desktops read tags in this text, and a name of a file can hold some.
        subprocess.run(["notify-send", "--app-name=pc98run", "--", "pc98run",
                        html.escape(text, quote=False)],
                       check=False, timeout=PATIENCE,
                       stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        _silent.add(True)


def stop(text, may_wait=True):
    """Say why nothing runs. Without a terminal it stands in a window until
    somebody has read it, because a notification is gone after seconds."""
    if may_wait and not _terminal() and _screen():
        shown = text if text[-1:] in ".?!" else text + "."
        if not re.match(r"\S*[\d/]", shown):  # no name of a program or file
            shown = shown[:1].upper() + shown[1:]
        if _show(shown):
            tell(text, only_print=True)
            return
    tell(text)


def _show(text):
    """A window with a message. Returns whether somebody could read it."""
    for way in (_show_player, _choose_window, _show_tool):
        try:
            way(APP_NAME, text, [])
        except Cancelled:
            pass                              # closed in another way
        except NoAnswer:
            return False
        except (ImportError, OSError, player.PlayerError):
            continue
        return True
    return False


def _show_player(title, text, _options):
    player.message(title, text)


def _show_tool(title, text, _options):
    _run_tool(text, ["kdialog", "--title", title, "--sorry", _rich(text)]
              if _tool() == "kdialog" else
              ["zenity", "--warning", "--title=" + title, "--no-markup",
               "--width=420", "--text=" + text])
