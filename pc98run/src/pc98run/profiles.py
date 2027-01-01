# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Where files live, and one plain text profile per title."""

import configparser
import hashlib
import os
import re
import tempfile
import unicodedata

APP = "pc98run"
FORMAT = 1                  # since then a number in `speed` means MHz
CHOICES = {
    "platform": ("pc98", "ibmpc"),
    "saves": ("auto", "copy", "overlay", "original"),
    "speed": ("slow", "normal", "fast"),       # or a number of MHz
    "sound": ("26k", "86", "86+26k", "none"),
    "display": ("auto", "x11", "wayland"),
    "drawing": ("auto", "gpu", "opengl", "software"),
    # Only pc98play uses the following; see player.SETTINGS.
    "machine": ("pc9801vm", "pc9801vx", "pc9801rs", "pc9801ra", "pc9821as",
                "pc9821ap"),
    "dos": ("3.10", "6.20"),
    "disk": ("fast", "real"),
    "shape": ("square", "4:3"),
    "fullscreen": ("on", "off"),
    "smooth": ("on", "off"),
    "language": ("auto", "en", "ja"),
    "keys": ("position", "character"),
    "pad": ("joystick", "keys", "off"),
}


def _home(variable, default):
    path = os.environ.get(variable, "")
    if not os.path.isabs(path):                # the XDG rule: else ignore it
        path = os.path.join(os.path.expanduser("~"), *default)
    return os.path.join(path, APP)


def config_home():
    return _home("XDG_CONFIG_HOME", (".config",))


def data_home():
    return _home("XDG_DATA_HOME", (".local", "share"))


def title_folder(title_id):
    return os.path.join(data_home(), "titles", title_id)


def make_id(name, *parts):
    """A readable name plus a check sum of what identifies the title."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore")
    slug = re.sub(rb"[^A-Za-z0-9]+", b"-", plain).strip(b"-").lower()[:40]
    total = hashlib.sha256()
    for part in parts:
        total.update(part if isinstance(part, bytes) else
                     str(part).encode("utf-8", "surrogateescape"))
        total.update(b"\0")
    return "%s-%s" % (slug.decode() or "title", total.hexdigest()[:12])


class Profile:
    """Settings of one title. Unknown keys are kept when it is saved."""

    def __init__(self, title_id):
        self.title_id = title_id
        self.path = os.path.join(config_home(), "titles", title_id + ".ini")
        self.data = _parser()
        self.changed = False
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8",
                      errors="surrogateescape") as handle:
                self.data.read_file(handle)

    def get(self, key, default="", section="run"):
        return self.data.get(section, key, fallback=default)

    def set(self, key, value, section="run"):
        value = re.sub(r"[\r\n]+", " ", str(value))
        if self.get(key, None, section) == value:
            return
        if not self.data.has_section(section):
            self.data.add_section(section)
        self.data.set(section, key, value)
        self.changed = True

    def remove(self, key, section="run"):
        if self.data.has_section(section) and \
                self.data.remove_option(section, key):
            self.changed = True

    def extras(self, engine):
        """Raw settings that the user wants in an engine's configuration."""
        if not self.data.has_section(engine):
            return {}
        return dict(self.data.items(engine))

    def save(self):
        if not self.get("format", section="title"):
            self.set("format", FORMAT, "title")
        if not self.changed:
            return
        folder = os.path.dirname(self.path)
        os.makedirs(folder, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=folder, suffix=".new")
        with os.fdopen(handle, "w", encoding="utf-8",
                       errors="surrogateescape") as out:
            out.write("# pc98run settings for one title. See the pc98run "
                      "README for every key.\n\n")
            self.data.write(out)
        os.replace(temporary, self.path)
        self.changed = False


def common():
    """The user's own defaults for all titles: settings.ini, [run]."""
    parser = _parser()
    path = os.path.join(config_home(), "settings.ini")
    if os.path.exists(path):
        with open(path, encoding="utf-8", errors="surrogateescape") as handle:
            parser.read_file(handle)
    return dict(parser.items("run")) if parser.has_section("run") else {}


def _parser():
    parser = configparser.RawConfigParser(
        delimiters=("=",), comment_prefixes=("#", ";"), strict=False)
    parser.optionxform = str                    # keep upper and lower case
    return parser


def load(title_id, source):
    """The profile for a folder with a program. When its files were changed in
    place, their check sum differs, so look for the same location as well.
    Titles on disk images are found by library.py."""
    profile = Profile(title_id)
    if os.path.exists(profile.path):
        return profile
    folder = os.path.dirname(profile.path)
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not name.endswith(".ini"):
            continue
        try:
            other = Profile(name[:-4])
        except configparser.Error:
            continue
        if other.get("source", section="title") == source:
            return other
    return profile
