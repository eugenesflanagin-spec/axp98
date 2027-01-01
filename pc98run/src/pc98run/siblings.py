# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Find the other disks of a title and put them in a sensible order.

Two versions of one disk, such as an original and its translation, can lie in
one folder. Only one of them belongs to a set."""

import os
import re
import unicodedata

from . import images

MAX_FILES = 400          # do not search enormous folders
FIRST, LAST = -1, 900    # places for "system" and "user" disks
MOST_COUNTED = 20        # more disks that are only numbered are a collection

# "(Disk 2 of 5)", "Disk B", "DISK_1", "disc-3"
_WORD = re.compile(r"(?:dis[kc]|dsk|ディスク)[\s_.\-]*"
                   r"([0-9]{1,2}|[a-z](?![a-z]))", re.IGNORECASE)
# "A_DISK"
_BEFORE = re.compile(r"^([0-9]{1,2}|[a-z])[\s_\-]*dis[kc]$", re.IGNORECASE)
_TAIL = re.compile(r"^(.*?)([\s_\-.(\[]*)([0-9]{1,2}|[a-z])[)\]]?$",
                   re.IGNORECASE)
_ALTERNATE = re.compile(r"\[(?:a|b|o|h)\d*\]", re.IGNORECASE)
# What tells two versions of a disk apart: "game_1_en", "Disk 1 [T-En]".
_VERSION = (r"(?:en|eng|english|jp|jpn|ja|jap|japanese|fr|es|it|pt|ru|ko|kr|cn"
            r"|zh|org|orig|original|patch|patched|alt)")
_GAP, _END = r"[\s_\-.(\[]", r"[)\]]*$"
_VERSION_LAST = re.compile(
    r"^(?:(.*[0-9])%s*([ej]|%s)|(.*[^\s_\-.(\[])%s+(%s)|"
    r"(.{4,}?)(en|eng|jp|jpn))%s" % (_GAP, _VERSION, _GAP, _VERSION, _END))
_LETTER_LAST = re.compile(r"^(.*[0-9])%s*([a-z])%s" % (_GAP, _END))
_VERSION_WORD = re.compile("[ej]|" + _VERSION)
_NUMBER_LAST = re.compile(r"^(.*?)%s*([0-9]{1,2}|[a-z])[)\]]?$" % _GAP)
_OF = re.compile(r"^\s*of\s*[0-9]{1,2}")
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


def _lettered(paths):
    """Beginnings of names after which a letter counts the disks. "2E" and
    "2J" are the English and the Japanese disk 2, unless there is a "2A"."""
    matches = [_LETTER_LAST.match(_plain(path).lower()) for path in paths]
    return {match.group(1) for match in matches
            if match and match.group(2) not in "ej"}


def _without_version(name, lettered=()):
    """`game_1_en` -> ("game_1", "en"); `game_1` -> ("game_1", "")"""
    match = _VERSION_LAST.match(name)
    if not match or match.group(1) in lettered and match.group(2) in "ej":
        return name, ""
    return tuple(part for part in match.groups() if part is not None)


def _number(text):
    return str(int(text)) if text.isdecimal() else text


def _parts(path, lettered=()):
    """((which disk of which set), what else the name says about it), for
    example (("game", "1"), ["en"]). Two files with the same first part and
    another second part may be two versions of one disk."""
    name = _plain(path).lower()
    match = _WORD.search(name)
    if match:
        rest = _OF.sub("", name[match.end():])
        if rest[:1].isalnum() and (
                name[:match.end()] in lettered or
                not match.group(1).isdecimal() or
                not _VERSION_WORD.fullmatch(rest.rstrip(")]"))):
            return (name,), []           # "DISK_D1", "Disks101"
        last = re.search(r"[\s_\-]([0-9]{1,2}|[a-z])$", rest)
        if last and not _VERSION_WORD.fullmatch(last.group(1)):
            rest = rest[:last.start()]   # "Disk 9 (J) A" and "Disk 9 (J) B"
        else:
            last = None
        return (name[:match.start()].strip(" _-.(["), _number(match.group(1)),
                last and _number(last.group(1))), re.findall(r"[^\W_]+", rest)
    name, version = _without_version(name, lettered)
    match = _NUMBER_LAST.match(name)
    if not match:
        return (name, ""), [version] if version else []
    shared, before = match.group(1), ""
    if not version:                      # "valleyen1" beside "valley1"
        shared, before = _without_version(shared)
    return (shared.strip(" _-.(["), _number(match.group(2))), \
        [word for word in (before, version) if word]


def are_versions(first, second, among=()):
    """Are these two versions of one disk, by their names? Then only one of
    them belongs to a set. `among`: all disks that are looked at."""
    lettered = _lettered([first, second, *among])
    (one, said), (two, told) = (_parts(path, lettered)
                                for path in (first, second))
    if one != two or said == told:
        return False
    same = len(os.path.commonprefix([said, told]))
    rests = said[same:], told[same:]
    if any(_USER.match(" ".join(rest)) for rest in rests if rest):
        return False
    return not all(rests) or all(any(map(_VERSION_WORD.fullmatch, words))
                                 for words in (said, told))


def one_version(chosen, others, left_out=None):
    """Those of the others that belong to the chosen disks. When there are
    several versions of a disk, the one whose name says most nearly the same
    as the chosen ones is taken. `left_out` is a list that gets the rest."""
    everything = [*chosen, *others]
    lettered = _lettered(everything)
    wanted = set(max((_parts(path, lettered)[1] for path in chosen), key=len))

    def distance(path):
        said = set(_parts(path, lettered)[1])
        return len(said ^ wanted), len(said), _plain(path).lower()

    kept = []
    for path in sorted(others, key=distance):
        if any(are_versions(path, other, everything)
               for other in [*chosen, *kept]):
            if left_out is not None and path not in left_out:
                left_out.append(path)
        else:
            kept.append(path)
    return [path for path in others if path in kept]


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


def _same_set(first, second, lettered):
    """`game_1_en` and `game_2`"""
    one, two = _parts(first, lettered)[0], _parts(second, lettered)[0]
    return len(one) == len(two) == 2 and one[0] == two[0] != "" and \
        "" not in (one[1], two[1])


def _only_number(path, lettered):
    """"3" for a disk called 3.hdm or 3_en.hdm, "c" for c.hdm. Otherwise
    empty: the name says more than that."""
    shared, *rest = _parts(path, lettered)[0]
    return rest[0] if not shared and len(rest) == 1 else ""


def _counted(path, others, lettered):
    """Disks with nothing but a number or a letter as their name, such as 1,
    2 and 3, are one set when they count from the first on without a gap."""
    own, places = _only_number(path, lettered), {}
    for other in [path, *others] if own else ():
        name = _only_number(other, lettered)
        if name and name.isdecimal() == own.isdecimal():
            places.setdefault(_place(name), []).append(other)
    number = first = 0 if 0 in places else 1
    while number in places:
        number += 1
    if not first <= _place(own or "0") < number or \
            number - first > MOST_COUNTED:
        return []
    return [other for place in range(first, number)
            for other in places[place] if other != path]


def find(path, boots=None, left_out=None):
    """All floppies of the title that `path` belongs to, in order.

    `boots(path)` tells whether a disk starts by itself with DOS. Two such
    disks without the word "disk" in the name are two different titles.
    `left_out` is a list that gets other versions of these disks."""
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
        return order([path] + one_version([path], group, left_out))
    lettered = _lettered([path] + others)
    group = [other for other in others if _shared_start(path, other)
             or (how == "tail" and split_name(other)[::2] == (shared, how))
             or _same_set(path, other, lettered)]
    group += [other for other in _counted(path, others, lettered)
              if other not in group]
    group = one_version([path], group, left_out)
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


def _numbered_version(rest):
    """`2_en` or `en2` -> `2`. Other names stay as they are, because "en" can
    also be the disk with the ending."""
    match = re.fullmatch(r"([a-z]?[0-9]{1,2})%s*(?:[ej]|%s)[)\]]?|"
                         r"([a-z])%s+%s[)\]]?|%s%s*([0-9]{1,2})" % (
                             _GAP, _VERSION, _GAP, _VERSION, _VERSION, _GAP),
                         rest)
    return next(filter(None, match.groups())) if match else rest


def order(paths):
    """Sort by disk number or letter; system disks first, user disks last."""
    rests = _rests(paths)

    def key(path):
        _, place, how = split_name(path)
        rest = rests[path]
        if how != "word" and rest:
            rest = _numbered_version(rest)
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
