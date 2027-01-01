# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Which library comes from where, and which one is missing."""

import os
import shlex

from . import files, peinfo
from .ui import Stop

# These must be the ones of axp98, even when a program brings its own: those
# of a real Windows talk to a system kernel that does not exist here.
ALWAYS_OURS = """
    ntdll kernelbase kernel32 win32u user32 gdi32 imm32 advapi32 sechost
    rpcrt4 combase ole32 ws2_32 wsock32 mswsock winmm mmdevapi dsound dinput
    dinput8 ddraw d3d8 d3d9 d3dim d3dim700 d3drm dxgi wined3d opengl32 shell32
    uxtheme wow64 wow64win wow64axp winspool.drv winex11.drv winewayland.drv
    winepulse.drv winealsa.drv wineps.drv
""".split()
# Never started in our prefix: no question about downloads, and no entries in
# the user's menus.
SWITCHED_OFF = "winemenubuilder.exe=d;mscoree=;mshtml="
WINE_MARKS = b"Wine builtin DLL", b"Wine placeholder DLL"


def full(name):
    """The name as Windows compares it: "MSVCRT" is msvcrt.dll."""
    name = name.lower()
    return name if "." in name else name + ".dll"


def always_ours(name):
    return full(name) in map(full, ALWAYS_OURS)


def simple(name):
    """Can the name stand in WINEDLLOVERRIDES? Blanks and ; , = divide the
    list there, * and folders have a meaning of their own."""
    return bool(name) and name.isprintable() and \
        not set(' ;,=*\\/:?"<>|') & set(name)


def replaceable(name):
    """May a library of the user stand in for this one?"""
    return simple(name) and not always_ours(name)


def overrides(own=(), without=()):
    """The value of WINEDLLOVERRIDES. Whatever the names are and wherever
    they come from, those that are always ours stay ours."""
    def names(some):
        return [name[:-4] if name.endswith(".dll") else name
                for name in map(full, filter(replaceable, some))]

    parts = [SWITCHED_OFF, ",".join(ALWAYS_OURS) + "=b"]
    own = names(own)
    if own:
        parts.append(",".join(own) + "=n,b")
    left = [name for name in names(without) if name not in own]
    if left:
        parts.append(",".join(left) + "=b")
    return ";".join(parts)


def _names(folder):
    try:
        return {name.lower(): os.path.join(folder, name)
                for name in os.listdir(folder)}
    except OSError:
        return {}


def _of_wine(path):
    """Wine writes a mark between the two headers of its own libraries."""
    try:
        with open(path, "rb") as file:
            return file.read(96)[64:].startswith(WINE_MARKS)
    except OSError:
        return True


class Search:
    """Follows the names of libraries as the loader of Wine does. `own` are
    the user's own libraries: name -> file."""

    def __init__(self, program, windows, own):
        self.missing, self.foreign = [], []
        ours = _names(os.path.join(windows, "sysalpha"))
        beside = _names(os.path.dirname(program.path))
        later = {}
        for folder in ("alphadlls", "", "system"):
            later.update(_names(os.path.join(windows, folder)))
        # axpdlls puts some libraries into the system folder too. They are not
        # Wine's own: they may need others that are missing.
        for name in _names(os.path.join(windows, "alphadlls")):
            if name in ours and not _of_wine(ours[name]):
                later[name] = ours.pop(name)
        waiting, seen = list(program.imports), set()
        while waiting:
            name = waiting.pop(0)
            if name in seen:
                continue
            seen.add(name)
            if name in own:
                waiting += self.look(own[name]).imports
                continue
            if name in beside and not always_ours(name):
                found = self.look(beside[name])
                if found.machine == peinfo.ALPHA:
                    waiting += found.imports
                    continue
                if name in ours or name in later:
                    self.foreign.append(name)
            if name in ours:
                continue
            if name in later:
                waiting += self.look(later[name]).imports
            else:
                self.missing.append(name)

    @staticmethod
    def look(path):
        try:
            return peinfo.read(path)
        except OSError:
            return peinfo.File(path, peinfo.OTHER, "a file without access")


def disc_command(program):
    """What the user types to take missing libraries from a disc."""
    here = os.path.dirname(os.path.abspath(__file__))
    tool = os.path.normpath(os.path.join(here, *[os.pardir] * 3, "tools",
                                         "axpdlls"))
    return "%s DISC --for %s" % (shlex.quote(tool), shlex.quote(program.path))


def add_own(path, folder):
    """Take a library of the user's own for one program."""
    found = Search.look(path)
    if not os.path.isfile(path):
        raise Stop("no-file", name=path)
    name = full(found.name)
    if always_ours(name):
        raise Stop("own-always", name=name)
    if found.kind != peinfo.LIBRARY:
        raise Stop("own-wrong", name=found.name, what=found.what)
    if not simple(name):
        raise Stop("own-name", name=found.name)
    os.makedirs(folder, exist_ok=True)
    files.copy(path, os.path.join(folder, name))
    return name
