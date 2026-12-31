# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Tests of the launcher with a stand-in for Wine and for the dialog programs.

Run: python3 -m unittest discover alpha/launcher/tests
Every test has its own home folder. Nothing of the user is read or changed.
"""

import fcntl
import glob
import html
import json
import os
import pty
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(SOURCE, "src")]

import builders as b  # noqa: E402
from axp98 import cli, libs, peinfo, result, settings, ui  # noqa: E402

DIALOG = """#!/usr/bin/env python3
import json, os, sys
folder = os.environ["TEST_FOLDER"]
with open(folder + "/dialogs.jsonl", "a") as file:
    file.write(json.dumps([os.path.basename(sys.argv[0])] + sys.argv[1:]))
    file.write("\\n")
sys.exit(int(open(folder + "/answer").read()))
"""


class Header(unittest.TestCase):
    """The header table of the design, section 9.3."""

    def kind(self, data, name="TEST.EXE"):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, name)
            with open(path, "wb") as file:
                file.write(data)
            return peinfo.read(path)

    def test_alpha_programs(self):
        found = self.kind(b.pe(imports=("USER32.dll", "KERNEL32", "x.ocx")))
        self.assertEqual(found.kind, peinfo.PROGRAM)
        self.assertFalse(found.console)
        self.assertEqual(found.imports,
                         ["user32.dll", "kernel32.dll", "x.ocx"])
        self.assertTrue(self.kind(b.pe(subsystem=b.CONSOLE)).console)
        self.assertTrue(self.kind(b.pe(), "MAZE.SCR").screen_saver)

    def test_header_far_behind(self):
        self.assertEqual(self.kind(b.pe(header=0x2F0)).kind, peinfo.PROGRAM)

    def test_parts_that_do_not_run_alone(self):
        self.assertEqual(self.kind(b.pe(dll=True)).kind, peinfo.LIBRARY)
        for subsystem in (b.NATIVE, b.POSIX, 0, 5, 9):
            self.assertEqual(self.kind(b.pe(subsystem=subsystem)).kind,
                             peinfo.SYSTEM)

    def test_64_bit(self):
        self.assertEqual(self.kind(b.pe(b.ALPHA64)).kind, peinfo.WIDE)
        self.assertEqual(self.kind(b.pe(magic=0x20B)).kind, peinfo.WIDE)
        # also when it is cut off behind the machine number
        self.assertEqual(self.kind(b.pe(b.ALPHA64)[:0x90]).kind, peinfo.WIDE)

    def test_not_ours(self):
        for data in (b.pe(b.I386), b.pe(b.AMD64), b.dos(), b.ne(), b"MZ",
                     b"text", b.pe()[:0x84], b"MZ" + b"\xff" * 200):
            self.assertEqual(self.kind(data).kind, peinfo.OTHER, data[:80])

    def test_damaged(self):
        self.assertEqual(self.kind(b"").kind, peinfo.DAMAGED)
        whole = b.pe(imports=("user32.dll", "kernel32.dll"))
        for size in (0x90, 0xA0, 0x178, 0x400, len(whole) - 1):
            self.assertEqual(self.kind(whole[:size]).kind, peinfo.DAMAGED,
                             size)

    def test_no_byte_can_break_the_reader(self):
        whole = b.pe(imports=("user32.dll",))
        for position in range(0x80, 0x1A0):
            for value in (0, 1, 0x7F, 0xFF):
                data = bytearray(whole)
                data[position] = value
                self.kind(bytes(data))
        for position in range(0x400, 0x430):
            data = bytearray(whole)
            data[position:position + 4] = b"\xff\xff\xff\x7f"
            self.kind(bytes(data))

    def test_only_ordinary_files(self):
        for path in (HERE, "/dev/null"):
            self.assertRaises(OSError, peinfo.read, path)


class Texts(unittest.TestCase):
    def test_every_message_has_a_text(self):
        with open(os.path.join(SOURCE, "messages.json"),
                  encoding="utf-8") as file:
            texts = json.load(file)["en"]
        used = set()
        for path in glob.glob(os.path.join(SOURCE, "src/axp98/*.py")):
            with open(path, encoding="utf-8") as file:
                source = file.read()
            used |= {word for word in re.findall(r'"([a-z0-9-]+)"', source)
                     if word in texts}
            for word in re.findall(
                    r'(?:Stop|tell|Busy)\(\s*"([a-z0-9-]+)"', source):
                self.assertIn(word, texts)
        self.assertEqual(set(texts) - used, set(), "texts without use")

    def test_document_names_every_setting_and_code(self):
        with open(os.path.join(SOURCE, "../docs/settings.md"),
                  encoding="utf-8") as file:
            page = file.read()
        for key in settings.KEYS:
            self.assertIn("| `%s` |" % key, page)
        for values in settings.CHOICES.values():
            for value in values:
                self.assertIn("`%s`" % value, page)
        for code in (result.REFUSED, result.NOT_READY, result.STOPPED,
                     result.ENGINE):
            self.assertIn("| %d |" % code, page)
        for code in (result.ENGINE_DEFECT, result.ENGINE_DEFECT_OLD):
            self.assertIn("| `%08X` |" % code, page)

    def test_document_names_every_option_and_folder(self):
        with open(os.path.join(SOURCE, "../docs/settings.md"),
                  encoding="utf-8") as file:
            page = file.read()
        table = page.split("## All options")[1].split("\n## ")[0]
        for action in cli.parser()._actions:
            for option in action.option_strings:
                if option != "-h":
                    self.assertRegex(table, r"`%s[ `\[]" % option)
        for name in ("alpha.ini", "programs/SHA256.ini", "alpha/prefix/",
                     "alpha/own/", "alpha/drives/", "alpha/logs/",
                     "alpha/reports/", "alpha/last-error.txt"):
            self.assertIn(name, page)

    def test_every_file_names_its_owner_and_licence(self):
        found = []
        for folder, _, names in os.walk(SOURCE):
            for name in names:
                if name.endswith((".exe", ".pyc")):
                    continue
                with open(os.path.join(folder, name),
                          encoding="utf-8") as file:
                    self.assertIn(
                        "axp98 is Copyright (C) 2026 by Eugene Flanagin. "
                        "Licensed under LGPL-2.1-or-later.", file.read(), name)
                found.append(name)
        for name in ("messages.json", "cli.py", "axpcon.c", "axp98"):
            self.assertIn(name, found)

    def test_strange_names_stay_on_one_line(self):
        self.assertEqual(ui.shown("a\nb\x1b[1m\u202ec").count("\n"), 0)
        self.assertLess(len(ui.shown("x" * 5000)), 320)


class Scratch(unittest.TestCase):
    """A home folder, an installed axp98 with a stand-in Wine, a desktop."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = os.path.realpath(scratch.name)
        self.home = self.base + "/home"
        self.wine = self.base + "/lib/axp98/wine"
        self.bin = self.base + "/bin"
        self.launcher = self.base + "/lib/axp98/launcher"
        self.games = self.home + "/games/one"
        self.prefix = self.home + "/data/axp98/alpha/prefix"
        for folder in (self.games, self.home + "/Documents", self.bin,
                       self.wine + "/bin", self.wine + "/share/wine",
                       self.wine + "/lib/wine/alpha-windows",
                       self.wine + "/lib/wine/x86_64-windows",
                       self.launcher + "/axpcon"):
            os.makedirs(folder)
        for name in ("src", "bin", "messages.json"):
            os.symlink(os.path.join(SOURCE, name),
                       os.path.join(self.launcher, name))
        # A real copy of the command: it finds the rest beside itself.
        os.unlink(self.launcher + "/bin")
        os.mkdir(self.launcher + "/bin")
        shutil.copy(SOURCE + "/bin/axp98", self.launcher + "/bin/axp98")
        os.unlink(self.launcher + "/src")
        shutil.copytree(SOURCE + "/src", self.launcher + "/src",
                        ignore=shutil.ignore_patterns("__pycache__"))
        os.symlink(self.launcher + "/bin/axp98", self.bin + "/axp98")
        for name in ("axpcon.exe", "axpwin.exe"):
            self.write(self.launcher + "/axpcon/" + name, b"stand-in")
        self.write(self.wine + "/share/wine/wine.inf", b"")
        for name in ("wine", "wineserver"):
            shutil.copy(HERE + "/fake_wine.py", self.wine + "/bin/" + name)
        self.drivers("x11", "wayland")
        for name in ("python3", "env"):
            os.symlink(shutil.which(name), self.bin + "/" + name)
        self.dialogs("kdialog")
        self.answer(1)
        self.env = {"PATH": self.bin, "HOME": self.home, "DISPLAY": ":test",
                    "XDG_DATA_HOME": self.home + "/data",
                    "XDG_CONFIG_HOME": self.home + "/config",
                    "XDG_DATA_DIRS": self.base + "/share",
                    "XDG_CONFIG_DIRS": self.base + "/etc",
                    "LANG": "C.UTF-8", "TEST_FOLDER": self.base}

    # ---- the scene

    @staticmethod
    def write(path, data, mode=0o644):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as file:
            file.write(data if isinstance(data, bytes) else data.encode())
        os.chmod(path, mode)
        return path

    def program(self, name="GAME.EXE", **values):
        return self.write(self.games + "/" + name, b.pe(**values))

    def drivers(self, *names):
        for arch in ("alpha", "x86_64"):
            for name in ("x11", "wayland"):
                path = self.wine + "/lib/wine/%s-windows/wine%s.drv" % (
                    arch, name)
                if name in names:
                    self.write(path, b"")
                elif os.path.exists(path):
                    os.unlink(path)

    def dialogs(self, *names):
        for name in ("kdialog", "zenity", "notify-send"):
            path = self.bin + "/" + name
            if name in names:
                self.write(path, DIALOG, 0o755)
            elif os.path.exists(path):
                os.unlink(path)

    def answer(self, code):
        self.write(self.base + "/answer", str(code))

    def play(self, **values):
        self.write(self.wine + "/play.json", json.dumps(values))

    def start(self, *words, cwd=None, **options):
        """Start axp98 as a desktop does: no terminal, empty input."""
        return subprocess.run(
            [self.bin + "/axp98", *words], env=self.env, check=False,
            cwd=cwd or self.home, stdin=options.pop(
                "stdin", subprocess.DEVNULL), capture_output=True, text=True,
            timeout=60, **options)

    def in_terminal(self, *words):
        """Start axp98 in a terminal: its exit code and what it wrote."""
        child, terminal = pty.fork()
        if not child:
            os.execve(self.bin + "/axp98", ["axp98", *words], self.env)
        text = b""
        while select.select([terminal], [], [], 20)[0]:
            try:
                text += os.read(terminal, 4096)
            except OSError:
                break
        os.close(terminal)
        return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]), text

    def lines(self, name):
        try:
            with open(name, encoding="utf-8") as file:
                return [json.loads(line) for line in file]
        except FileNotFoundError:
            return []

    def shown(self):
        return self.lines(self.base + "/dialogs.jsonl")

    @staticmethod
    def said(dialog):
        """The text of a dialog as the user reads it."""
        value = dialog[4 if "--yes-label" in dialog else -1]
        if dialog[0] == "kdialog":
            start = '<p style="white-space: pre-wrap">'
            assert value.startswith(start) and value.endswith("</p>"), value
            value = value[len(start):-4].replace("<br>", "\n")
            assert not re.search("[<>]", value), value
            return html.unescape(value).replace("\\\\", "\\")
        return value.removeprefix("--text=")

    def calls(self, first=None):
        found = self.lines(self.wine + "/calls.jsonl")
        if first is None:
            return found
        return [one for one in found if one.get("name") == "wine" and
                one["words"][0].endswith(first)]

    def helper(self):
        found = self.calls(".exe")
        self.assertEqual(len(found), 1, found)
        return found[0]

    def drives(self):
        return sorted(os.listdir(self.prefix + "/dosdevices"))


class Messages(Scratch):
    """Every stop has one sentence. Nothing of Wine may start."""

    def refused(self, path, *parts):
        done = self.start(path)
        self.assertEqual(done.returncode, 120, done)
        (dialog,) = self.shown()
        self.assertEqual(dialog[0], "kdialog")
        for part in parts:
            self.assertIn(part, dialog[-1])
        self.assertEqual(self.calls(), [])
        self.assertFalse(os.path.exists(self.prefix))

    def test_64_bit(self):
        self.refused(self.program(machine=b.ALPHA64), "GAME.EXE", "64-bit",
                     "32-bit")

    def test_driver(self):
        self.refused(self.program("X.SYS", subsystem=b.NATIVE), "Windows NT")

    def test_library(self):
        self.refused(self.program("X.DLL", dll=True), "library")

    def test_damaged(self):
        path = self.program(imports=("a.dll",))
        with open(path, "r+b") as file:
            file.truncate(0x500)
        self.refused(path, "damaged")

    def test_missing_file(self):
        self.refused(self.games + "/NO.EXE", "not found")

    def test_file_that_cannot_be_read(self):
        path = self.program()
        os.chmod(path, 0)
        if os.access(path, os.R_OK):
            self.skipTest("root can read everything")
        self.refused(path, "GAME.EXE cannot be read")

    def test_helper_is_missing(self):
        os.unlink(self.launcher + "/axpcon/axpwin.exe")
        done = self.start(self.program())
        self.assertEqual(done.returncode, 121)
        self.assertIn("axpwin.exe", self.shown()[-1][-1])

    def test_folder(self):
        self.refused(self.games, "folder")

    def test_pipe(self):
        os.mkfifo(self.games + "/PIPE.EXE")
        self.refused(self.games + "/PIPE.EXE", "PIPE.EXE cannot be read",
                     "not an ordinary file")

    def test_something_that_the_system_refuses(self):
        """No start may end with a page of Python and no message."""
        path = self.program()
        self.start(path)
        logs = self.home + "/data/axp98/alpha/logs"
        os.chmod(logs, 0o500)
        self.addCleanup(os.chmod, logs, 0o700)
        if os.access(logs, os.W_OK):
            self.skipTest("root can write everywhere")
        done = self.start(path)
        self.assertEqual(done.returncode, 121)
        self.assertNotIn("Traceback", done.stderr)
        self.assertIn("Permission denied: " + logs,
                      self.said(self.shown()[-1]))

    def test_name_that_windows_cannot_have(self):
        self.refused(self.program("a:b.exe"), "a:b.exe")

    def test_no_screen(self):
        del self.env["DISPLAY"]
        path = self.program()
        done = self.start(path)
        self.assertEqual(done.returncode, 120)
        self.assertIn("desktop", done.stderr)

    def test_no_wine(self):
        shutil.rmtree(self.wine)
        done = self.start(self.program())
        self.assertEqual(done.returncode, 121)
        self.assertIn("Install axp98 again", self.shown()[0][-1])

    def test_each_dialog_program(self):
        path = self.program(machine=b.ALPHA64)
        for tool in ("zenity", "notify-send"):
            self.dialogs(tool)
            self.start(path)
            self.assertEqual(self.shown()[-1][0], tool)
        self.dialogs()
        self.assertIn("64-bit", self.start(path).stderr)

    def test_text_that_looks_like_an_escape(self):
        """kdialog would turn \\n in a name into a new line."""
        self.program("a\\new.exe")
        self.start(self.games + "/a\\new.exe")
        self.assertIn("a\\\\new.exe", self.shown()[0][-1])
        self.dialogs("zenity")
        self.start(self.games + "/a\\new.exe")
        self.assertEqual(self.shown()[-1][0], "zenity")
        for dialog in self.shown():
            self.assertIn("a\\new.exe. Rename the file without the characters "
                          "\\ : * ?", self.said(dialog))

    def test_name_with_tags(self):
        """kdialog shows tags as rich text, also those in a file name."""
        name = "<h1>A & B<u>  &lt;<img src='file:.png'>.exe"
        path = self.program(name, machine=b.ALPHA64)
        for tool in ("kdialog", "zenity"):
            self.dialogs(tool)
            self.start(path)
            dialog = self.shown()[-1]
            self.assertTrue(self.said(dialog).startswith(
                name + " is a program for 64-bit"), dialog)
            self.assertEqual("--no-markup" in dialog, tool == "zenity")
        self.dialogs("notify-send")
        self.start(path)
        self.assertNotIn("<", self.shown()[-1][-1])
        # the same in a question
        self.dialogs("kdialog")
        path = self.program(name.replace("<", "(").replace(">", ")").replace(
            ":", "_"), imports=("<b>.dll",))
        self.start(path)
        self.assertIn("missing: <b>.dll.\n\nIf", self.said(self.shown()[-1]))

    def test_translation(self):
        path = self.launcher + "/messages.json"
        with open(path, encoding="utf-8") as file:
            texts = json.load(file)
        os.unlink(path)
        texts["de"] = {"alpha64": "{name} ist ein 64-Bit-Programm."}
        self.write(path, json.dumps(texts))
        self.env["LANG"] = "de_DE.UTF-8"
        self.start(self.program(machine=b.ALPHA64))
        self.assertEqual(self.said(self.shown()[0]),
                         "GAME.EXE ist ein 64-Bit-Programm.")

    def test_program_in_the_home_folder(self):
        path = self.write(self.home + "/GAME.EXE", b.pe())
        done = self.start(path)
        self.assertEqual(done.returncode, 120)
        self.assertIn("--warningyesno", self.shown()[0])
        self.assertEqual(self.calls(), [])
        self.answer(0)
        self.assertEqual(self.start(path).returncode, 0)


class FirstStart(Scratch):
    def test_prefix(self):
        self.play(home=self.home, makes_z=True)
        done = self.start(self.program())
        self.assertEqual(done.returncode, 0, done)
        # a message while it is prepared, and no other
        (dialog,) = self.shown()
        self.assertIn("preparing", dialog[-1])
        # Wine never saw the user's home folder or the screen
        boot = self.calls("wineboot")[0]
        self.assertEqual(boot["words"], ["wineboot", "-i"])
        self.assertNotIn("DISPLAY", boot["env"])
        self.assertFalse(boot["env"]["HOME"] == self.home)
        self.assertNotIn("XDG_CONFIG_HOME", boot["env"])
        self.assertIn("mshtml=", boot["env"]["WINEDLLOVERRIDES"])
        # no drive for the disk, no link to the user's folders
        self.assertEqual(self.drives(), ["c:"])
        for name in ("Documents", "Desktop"):
            path = self.prefix + "/drive_c/users/somebody/" + name
            self.assertTrue(os.path.isdir(path))
            self.assertFalse(os.path.islink(path))
        registry = "".join(call.get("registry", "") for call in self.calls())
        self.assertIn('"Debugger"=""', registry)
        self.assertIn('"Graphics"="x11"', registry)

    def test_only_once(self):
        path = self.program()
        self.start(path)
        self.start(path)
        self.assertEqual(len(self.calls("wineboot")), 1)
        self.assertEqual(len(self.calls("regedit")), 1)

    def test_two_at_the_same_time(self):
        self.play(seconds=1)
        path = self.program()
        both = [subprocess.Popen([self.bin + "/axp98", path], env=self.env,
                                 stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL) for _ in "12"]
        self.assertEqual([one.wait(30) for one in both], [0, 0])
        self.assertEqual(len(self.calls("wineboot")), 1)

    def test_failure_leaves_nothing_behind(self):
        for plan in ({"wineboot": 1}, {"incomplete": True}):
            self.play(**plan)
            done = self.start(self.program())
            self.assertEqual(done.returncode, 121)
            self.assertIn("could not prepare", self.shown()[-1][-1])
            self.assertFalse(os.path.exists(self.prefix))
        self.play()
        self.assertEqual(self.start(self.program()).returncode, 0)

    def test_update_keeps_everything(self):
        path = self.program()
        self.start(path)
        kept = self.write(self.prefix + "/drive_c/windows/alphadlls/MFC.DLL",
                          b"mine")
        self.write(self.wine + "/share/wine/wine.inf", b"new version")
        self.start(path)
        self.assertEqual([one["words"] for one in self.calls("wineboot")],
                         [["wineboot", "-i"], ["wineboot", "-u"]])
        self.assertIn("up to date", self.shown()[-1][-1])
        self.assertTrue(os.path.isfile(kept))
        self.start(path)
        self.assertEqual(len(self.calls("wineboot")), 2)

    def test_update_waits_for_running_programs(self):
        path = self.program()
        self.start(path)
        self.write(self.wine + "/share/wine/wine.inf", b"new version")
        self.play(running=True)
        done = self.start(path)
        self.assertEqual(done.returncode, 120)
        self.assertIn("Close them", self.shown()[-1][-1])
        self.assertEqual(len(self.calls("wineboot")), 1)

    def test_link_that_came_later(self):
        path = self.program()
        self.start(path)
        link = self.prefix + "/drive_c/users/somebody/Music"
        os.symlink(self.home + "/Documents", link)
        os.symlink("/", self.prefix + "/dosdevices/z:")
        self.start(path)
        self.assertFalse(os.path.islink(link))
        self.assertEqual(self.drives(), ["c:"])

    def test_reset(self):
        self.start(self.program())
        self.write(self.prefix + "/drive_c/mine.txt", b"mine")
        self.play(running=True)
        done = self.start("--reset-alpha")
        self.assertEqual(done.returncode, 120)
        self.assertTrue(os.path.isdir(self.prefix))
        self.play()
        done = self.start("--reset-alpha")
        self.assertEqual(done.returncode, 0)
        self.assertFalse(os.path.exists(self.prefix))
        (old,) = glob.glob(self.prefix + "-old-*")
        self.assertIn(old, self.shown()[-1][-1])
        self.assertTrue(os.path.isfile(old + "/drive_c/mine.txt"))
        self.assertEqual(self.start("--reset-alpha").returncode, 0)
        self.assertIn("nothing was changed", self.shown()[-1][-1])


class Environment(Scratch):
    def test_no_foreign_variable(self):
        """With every variable set to nonsense the program sees only ours."""
        names = """WINEPREFIX WINEARCH WINEDEBUG WINEDLLOVERRIDES WINEDLLPATH
            WINESERVER WINELOADER WINESERVERSOCKET WINELOADERNOEXEC
            WINEPRELOADRESERVE WINEESYNC WINEFSYNC WINE WINE_HOST_PATH
            WINE_LARGE_ADDRESS_AWARE WINEDATADIR WINEBUILDDIR WINEUSERNAME
            WINEHOMEDIR WINETEST_X AXP98_CPUS AXP98_OWN_DLLS AXP98_PASSED_ON
            AXP_JIT AXP98_OTHER""".split()
        for name in names:
            self.env[name] = "/nonsense"
        self.start(self.program())
        self.assertGreater(len(self.calls()), 4)
        for call in self.calls():
            if "env" not in call:
                continue
            ours = {name: value for name, value in call["env"].items()
                    if name.startswith(("WINE", "AXP"))}
            self.assertEqual(set(ours), {"WINEPREFIX", "WINEDEBUG",
                                         "WINEDLLOVERRIDES"})
            self.assertNotIn("nonsense", str(ours))
        env = self.helper()["env"]
        self.assertEqual(env["WINEPREFIX"], self.prefix)
        self.assertEqual(env["HOME"], self.home)

    def test_core_libraries_are_always_ours(self):
        parts = libs.overrides(["msvcrt.dll"], ["cards.dll"]).split(";")
        core = next(part for part in parts if "user32" in part)
        self.assertTrue(core.endswith("=b"))
        for name in ("ntdll", "gdi32", "winspool.drv", "d3d9", "opengl32"):
            self.assertIn(name, core.split("=")[0].split(","))
        self.assertIn("msvcrt=n,b", parts)
        self.assertIn("cards=b", parts)
        self.assertIn("mscoree=", parts)

    def test_display_order(self):
        path = self.program()
        self.env["WAYLAND_DISPLAY"] = "wayland-test"
        self.start(path)
        self.start("--display", "x11", path)
        self.drivers("x11")
        self.start(path)
        orders = re.findall('"Graphics"="(.*?)"', "".join(
            call.get("registry", "") for call in self.calls()))
        self.assertEqual(orders, ["wayland,x11", "x11,wayland", "x11"])


class Running(Scratch):
    def words(self):
        return self.helper()["words"]

    def test_window_program(self):
        done = self.start(self.program(), "a b", "/x")
        self.assertEqual(done.returncode, 0)
        words = self.words()
        self.assertTrue(words[0].endswith("axpwin.exe"))
        self.assertNotIn("/window", words)
        self.assertEqual(words[words.index("--") + 1:],
                         ["D:\\GAME.EXE", "a b", "/x"])
        self.assertEqual(words[words.index("/dir") + 1], "D:\\")
        self.assertTrue(self.calls()[-1]["program_exists"])
        self.assertEqual(self.calls()[-1]["drives"], ["c:", "d:"])
        self.assertEqual(self.drives(), ["c:"])

    def test_console_program_by_double_click(self):
        self.start(self.program(subsystem=b.CONSOLE))
        words = self.words()
        self.assertTrue(words[0].endswith("axpwin.exe"))
        self.assertIn("%s", words[words.index("/window") + 1])

    def test_console_program_with_a_pipe(self):
        read, write = os.pipe()
        os.close(write)
        self.start(self.program(subsystem=b.CONSOLE), stdin=read)
        os.close(read)
        self.assertTrue(self.words()[0].endswith("axpcon.exe"))

    def test_console_program_in_a_terminal(self):
        path = self.program(subsystem=b.CONSOLE)
        self.play(code=7)
        code, text = self.in_terminal(path)
        self.assertEqual(code, 7, text)
        self.assertTrue(self.words()[0].endswith("axpcon.exe"))
        self.assertIn(b"preparing", text)
        self.assertEqual(self.shown(), [])

    def test_screen_saver(self):
        self.start(self.program("MAZE.SCR"))
        self.assertEqual(self.words()[-2:], ["D:\\MAZE.SCR", "/s"])

    def test_screen_saver_with_argument(self):
        self.start(self.program("MAZE.SCR"), "/c")
        self.assertEqual(self.words()[-2:], ["D:\\MAZE.SCR", "/c"])

    def test_options_behind_the_program_are_its_own(self):
        self.start("--cores", "3", self.program(), "--cores", "9", "--info")
        call = self.helper()
        self.assertEqual(call["words"][-3:], ["--cores", "9", "--info"])
        self.assertEqual(call["env"]["AXP98_CPUS"], "3")
        self.assertIn("/cpus", call["words"])

    def test_program_on_drive_c(self):
        self.start(self.program())
        path = self.write(self.prefix + "/drive_c/Tools/New One/T.EXE",
                          b.pe())
        self.start(path)
        words = self.calls(".exe")[-1]["words"]
        self.assertEqual(words[-1], "C:\\Tools\\New One\\T.EXE")
        self.assertEqual([one["drives"] for one in self.calls()
                          if "drives" in one][-1], ["c:"])

    def test_link_to_a_program(self):
        path = self.program(imports=("own.dll",))
        self.program("OWN.DLL", dll=True)
        link = self.home + "/Desktop/My Game"
        os.makedirs(os.path.dirname(link))
        os.symlink(path, link)
        self.assertEqual(self.start(link).returncode, 0)
        self.assertEqual(self.words()[-1], "D:\\GAME.EXE")

    def test_working_folder(self):
        path = self.program()
        os.mkdir(self.games + "/DATA")
        self.start(path, cwd=self.games + "/DATA")
        words = self.words()
        self.assertEqual(words[words.index("/dir") + 1], "D:\\DATA")

    def test_file_as_argument(self):
        path = self.program()
        self.write(self.games + "/A B.TXT", b"")
        self.write(self.home + "/Documents/secret.txt", b"")
        self.start(path, "./A B.TXT", cwd=self.games)
        self.assertEqual(self.words()[-1], "D:\\A B.TXT")
        done = self.start(path, self.home + "/Documents/secret.txt")
        self.assertEqual(done.returncode, 120)
        self.assertIn("--share", self.shown()[-1][-1])
        self.start("--share", self.home + "/Documents", path,
                   self.home + "/Documents/secret.txt")
        self.assertEqual(self.calls(".exe")[-1]["words"][-1],
                         "E:\\secret.txt")


class Letters(Scratch):
    def test_letters_are_announced_and_nothing_is_left(self):
        path = self.program()
        self.write(self.home + "/.drives", b"mine")
        self.start("--share", self.home + "/Documents", path)
        words = self.helper()["words"]
        self.assertIn("/drives", words)
        self.assertEqual(self.calls()[-1]["announced"],
                         "d%s\0e%s\0" % (self.games, self.home +
                                         "/Documents"))
        self.assertEqual(os.listdir(self.prefix + "/drive_c/windows/temp"),
                         [])
        # a start that stops early must not touch the current folder
        self.assertEqual(self.start("--windows", "nt40", path,
                                    "/etc/passwd").returncode, 120)
        self.assertTrue(os.path.isfile(self.home + "/.drives"))

    def test_same_folder_same_letter(self):
        other = self.write(self.home + "/games/two/B.EXE", b.pe())
        path = self.program()
        for name in (path, other, path, other):
            self.start(name)
        self.assertEqual([call["words"][-1] for call in self.calls(".exe")],
                         ["D:\\GAME.EXE", "E:\\B.EXE"] * 2)

    def test_two_running_programs(self):
        other = self.write(self.home + "/games/two/B.EXE", b.pe())
        path = self.program()
        self.start(path)
        self.play(seconds=3)
        first = subprocess.Popen([self.bin + "/axp98", path], env=self.env,
                                 stdin=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
        time.sleep(1.5)
        self.assertEqual(self.drives(), ["c:", "d:"])
        self.play()
        self.start(other)
        self.assertEqual(self.calls(".exe")[-1]["words"][-1], "E:\\B.EXE")
        self.assertEqual(self.drives(), ["c:", "d:"])
        self.start(path)            # the same folder again, and it ends first
        self.assertEqual(self.drives(), ["c:", "d:"])
        self.assertEqual(first.wait(20), 0)
        self.assertEqual(self.drives(), ["c:"])

    def test_second_program_goes_on(self):
        """An installer starts another program and ends."""
        self.play(lingers=4)
        started = time.monotonic()
        self.assertEqual(self.start(self.program()).returncode, 0)
        self.assertLess(time.monotonic() - started, 3.5)
        self.assertEqual(self.drives(), ["c:", "d:"])
        for _ in range(60):
            if self.drives() == ["c:"]:
                break
            time.sleep(0.1)
        self.assertEqual(self.drives(), ["c:"])

    def test_no_letter_left(self):
        path = self.program()
        self.start(path)
        folder = self.home + "/data/axp98/alpha/drives/"
        self.write(folder + "letters.json", "{}")
        held = []
        for letter in "defghijklmnopqrstuvwxy":     # 22 running programs
            held.append(open(folder + letter, "a", encoding="ascii"))
            fcntl.flock(held[-1], fcntl.LOCK_SH)
        self.assertEqual(self.start(path).returncode, 120)
        self.assertIn("Too many", self.shown()[-1][-1])
        for file in held:
            file.close()
        self.assertEqual(self.start(path).returncode, 0)

    def test_oldest_letter_is_used_again(self):
        self.start(self.program())
        table = {letter: "/gone/" + letter
                 for letter in "defghijklmnopqrstuvwxy"}
        self.write(self.home + "/data/axp98/alpha/drives/letters.json",
                   json.dumps(table))
        self.start(self.games + "/GAME.EXE")
        self.assertEqual(self.calls(".exe")[-1]["words"][-1],
                         "D:\\GAME.EXE")


class Ends(Scratch):
    def end(self, console=False, **plan):
        self.play(**plan)
        done = self.start(self.program(
            subsystem=b.CONSOLE if console else b.WINDOWS))
        return done.returncode, [one for one in self.shown()
                                 if "preparing" not in one[-1]]

    def test_exit_codes(self):
        self.assertEqual(self.end(code=0), (0, []))
        self.assertEqual(self.end(code=5), (5, []))
        self.assertEqual(self.end(code=0x100), (1, []))
        self.assertEqual(self.end(code=0xC000013A), (0x3A, []))
        self.assertEqual(self.end(code=0xFFFFFFFF), (255, []))

    def test_crash_with_address_and_report(self):
        self.answer(0)              # "Save a report"
        code, dialogs = self.end(code=0xC0000005, log=(
            "wine: Unhandled page fault on read access to 00000010 at "
            "address 00000000010012A4 (thread 0024), starting debugger..."))
        self.assertEqual(code, 122)
        self.assertIn("C0000005", dialogs[0][4])
        self.assertIn("010012A4", dialogs[0][4])
        self.assertIn("report", dialogs[0][6])
        (report,) = glob.glob(self.home + "/data/axp98/alpha/reports/*")
        self.assertIn(report, dialogs[1][-1])
        with open(report, encoding="utf-8") as file:
            text = file.read()
        with open(self.games + "/GAME.EXE", "rb") as file:
            data = file.read()
        import hashlib
        self.assertIn(hashlib.sha256(data).hexdigest(), text)
        self.assertIn("010012A4", text)
        for private in (self.home, "GAME", os.uname().nodename,
                        os.environ.get("USER") or "\0"):
            self.assertNotIn(private, text)

    def test_report_later(self):
        self.end(code=0xC0000005)
        self.assertFalse(os.path.exists(
            self.home + "/data/axp98/alpha/reports"))
        target = self.home + "/r.txt"
        self.assertEqual(self.start("--save-report", target).returncode, 0)
        self.assertTrue(os.path.isfile(target))

    def test_report_never_replaces_a_file(self):
        """`axp98 --save-report PROGRAM.EXE` is an easy mistake."""
        self.end(code=0xC0000005)
        path = self.games + "/GAME.EXE"
        with open(path, "rb") as file:
            before = file.read()
        link = self.home + "/link"
        os.symlink(self.home + "/nothing", link)
        for target in (path, link):
            self.assertEqual(self.start("--save-report",
                                        target).returncode, 120)
            self.assertIn(target + " is there already",
                          self.said(self.shown()[-1]))
        with open(path, "rb") as file:
            self.assertEqual(file.read(), before)
        self.assertFalse(os.path.exists(self.home + "/nothing"))
        # without a name there is always a free one
        for _ in "123":
            self.assertEqual(self.start("--save-report").returncode, 0)
        self.assertEqual(len(os.listdir(
            self.home + "/data/axp98/alpha/reports")), 3)

    def test_report_that_cannot_be_saved(self):
        self.answer(0)              # "Save a report"
        self.write(self.home + "/data/axp98/alpha/reports", b"in the way")
        code, dialogs = self.end(code=0xC0000005)
        self.assertEqual(code, 122, "still the code for a crash")
        self.assertIn("could not be saved", self.said(dialogs[-1]))
        target = self.home + "/not/there/r.txt"
        done = self.start("--save-report", target)
        self.assertEqual(done.returncode, 120)
        self.assertNotIn("Traceback", done.stderr)
        self.assertIn(target, self.said(self.shown()[-1]))
        # the folder in the way does not matter for a name of one's own
        self.assertEqual(self.start("--save-report",
                                    self.home + "/r.txt").returncode, 0)

    def test_no_report_yet(self):
        self.assertEqual(self.start("--save-report").returncode, 120)

    def test_engine_defect(self):
        for number in (0xE0A80001, 0xC00000E5):
            code, dialogs = self.end(code=number, log=(
                "0024:err:axp:BTCpuResetToConsistentState defect in the CPU "
                "engine: exception c0000005 for 0x1 at pc 01001234, x"))
            self.assertEqual(code, 123)
            self.assertIn("axp98 itself", dialogs[-1][4])
        with open(self.home + "/data/axp98/alpha/last-error.txt",
                  encoding="utf-8") as file:
            self.assertIn("01001234", file.read())

    def test_missing_function(self):
        code, dialogs = self.end(code=0x80000100, log=(
            "wine: Unimplemented function user32.dll.Nothing called at "
            "address 7B001234 (thread 0024), starting debugger..."))
        self.assertEqual(code, 122)
        self.assertIn("user32.dll.Nothing", dialogs[0][4])

    def test_library_that_only_the_loader_missed(self):
        start = "GAME.EXE can't start because it needs libraries that are " \
            "missing:"
        rest = "They are not part of this package. x tool axpdlls."
        lists = ("    mfc42.dll (needed by GAME.EXE)",
                 "    other.ocx (needed by mfc42.dll)")
        for log in ('wine: L"%s\\n\\n%s\\n\\n%s"...' % (
                        start, "\\n".join(lists), rest),
                    "\n".join(["wine: " + start, "", *lists, "", rest])):
            code, dialogs = self.end(True, code=0xC0000135, log=log)
            self.assertEqual(code, 122)
            self.assertIn("missing: mfc42.dll, other.ocx.", dialogs[-1][-1])
        # A window program was told by Wine itself, in a window.
        before = len(dialogs)
        self.assertEqual(len(self.end(False, code=0xC0000135, log=log)[1]),
                         before)

    def test_crash_without_a_debugger(self):
        for more in ("", ", starting debugger..."):
            _, dialogs = self.end(code=0xC0000005, log=(
                "wine: Unhandled page fault on read access to 00000010 at "
                "address 010012A4 (thread 0024)" + more))
            self.assertIn("010012A4", dialogs[-1][4])

    def test_library_that_does_not_fit(self):
        for number in (0xC000007B, 0xC0000139, 0xC0000142):
            code, dialogs = self.end(code=number)
            self.assertEqual(code, 122)
            self.assertIn("one of its libraries", dialogs[-1][4])

    def test_not_started(self):
        code, dialogs = self.end(error=5)
        self.assertEqual(code, 120)
        self.assertIn("error 5", dialogs[0][-1])

    def test_wine_does_not_work(self):
        code, dialogs = self.end(broken=True)
        self.assertEqual(code, 121)
        self.assertIn("did not work", dialogs[0][-1])

    def test_window_closed_by_the_user(self):
        self.assertEqual(self.end(True, closed=True), (0x3A, []))

    def test_few_logs_are_kept(self):
        path = self.program()
        for _ in range(12):
            self.start(path)
        self.assertLessEqual(len(os.listdir(
            self.home + "/data/axp98/alpha/logs")), 8)


class Libraries(Scratch):
    def test_all_missing_ones_at_once(self):
        path = self.program(imports=("KERNEL32.dll", "MFC42.DLL", "a.ocx",
                                     "BESIDE.DLL"))
        self.program("beside.dll", dll=True, imports=("deep.dll",))
        done = self.start(path)
        self.assertEqual(done.returncode, 120)
        text = self.shown()[-1][4]
        self.assertIn("mfc42.dll, a.ocx, deep.dll", text)
        # the whole command, ready to be copied
        self.assertIn("%s/lib/axp98/tools/axpdlls DISC --for %s" % (
            self.base, path), text)
        self.assertNotIn("kernel32", text)
        self.assertEqual(self.calls(".exe"), [])
        self.answer(0)              # "Start anyway"
        self.assertEqual(self.start(path).returncode, 0)

    def test_places_where_a_library_can_be(self):
        self.start(self.program())
        for name in ("alphadlls/mfc42.dll", "one.dll", "system/two.dll"):
            self.write(self.prefix + "/drive_c/windows/" + name,
                       b.pe(dll=True))
        path = self.program("B.EXE", imports=("mfc42", "one", "two"))
        self.assertEqual(self.start(path).returncode, 0)

    def test_for_another_processor(self):
        path = self.program(imports=("msvcrt.dll",))
        self.program("MSVCRT.DLL", machine=b.I386, dll=True)
        self.assertEqual(self.start(path).returncode, 120)
        self.assertIn("msvcrt.dll beside GAME.EXE is for another processor",
                      self.shown()[-1][4])
        self.answer(0)
        self.assertEqual(self.start(path).returncode, 0)
        self.assertIn("msvcrt=b", self.helper()["env"]["WINEDLLOVERRIDES"])
        asked = len(self.shown())
        self.assertEqual(self.start(path).returncode, 0)
        self.assertEqual(len(self.shown()), asked, "asked only once")

    def test_two_for_another_processor(self):
        path = self.program(imports=("msvcrt.dll", "cards.dll"))
        self.start(self.program("B.EXE"))
        self.write(self.prefix + "/drive_c/windows/sysalpha/cards.dll", b"")
        for name in ("MSVCRT.DLL", "CARDS.DLL"):
            self.program(name, machine=b.I386, dll=True)
        self.assertEqual(self.start(path).returncode, 120)
        text = self.shown()[-1][4]
        self.assertIn("msvcrt.dll, cards.dll beside GAME.EXE are for", text)

    def test_core_library_beside_the_program(self):
        """An old disc has its own user32 beside the programs."""
        self.program("USER32.DLL", dll=True, imports=("nowhere.dll",))
        path = self.program(imports=("user32.dll",))
        self.assertEqual(self.start(path).returncode, 0)

    def test_own_library(self):
        path = self.program(imports=("msvcrt.dll",))
        own = self.write(self.home + "/disc/MSVCRT.DLL", b.pe(dll=True))
        self.assertEqual(self.start("--own-library", own, path).returncode, 0)
        os.unlink(own)
        self.start(path)            # it was copied and is remembered
        env = self.calls(".exe")[-1]["env"]
        self.assertIn("msvcrt=n,b", env["WINEDLLOVERRIDES"])
        name = env["AXP98_OWN_DLLS"]
        self.assertRegex(name, r"^C:\\windows\\axp98\\own-[0-9a-f]{16}$")
        folder = self.prefix + "/drive_c/" + name[3:].replace("\\", "/")
        self.assertEqual(os.listdir(folder), ["msvcrt.dll"])
        self.assertEqual(os.listdir(self.games), ["GAME.EXE"])
        # another program is not touched by this
        self.start(self.program("B.EXE", imports=("user32.dll",)))
        self.assertNotIn("AXP98_OWN_DLLS", self.calls(".exe")[-1]["env"])

    def test_own_library_that_cannot_be(self):
        path = self.program()
        for name, data, part in (
                ("USER32.DLL", b.pe(dll=True), "cannot be replaced"),
                ("X.DLL", b.pe(b.I386, dll=True), "Intel"),
                ("Y.DLL", b.pe(), "not a library"),
                ("USER32", b.pe(dll=True), "cannot be replaced"),
                ("x;user32=n.dll", b.pe(dll=True), "its name"),
                ("x user32.dll", b.pe(dll=True), "its name")):
            own = self.write(self.home + "/disc/" + name, data)
            self.assertEqual(self.start("--own-library", own,
                                        path).returncode, 120)
            self.assertIn(part, self.shown()[-1][-1])
        self.assertEqual(self.calls(), [])

    def settings_of(self, path, text):
        return self.write(self.home + "/config/axp98/programs/%s.ini" %
                          peinfo.sha256(path), text)

    def test_core_library_in_the_settings(self):
        path = self.program()
        folder = self.home + "/data/axp98/alpha/own/" + peinfo.sha256(path)
        self.write(folder + "/kernel32.dll", b.pe(dll=True))
        for name in ("kernel32.dll", "KERNEL32", "*kernel32", "x;user32=n.dll",
                     "x user32.dll", "C:\\x\\kernel32.dll"):
            file = self.settings_of(path, "[run]\nlibraries = msvcrt.dll\n"
                                    "  %s\n" % name)
            self.assertEqual(self.start(path).returncode, 120, name)
            text = self.said(self.shown()[-1])
            self.assertIn("cannot be replaced", text)
            self.assertIn(file, text)
        self.assertEqual(self.calls(), [])

    def test_overrides_hold_only_names(self):
        """The last guard, wherever the names come from."""
        strange = ["kernel32.dll", "User32", "x;gdi32=n.dll", "a ntdll.dll",
                   "a\tntdll.dll", "*ole32", "c:\\ole32.dll", "a,b.dll", ""]
        self.assertEqual(libs.overrides(strange, strange), libs.overrides())
        self.assertTrue(libs.overrides(["MSVCRT.DLL"], ["cards.dll"]).endswith(
            ";msvcrt=n,b;cards=b"))

    def test_only_own_libraries_of_the_list(self):
        """To go back, a name is removed from the list, not the file."""
        path = self.program(imports=("msvcrt.dll", "mfc42.dll"))
        for name in ("MSVCRT.DLL", "MFC42.DLL"):
            own = self.write(self.home + "/disc/" + name, b.pe(dll=True))
            self.start("--own-library", own, path)
        env = self.calls(".exe")[-1]["env"]
        folder = self.prefix + "/drive_c/" + \
            env["AXP98_OWN_DLLS"][3:].replace("\\", "/")
        self.assertEqual(sorted(os.listdir(folder)),
                         ["mfc42.dll", "msvcrt.dll"])
        self.settings_of(path, "[run]\nlibraries = MFC42\n")
        self.assertEqual(self.start(path).returncode, 0)
        self.assertEqual(os.listdir(folder), ["mfc42.dll"])
        env = self.calls(".exe")[-1]["env"]
        self.assertTrue(env["WINEDLLOVERRIDES"].endswith("=b;mfc42=n,b"))
        # A link to the real folder must not cost the user a library.
        shutil.rmtree(folder)
        real = self.home + "/data/axp98/alpha/own/" + peinfo.sha256(path)
        os.symlink(real, folder)
        self.assertEqual(self.start(path).returncode, 0)
        self.assertEqual(os.listdir(folder), ["mfc42.dll"])
        self.assertEqual(sorted(os.listdir(real)), ["mfc42.dll", "msvcrt.dll"])
        self.settings_of(path, "[run]\nlibraries = msvcrt.dll\n")
        self.assertEqual(self.start(path).returncode, 120)
        self.assertIn("missing: mfc42.dll", self.said(self.shown()[-1]))

    def test_pipe_beside_the_program(self):
        path = self.program(imports=("mfc42.dll",))
        os.mkfifo(self.games + "/MFC42.DLL")
        self.assertEqual(self.start(path).returncode, 120)
        self.assertIn("missing: mfc42.dll", self.said(self.shown()[-1]))


class Options(Scratch):
    def test_settings_files(self):
        path = self.program()
        digest = peinfo.sha256(path)
        self.write(self.home + "/config/axp98/alpha.ini",
                   "[run]\ncores = 4\njit = off\n")
        self.write(self.home + "/config/axp98/programs/%s.ini" % digest,
                   "[run]\ncores = 2\n")
        self.start(path)
        env = self.helper()["env"]
        self.assertEqual((env["AXP98_CPUS"], env["AXP_JIT"]), ("2", "off"))
        self.start("--cores", "all", path)
        self.assertNotIn("AXP98_CPUS", self.calls(".exe")[-1]["env"])

    def test_remember(self):
        path = self.program()
        self.start("--cores", "2", "--share", self.home + "/Documents",
                   "--windows", "nt40", "--remember", path)
        moved = self.home + "/games/NEW.EXE"
        os.rename(path, moved)
        self.start(moved)
        self.assertEqual(self.calls(".exe")[-1]["env"]["AXP98_CPUS"], "2")
        self.assertEqual([one["drives"] for one in self.calls()
                          if "drives" in one][-1], ["c:", "e:", "f:"])
        registry = [one["registry"] for one in self.calls()
                    if "registry" in one]
        self.assertIn('AppDefaults\\GAME.EXE]\n"Version"="nt40"',
                      registry[1])
        self.assertIn('AppDefaults\\NEW.EXE]', registry[2])

    def test_version_can_be_taken_back(self):
        path = self.program()
        self.start("--windows", "nt40", path)
        self.start(path)
        self.start(path)
        registry = [one["registry"] for one in self.calls()
                    if "registry" in one]
        self.assertEqual(len(registry), 3)
        self.assertIn('"Version"=-', registry[2])

    def test_lists_are_added(self):
        path = self.program()
        for name in ("one", "two", "three"):
            os.makedirs(self.home + "/more/" + name)
        self.write(self.home + "/config/axp98/alpha.ini",
                   "[run]\nshare = %s/more/one\n" % self.home)
        self.write(self.home + "/config/axp98/programs/%s.ini" %
                   peinfo.sha256(path),
                   "[run]\nshare = %s/more/two\n" % self.home)
        self.start("--share", self.home + "/more/three", path)
        self.assertEqual(self.calls()[-1]["drives"],
                         ["c:", "d:", "e:", "f:", "g:"])

    def test_wrong_values(self):
        path = self.program()
        digest = peinfo.sha256(path)
        file = self.home + "/config/axp98/programs/%s.ini" % digest
        for text, part in (("[run]\ncores = many\n", "cores = many"),
                           ("[run]\njit = 3\n", "verify"),
                           ("no section", "settings file")):
            self.write(file, text)
            self.assertEqual(self.start(path).returncode, 120)
            self.assertIn(part, self.shown()[-1][-1])
        self.assertEqual(self.calls(), [])
        os.unlink(file)
        self.assertEqual(self.start("--share", "/not/there",
                                    path).returncode, 120)

    def test_settings_file_that_cannot_be_read(self):
        path = self.program()
        file = self.write(self.home + "/config/axp98/alpha.ini", "[run]\n", 0)
        if os.access(file, os.R_OK):
            self.skipTest("root can read everything")
        done = self.start(path)
        self.assertEqual(done.returncode, 120)
        self.assertNotIn("Traceback", done.stderr)
        self.assertIn(file + " cannot be read. Permission denied",
                      self.said(self.shown()[-1]))
        self.assertEqual(self.calls(), [])

    def test_folder_name_that_is_not_utf_8(self):
        """Old discs have names in Shift-JIS."""
        folder = os.fsdecode(os.fsencode(self.home) + b"/\x83Q\x81[\xff")
        os.makedirs(folder)
        path = self.program()
        self.assertEqual(self.start("--share", folder, "--remember",
                                    path).returncode, 0)
        self.start(path)
        self.assertEqual([one["drives"] for one in self.calls()
                          if "drives" in one][-1], ["c:", "d:", "e:"])
        shutil.copy(path, folder + "/GAME.EXE")
        self.env["LANG"] = "en_US.UTF-8"
        for option in ("--info", "--dry-run"):
            done = self.start(option, folder + "/GAME.EXE")
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("a Windows NT program for Alpha", done.stdout)

    def test_folder_that_a_settings_file_cannot_hold(self):
        path = self.program()
        for name in ("two\nlines", "blank "):
            folder = self.home + "/" + name
            os.makedirs(folder)
            done = self.start("--share", folder, "--remember", path)
            self.assertEqual(done.returncode, 120)
            self.assertIn("cannot be remembered", self.said(self.shown()[-1]))
            self.assertEqual(self.start("--share", folder,
                                        path).returncode, 0)
        self.assertEqual(self.start(path).returncode, 0)

    def test_dry_run_changes_nothing(self):
        path = self.program()
        before = sorted(glob.glob(self.home + "/**", recursive=True))
        done = self.start("--dry-run", "--cores", "2", "--remember", path)
        self.assertEqual(done.returncode, 0, done)
        self.assertIn(self.games, done.stdout)
        self.assertEqual(before, sorted(glob.glob(self.home + "/**",
                                                  recursive=True)))

    def test_info(self):
        done = self.start("--info", self.program(imports=("user32.dll",)))
        self.assertIn("user32.dll", done.stdout)
        self.assertEqual(done.returncode, 0)
        done = self.start("--info")
        self.assertIn("wine-0.0-stand-in", done.stdout)
        self.assertIn("not made yet", done.stdout)

    def test_split(self):
        self.assertEqual(cli.split(["--info", "a", "--info"]),
                         (["--info"], "a", ["--info"]))
        self.assertEqual(cli.split(["--", "-a.exe", "b"]),
                         ([], "-a.exe", ["b"]))
        self.assertEqual(cli.split(["--cores", "2", "--", "-a.exe", "--"]),
                         (["--cores", "2"], "-a.exe", ["--"]))
        self.assertEqual(cli.split(["--info", "--"]), (["--info"], None, []))
        self.assertEqual(cli.split(["--save-report", "a"]),
                         (["--save-report", "a"], None, []))

    def test_options_with_a_value(self):
        """The list in split() must not differ from the parser."""
        help_text = cli.parser().format_help()
        found = set(re.findall(r"^  (--[a-z-]+) [A-Z{]", help_text, re.M))
        self.assertEqual(found, cli.WITH_VALUE)

    def test_program_whose_name_begins_with_a_line(self):
        self.program("-x.exe")
        for words in (["--"], ["--cores", "2", "--"]):
            done = self.start(*words, "-x.exe", "--info", cwd=self.games)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(self.calls(".exe")[-1]["words"][-2:],
                             ["D:\\-x.exe", "--info"])

    def test_wrong_option_is_named(self):
        for words in (["--core", "1"], ["--nonsense"]):
            done = self.start(*words, self.program())
            self.assertEqual(done.returncode, 2)
            self.assertIn("unrecognized arguments: " + words[0], done.stderr)
        self.assertEqual(self.calls(), [])


class PassingOn(Scratch):
    """Files that are not for us, section 9.3 of the design."""

    def setUp(self):
        super().setUp()
        self.write(self.bin + "/otherwine", DIALOG.replace(
            "sys.argv[1:]", "sys.argv[1:] + [os.environ.get(name, '-') for "
            "name in ('WINEPREFIX', 'AXP98_PASSED_ON')]"), 0o755)
        self.answer(0)
        self.entry("other.desktop", "otherwine start /unix %f")
        self.entry("axp98.desktop", "axp98 %f")
        self.write(self.base + "/share/mime/globs2",
                   "50:application/x-msdownload:*.exe\n"
                   "60:application/x-axp98-alpha-program:*.exe\n")
        self.env["WINEPREFIX"] = "/the/users/own"

    def entry(self, name, line, more=""):
        self.write(self.base + "/share/applications/" + name,
                   "[Desktop Entry]\nType=Application\nName=%s\nExec=%s\n%s"
                   % (name, line, more))

    def default(self, *names):
        self.write(self.home + "/config/mimeapps.list",
                   "[Default Applications]\napplication/x-msdownload=%s\n"
                   % ";".join(names))

    def test_goes_to_the_old_default(self):
        self.default("other.desktop")
        path = self.program(machine=b.I386)
        self.assertEqual(self.start(path).returncode, 0)
        ((name, *words, prefix, mark),) = self.shown()
        self.assertEqual((name, words), ("otherwine",
                                         ["start", "/unix", path]))
        self.assertEqual(prefix, "/the/users/own")
        self.assertEqual(len(mark), 32)
        self.assertEqual(self.calls(), [])

    def test_a_terminal_is_told(self):
        self.default("other.desktop")
        code, text = self.in_terminal(self.program(machine=b.I386))
        self.assertEqual(code, 0)
        self.assertIn(b"It is opened with", text)
        self.assertEqual(self.shown()[0][0], "otherwine")

    def test_never_to_ourselves(self):
        self.default("axp98.desktop", "other.desktop")
        self.start(self.program(machine=b.AMD64))
        self.assertEqual(self.shown()[0][0], "otherwine")

    def test_ourselves_under_another_name(self):
        """The desktop starts us through a script that we don't know."""
        self.write(self.bin + "/wrapper",
                   "#!/usr/bin/env python3\nimport os, sys\n"
                   "open(os.environ['TEST_FOLDER'] + '/rounds', 'a')"
                   ".write('x')\nos.execvp('axp98', ['axp98', sys.argv[1]])\n",
                   0o755)
        self.entry("wrapper.desktop", "wrapper %f")
        self.default("wrapper.desktop")
        done = self.start(self.program(machine=b.I386))
        self.assertEqual(done.returncode, 120)
        with open(self.base + "/rounds", encoding="ascii") as file:
            self.assertEqual(file.read(), "x", "exactly one round")
        self.assertIn("again and again", self.shown()[-1][-1])

    def test_no_other_program(self):
        shutil.rmtree(self.base + "/share/applications")
        done = self.start(self.program(machine=b.I386))
        self.assertEqual(done.returncode, 120)
        self.assertIn("Intel", self.shown()[-1][-1])

    def test_only_an_association(self):
        self.write(self.base + "/share/applications/mimeinfo.cache",
                   "[MIME Cache]\napplication/x-msdownload="
                   "axp98.desktop;gone.desktop;other.desktop;\n")
        self.start(self.program(machine=b.I386))
        self.assertEqual(self.shown()[0][0], "otherwine")

    def test_strange_exec_lines(self):
        path = self.games + "/a b'c.exe"
        self.write(path, b.dos())
        for line, words in (
                ('env X="a b" otherwine %F', [path]),
                ("otherwine --file=%f", ["--file=" + path]),
                ("otherwine", [path]),
                ("otherwine %c %%", ["other.desktop", "%", path])):
            self.entry("other.desktop", line)
            self.default("other.desktop")
            self.start(path)
            self.assertEqual(self.shown()[-1][1:-2], words)

    def test_an_alpha_program_started_from_there(self):
        self.env["AXP98_PASSED_ON"] = "0" * 32
        self.assertEqual(self.start(self.program()).returncode, 0)
        self.assertNotIn("AXP98_PASSED_ON", self.helper()["env"])

    def test_dry_run(self):
        self.default("other.desktop")
        done = self.start("--dry-run", self.program(machine=b.I386))
        self.assertIn("otherwine", done.stdout)
        self.assertEqual(self.shown(), [])


if __name__ == "__main__":
    unittest.main()
