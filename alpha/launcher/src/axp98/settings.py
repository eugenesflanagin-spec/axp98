# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Settings: for all Alpha programs, and for one program.

    ~/.config/axp98/alpha.ini               for all
    ~/.config/axp98/programs/SHA256.ini     for one program

A program is known by the SHA-256 of its file, so its settings stay when it is
moved or renamed. The keys are explained in alpha/docs/settings.md.
"""

import configparser
import io
import os
from dataclasses import dataclass, field

from . import files, libs
from .ui import Stop

AUTO = "auto"
CHOICES = {
    "jit": ("off", "on", "verify", "guard"),
    "windows": ("nt351", "nt40", "win2000", "wine"),
    "display": (AUTO, "wayland", "x11"),
}
LISTS = ("libraries", "share", "without", "agreed")
KEYS = ("cores", *CHOICES, *LISTS)
# The name of a folder can be any bytes. They stay as they are in the file.
ERRORS = "surrogateescape"


def _base(variable, default):
    value = os.environ.get(variable, "")
    if not os.path.isabs(value):
        value = os.path.join(os.path.expanduser("~"), default)
    return os.path.join(value, "axp98")


def config_folder():
    return _base("XDG_CONFIG_HOME", ".config")


def data_folder():
    return os.path.join(_base("XDG_DATA_HOME", ".local/share"), "alpha")


def program_file(digest):
    return os.path.join(config_folder(), "programs", digest + ".ini")


@dataclass
class Settings:
    cores: int = 0                  # 0: all
    jit: str = ""                   # "": what the engine does by itself
    windows: str = "win2000"
    display: str = AUTO
    libraries: list = field(default_factory=list)   # the user's own
    share: list = field(default_factory=list)       # more visible folders
    without: list = field(default_factory=list)     # unusable, known to user
    agreed: list = field(default_factory=list)      # asked, and answered yes


def check(key, value, place):
    """Turn the text of a setting into its value."""
    value = value.strip()
    if key in LISTS:
        found = [line.strip() for line in value.splitlines() if line.strip()]
        if key == "libraries":
            for name in found:
                if not libs.replaceable(name):
                    raise Stop("own-listed", name=name, file=place)
            found = [libs.full(name) for name in found]
        return found
    if key == "cores":
        if value.lower() == "all":
            return 0
        # Python refuses to turn thousands of digits into a number.
        if value.isascii() and value.isdigit() and len(value) < 10 and \
                1 <= int(value) <= 4096:
            return int(value)
        choices = ("all", "1", "2", "3", "...")
    else:
        choices = CHOICES[key]
        if value.lower() in choices:
            return value.lower()
    raise Stop("bad-setting", key=key, value=value, file=place,
               choices=", ".join(choices))


def _read(path):
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(files.read(path, ERRORS))
    except FileNotFoundError:
        pass
    except OSError as error:
        raise Stop("no-access", name=path, reason=error.strerror) from None
    except configparser.Error:
        raise Stop("bad-file", file=path) from None
    return parser


def load(digest, given=None):
    """The settings of a program. `given` are those of this one start."""
    found = Settings()
    for path in (os.path.join(config_folder(), "alpha.ini"),
                 program_file(digest)):
        parser = _read(path)
        for key in KEYS:
            if parser.has_option("run", key):
                value = check(key, parser.get("run", key), path)
                if key in LISTS:
                    value = getattr(found, key) + [
                        item for item in value
                        if item not in getattr(found, key)]
                setattr(found, key, value)
    for key, value in (given or {}).items():
        if key in LISTS:
            value = getattr(found, key) + value
        else:
            value = check(key, value, "--" + key)
        setattr(found, key, value)
    return found


def remember(digest, name, values):
    """Write settings into the file of one program."""
    # What another start of axp98 writes at this moment must not get lost.
    with files.lock(os.path.join(data_folder(), "settings.lock")):
        _remember(program_file(digest), name, values)


def _remember(path, name, values):
    parser = _read(path)
    for section in ("program", "run"):
        if not parser.has_section(section):
            parser.add_section(section)
    parser.set("program", "name", name.replace("\n", " "))
    for key, value in values.items():
        if key in LISTS:
            if key == "share":
                for folder in value:
                    if check(key, folder, path) != [folder]:
                        raise Stop("not-remembered", folder=folder)
            old = check(key, parser.get("run", key, fallback=""), path)
            value = "\n" + "\n".join(
                old + [item for item in value if item not in old])
        parser.set("run", key, value)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = io.StringIO()
    text.write("# Settings of one program for axp98.\n"
               "# The name is only for you; the file name decides.\n")
    parser.write(text)
    files.write(path, text.getvalue(), ERRORS)
