# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
# Licensed under LGPL-2.1-or-later.
"""What pc98run and pc98play, the player of this project, say to each other.

pc98play decides nothing: it gets a job file that names every disk, the
computer and each setting. The form of all files here is described in
`pc98/contract`. The plan for a start is made in `engines.Pc98Play`.
"""

import contextlib
import functools
import json
import os
import re
import shutil
import subprocess
import tempfile

NAME = "pc98play"
# The word in [run] of a profile, and the place in the job file.
SETTINGS = {
    "machine": "machine.model", "dos": "machine.dos", "disk": "machine.disk",
    "volume": "sound.volume", "scale": "window.scale",
    "shape": "window.shape", "fullscreen": "window.fullscreen",
    "smooth": "window.smooth", "language": "window.language",
    "keys": "input.keys", "panel_key": "input.panel_key", "pad": "input.pad",
    "font": "roms.font", "cores": "cores"}
_KEY_OF = {place: key for key, place in SETTINGS.items()}
_NUMBERS = {"scale": (1, 16), "volume": (0, 100), "cores": (1, 1024)}
_MAY_BE_AUTO = ("scale", "cores")
_LONGEST_SOCKET = 107                         # the limit of Linux


class PlayerError(Exception):
    """pc98play could not do what it was asked. The text says why."""


def find():
    """The program: named by AXP98_PC98PLAY, installed, or built in the source
    folder that pc98run is started from. Otherwise '': then pc98run uses the
    other emulators and does not speak of pc98play at all."""
    named = os.environ.get("AXP98_PC98PLAY", "")
    here = os.path.dirname(os.path.realpath(__file__))
    built = os.path.join(here, *[os.pardir] * 3, "pc98", "target", "release",
                         NAME)
    for place in [named] if named else [NAME, os.path.normpath(built)]:
        path = shutil.which(place)
        if path and _plays(path, os.stat(path).st_mtime_ns):
            return path
    return ""


@functools.lru_cache(maxsize=8)
def _plays(path, _changed):
    """Can it run a title? A pc98play that was built without an engine has
    nothing but a test picture to show, and it lacks --convert."""
    try:
        done = subprocess.run([path, "--help"], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, errors="replace",
                              timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return not done.returncode and "--convert" in done.stdout


# ------------------------------------------------------------------ settings

def value_of(key, text):
    """A setting of the profile as the job file wants it, or ValueError."""
    if key in _NUMBERS:
        if text == "auto" and key in _MAY_BE_AUTO:
            return text
        least, most = _NUMBERS[key]
        if not re.fullmatch(r"\d{1,4}", text) or \
                not least <= int(text) <= most:
            raise ValueError("%s = %s is not possible; use %sa number from "
                             "%d to %d" % (key, text, "auto or " if key in
                                           _MAY_BE_AUTO else "", least, most))
        return int(text)
    if key in ("fullscreen", "smooth"):
        return text == "on"
    if key == "font":
        return os.path.abspath(os.path.expanduser(text))
    return text


def raw_value(text):
    """A value from the section [pc98play]: a word, a number, true, false."""
    if text in ("true", "false"):
        return text == "true"
    with contextlib.suppress(ValueError):
        if re.fullmatch(r"-?\d+(?:\.\d+)?", text):
            return float(text) if "." in text else int(text)
    return text


def put(job, place, value):
    """Sets `window.scale` and the like in a job."""
    *groups, name = place.split(".")
    for group in groups:
        inner = job.setdefault(group, {})
        if not isinstance(inner, dict):
            raise ValueError("%s is no setting of pc98play" % place)
        job = inner
    job[name] = value


def read_changed(path):
    """What the user changed in the window: {word in [run]: text}."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        settings = data["settings"] if data["format"] == 1 else {}
        settings = dict(settings)
    except (OSError, ValueError, TypeError, KeyError):
        return {}
    found = {}
    for place, value in settings.items():
        if place in _KEY_OF and isinstance(value, (bool, int, str)):
            found[_KEY_OF[place]] = ("off", "on")[value] \
                if isinstance(value, bool) else str(value)
    return found


# --------------------------------------------------------------------- texts

def line(text, instead="PC-98"):
    """One line as the job file takes it: no control characters, and only
    letters that exist. A file name can hold other bytes."""
    text = text.encode("utf-8", "replace").decode("utf-8")
    text = re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", text).strip()
    return text or instead


def _show(option, title, text, choices=()):
    """Runs pc98play with a question or a message. Returns what it did."""
    program = find()
    if not program:
        raise PlayerError("pc98play is not there")
    lines = "\n".join(filter(None, (line(part, "") for part in
                                    text.split("\n")))) or "?"
    question = {"format": 1, "title": line(title), "text": lines}
    if choices:
        question["choices"] = [line(choice, "-") for choice in choices]
    with tempfile.TemporaryDirectory(prefix="pc98run-") as folder:
        path = os.path.join(folder, "question.json")
        with open(path, "w", encoding="utf-8") as out:
            json.dump(question, out)
        return subprocess.run([program, option, path], check=False,
                              stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, text=True)


def ask(title, text, choices):
    """The number of the answer from 0, or None when the user closed the
    window. PlayerError: nothing could be shown."""
    done = _show("--ask", title, text, choices)
    if done.returncode == 3:
        return None
    answer = done.stdout.strip()
    if done.returncode or not answer.isdecimal() or \
            not 1 <= int(answer) <= len(choices):
        raise PlayerError("the question could not be shown")
    return int(answer) - 1


def message(title, text):
    """Shows a message until the user has read it."""
    if _show("--message", title, text).returncode:
        raise PlayerError("the message could not be shown")


# --------------------------------------------------------------------- disks

def convert(path, stem):
    """Makes a copy of a disk image that pc98play can save into, when it
    cannot save into this one. Returns the ending of the copy, or ''. `stem`
    is the name of the copy without its ending."""
    done = subprocess.run([find() or NAME, "--convert", path, stem],
                          check=False, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, errors="replace")
    if done.returncode:
        raise PlayerError(last_words(done.stderr.splitlines()) or
                          "code %d" % done.returncode)
    ending = done.stdout.strip()
    if ending and not re.fullmatch(r"\.[a-z0-9]{1,8}", ending):
        raise PlayerError("pc98play gave the answer %r" % ending)
    return ending


def last_words(lines):
    """The last thing that pc98play said about itself."""
    for text in reversed(lines):
        if text.startswith(NAME + ": "):
            return text[len(NAME) + 2:].strip()
    return ""


# ------------------------------------------------------- the control socket

def _places(title_id):
    base = os.environ.get("XDG_RUNTIME_DIR", "")
    if not os.path.isdir(base):
        base = tempfile.gettempdir()
    # The end of an id is its check sum. The path has to be short.
    return base, "pc98run-%s-" % title_id[-16:].strip("-")


def new_socket(title_id):
    """A place for the socket of one start, in a new folder that only this
    user can open. pc98play refuses a place where something lies, and after
    a forced end the old socket still does. The caller holds the lock of the
    title, so nobody uses the old ones: they are removed."""
    base, start = _places(title_id)
    for name in os.listdir(base):
        if name.startswith(start):
            remove_socket(os.path.join(base, name, "control"))
    path = os.path.join(tempfile.mkdtemp(prefix=start, dir=base), "control")
    if len(os.fsencode(path)) > _LONGEST_SOCKET:
        os.rmdir(os.path.dirname(path))
        raise PlayerError("the path of the control socket is too long: "
                          + path)
    return path


def remove_socket(path):
    """Only what pc98run and pc98play made. Anything else stays."""
    with contextlib.suppress(OSError):
        os.unlink(path)
    with contextlib.suppress(OSError):
        os.rmdir(os.path.dirname(path))
