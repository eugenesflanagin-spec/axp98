# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Questions and messages: in a terminal, or with kdialog or zenity.

Names of programs stand in these texts, so kdialog gets every text with its
signs written as such, and zenity is told not to look for tags.
"""

import html
import os
import shutil
import subprocess
import sys

TITLE = "axp98"
PATIENCE = 5                    # seconds for a notification
_silent = set()                 # a notification that did not end


def terminal():
    return sys.stdin is not None and sys.stdin.isatty() and \
        sys.stderr is not None and sys.stderr.isatty()


def screen():
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _tool():
    return next((name for name in ("kdialog", "zenity")
                 if screen() and shutil.which(name)), "")


def can_ask():
    """Is there a terminal or a program that shows a question?"""
    return terminal() or bool(_tool())


def _run(command, limit=None):
    return subprocess.run(command, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, errors="replace", check=False,
                          timeout=limit)


def _rich(text):
    text = html.escape(text, quote=False).replace("\\", "\\\\")
    return '<p style="white-space: pre-wrap">%s</p>' % text.replace(
        "\n", "<br>")


def choose(text, choices, title=TITLE):
    """The number of the answer, or None when there is none."""
    if terminal():
        print(text, file=sys.stderr)
        for number, choice in enumerate(choices, 1):
            print("  %d) %s" % (number, choice), file=sys.stderr)
        print("Number (empty to cancel): ", end="", file=sys.stderr,
              flush=True)
        answer = sys.stdin.readline().strip()
    else:
        tool, rows = _tool(), []
        for number, choice in enumerate(choices, 1):
            if tool == "zenity" and choice.startswith("-"):
                choice = " " + choice       # it would show a "--" as a row
            rows += [str(number), choice]
        if tool == "kdialog":
            answer = _run(["kdialog", "--title", title, "--menu",
                           _rich(text), "--", *rows]).stdout.strip()
        elif tool == "zenity":
            answer = _run([
                "zenity", "--list", "--title=" + title, "--text=" +
                html.escape(text, quote=False), "--column=", "--column=",
                "--hide-column=1", "--hide-header", "--width=420",
                "--height=320", *rows]).stdout.strip()
        else:
            return None
    if answer.isascii() and answer.isdigit() and \
            1 <= int(answer) <= len(choices):
        return int(answer) - 1
    return None


def confirm(text, yes, no="Cancel", title=TITLE):
    """True only when somebody has said so. None: nobody could be asked."""
    if terminal():
        print("%s\n%s? [y/N] " % (text, yes), end="", file=sys.stderr,
              flush=True)
        return sys.stdin.readline().strip().lower() in ("y", "yes")
    tool = _tool()
    if tool == "kdialog":
        return not _run(["kdialog", "--title", title, "--yesno", _rich(text),
                         "--yes-label", yes, "--no-label", no]).returncode
    if tool == "zenity":
        return not _run(["zenity", "--question", "--title=" + title,
                         "--no-markup", "--width=420", "--text=" + text,
                         "--ok-label=" + yes, "--cancel-label=" + no
                         ]).returncode
    return None


def note(text, title=TITLE):
    """A message that nobody has to close."""
    if not terminal() and screen() and not _silent and \
            shutil.which("notify-send"):
        # It waits for the desktop, but no program waits for it for long.
        try:
            if not _run(["notify-send", "--app-name=" + title, "--", title,
                         html.escape(text, quote=False)],
                        PATIENCE).returncode:
                return
        except (OSError, subprocess.TimeoutExpired):
            _silent.add(True)
    if sys.stderr is not None:
        print("%s: %s" % (title, text), file=sys.stderr)


def tell(text, title=TITLE):
    """A message that has to be read, such as why nothing happens."""
    print("%s: %s" % (title, text), file=sys.stderr)
    tool = "" if terminal() else _tool()
    if tool == "kdialog":
        _run(["kdialog", "--title", title, "--msgbox", _rich(text)])
    elif tool == "zenity":
        _run(["zenity", "--info", "--title=" + title, "--no-markup",
              "--width=420", "--text=" + text])
