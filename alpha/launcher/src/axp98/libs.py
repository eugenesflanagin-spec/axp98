# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Which library comes from where, and which one is missing."""

import os
import shutil

from . import peinfo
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


def _full(name):
    return name if "." in name else name + ".dll"


def always_ours(name):
    return name.lower() in map(_full, ALWAYS_OURS)


def overrides(own=(), without=()):
    """The value of WINEDLLOVERRIDES."""
    def plain(name):
        return name[:-4] if name.endswith(".dll") else name

    parts = [SWITCHED_OFF, ",".join(ALWAYS_OURS) + "=b"]
    if own:
        parts.append(",".join(map(plain, own)) + "=n,b")
    left = [plain(name) for name in without
            if name not in own and not always_ours(name)]
    if left:
        parts.append(",".join(left) + "=b")
    return ";".join(parts)


def _names(folder):
    try:
        return {name.lower(): os.path.join(folder, name)
                for name in os.listdir(folder)}
    except OSError:
        return {}


class Search:
    """Follows the names of libraries as the loader of Wine does."""

    def __init__(self, program, windows, own_folder=""):
        self.missing, self.foreign = [], []
        ours = _names(os.path.join(windows, "sysalpha"))
        beside = _names(os.path.dirname(program.path))
        own = _names(own_folder) if own_folder else {}
        later = {}
        for folder in ("alphadlls", "", "system"):
            later.update(_names(os.path.join(windows, folder)))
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


def add_own(path, folder):
    """Take a library of the user's own for one program."""
    found = Search.look(path)
    if not os.path.isfile(path):
        raise Stop("no-file", name=path)
    name = found.name.lower()
    if always_ours(name):
        raise Stop("own-always", name=name)
    if found.kind != peinfo.LIBRARY:
        raise Stop("own-wrong", name=found.name, what=found.what)
    os.makedirs(folder, exist_ok=True)
    new = os.path.join(folder, name + ".new")
    shutil.copyfile(path, new)
    os.replace(new, os.path.join(folder, name))
    return name
