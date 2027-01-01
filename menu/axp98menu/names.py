# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""What a program is called in the menu, and its ID.

Names come from old disks and programs, so they can hold anything. They are
only ever shown: no name becomes part of a command.
"""

import hashlib
import os
import re
import unicodedata

HALVES = {"alpha": "Alpha", "pc98": "PC-98"}
# The ID of a title is made from the first 40 signs of its name, so two dashes
# can follow each other: axp98-pc98-a-long-name--0123456789ab.
ID = re.compile(r"axp98-(alpha|pc98)-[a-z0-9](?:[a-z0-9-]*[a-z0-9])?",
                re.ASCII)
LONGEST_ID = 100                # what pc98play accepts as a window name
LONGEST = 80

# The name of a shortcut, or of a file: "Uninstall Quest", QuestUninst.exe and
# "Remove". Not "Uninspired Golf" and not "Suninst Tennis".
_UNINSTALL = re.compile(
    r"(?i:uninstal|deinstal|d[eé]sinstal|disinstal|アンインストール|"
    r"^(?:remove|entfernen)(?:\.\w+)?$|"
    r"(?<![^\W\d_])(?:is)?(?:uninst|unins\d|deisl\d))|"
    r"(?<=[a-z])Uninst")
# The name of a file alone: UNWISE.EXE, and with the first letter of the
# product QUNINST.EXE. Not RUNINST.EXE, which can also mean "run inst".
_UNINSTALL_FILE = re.compile(
    r"un(?:wise|vise)(?:32)?\.exe|(?:[a-qs-z]|\w*[a-qs-z_\d])uninst\w{0,3}"
    r"(?:\.\w+)?", re.IGNORECASE)
# These words can also stand in the name of a game: "Remove Before Flight". So
# something else has to agree: the file, its arguments, another shortcut or the
# list of installed programs. See WindowsFolder._judge().
_TAKE_AWAY = re.compile(
    r"(?:remove|delete|erase|supprimer|eliminar|rimuovi)\s+(.+)|"
    r"(.+?)[\s_-]+(?:remove|removal|remover|delete)|"
    r"(.+?)[\s_-]*(?:entfernen|löschen|を?削除)", re.IGNORECASE)
_REMOVER = re.compile(r"(?:remove?|delete|unin|unins|uninst)(?:32)?"
                      r"(?:\.\w+)?$|^(?:remove|delete)", re.IGNORECASE)
_TAKES_AWAY = re.compile(r"(?:^|\s)[-/](?:u|x|remove|uninst\w*)\b",
                         re.IGNORECASE)
_INSTALL = re.compile(
    r"^(?:(?:setup|install)\w{0,4}|inst\d{0,2}|autorun)(?:\.|$)|"
    r"インストール", re.IGNORECASE)
# What a program says about itself when it is a setup with another name.
_SETUP_TEXT = re.compile(
    r"\b(?:setup|install\w*|self.?extract\w*|sfx|unpack\w*)\b|"
    r"インストール|セットアップ|自己解凍", re.IGNORECASE)
# Texts that the makers of compilers and setup tools leave in a program.
_BUILDER = re.compile(
    r"\bMFC\b|^(?:windows )?application$|^(?:sample|test|setup|install)\w*$|"
    r"アプリケーション|installshield|installation|visual (?:basic|c)|"
    r"^todo:", re.IGNORECASE)


# ----------------------------------------------------------------- any name

def clean(text, limit=LONGEST):
    """One line of plain text, or "" when nothing readable is left."""
    out = []
    for sign in unicodedata.normalize("NFC", text.split("\0", 1)[0]):
        kind = unicodedata.category(sign)
        if kind in ("Cc", "Zl", "Zp", "Zs"):
            out.append(" ")
        elif kind[0] != "C":        # no direction marks, no half letters
            out.append(sign)
    text = re.sub(" +", " ", "".join(out)).strip()
    if len(text) > limit:
        text = text[:limit - 1].rstrip() + "\N{HORIZONTAL ELLIPSIS}"
    return text if any(unicodedata.category(sign)[0] in "LN"
                       for sign in text) else ""


def same(name):
    """Two names that look equal in a menu give the same text."""
    return unicodedata.normalize("NFKC", name).casefold().strip()


def is_uninstaller(name, file="", arguments=""):
    """`name` is that of a shortcut, with its file and arguments, or that of a
    file alone. What the other shortcuts tell is not known here."""
    name, file = (unicodedata.normalize("NFKC", text) for text in (name, file))
    stem = same(os.path.splitext(file)[0])
    return bool(
        _UNINSTALL.search(name) or _UNINSTALL.search(file) or
        # "Suninst Tennis" can start SUNINST.EXE.
        _UNINSTALL_FILE.fullmatch(file or name) and not (
            stem and stem != same(name) and begins_with(name, stem)) or
        taken_away(name) and (is_installer(file) or _REMOVER.search(file) or
                              takes_away(arguments)))


def taken_away(name):
    """"Remove Quest" and "Quest entfernen" -> "Quest", others -> ""."""
    found = _TAKE_AWAY.fullmatch(unicodedata.normalize("NFKC", name).strip())
    return next(filter(None, found.groups())).strip() if found else ""


def begins_with(name, first):
    """Is `first` the name, or its first words? Quest 2000 and Quest."""
    name, first = same(name), same(first)
    return bool(first) and name.startswith(first) and \
        not name[len(first):][:1].isalnum()


def takes_away(arguments):
    """Do these arguments make a program uninstall something?"""
    return bool(_TAKES_AWAY.search(arguments))


def is_installer(name):
    return bool(_INSTALL.search(unicodedata.normalize("NFKC", name)))


def is_setup_text(description):
    """Does a program say about itself that it is a setup?"""
    return bool(_SETUP_TEXT.search(unicodedata.normalize("NFKC",
                                                         description)))


# ---------------------------------------------------------------------- IDs

def slug(text, limit=24):
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore")
    text = re.sub(r"[^a-z0-9]+", "-", plain.decode().lower())
    return text[:limit].strip("-") or "program"


def id_for(half, name, *parts):
    """The same parts always give the same ID, also after a new setup."""
    total = hashlib.sha256()
    for part in parts:
        total.update(part.encode("utf-8", "surrogateescape") + b"\0")
    return "axp98-%s-%s-%s" % (half, slug(name), total.hexdigest()[:12])


def id_for_file(half, name, sha256):
    """A single program is known by its contents."""
    return "axp98-%s-%s-%s" % (half, slug(os.path.splitext(name)[0]),
                               sha256[:12])


def is_id(text):
    return len(text) <= LONGEST_ID and bool(ID.fullmatch(text))


# --------------------------------------------------------- single programs

def of_program(description, path):
    """The text in the program says best what it is, when its author wrote
    one. Otherwise its file name."""
    stem = os.path.splitext(os.path.basename(path))[0]
    text = clean(description)
    if len(text) < 2 or _BUILDER.search(unicodedata.normalize("NFKC", text)) \
            or same(text) in (same(stem), same(os.path.basename(path))):
        return clean(stem) or "Program"
    return text


# ------------------------------------------------------------- disk images

_ENGLISH = re.compile(r"[\[(](?:t-?en\b|en\b|en[ _-]?patch|eng(?:lish)?\b)"
                      r"[^\])]*[\])]", re.IGNORECASE)
_YEAR_MAKER = re.compile(r"\((?:19|20)[0-9x]{2}(?:-[0-9x-]+)?\)\s*"
                         r"(?:\([^)]*\))?", re.IGNORECASE)
_NOISE = re.compile(
    r"[\[(【](?:pc-?98(?:01|21)?|nec|fdi|hdi|d88|hdm|req[^\])】]*|[abhot]\d*|"
    r"!|-|dis[kc][^\])】]*|side [ab]|system disk|master disk|ms-?dos[^\])】]*)"
    r"[\])】]", re.IGNORECASE)
_NOTHING = re.compile(
    r"(?:dis[kc]|dsk|game|games?data|system|sys|boot|data|user|start|"
    r"start ?up|master|new ?folder|image|floppy|fd|hdd?|pc-?98|main|prg|"
    r"program|ディスク|システム|ゲーム)?[\s_\-]*(?:\d{1,2}|[a-z])?",
    re.IGNORECASE)
_SHORT = re.compile(r"[A-Za-z0-9_\-!#$&]{1,8}")
_MARKS = 0x80
_WORDS = re.compile(r"[a-z]+|\d+|[^\W\d_a-z]+")
# Folders in which people keep many titles have such names.
_PLACES = frozenset("""
    a all and app apps archive archives backup backups cd collection
    collections copy data desktop directory disc discs disk disks document
    documents dos dosbox download downloads dvd emu emudeck emulation
    emulator emulators english external fdd fdi file files floppies floppy
    folder folders for from game games hdd hdi hdm home image images img
    japanese local media misc ms msdos my nas nec new nhd of old other others
    pc pcs private program programs public retro rom roms sets share shared
    software ssd stick storage stuff temp tmp translated translation
    translations unsorted usb user users various volume
    ゲーム 集 コレクション ダウンロード デスクトップ ドキュメント
    書類 ディスク イメージ フロッピー
    新しい フォルダ フォルダー ソフト レトロ 日本語 全部 他 その他 旧
    """.split())
# So have they, but a title can be called so too: "Hard Test".
_GENERAL = _PLACES | frozenset("""
    drive hard japan library main original originals test tests the title
    titles の
    """.split())
# What people call the folder of one version of a title.
_VERSION = frozenset("""
    beta clean cracked en eng english final fixed hacked installed japanese
    jp modified original originals patch patched rev revision translated
    translation unmodified unpatched untouched v ver version working
    原版 修正 修正版 改造 改造版 英語 英語版 日本語 日本語版
    """.split())
_OTHERS = _PLACES - _VERSION
_VERSIONS = _PLACES | _VERSION


def _japanese(words):
    """What finds these words in a text without blanks."""
    return re.compile("|".join(sorted(
        (word for word in words if not word.isascii()), key=len,
        reverse=True)))


_IN_JAPANESE = {words: _japanese(words)
                for words in (_PLACES, _GENERAL, _OTHERS, _VERSIONS)}


def _is_japanese(sign):
    return 0x3000 <= ord(sign) < 0xA000 or ord(sign) >= 0xFF00


def repaired(name):
    """Japanese letters that an unpacker took for those of a Western DOS, or
    left as the bytes of code page 932. Returns (name, whether it can be read
    now). Call it before the letters are changed in any other way."""
    if any(0xDC80 <= ord(sign) < 0xDD00 for sign in name):
        # Its bytes are no UTF-8. Old unpackers leave them as they were.
        try:
            return name.encode("utf-8", "surrogateescape").decode(
                "cp932"), True
        except UnicodeError:
            return name, False
    name = unicodedata.normalize("NFC", name)
    if all(ord(sign) < _MARKS for sign in name) or \
            any(map(_is_japanese, name)):
        return name, True
    for page in ("cp850", "cp437", "mac_roman", "latin-1", "cp1252"):
        try:
            fixed = name.encode(page).decode("cp932")
        except UnicodeError:
            continue
        if any(map(_is_japanese, fixed)):
            return fixed, True
    return name, all(sign.isalpha() for sign in name if ord(sign) >= _MARKS)


def _without_noise(name):
    """(the name without year, maker and number of the disk, is it English,
    is it readable)"""
    name, readable = repaired(name)
    name = unicodedata.normalize("NFKC", name)
    english = bool(_ENGLISH.search(name))
    name = _NOISE.sub(" ", _YEAR_MAKER.sub(" ", _ENGLISH.sub(" ", name)))
    name = re.sub(r"\(\s*\)|\[\s*\]", " ", name)
    if " " not in name.strip():
        name = name.replace("_", " ")
    name = re.sub(r"\s+", " ", name).strip(" -_.,")
    for first, last in ("()", "[]"):        # one half of a pair is left over
        if name.count(first) != name.count(last):
            name = name.strip(" " + first + last)
    return name, english, readable


def says_nothing(name):
    """Is this the name of any disk or program, such as DISK1, A or GAME?"""
    name, _, readable = _without_noise(name)
    return not readable or len(name) < 2 or bool(_NOTHING.fullmatch(name))


def hint_of(name):
    """What the name of a file or folder says about a title, or ""."""
    name, _, readable = _without_noise(name)
    return clean(name, 40) if readable else ""


def _only(words, name):
    """Is a name made of these words and of numbers alone?"""
    return all(one.isdecimal() or one in words or
               not one.isascii() and not _IN_JAPANESE[words].sub("", one)
               for one in _WORDS.findall(
                   unicodedata.normalize("NFKC", name).casefold()))


def is_general(folder):
    """Is this a place for many titles, such as "Downloads" or "PC98 Games"?
    A title can have such a name too: "Hard Test"."""
    return _only(_GENERAL, folder)


def is_version(folder):
    """Does this folder say only which version of a title lies in it, such
    as "Original", "Patched" or "2"?"""
    return folder.strip().isdecimal() or \
        _only(_VERSIONS, folder) and not _only(_OTHERS, folder)


def _abbreviates(short_name, name):
    """SAGA stands for "Star Saga", and QUESTGM for "Quest of Games"."""
    words = re.findall(r"[^\W_]+", name.casefold())
    letters = re.sub(r"[\W_]+", "", short_name.casefold())
    if any(map(_is_japanese, name)):
        return True                     # it cannot be compared
    for first in range(len(words)):
        rest = iter("".join(words[first:]))
        if words[first][0] == letters[:1] and \
                all(sign in rest for sign in letters):
            return True
    return False


def _of_folder(folder, above, alone):
    """(the name that a folder gives to the title in it, the part of it with
    which the files can be compared, is it English)"""
    name, english, good = _without_noise(folder)
    good = good and len(name) > 1 and not _NOTHING.fullmatch(name)
    if above:
        over, more, fits = _without_noise(above)
        if fits and len(over) > 1 and not _only(_PLACES, over) and \
                not _NOTHING.fullmatch(over):
            hint = hint_of(folder)
            return "%s (%s)" % (over, hint) if hint else over, over, \
                english or more
    if not good or _only(_PLACES, name) or is_general(name) and not alone:
        return "", "", False
    return name, name, english


def of_disks(own, folder="", others=(), alone=False, above=""):
    """The name of a title. `own` is what its files have in common, `folder`
    the name of the folder in which they lie, and `others` are the names of
    other titles in there. The folder gives the name only when it seems to be
    the folder of this title and says more than the files do. `alone`: there
    is certainly no other title in it or below it. `above` is the name of the
    next folder when `folder` is one of several versions of a title."""
    first, english, readable = _without_noise(own)
    empty = not readable or len(first) < 2 or bool(_NOTHING.fullmatch(first))
    if (empty or _SHORT.fullmatch(first)) and folder and \
            all(map(says_nothing, others)):
        other, title, more = _of_folder(folder, above, alone)
        if other and (empty or not _SHORT.fullmatch(title) and
                      _abbreviates(first, title)):
            first, english, readable = other, english or more, True
    name = (clean(first) or clean(own)) if readable else ""
    name = name or "PC-98 title"
    return name + " (English)" if english else name


# ------------------------------------------------------------- equal names

def unlike(name, others, half, *hints):
    """`others` are names in the menu that are not ours, `hints` what tells
    this one from ours: its group, its folder."""
    taken = {same(other) for other in others}
    if same(name) not in taken:
        return name
    for hint in (HALVES[half], *hints):
        hint = clean(hint, 40)
        if hint and same(hint) != same(name) and \
                same("%s (%s)" % (name, hint)) not in taken:
            return "%s (%s)" % (name, hint)
    number = 2
    while same("%s (%d)" % (name, number)) in taken:
        number += 1
    return "%s (%d)" % (name, number)
