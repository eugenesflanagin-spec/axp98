# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Find the other disks of a title and put them in a sensible order."""

import os
import re
import unicodedata

from . import images

MAX_FILES = 400          # do not search enormous folders
FIRST, LAST = -1, 900    # places for "system" and "user" disks

# "(Disk 2 of 5)", "Disk B", "DISK_1", "disc-3"
_WORD = re.compile(r"(?:dis[kc]|dsk|ディスク)[\s_.\-]*"
                   r"([0-9]{1,2}|[a-z](?![a-z]))", re.IGNORECASE)
# "A_DISK"
_BEFORE = re.compile(r"^([0-9]{1,2}|[a-z])[\s_\-]*dis[kc]$", re.IGNORECASE)
_TAIL = re.compile(r"^(.*?)([\s_\-.(\[]*)([0-9]{1,2}|[a-z])[)\]]?$",
                   re.IGNORECASE)
_ALTERNATE = re.compile(r"\[(?:a|b|o|h)\d*\]", re.IGNORECASE)
_EARLY = ("system", "sys", "sy", "boot", "start", "起動", "システム", "しすてむ",
          "game", "gm", "main", "master", "program", "prg")
_LATE = ("user", "usr", "us", "save", "sv", "ユーザ", "data disk")
# Stricter than _LATE: such a disk does not count when titles are compared.
_USER = re.compile(r"^(?:user|usr|us|save|sv|ユーザー?|セーブ)[\s_\-]*(?:data)?"
                   r"[\s_\-]*(?:dis[kc]|dsk|ディスク)?[\s_\-]*\d{0,2}$")


def _plain(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    return unicodedata.normalize("NFKC", stem)


def _place(token):
    token = token.lower()
    if token.isdigit():
        return int(token)
    if len(token) == 1 and token.isalpha():
        return ord(token) - ord("a") + 1
    if token.startswith(_EARLY):
        return FIRST
    if token.startswith(_LATE):
        return LAST
    return 500


def split_name(path):
    """Return (what the disks share, place in the set, how sure)."""
    name = _plain(path)
    match = _BEFORE.match(name)
    if match:
        return "", _place(match.group(1)), "word"
    match = _WORD.search(name)
    if match:
        rest = name[:match.start()].strip(" _-.([").lower()
        return rest, _place(match.group(1)), "word"
    match = _TAIL.match(name)
    if match and match.group(1):
        return match.group(1).lower(), _place(match.group(3)), "tail"
    return name.lower(), 0, "none"


def _alternate(path):
    return tuple(_ALTERNATE.findall(os.path.basename(path).lower()))


def _shared_start(first, second):
    """Names such as 46okumsy and 46okumd1: a long common start, then at
    most three characters. Returns the length of the common start or 0."""
    first, second = _plain(first).lower(), _plain(second).lower()
    count = len(os.path.commonprefix([first, second]))
    longest = max(len(first), len(second))
    if count >= 4 and count >= 0.6 * longest and longest - count <= 3:
        return count
    return 0


def find(path, boots=None):
    """All floppies of the title that `path` belongs to, in order.

    `boots(path)` tells whether a disk starts by itself with DOS. Two such
    disks without the word "disk" in the name are two different titles."""
    path = os.path.abspath(path)
    folder, ending = os.path.dirname(path), os.path.splitext(path)[1].lower()
    try:
        names = os.listdir(folder)
    except OSError:
        return [path]
    others = [os.path.join(folder, name) for name in names
              if os.path.splitext(name)[1].lower() == ending
              and name != os.path.basename(path)]
    others = [other for other in others if os.path.isfile(other)
              and _alternate(other) == _alternate(path)]
    if not others or len(others) > MAX_FILES:
        return [path]

    shared, _, how = split_name(path)
    if how == "word":
        group = [other for other in others
                 if split_name(other)[::2] == (shared, how)]
        return order([path] + group)
    group = [other for other in others if _shared_start(path, other)
             or (how == "tail" and split_name(other)[::2] == (shared, how))]
    if group and not (boots and boots(path) and
                      any(boots(other) for other in group)):
        return order([path] + group)
    return [path]


def _rests(paths):
    """What is left of each name behind the part that all names share."""
    names = {path: _plain(path).lower() for path in paths}
    prefix = os.path.commonprefix(list(names.values()))
    return {path: name[len(prefix):].strip(" _-.()[]")
            for path, name in names.items()}


def order(paths):
    """Sort by disk number or letter; system disks first, user disks last."""
    rests = _rests(paths)

    def key(path):
        _, place, how = split_name(path)
        rest = rests[path]
        if how != "word" and rest:
            digits = re.match(r"^[a-z]?(\d{1,2})$", rest)
            place = int(digits.group(1)) if digits else _place(rest)
        return place, _plain(path).lower()

    return sorted(paths, key=key)


def user_disks(paths):
    """Those that are for saves only, by their names: "saga_us" beside
    "saga_d1", or "Saga (User Disk)" beside "Saga (Disk 1)". A disk that is
    alone has nothing to compare its name with."""
    return {path for path, rest in _rests(paths).items() if _USER.match(rest)}


def common_name(paths):
    """What to call a title that has these disks. May be empty."""
    names = [_plain(path) for path in paths]
    if len(names) == 1:
        return names[0].strip()
    match = _WORD.search(names[0])
    if match:
        return names[0][:match.start()].strip(" _-.([")
    return os.path.commonprefix(names).strip(" _-.([")


def bootable_first(paths, starts):
    """Move the first disk that starts by itself to the front."""
    if not paths or starts(paths[0]):
        return paths
    for path in paths[1:]:
        if starts(path):
            return [path] + [other for other in paths if other != path]
    return paths


def is_image_name(name):
    ending = os.path.splitext(name)[1].lower()
    return ending in images.ENDINGS.values() or ending in images.RAW_NAMES \
        or ending in images.FIM_NAMES or ending in images.DCP_NAMES \
        or ending in (".88d", ".d98", ".98d")
