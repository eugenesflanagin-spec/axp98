# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Messages: one sentence, and one thing to do.

In a terminal they are plain text. Without one, a window is shown by kdialog
or zenity, or else a notification by notify-send, whichever is installed.
"""

import html
import json
import os
import shutil
import subprocess
import sys

TITLE = "axp98"
PATIENCE = 5                    # seconds for a notification
FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir,
                    os.pardir, "messages.json")
_texts = {}
_silent = set()                 # a notification that did not end


class Stop(Exception):
    """End here and show a message. `code` is the exit code of axp98."""

    def __init__(self, message, code=None, **values):
        super().__init__(message)
        self.message, self.code, self.values = message, code, values


def language():
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(name)
        if value:
            return value.split(".")[0].split("@")[0]
    return "en"


def text(message, **values):
    """The text for a message, in the user's language if there is one."""
    if not _texts:
        with open(FILE, encoding="utf-8") as handle:
            _texts.update((name, group) for name, group in
                          json.load(handle).items() if isinstance(group, dict))
    wanted = language()
    for name in (wanted, wanted.split("_")[0], "en"):
        found = _texts.get(name, {}).get(message)
        if found:
            break
    if not values:
        return found
    return found.format_map({key: shown(value)
                             for key, value in values.items()})


def plain(value):
    """A name can hold anything, also signs that steer a terminal: keep it to
    one line of plain text. Names come from the disk and out of programs."""
    return "".join(sign if sign.isprintable() else "\N{REPLACEMENT CHARACTER}"
                   for sign in str(value))


def show(line):
    """One line of an answer such as that of --info."""
    print(plain(line))


def shown(value):
    """A name in a message, which must not be too long either."""
    value = plain(value)
    return value if len(value) <= 300 else value[:140] + " ... " + value[-140:]


def visible_terminal():
    """Is there a terminal that the user looks at?

    A desktop that was started from a text console hands that console on to
    every program. Nobody sees it, so it doesn't count.
    """
    for number in (0, 1, 2):
        try:
            name = os.ttyname(number)
        except OSError:
            continue
        console = name.startswith("/dev/tty") and name[8:].isdigit()
        if not (console and screen()):
            return True
    return False


def screen():
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _run(command, wait=True):
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
    return process.wait() if wait else process


def _tool():
    if screen():
        for name in ("kdialog", "zenity"):
            if shutil.which(name):
                return name
    return "notify-send" if shutil.which("notify-send") else ""


def _rich(value):
    """kdialog guesses whether a text has tags, and a file name can hold some.
    So it always gets rich text in which every sign of ours stands for itself.
    It also turns \\n and the like into other signs. zenity does neither with
    --no-markup.
    """
    value = html.escape(value, quote=False).replace("\\", "\\\\")
    return '<p style="white-space: pre-wrap">%s</p>' % value.replace(
        "\n", "<br>")


def _notify(value):
    """It waits for the desktop, but no program waits for it longer than some
    seconds, and only once. Returns whether the desktop took it."""
    if _silent:
        return False
    process = _run(["notify-send", "--app-name=" + TITLE, "--", TITLE,
                    html.escape(value, quote=False)], wait=False)
    try:
        return not process.wait(PATIENCE)
    except subprocess.TimeoutExpired:
        _silent.add(True)
        process.kill()
        process.wait()
        return False


def tell(message, error=True, **values):
    """Show a message that needs no answer."""
    value = text(message, **values)
    if visible_terminal():
        print("%s: %s" % (TITLE, value.replace("\n\n", "\n")),
              file=sys.stderr)
        return
    tool = _tool()
    if tool == "kdialog":
        _run(["kdialog", "--title", TITLE,
              "--error" if error else "--msgbox", _rich(value)])
    elif tool == "zenity":
        _run(["zenity", "--title=" + TITLE, "--no-markup", "--width=420",
              "--error" if error else "--info", "--text=" + value])
    elif tool:
        _notify(value)
    print("%s: %s" % (TITLE, value), file=sys.stderr)


def note(value):
    """A line that nobody has to answer or close."""
    value = plain(value)
    if visible_terminal() or not (screen() and shutil.which("notify-send")) \
            or not _notify(value):
        print("%s: %s" % (TITLE, value), file=sys.stderr)


def offer(button, message, **values):
    """Show a message with one thing to do. True: the user wants it."""
    value = text(message, **values)
    if visible_terminal():
        print("%s: %s" % (TITLE, value.replace("\n\n", "\n")),
              file=sys.stderr)
        if not (sys.stdin.isatty() and sys.stderr.isatty()):
            return False
        print("%s? [y/N] " % text(button), end="", file=sys.stderr,
              flush=True)
        return sys.stdin.readline().strip().lower() in ("y", "yes")
    tool = _tool()
    print("%s: %s" % (TITLE, value), file=sys.stderr)
    if tool == "kdialog":
        return not _run(["kdialog", "--title", TITLE, "--warningyesno",
                         _rich(value), "--yes-label", text(button),
                         "--no-label", text("button-close")])
    if tool == "zenity":
        return not _run(["zenity", "--question", "--title=" + TITLE,
                         "--no-markup", "--width=420", "--icon=dialog-warning",
                         "--text=" + value,
                         "--ok-label=" + text(button),
                         "--cancel-label=" + text("button-close")])
    if tool:
        _notify(value)
    return False


class Busy:
    """A message that stays while something takes time."""

    def __init__(self, message):
        self.message, self.process = message, None

    def __enter__(self):
        value = text(self.message)
        print("%s: %s" % (TITLE, value), file=sys.stderr)
        if visible_terminal():
            return self
        tool = _tool()
        if tool == "kdialog":
            self.process = _run(["kdialog", "--title", TITLE, "--msgbox",
                                 _rich(value)], wait=False)
        elif tool == "zenity":
            self.process = _run(
                ["zenity", "--info", "--title=" + TITLE, "--no-markup",
                 "--width=420", "--text=" + value], wait=False)
        elif tool:
            _notify(value)
        return self

    def __exit__(self, *_):
        if self.process:
            if self.process.poll() is None:
                self.process.terminate()
            self.process.wait()
