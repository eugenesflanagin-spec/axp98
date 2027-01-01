# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""The text of a menu entry.

Written from the Desktop Entry Specification 1.5 of freedesktop.org. `Exec`
holds nothing but the path of our own command and an ID, so no name, path or
argument of an old program can ever become a command.
"""

import os
import re

from . import names

MARK = "X-axp98-Id"
GROUP = "Desktop Entry"
HIDE, UNINSTALL = "hide", "uninstall"
CATEGORIES = {"Game": "Games", "Utility": "Utilities"}
# What the specification allows without quotation marks, and what we refuse
# even inside them, because desktops do not agree on it.
_PLAIN = re.compile(r"[A-Za-z0-9/._+,:@-]+")
_REFUSED = re.compile(r"[=%\"$`\\\x00-\x1f\x7f]")
_KEYWORD = re.compile(r"[A-Za-z0-9._-]{1,64}")


class BadPath(Exception):
    """The path of a command cannot stand in an entry."""


def check_path(path):
    """The folder of axp98 can have a blank in its name, but not a sign that
    means something in `Exec`."""
    try:
        path.encode("utf-8")
    except UnicodeEncodeError:
        raise BadPath(path) from None
    if not os.path.isabs(path) or _REFUSED.search(path):
        raise BadPath(path)
    return path


def command(path, *words):
    path = check_path(path)
    if not _PLAIN.fullmatch(path):
        path = '"%s"' % path
    return " ".join((path, *words))


def _value(text):
    return text.replace("\\", "\\\\")


def text(record, launcher, tool):
    """The whole file. `launcher` starts the program, `tool` is axp98-menu."""
    ident, half = record["id"], record["half"]
    actions = [HIDE] + ([UNINSTALL] if record["kind"] != "single" else [])
    words = ["axp98", names.HALVES[half]]
    words += [word for word in [record.get("file", "")]
              if _KEYWORD.fullmatch(word)]
    words = [word for word in words
             if word.lower() != record["shown"].lower()]
    lines = [
        "[%s]" % GROUP, "Type=Application", "Version=1.5",
        "Name=" + _value(record["shown"]),
        "Comment=" + _value(record["comment"]),
        "Keywords=" + "".join(word + ";" for word in words),
        "Exec=" + command(launcher, "--entry", ident),
        "TryExec=" + check_path(launcher),
        "Icon=" + ident, "StartupWMClass=" + ident, "StartupNotify=true",
        "Terminal=false",
        "Categories=%s;X-axp98-%s;" % (record["category"], {
            "alpha": "Alpha", "pc98": "PC98"}[half]),
        MARK + "=" + ident,
        "Actions=" + "".join(action + ";" for action in actions)]
    for action, name, word in ((HIDE, "Remove from Menu", "hide"),
                               (UNINSTALL, "Uninstall", "remove")):
        if action in actions:
            lines += ["", "[Desktop Action %s]" % action, "Name=" + name,
                      "Exec=" + command(tool, word, ident)]
    return "\n".join(lines) + "\n"


# ------------------------------------------------- entries that lie there

def groups(content):
    """[(name of the group, number of the line, key, value)]"""
    found, group = [], ""
    for number, line in enumerate(content.split("\n")):
        if line.startswith("[") and line.rstrip().endswith("]"):
            group = line.strip()[1:-1]
        elif "=" in line and not line.startswith("#"):
            key, _, value = line.partition("=")
            found.append((group, number, key.strip(), value.strip()))
    return found


def value(content, wanted):
    for group, _, key, found in groups(content):
        if group == GROUP and key == wanted:
            return found
    return ""


def is_ours(content, ident):
    return value(content, MARK) == ident


def name(content):
    """The name as the menu shows it."""
    return re.sub(r"\\(.)", lambda one: " " if one.group(1) in "sntr"
                  else one.group(1), value(content, "Name"))


def _hides(group, key, text):
    return group == GROUP and key in ("NoDisplay", "Hidden") and \
        text.lower() == "true"


def is_hidden(content):
    """A menu editor hides an entry with such a line and leaves the file."""
    return any(_hides(group, key, text)
               for group, _, key, text in groups(content))


def unhidden(content):
    drop = {number for group, number, key, text in groups(content)
            if _hides(group, key, text)}
    return "\n".join(line for number, line in enumerate(content.split("\n"))
                     if number not in drop)


def renewed(content, fresh, new_name=False):
    """An entry that the user has edited keeps everything except what makes
    it work: the commands and our own marks come from `fresh`."""
    good = {(group, key): text for group, _, key, text in groups(fresh)}
    lines = content.split("\n")
    drop = set()
    for group, number, key, _ in groups(content):
        ours = key in ("Exec", "TryExec") or key.startswith("X-axp98-")
        if ours and (group, key) in good:
            lines[number] = "%s=%s" % (key, good[group, key])
        elif new_name and group == GROUP and key == "Name":
            lines[number] = "Name=" + good[group, key]
        elif new_name and group == GROUP and key.startswith("Name["):
            drop.add(number)
    return "\n".join(line for number, line in enumerate(lines)
                     if number not in drop)


# ------------------------------------------------------- everybody's names

def visible_names(folders, but=()):
    """The names in the menu. `but` are files that do not count."""
    found, seen = set(), set()
    for folder in folders:
        for root, below, files in os.walk(folder):
            below.sort()
            for file in files:
                path = os.path.join(root, file)
                ident = os.path.relpath(path, folder).replace(os.sep, "-")
                if not file.endswith(".desktop") or ident in seen:
                    continue
                seen.add(ident)         # an entry of the user hides others
                if file in but:
                    continue
                try:
                    with open(path, encoding="utf-8",
                              errors="replace") as handle:
                        content = handle.read(1 << 16)
                except OSError:
                    continue
                keys = {key: value for group, _, key, value in
                        groups(content) if group == GROUP}
                if "true" not in (keys.get("NoDisplay", "").lower(),
                                  keys.get("Hidden", "").lower()) and \
                        keys.get("Type") == "Application":
                    found.add(keys.get("Name", ""))
    return found - {""}
