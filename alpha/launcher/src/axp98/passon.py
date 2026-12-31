# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Files that are not for us go to the program that opened them before.

The desktop's own lists are read here instead of asking a tool of one desktop,
because the answer must leave out axp98 itself. Written from the freedesktop.org
specifications for MIME applications, shared MIME info and desktop entries.
"""

import configparser
import hashlib
import os
import shlex
import shutil
import subprocess

from .ui import Stop, tell, visible_terminal

MARK = "AXP98_PASSED_ON"
OUR_TYPES = "application/x-axp98-"
# Used when the desktop knows no type for the ending of the file.
PROGRAM_TYPES = (
    "application/x-msdownload",
    "application/vnd.microsoft.portable-executable",
    "application/x-ms-dos-executable", "application/x-dosexec",
    "application/x-msdos-program")


def _folders(variable, default, home_variable, home_default):
    home = os.environ.get(home_variable) or os.path.join(
        os.path.expanduser("~"), home_default)
    others = os.environ.get(variable) or default
    found = []
    for folder in [home] + others.split(":"):
        if os.path.isabs(folder) and folder not in found:
            found.append(folder)
    return found


def data_folders():
    return _folders("XDG_DATA_DIRS", "/usr/local/share:/usr/share",
                    "XDG_DATA_HOME", ".local/share")


def config_folders():
    return _folders("XDG_CONFIG_DIRS", "/etc/xdg", "XDG_CONFIG_HOME",
                    ".config")


def _ini(path):
    parser = configparser.RawConfigParser(strict=False, delimiters=("=",),
                                          comment_prefixes=("#",),
                                          empty_lines_in_values=False)
    parser.optionxform = str
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            parser.read_file(handle)
    except (OSError, configparser.Error):
        pass
    return parser


def types(path):
    """The types that the ending of a file stands for, the strongest first."""
    name, found = os.path.basename(path).lower(), {}
    for folder in data_folders():
        try:
            with open(os.path.join(folder, "mime", "globs2"),
                      encoding="utf-8", errors="replace") as handle:
                lines = handle.read().splitlines()
        except OSError:
            continue
        for line in lines:
            parts = line.split(":")
            if len(parts) < 3 or not parts[0].isdigit() or \
                    not parts[2].startswith("*."):
                continue
            ending = parts[2][1:].lower()
            if name.endswith(ending) and not parts[1].startswith(OUR_TYPES):
                rank = (int(parts[0]), len(ending))
                found[parts[1]] = max(rank, found.get(parts[1], rank))
    order = sorted(found, key=lambda one: found[one], reverse=True)
    with open(path, "rb") as handle:
        if handle.read(2) == b"MZ":
            order += [one for one in PROGRAM_TYPES if one not in order]
    return order


def _lists():
    """Every mimeapps.list, in the order in which they count."""
    desktops = [name.lower() for name in
                os.environ.get("XDG_CURRENT_DESKTOP", "").split(":") if name]
    for folder in config_folders() + [os.path.join(one, "applications")
                                      for one in data_folders()]:
        for name in desktops:
            yield os.path.join(folder, name + "-mimeapps.list")
        yield os.path.join(folder, "mimeapps.list")


def _split(value):
    return [name for name in value.split(";") if name]


def programs(kind):
    """Desktop entries for a type: the chosen one first, then all others."""
    chosen, added, removed = [], [], set()
    for path in _lists():
        parser = _ini(path)
        chosen += _split(parser.get("Default Applications", kind,
                                    fallback=""))
        added += [name for name in _split(parser.get(
            "Added Associations", kind, fallback="")) if name not in removed]
        removed |= set(_split(parser.get("Removed Associations", kind,
                                         fallback="")))
    for folder in data_folders():
        parser = _ini(os.path.join(folder, "applications", "mimeinfo.cache"))
        added += [name for name in _split(parser.get(
            "MIME Cache", kind, fallback="")) if name not in removed]
    return list(dict.fromkeys(chosen + added))


def entry(name):
    """The [Desktop Entry] of a program, or None if it can't be used."""
    for folder in data_folders():
        for path in (name, name.replace("-", "/", 1)):
            path = os.path.join(folder, "applications", path)
            if not os.path.isfile(path):
                continue
            parser = _ini(path)
            if not parser.has_section("Desktop Entry"):
                return None
            found = dict(parser.items("Desktop Entry"))
            if found.get("Hidden", "").lower() == "true" or \
                    not found.get("Exec"):
                return None
            found["path"] = path
            return found
    return None


def command(found, path):
    """The command line of a desktop entry for one file."""
    value = found["Exec"]
    for sign, meaning in (("s", " "), ("n", "\n"), ("t", "\t"), ("r", "\r")):
        value = value.replace("\\" + sign, meaning)
    value = value.replace("\\\\", "\\")
    try:
        words = shlex.split(value)
    except ValueError:
        return []
    line, used = [], False
    for word in words:
        if word in ("%f", "%F", "%u", "%U"):
            line.append(path)
            used = True
        elif word == "%i":
            if found.get("Icon"):
                line += ["--icon", found["Icon"]]
        elif word not in ("%d", "%D", "%n", "%N", "%v", "%m"):
            for sign, text in (("%f", path), ("%u", path),
                               ("%c", found.get("Name", "")),
                               ("%k", found["path"])):
                used = used or sign in ("%f", "%u") and sign in word
                word = word.replace(sign, text)
            line.append(word.replace("%%", "%"))
    return line if used else line + [path]


def is_ours(line, ourselves):
    """Would this command start axp98 again?"""
    for word in line:
        if os.path.basename(word) == "axp98":
            return True
        found = shutil.which(word)
        if found and os.path.realpath(found) == ourselves:
            return True
        if os.path.basename(word) not in ("env", "sh", "python3") and \
                "=" not in word and not word.startswith("-"):
            return False
    return False


def choose(path, ourselves):
    """(name, command) of the program for a file that isn't ours."""
    for kind in types(path):
        for name in programs(kind):
            found = entry(name)
            if not found:
                continue
            line = command(found, path)
            if not line or is_ours(line, ourselves) or \
                    not shutil.which(line[0]):
                continue
            if found.get("TryExec") and not shutil.which(found["TryExec"]):
                continue
            if found.get("Terminal", "").lower() == "true" and \
                    not visible_terminal():
                if not shutil.which("gio"):
                    continue
                line = ["gio", "launch", found["path"], path]
            return found.get("Name") or name, line
    return "", []


def mark(path):
    """Tells a file from others, also when a desktop hands over a copy."""
    digest = hashlib.sha256(str(os.path.getsize(path)).encode())
    with open(path, "rb") as handle:
        digest.update(handle.read(65536))
    return digest.hexdigest()[:32]


def pass_on(info, ourselves, dry=False):
    """Open a file with the program that was there before axp98.

    The environment stays exactly as it was, so the user's Wine finds its own
    settings. Only the mark is added: when the same file comes back here, the
    desktop is sending it in a circle.
    """
    own_mark = mark(info.path)
    if os.environ.get(MARK) == own_mark:
        raise Stop("not-alpha-again", name=info.name)
    name, line = choose(info.path, ourselves)
    if not line:
        raise Stop("not-alpha", name=info.name, what=info.what)
    if dry:
        print("passed on: " + shlex.join(line))
        return 0
    if visible_terminal():
        tell("not-alpha-passed", name=info.name, what=info.what, program=name)
    env = dict(os.environ)
    env[MARK] = own_mark
    try:
        return subprocess.run(line, env=env, check=False).returncode
    except OSError:
        raise Stop("not-alpha", name=info.name, what=info.what) from None
