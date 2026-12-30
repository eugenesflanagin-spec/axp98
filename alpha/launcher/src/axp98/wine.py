# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""The Wine that belongs to axp98, and its Windows folder (the "prefix").

Nothing here touches the user's own Wine or Proton: another program folder,
another prefix and so another server.
"""

import contextlib
import fcntl
import json
import os
import shutil
import subprocess
import time

from . import settings
from .libs import overrides
from .ui import Busy, Stop, tell

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, os.pardir, os.pardir, os.pardir))
INSTALLED = "/usr/lib/axp98"
OURS = ("WINE", "AXP98_", "AXP_")       # variables that only we may set
MARKER = "axp98.json"
HELPERS = ("axpcon.exe", "axpwin.exe")
HELPER_FOLDER = "axp98"                 # below C:\windows
FORMAT = 1                              # raise it when REGISTRY changes

REGISTRY = """REGEDIT4

[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\AeDebug]
"Debugger"=""

[HKEY_LOCAL_MACHINE\\Software\\Wow6432Node\\Microsoft\\Windows NT\\CurrentVersion\\AeDebug]
"Debugger"=""

[HKEY_CURRENT_USER\\Software\\Wine\\Drivers]
"Graphics"="%(graphics)s"
"""
APP_VERSION = """REGEDIT4

[HKEY_CURRENT_USER\\Software\\Wine\\AppDefaults\\%s]
"Version"=%s
"""
VERSIONS = {"nt351": "nt351", "nt40": "nt40", "win2000": "win2k"}


def clean(environment):
    """A copy without every variable that could steer our Wine."""
    return {name: value for name, value in environment.items()
            if not name.startswith(OURS)}


class Wine:
    def __init__(self, folder=None):
        places = [folder or os.environ.get("AXP98_WINE"),
                  os.path.join(ROOT, "wine"), INSTALLED + "/wine"]
        places = [place for place in places if place][:1 if folder else None]
        for place in places:
            self.folder = os.path.abspath(place)
            self.program = os.path.join(self.folder, "bin", "wine")
            self.server = os.path.join(self.folder, "bin", "wineserver")
            if os.access(self.program, os.X_OK) and \
                    os.access(self.server, os.X_OK):
                break
        else:
            raise Stop("no-wine", folder=places[-1])

    def file(self, *parts):
        return os.path.join(self.folder, *parts)

    def stamp(self):
        """Changes with every new version of the package."""
        try:
            found = os.stat(self.file("share", "wine", "wine.inf"))
        except FileNotFoundError:
            raise Stop("no-wine", folder=self.folder) from None
        return "%d-%d-%d" % (FORMAT, found.st_mtime_ns, found.st_size)

    def drivers(self):
        """Display drivers that this build has for both processors."""
        return [name for name in ("wayland", "x11") if all(
            os.path.exists(self.file("lib", "wine", arch + "-windows",
                                     "wine%s.drv" % name))
            for arch in ("x86_64", "alpha"))]

    def helper(self, name):
        path = os.path.normpath(os.path.join(HERE, os.pardir, os.pardir,
                                             "axpcon", name))
        if not os.path.isfile(path):
            raise Stop("no-helper", file=name)
        return path


def graphics(wine, wanted=settings.AUTO):
    """Display drivers in the order in which Wine shall try them."""
    session = [name for name, variable in (
        ("wayland", "WAYLAND_DISPLAY"), ("x11", "DISPLAY"))
        if os.environ.get(variable)]
    if wanted != settings.AUTO:
        session = [wanted] + [name for name in session if name != wanted]
    have = wine.drivers()
    order = [name for name in session if name in have]
    return ",".join(order or have or ["x11"])


@contextlib.contextmanager
def lock(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


class Prefix:
    def __init__(self, wine):
        self.wine = wine
        self.data = settings.data_folder()
        self.folder = os.path.join(self.data, "prefix")
        self.logs = os.path.join(self.data, "logs")

    # ---- places

    @property
    def drive_c(self):
        return os.path.join(self.folder, "drive_c")

    @property
    def windows(self):
        return os.path.join(self.drive_c, "windows")

    @property
    def dosdevices(self):
        return os.path.join(self.folder, "dosdevices")

    def own_folder(self, digest):
        """The user's own libraries for one program, beside the prefix."""
        return os.path.join(self.data, "own", digest)

    # ---- running Wine

    def environment(self, own=(), without=(), debug=None):
        env = clean(os.environ)
        env["WINEPREFIX"] = self.folder
        env["WINEDLLOVERRIDES"] = overrides(own, without)
        # err+axp: the report of the engine about a defect of its own
        env["WINEDEBUG"] = debug or "-all,err+axp"
        # Wine would give a drive letter to every disc and memory stick that
        # the system reports on this bus.
        env["DBUS_SYSTEM_BUS_ADDRESS"] = "unix:path=/dev/null"
        return env

    def running(self):
        """Is the server of this prefix running?"""
        if not os.path.isdir(self.folder):
            return False
        return subprocess.run([self.wine.server, "-k0"], check=False,
                              env=self.environment(),
                              stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0

    def finish(self, seconds=60):
        """Wait until the server has written everything and ended."""
        with contextlib.suppress(subprocess.TimeoutExpired):
            subprocess.run([self.wine.server, "-w"], check=False,
                           env=self.environment(), timeout=seconds,
                           stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)

    # ---- making it and keeping it right

    def marker(self):
        try:
            with open(os.path.join(self.folder, MARKER),
                      encoding="utf-8") as handle:
                found = json.load(handle)
            return found if isinstance(found, dict) else {}
        except (OSError, ValueError):
            return {}

    def write_marker(self, values):
        path = os.path.join(self.folder, MARKER)
        with open(path + ".new", "w", encoding="utf-8") as handle:
            json.dump(values, handle, indent=1)
        os.replace(path + ".new", path)

    def fresh_marker(self, stamp):
        return {"stamp": stamp, "graphics": graphics(self.wine)}

    def prepare(self, name=""):
        """Make the prefix, or bring it up to date. Then check it."""
        with lock(os.path.join(self.data, "prefix.lock")):
            stamp, old = self.wine.stamp(), self.marker()
            if not os.path.isdir(self.folder):
                with Busy("first-start"):
                    self.create(stamp)
            elif old.get("stamp") != stamp:
                if self.running():
                    # The server of the last program needs a moment to end.
                    self.finish(6)
                if self.running():
                    raise Stop("update-running", name=name)
                with Busy("update"):
                    self.setup("-u")
                    self.write_marker({**old, **self.fresh_marker(stamp)})
            self.close_doors()
            self.copy_helpers()

    def create(self, stamp):
        """Build it under another name, so that it is complete or absent."""
        final, self.folder = self.folder, self.folder + ".new"
        try:
            if os.path.isdir(self.folder):      # the last attempt was cut off
                shutil.rmtree(self.folder)
            # Wine makes a drive Z: for the whole disk, but only when it
            # makes this folder itself.
            os.makedirs(self.dosdevices)
            os.makedirs(self.drive_c)
            os.symlink("../drive_c", os.path.join(self.dosdevices, "c:"))
            self.setup("-i")
            self.close_doors()
            self.write_marker(self.fresh_marker(stamp))
            os.rename(self.folder, final)
        finally:
            self.folder = final

    def setup(self, option):
        """Let Wine install its files and registry, then add ours."""
        log = self.new_log("setup")
        # Wine links Documents, Desktop and others to those of the user. So
        # it gets an empty home folder here.
        home = os.path.join(self.data, "setup-home")
        os.makedirs(home, exist_ok=True)
        env = self.environment(debug="-all,err+all")
        for variable in list(env):
            if variable.startswith("XDG_") and variable != "XDG_RUNTIME_DIR":
                del env[variable]
        # Without a display Wine opens no window of its own for this.
        for variable in ("DISPLAY", "WAYLAND_DISPLAY"):
            env.pop(variable, None)
        env["HOME"] = home
        script = os.path.join(self.windows, "axp98.reg")
        with open(log, "wb") as output:
            def run(*command):
                return subprocess.run(
                    [self.wine.program, *command], env=env, check=False,
                    cwd=self.drive_c, stdin=subprocess.DEVNULL, stdout=output,
                    stderr=output).returncode

            failed = run("wineboot", option)
            self.finish(300)
            if not self.complete():
                failed = 1
            if not failed:
                with open(script, "w", encoding="ascii") as handle:
                    handle.write(REGISTRY % {"graphics": graphics(self.wine)})
                failed = run("regedit", "/S", "C:\\windows\\axp98.reg") or \
                    run("winecfg", "/v", "win2k")
                self.finish()
        shutil.rmtree(home, ignore_errors=True)
        if failed:
            raise Stop("setup-failed", file=log)

    def complete(self):
        """Did Wine install the parts for Alpha and our processor module?"""
        return all(os.path.isfile(os.path.join(self.windows, *path)) for path
                   in (("sysalpha", "ntdll.dll"), ("sysalpha", "user32.dll"),
                       ("system32", "wow64axp.dll")))

    def close_doors(self):
        """No drive for the whole disk, no links to the user's folders."""
        for name in _list(self.dosdevices):
            if name.lower() in ("z:", "z::"):
                os.unlink(os.path.join(self.dosdevices, name))
        users = os.path.join(self.drive_c, "users")
        inside = os.path.realpath(self.folder) + os.sep
        for folder, names, files in os.walk(users):
            for name in names + files:
                path = os.path.join(folder, name)
                if os.path.islink(path) and not (
                        os.path.realpath(path) + os.sep).startswith(inside):
                    os.unlink(path)
                    os.makedirs(path)
            if folder.count(os.sep) - users.count(os.sep) >= 3:
                names.clear()           # Wine's links are never deeper

    def copy_helpers(self):
        folder = os.path.join(self.windows, HELPER_FOLDER)
        os.makedirs(folder, exist_ok=True)
        for name in HELPERS:
            source, target = self.wine.helper(name), os.path.join(folder, name)
            if not _same(source, target):
                shutil.copyfile(source, target + ".new")
                os.replace(target + ".new", target)

    def choose(self, name, chosen):
        """Write the settings that Wine reads from its registry."""
        with lock(os.path.join(self.data, "prefix.lock")):
            marker = self.marker()
            order = graphics(self.wine, chosen.display)
            versions = marker.setdefault("versions", {})
            version = "" if chosen.windows == "win2000" else chosen.windows
            parts = []
            if marker.get("graphics") != order:
                parts.append(REGISTRY % {"graphics": order})
            if versions.get(name.lower(), "") != version:
                if version == "wine":
                    value = '"win10"'
                else:
                    value = '"%s"' % VERSIONS[version] if version else "-"
                parts.append(APP_VERSION % (name, value))
            if not parts:
                return
            script = os.path.join(self.windows, "axp98.reg")
            with open(script, "w", encoding="utf-8") as handle:
                handle.write(parts[0] + "".join(
                    part.replace("REGEDIT4", "", 1) for part in parts[1:]))
            result = subprocess.run(
                [self.wine.program, "regedit", "/S", "C:\\windows\\axp98.reg"],
                env=self.environment(), cwd=self.drive_c, check=False,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL)
            if result.returncode:
                return
            marker["graphics"] = order
            versions.pop(name.lower(), None)
            if version:
                versions[name.lower()] = version
            self.write_marker(marker)

    def reset(self):
        """Put the prefix aside. It is renamed, never deleted."""
        with lock(os.path.join(self.data, "prefix.lock")):
            if not os.path.isdir(self.folder):
                tell("reset-nothing", error=False)
                return
            if self.running():
                self.finish(6)
            if self.running():
                raise Stop("still-running")
            base = target = self.folder + time.strftime("-old-%Y%m%d-%H%M%S")
            number = 1
            while os.path.lexists(target):
                number += 1
                target = "%s-%d" % (base, number)
            os.rename(self.folder, target)
        tell("reset-done", error=False, folder=target)

    # ---- logs

    def new_log(self, name, keep=8):
        """A new log file. Only the newest ones are kept."""
        os.makedirs(self.logs, exist_ok=True)
        old = sorted(_list(self.logs))
        for entry in old[:max(0, len(old) - keep + 1)]:
            os.unlink(os.path.join(self.logs, entry))
        return os.path.join(self.logs, "%s-%d-%s.log" % (
            time.strftime("%Y%m%d-%H%M%S"), os.getpid(), name))


def _list(folder):
    try:
        return os.listdir(folder)
    except FileNotFoundError:
        return []


def _same(first, second):
    try:
        one, two = os.stat(first), os.stat(second)
    except FileNotFoundError:
        return False
    if one.st_size != two.st_size:
        return False
    with open(first, "rb") as a, open(second, "rb") as b:
        return a.read() == b.read()
