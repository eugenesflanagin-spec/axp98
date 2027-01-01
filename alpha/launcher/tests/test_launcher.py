# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Tests of the launcher with a stand-in for Wine and for the dialog programs.

Run: python3 -m unittest discover alpha/launcher/tests
Every test has its own home folder. Nothing of the user is read or changed.
"""

import base64
import contextlib
import fcntl
import glob
import importlib.util
import html
import io
import json
import os
import pty
import re
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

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

    def test_a_file_that_is_cut_off_while_it_is_read(self):
        """Another program writes it anew. That must not end axp98."""
        script = (
            "import contextlib, resource, sys\n"
            "with contextlib.suppress(ValueError):\n"     # it is 0 already
            "    resource.setrlimit(resource.RLIMIT_CORE, (1, 1))\n"
            "sys.path[:0] = sys.argv[1:3]\n"
            "import builders as b\n"
            "from axp98 import peinfo\n"
            "path, real, kinds = sys.argv[3], peinfo._get, []\n"
            "for calls in range(12):\n"
            "    for size in 0, 4096:\n"
            "        with open(path, 'wb') as file:\n"
            "            file.write(b.pe(imports=('USER32.dll', 'x.ocx'))\n"
            "                       + bytes(9000))\n"
            "        left = [calls]\n"
            "        def get(*words):\n"
            "            if not left[0]:\n"
            "                open(path, 'r+b').truncate(size)\n"
            "            left[0] -= 1\n"
            "            return real(*words)\n"
            "        peinfo._get = get\n"
            "        kinds.append(peinfo.read(path).kind)\n"
            "print(*kinds)\n")
        with tempfile.TemporaryDirectory() as folder:
            done = subprocess.run(
                [sys.executable, "-B", "-c", script, HERE, SOURCE + "/src",
                 folder + "/A.EXE"], stdout=subprocess.PIPE, text=True,
                check=False)
        self.assertEqual(done.returncode, 0)
        kinds = done.stdout.split()
        self.assertEqual(len(kinds), 24)
        self.assertEqual(kinds[0], peinfo.DAMAGED)
        self.assertLessEqual(set(kinds), {peinfo.DAMAGED, peinfo.PROGRAM,
                                          peinfo.OTHER})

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
        for code in (cli.USAGE, result.REFUSED, result.NOT_READY,
                     result.STOPPED, result.ENGINE):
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

    def test_documents_say_when_the_users_own_wine_is_used(self):
        """A file that is not for Alpha goes to the program of the desktop,
        and that can be the user's own Wine."""
        found = 0
        for name in ("alpha/docs/settings.md", "docs/GUIDE.md",
                     "CHANGELOG.md", "README.md"):
            with open(os.path.join(SOURCE, "../..", name),
                      encoding="utf-8") as file:
                text = file.read()
            for part in re.split(r"\n\s*\n|\n(?=\s*[-|])", text):
                if "~/.wine" in part and re.search("never|not use", part):
                    found += 1
                    self.assertIn("not for Alpha", part, name)
        self.assertGreaterEqual(found, 3)

    def test_guide_quotes_messages_that_exist(self):
        """The tables about axp98 and its build in chapter 10.1. What other
        programs say is left out. A row that names install.py must quote
        install.py."""
        known = {}
        for name in ("alpha/launcher/messages.json", "alpha/wine/apply.sh",
                     "alpha/wine/install.py", "alpha/tools/axpdlls",
                     "alpha/launcher/src/axp98/cli.py",
                     "menu/axp98menu/menu.py"):
            with open(os.path.join(SOURCE, "../..", name),
                      encoding="utf-8") as file:
                known[os.path.basename(name)] = re.sub(r"\s+", " ", re.sub(
                    r"""["']\s*\n\s*["']""", "", file.read()))
        everything = "".join(known.values())
        with open(os.path.join(SOURCE, "../../docs/GUIDE.md"),
                  encoding="utf-8") as file:
            table = file.read().split("\n**Alpha: messages of `axp98`.**")[
                1].split("\n**Alpha: messages of the test tools.**")[0]
        others = ("axp98: command not found", "configure: error:", "make")
        rows = 0
        for line in table.splitlines():
            row = line.split("|")[1] if line.startswith("| ") else ""
            row, _, source = row.partition(" from `")
            source = known[source.strip("` ")] if source else everything
            for quoted in re.findall(r"`([^`]+)`", row):
                if quoted in others:
                    continue
                rows += 1
                # all parts in this order in one message
                parts = re.split(r"\.\.\.|C0000005\)?|wine-12\S*|\b\d+\b",
                                 quoted)
                self.assertRegex(source, r'[^"]*?'.join(
                    re.escape(part.strip(" .:")) for part in parts), row)
        self.assertGreater(rows, 20)

    def test_credits_name_what_the_helper_names(self):
        with open(os.path.join(SOURCE, "axpcon/axpcon.c"),
                  encoding="utf-8") as file:
            helper = file.read()
        with open(os.path.join(SOURCE, "../../CREDITS.md"),
                  encoding="utf-8") as file:
            part = file.read().split("\n## The command axp98")[1]
        part = part.split("\n#")[0]
        for name in ("mountmgr.h", "wineconsole", "Eric Pouech"):
            self.assertIn(name, helper)
            self.assertIn(name, part)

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

    def test_a_desktop_that_takes_no_notification(self):
        """axp98 goes on after some seconds, waits only once, and prints what
        the desktop did not take."""
        self.addCleanup(ui._silent.clear)
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "/notify-send"

            def tool(script):
                with open(path, "w", encoding="ascii") as file:
                    file.write("#!/bin/sh\necho x >>%s/said\n%s\n" % (
                        folder, script))
                os.chmod(path, 0o755)

            tool("exec /usr/bin/sleep 20")
            start = time.monotonic()
            with mock.patch.dict(os.environ, {"PATH": folder,
                                              "DISPLAY": ":nothing"}), \
                    mock.patch.object(ui, "PATIENCE", 0.5), \
                    mock.patch.object(ui, "visible_terminal",
                                      return_value=False), \
                    contextlib.redirect_stderr(err):
                ui.note("one")
                ui.note("two")
                ui._silent.clear()
                tool("exit 1")
                ui.note("three")
                tool("exit 0")
                ui.note("four")
            self.assertLess(time.monotonic() - start, 10)
            with open(folder + "/said", encoding="ascii") as file:
                self.assertEqual(file.read(), "x\n" * 3)
        self.assertEqual(err.getvalue(),
                         "axp98: one\naxp98: two\naxp98: three\n")

    def test_strange_names_stay_on_one_line(self):
        self.assertEqual(ui.shown("a\nb\x1b[1m\u202ec").count("\n"), 0)
        self.assertLess(len(ui.shown("x" * 5000)), 320)
        self.assertEqual(ui.plain("x" * 5000), "x" * 5000)
        self.assertEqual(ui.plain("\u30b2\u30fc\u30e0 a"),
                         "\u30b2\u30fc\u30e0 a")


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
            timeout=options.pop("timeout", 60), **options)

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

    def test_name_that_windows_keeps_for_a_device(self):
        for name in ("CON.exe", "nul.txt.exe", "Com1.EXE", "aux .exe",
                     "conin$.exe"):
            self.refused(self.program(name), "keeps the name " + name)
            os.unlink(self.base + "/dialogs.jsonl")
        for name in ("CONSOLE.exe", "com10.exe", "x.con.exe"):
            self.assertEqual(self.start(self.program(name)).returncode, 0)

    def test_current_folder_that_windows_keeps_for_a_device(self):
        path = self.program()
        folder = self.games + "/con/in"
        os.makedirs(folder)
        shutil.copy(path, folder + "/../GAME.EXE")
        done = self.start(path, cwd=self.games + "/con")
        self.assertEqual(done.returncode, 120)
        self.assertIn("current folder " + self.games + "/con for a device",
                      self.said(self.shown()[-1]))
        self.assertEqual(self.calls(".exe"), [])
        # as the folder of a program, which has a letter of its own, it is
        # good, and so is a folder in it
        self.assertEqual(self.start(self.games + "/con/GAME.EXE",
                                    cwd=self.games + "/con").returncode, 0)
        self.assertEqual(self.start(path, cwd=folder).returncode, 0)

    def test_folder_that_is_too_long(self):
        """Only the folder where the program starts has this limit."""
        path = self.program()
        good = self.games + ("/" + "x" * 84) * 3    # D:\\ and 255 letters
        os.makedirs(good + "x")
        os.makedirs(good)
        self.assertEqual(self.start(path, cwd=good).returncode, 0)
        words = self.helper()["words"]
        self.assertEqual(len(words[words.index("/dir") + 1]), 257)
        done = self.start(path, cwd=good + "x")     # exactly the limit
        self.assertEqual(done.returncode, 0)
        folder = good + "xx"
        os.makedirs(folder)
        done = self.start(path, cwd=folder)
        self.assertEqual(done.returncode, 120)
        self.assertIn("current folder", self.said(self.shown()[-1]))
        self.assertIn("too long", self.said(self.shown()[-1]))
        self.assertEqual(len(self.calls(".exe")), 2)
        shutil.copy(path, folder)
        self.assertEqual(self.start(folder + "/GAME.EXE",
                                    cwd=folder).returncode, 0)
        # the same limit for a program deep on drive C:
        deep = self.prefix + "/drive_c" + ("/" + "x" * 100) * 3
        os.makedirs(deep)
        shutil.copy(path, deep)
        done = self.start(deep + "/GAME.EXE")
        self.assertEqual(done.returncode, 120)
        self.assertIn("too long", self.said(self.shown()[-1]))

    def test_too_many_arguments(self):
        path = self.program()
        self.assertEqual(self.start(path, "a" * 32000).returncode, 0)
        for words in (["a" * 33000], ["\U0001f600" * 17000],
                      ["a b"] * 7000):
            done = self.start(path, *words)
            self.assertEqual(done.returncode, 120)
            self.assertIn("behind GAME.EXE is too long",
                          self.said(self.shown()[-1]))
        self.assertEqual(len(self.calls(".exe")), 1)
        # exactly at the border, as it was measured with the real Wine
        rest = 32764 - len(subprocess.list2cmdline(self.helper()["words"]))
        self.assertEqual(self.start(path, "a" * (
            32000 + rest)).returncode, 0)
        self.assertEqual(self.start(path, "a" * (
            32001 + rest)).returncode, 120)

    def test_error_of_our_own(self):
        """A mistake in the launcher ends with 123 and no page of Python."""
        with open(self.launcher + "/src/axp98/peinfo.py", "a",
                  encoding="utf-8") as file:
            file.write("\n\ndef sha256(path):\n    raise KeyError(path)\n")
        path = self.program()
        done = self.start(path)
        self.assertEqual(done.returncode, 123)
        self.assertNotIn("Traceback", done.stderr)
        text = self.said(self.shown()[-1])
        self.assertRegex(text, r"\(KeyError, peinfo\.py, line \d+\)")
        self.assertNotIn(self.home, text)
        done = self.start("--debug", "+x", path)
        self.assertEqual(done.returncode, 123)
        self.assertIn("Traceback", done.stderr)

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


class OurFiles(Scratch):
    """Something else lies where axp98 keeps its own small files."""

    def test_links_do_not_lead_outside(self):
        path = self.program(imports=("own.dll", "kernel32.dll"))
        own = self.write(self.home + "/more/own.dll", b.pe(dll=True))
        data = self.home + "/data/axp98/alpha"
        windows = self.prefix + "/drive_c/windows"
        digest = peinfo.sha256(path)
        words = ("--own-library", own, "--share", self.home + "/Documents",
                 "--windows", "nt40", "--remember", path)
        self.assertEqual(self.start(*words).returncode, 0)
        places = [
            windows + "/axp98.reg", data + "/last-error.txt",
            self.home + "/config/axp98/programs/%s.ini.new" % digest,
            self.prefix + "/axp98.json.new",
            data + "/drives/letters.json.new",
            windows + "/axp98/axpcon.exe.new"]
        victims = []
        for place in places:
            victims.append(self.write(
                self.home + "/victim%d" % len(victims), b"my own text"))
            if os.path.lexists(place):
                os.unlink(place)
            os.symlink(victims[-1], place)
        for name in ("axpcon.exe", "axpwin.exe"):   # an update of axp98
            self.write(self.launcher + "/axpcon/" + name, b"newer")
        self.write(self.wine + "/share/wine/wine.inf", b"newer")
        self.play(code=0xC0000005)
        for version in ("win2000", "nt40"):
            self.assertEqual(self.start(
                "--windows", version, "--cores", "2", "--share",
                self.games + "/..", "--remember", path).returncode, 122)
        for victim, place in zip(victims, places):
            with open(victim, "rb") as file:
                self.assertEqual(file.read(), b"my own text", place)
        with open(data + "/last-error.txt", encoding="utf-8") as file:
            self.assertIn("C0000005", file.read())

    def test_linked_folder_of_the_helpers(self):
        path = self.program()
        self.start(path)
        folder = self.prefix + "/drive_c/windows/axp98"
        shutil.rmtree(folder)
        os.makedirs(self.home + "/mine")
        os.symlink(self.home + "/mine", folder)
        self.assertEqual(self.start(path).returncode, 0)
        self.assertEqual(os.listdir(self.home + "/mine"), [])
        self.assertTrue(os.path.isfile(folder + "/axpwin.exe"))

    def test_pipes_do_not_stop_us_for_ever(self):
        path = self.program()
        self.assertEqual(self.start(path).returncode, 0)
        data = self.home + "/data/axp98/alpha"
        for place, words, code in (
                (self.home + "/config/axp98/alpha.ini", [path], 120),
                (self.home + "/config/axp98/programs/%s.ini" %
                 peinfo.sha256(path), [path], 120),
                (self.prefix + "/axp98.json", [path], 0),
                (data + "/drives/letters.json", [path], 0),
                (data + "/last-error.txt", ["--save-report"], 120)):
            if os.path.lexists(place):
                os.unlink(place)
            os.makedirs(os.path.dirname(place), exist_ok=True)
            os.mkfifo(place)
            done = self.start(*words, timeout=20)
            self.assertEqual(done.returncode, code, (place, done))
            self.assertNotIn("Traceback", done.stderr)
            if os.path.exists(place) and words == [path] and code:
                self.assertIn(place + " cannot be read. It is not an "
                              "ordinary file.", self.said(self.shown()[-1]))
                os.unlink(place)

    def test_locks_are_ordinary_files(self):
        path = self.program()
        self.assertEqual(self.start(path).returncode, 0)
        data = self.home + "/data/axp98/alpha"
        for place in ("prefix.lock", "settings.lock", "drives/lock",
                      "drives/d"):
            place = data + "/" + place
            victim = self.home + "/victim"
            for make in (os.mkfifo, lambda name: os.symlink(victim, name)):
                if os.path.lexists(place):
                    os.unlink(place)
                make(place)
                done = self.start("--remember", path, timeout=20)
                self.assertEqual(done.returncode, 121, (place, done))
                self.assertNotIn("Traceback", done.stderr)
                self.assertIn(place, self.said(self.shown()[-1]))
                self.assertFalse(os.path.exists(victim))
            os.unlink(place)
        self.assertEqual(self.start(path).returncode, 0)

    def test_damaged_notes(self):
        """What axp98 has written down is made again, not trusted."""
        path = self.program()
        self.start("--windows", "nt40", path)
        marker = self.prefix + "/axp98.json"
        with open(marker, encoding="utf-8") as file:
            good = json.load(file)
        letters = self.home + "/data/axp98/alpha/drives/letters.json"
        for text in ([json.dumps(dict(good, versions=value))
                      for value in ([], "x", 5, None)] +
                     ["", "[]", "{", "[" * 200000, "\xff"]):
            for place in (marker, letters):
                self.write(place, text.encode("latin-1"))
                before = len(self.calls("regedit"))
                done = self.start("--windows", "nt40", path)
                self.assertEqual(done.returncode, 0, (place, text[:80], done))
                if place == marker:
                    self.assertGreater(len(self.calls("regedit")), before)

    def test_remember_at_the_same_moment(self):
        """No start may disturb another one, and no setting gets lost."""
        path = self.program()
        self.start(path)
        words = (["--cores", "3"], ["--display", "x11"], ["--jit", "off"],
                 ["--windows", "nt40"])
        file = self.home + "/config/axp98/programs/%s.ini" % \
            peinfo.sha256(path)
        for _ in range(8):
            if os.path.exists(file):
                os.unlink(file)
            running = [subprocess.Popen(
                [self.bin + "/axp98", *more, "--remember", path],
                env=self.env, cwd=self.home, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                for more in words]
            for one in running:
                text = one.communicate(timeout=60)[0]
                self.assertEqual(one.returncode, 0, text)
            with open(file, encoding="utf-8") as handle:
                text = handle.read()
            for key, value in (more for more in words):
                self.assertIn("%s = %s" % (key[2:], value), text)
        self.assertEqual(os.listdir(os.path.dirname(file)),
                         [os.path.basename(file)])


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
            ours.pop("AXP98_APP_ID", None)      # only the program itself
            self.assertEqual(set(ours), {"WINEPREFIX", "WINEDEBUG",
                                         "WINEDLLOVERRIDES"})
            self.assertNotIn("nonsense", str(ours))
        env = self.helper()["env"]
        self.assertEqual(env["WINEPREFIX"], self.prefix)
        self.assertEqual(env["HOME"], self.home)
        self.assertRegex(env["AXP98_APP_ID"], "^axp98-alpha-[a-z0-9-]+$")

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
        # The names of the user and of the computer can be everyday words. So
        # every line must be exactly what it may be, and no line is more.
        words = [
            r"axp98 error report, \d{4}-\d\d-\d\d",
            r"axp98:      \d+\.\d+\.\d+", r"Wine:       wine-0\.0-stand-in",
            r"Linux:      [\d.]+", r"processors: \d+", "",
            r"program:    SHA-256 [0-9a-f]{64}", r"size:       \d+ bytes",
            r"kind:       a Windows NT program for Alpha",
            r"linker:     \d+\.\d+", r"libraries:  (kernel32\.dll)?", "",
            r"exit code:  C0000005", r"address:    010012A4",
            r"whose:      program or Windows library", "",
            r"cores:      all", r"jit:        default", r"windows:    win2000",
            r"own files:  none"]
        lines = text.splitlines()
        self.assertEqual(len(lines), len(words), text)
        for line, word in zip(lines, words):
            self.assertRegex(line, "^(?:%s)$" % word)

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

    def test_report_with_strange_library_names(self):
        self.play(code=0xC0000005)
        name = "a\x1b[31m\nwhose: you.dll"
        self.program(name, dll=True)
        self.start(self.program(imports=(name,)))
        with open(self.home + "/data/axp98/alpha/last-error.txt",
                  encoding="utf-8") as file:
            text = file.read()
        self.assertNotIn("\x1b", text)
        self.assertEqual(len(re.findall("^whose:", text, re.M)), 1)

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

    def test_library_from_a_disc_in_the_system_folder(self):
        self.start(self.program())
        mfc = b.pe(dll=True, imports=("more.dll",))
        for folder in ("alphadlls", "sysalpha"):
            self.write(self.prefix + "/drive_c/windows/%s/mfc42.dll" % folder,
                       mfc)
        path = self.program("B.EXE", imports=("mfc42.dll",))
        self.assertEqual(self.start(path).returncode, 120)
        self.assertIn("more.dll", self.shown()[-1][4])

    def test_library_of_wine_with_an_old_copy_in_alphadlls(self):
        self.start(self.program())
        windows = self.prefix + "/drive_c/windows/"
        for name, mark in (("other.dll", b"Wine builtin DLL"),
                           ("mfc42.dll", b"Wine placeholder DLL")):
            self.write(windows + "alphadlls/" + name,
                       b.pe(dll=True, imports=("more.dll",)))
            self.write(windows + "sysalpha/" + name, b.pe(dll=True, mark=mark))
        path = self.program("B.EXE", imports=("other.dll", "mfc42.dll"))
        self.assertEqual(self.start(path).returncode, 0)

    def test_the_file_in_the_system_folder_counts(self):
        self.start(self.program())
        windows = self.prefix + "/drive_c/windows/"
        self.write(windows + "alphadlls/mfc42.dll",
                   b.pe(dll=True, imports=("older.dll",)))
        self.write(windows + "sysalpha/mfc42.dll",
                   b.pe(dll=True, imports=("newer.dll",)))
        path = self.program("B.EXE", imports=("mfc42.dll",))
        self.assertEqual(self.start(path).returncode, 120)
        self.assertIn("newer.dll", self.shown()[-1][4])
        self.assertNotIn("older.dll", self.shown()[-1][4])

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

    def test_number_with_thousands_of_digits(self):
        """Python itself refuses to read such a number."""
        path = self.program()
        self.write(self.home + "/config/axp98/alpha.ini",
                   "[run]\ncores = %s\n" % ("9" * 5000))
        for words in ([], ["--cores", "9" * 5000], ["--dry-run"]):
            done = self.start(*words, path)
            self.assertEqual(done.returncode, 120, done)
            self.assertNotIn("Traceback", done.stderr)
            self.assertIn("cores = 999", self.said(self.shown()[-1]))
        self.assertEqual(self.calls(), [])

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

    def test_answers_stay_plain_text(self):
        """Names out of a file must not steer the terminal or add lines."""
        bad = "a\x1b[31mRED\x1b]0;TITLE\x07\r\nSHA-256:   00 (forged).dll"
        folder = self.home + "/games/two\x1b[1m\nlines"
        path = self.write(folder + "/X\x1b[2J.EXE", b.pe(
            imports=(bad, "kernel32.dll")))
        plain = self.program(imports=("x.dll", "kernel32.dll"))
        self.env["XDG_CONFIG_HOME"] = self.home + "/config\x1b[1m"
        nice = self.write(folder + "/X.EXE", b.pe(imports=("x.dll",)))
        self.write(folder + "/x.dll", b.pe(dll=True))
        self.program("x.dll", dll=True)
        for words, path in ((["--info"], path), (["--dry-run"], nice)):
            done = self.start(*words, path)
            self.assertEqual(done.returncode, 0, done)
            self.assertNotRegex(done.stdout, r"[^\S\n ]|[\x00-\x09\x0b-\x1f]"
                                r"|[\x7f-\x9f]")
            self.assertEqual(
                done.stdout.count("\n"),
                self.start(*words, plain).stdout.count("\n"), done.stdout)
        done = self.start("--info")
        self.assertIn("config", done.stdout)
        self.assertNotIn("\x1b", done.stdout)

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

    def test_codes_in_the_name_of_a_file(self):
        """What is put in for a code is not read as a code again."""
        self.default("other.desktop")
        path = self.write(self.games + "/%U 100%% %k %c.exe", b.dos())
        entry = self.base + "/share/applications/other.desktop"
        for line, words in (
                ("otherwine --file=%f", ["--file=" + path]),
                ("otherwine --file=%U%%", ["--file=" + path + "%"]),
                ("otherwine --from=%k --name=%c %u",
                 ["--from=" + entry, "--name=other.desktop", path]),
                ("otherwine --old=%d --new=%% %f",
                 ["--old=", "--new=%", path]),
                ("otherwine %i %m a\\\\sb %f", ["a\\sb", path])):
            self.entry("other.desktop", line.replace("\\\\s", "\\\\\\\\s"))
            self.start(path)
            self.assertEqual(self.shown()[-1][1:-2], words, line)

    def test_name_inside_a_text_for_a_shell(self):
        """`sh -c "program %f"` would carry out what the name says."""
        os.symlink(shutil.which("sh"), self.bin + "/sh")
        os.symlink(shutil.which("touch"), self.bin + "/touch")
        self.default("other.desktop")
        names = ("$(touch BAD).exe", "x;touch BAD;.exe", "`touch BAD`.exe",
                 "a b.exe", "a'b.exe", "x&touch BAD&.exe",
                 "a\ntouch BAD\n.exe")
        for line in ('sh -c "otherwine %f"', "sh -c 'otherwine \"%f\"'",
                     'env A=1 sh -ec "otherwine %u"', "sh -c %f",
                     'env -S "sh -c otherwine\\\\ %f"'):
            self.entry("other.desktop", line)
            for name in names:
                path = self.write(self.games + "/" + name, b.dos())
                for more in ([], ["--dry-run"]):
                    done = self.start(*more, path, cwd=self.home)
                    self.assertEqual(done.returncode, 120, (line, name, done))
                    self.assertIn("through a shell",
                                  self.said(self.shown()[-1]))
        self.assertFalse(os.path.exists(self.home + "/BAD"))
        self.assertNotIn("otherwine", [one[0] for one in self.shown()])
        # A name without such signs is no danger, and a name that arrives as
        # one argument is none either.
        path = self.write(self.games + "/GAME-1.0.exe", b.dos())
        self.entry("other.desktop", 'sh -c "otherwine %f"')
        self.assertEqual(self.start(path).returncode, 0)
        self.assertEqual(self.shown()[-1][:2], ["otherwine", path])
        path = self.games + "/" + names[0]
        self.entry("other.desktop", "sh -c 'otherwine \"$1\"' x %f")
        self.assertEqual(self.start(path).returncode, 0)
        self.assertEqual(self.shown()[-1][:2], ["otherwine", path])
        self.assertFalse(os.path.exists(self.home + "/BAD"))

    def test_the_next_program_is_taken_instead(self):
        os.symlink(shutil.which("sh"), self.bin + "/sh")
        self.entry("shell.desktop", 'sh -c "otherwine %f"')
        self.default("shell.desktop", "other.desktop")
        path = self.write(self.games + "/a b.exe", b.dos())
        self.assertEqual(self.start(path).returncode, 0)
        self.assertEqual(self.shown()[-1][1:-2], ["start", "/unix", path])

    def test_pipes_among_the_lists_of_the_desktop(self):
        self.default("other.desktop")
        for place in ("config/mimeapps.list", "data/mime/globs2",
                      "data/applications/mimeapps.list"):
            place = self.home + "/" + place
            if os.path.exists(place):
                os.unlink(place)
            os.makedirs(os.path.dirname(place), exist_ok=True)
            os.mkfifo(place)
        done = self.start(self.program(machine=b.I386), timeout=20)
        self.assertEqual(done.returncode, 120)

    def test_dry_run_stays_plain_text(self):
        self.default("other.desktop")
        path = self.write(self.games + "/a\x1b[31m\nb.exe", b.dos())
        done = self.start("--dry-run", path)
        self.assertEqual(done.returncode, 0)
        self.assertNotIn("\x1b", done.stdout)
        self.assertEqual(done.stdout.count("\n"), 1)

    def test_an_alpha_program_started_from_there(self):
        self.env["AXP98_PASSED_ON"] = "0" * 32
        self.assertEqual(self.start(self.program()).returncode, 0)
        self.assertNotIn("AXP98_PASSED_ON", self.helper()["env"])

    def test_dry_run(self):
        self.default("other.desktop")
        done = self.start("--dry-run", self.program(machine=b.I386))
        self.assertIn("otherwine", done.stdout)
        self.assertEqual(self.shown(), [])


MENU = os.path.normpath(os.path.join(SOURCE, "../../menu"))
_spec = importlib.util.spec_from_file_location(
    "menu_builders", MENU + "/tests/builders.py")
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


class MenuEntries(Scratch):
    """The connection with menu/. The rules are tested in menu/tests."""
    PROGRAMS = "users/somebody/AppData/Roaming/Microsoft/Windows/" \
        "Start Menu/Programs"

    def setUp(self):
        super().setUp()
        shutil.copytree(MENU, self.base + "/lib/axp98/menu",
                        ignore=shutil.ignore_patterns("__pycache__", "tests"))
        os.mkdir(self.base + "/passing")
        self.env["TMPDIR"] = self.base + "/passing"
        # Programs in /tmp get no entry, and all of this can lie there.
        path = self.base + "/lib/axp98/menu/axp98menu/menu.py"
        with open(path, encoding="utf-8") as file:
            old = file.read()
        new = re.sub(r"^PASSING = .*$", "PASSING = ()", old, flags=re.M)
        self.assertNotEqual(new, old)
        self.write(path, new)
        self.dialogs("kdialog", "notify-send")
        self.answer(0)
        self.setup = self.program("SETUP.EXE")

    def installs(self, arguments='/a "b c" \\"d', **values):
        exe = b.pe(**values)
        files = {
            "Quest/QUEST.EXE": exe, "Quest/BYE.EXE": exe,
            self.PROGRAMS + "/Quest/Quest.lnk": m.lnk(
                "C:\\Quest\\QUEST.EXE", arguments, "C:\\QUEST"),
            self.PROGRAMS + "/Quest/Uninstall Quest.lnk": m.lnk(
                "C:\\Quest\\BYE.EXE", "now")}
        return {name: base64.b64encode(data).decode()
                for name, data in files.items()}

    def there(self):
        found = {}
        for path in glob.glob(self.home + "/data/applications/*.desktop"):
            with open(path, encoding="utf-8") as file:
                text = file.read()
            found[re.search("^Name=(.*)$", text, re.M).group(1)] = text
        return found

    def ident(self, name="Quest"):
        return re.search("^X-axp98-Id=(.*)$", self.there()[name],
                         re.M).group(1)

    def notes(self):
        return [one[-1] for one in self.shown() if one[0] == "notify-send"]

    def install(self, **values):
        self.play(creates=self.installs(**values))
        self.assertEqual(self.start(self.setup).returncode, 0)
        self.play()
        return self.ident()

    def last(self, key):
        return [one for one in self.calls() if key in one][-1]

    def test_install_start_and_uninstall(self):
        ident = self.install()
        self.assertEqual(self.notes(), [
            '"Quest" is in your menu now, under Utilities.'])
        line = re.search("^Exec=(.*)$", self.there()["Quest"], re.M).group(1)
        self.assertEqual(line, "%s/bin/axp98 --entry %s" % (
            self.launcher, ident))
        done = subprocess.run(line.split(), env=self.env, cwd="/",
                              stdin=subprocess.DEVNULL, check=False)
        self.assertEqual(done.returncode, 0)
        call = self.calls(".exe")[-1]
        self.assertEqual(call["env"]["AXP98_APP_ID"], ident)
        self.assertEqual(call["words"][call["words"].index("/dir") + 1],
                         "C:\\Quest")
        self.assertEqual(self.last("line")["line"],
                         '"C:\\Quest\\QUEST.EXE" /a "b c" \\"d')
        # by a double-click the window has the same name
        self.start(self.prefix + "/drive_c/Quest/QUEST.EXE")
        self.assertEqual(self.calls(".exe")[-1]["env"]["AXP98_APP_ID"], ident)
        self.play(removes=["Quest", self.PROGRAMS + "/Quest"])
        self.assertEqual(self.start("--entry", ident,
                                    "--uninstall").returncode, 0)
        self.assertEqual(self.last("line")["line"],
                         '"C:\\Quest\\BYE.EXE" now')
        self.assertEqual(self.there(), {})
        self.assertEqual(self.notes()[1:], [
            '"Quest" is no longer in your menu.'])
        self.assertEqual(glob.glob(self.prefix +
                                   "/drive_c/windows/temp/*"), [])

    def test_a_second_program_makes_the_shortcuts(self):
        self.play(creates=self.installs(), late=True, lingers=3)
        self.start(self.setup)
        self.assertEqual(self.there(), {})
        for _ in range(100):
            if self.notes():
                break
            time.sleep(0.1)
        self.assertEqual(list(self.there()), ["Quest"])

    def test_programs_for_intel_processors_on_drive_c(self):
        ident = self.install(machine=b.I386)
        self.assertEqual(self.start("--entry", ident).returncode, 0)
        self.assertIn("axpwin.exe", self.calls(".exe")[-1]["words"][0])
        self.assertIn("Comment=Windows program, started by axp98",
                      self.there()["Quest"])

    def test_without_an_uninstaller_the_list_opens(self):
        ident = self.install()
        shutil.rmtree(self.prefix + "/drive_c/" + self.PROGRAMS + "/Quest")
        self.write(self.prefix + "/drive_c/windows/system32/uninstaller.exe",
                   m.pe(b.AMD64, wine=True))
        count = len(self.calls(".exe"))
        self.assertEqual(self.start("--entry", ident,
                                    "--uninstall").returncode, 120)
        self.assertEqual(len(self.calls(".exe")), count)
        self.assertIn("Quest has no uninstaller", str(self.shown()[-1]))
        # BYE.EXE can be another program, so the folder is not named.
        self.assertIn("/drive_c/Quest/QUEST.EXE\n",
                      self.said(self.shown()[-1]))
        self.assertIn("do not delete the whole folder",
                      self.said(self.shown()[-1]))
        os.unlink(self.prefix + "/drive_c/Quest/BYE.EXE")
        self.start("--entry", ident, "--uninstall")
        self.assertIn("/drive_c/Quest\n", self.said(self.shown()[-1]))
        self.play(running=True)         # the list may not be on the disk yet
        self.start("--entry", ident, "--uninstall")
        self.assertEqual(len(self.calls(".exe")), count + 1)
        self.play(creates=self.installs())
        self.start(self.setup)
        self.play()
        shutil.rmtree(self.prefix + "/drive_c/" + self.PROGRAMS + "/Quest")
        self.write(self.prefix + "/system.reg", "[Software\\\\Microsoft\\\\"
                   "Windows\\\\CurrentVersion\\\\Uninstall\\\\Q] 1\n"
                   '"DisplayName"="Quest"\n')
        self.start("--entry", ident, "--uninstall")
        words = self.calls(".exe")[-1]["words"]
        self.assertEqual(words[-1], "C:\\windows\\system32\\uninstaller.exe")
        self.assertIn("Choose Quest in the list", str(self.notes()))
        # The last program of the list was removed a moment ago: Wine still
        # runs, and the file is older than that.
        self.play(creates=self.installs())
        self.start(self.setup)
        shutil.rmtree(self.prefix + "/drive_c/" + self.PROGRAMS + "/Quest")
        self.play(running=True, registry="WINE REGISTRY Version 2\n")
        count = len(self.calls(".exe"))
        self.start("--entry", ident, "--uninstall")
        self.assertIn("Quest has no uninstaller", str(self.shown()[-1]))
        self.assertEqual(len(self.calls(".exe")), count)

    def test_the_uninstaller_of_another_program_never_starts(self):
        files = self.installs()
        files[self.PROGRAMS + "/Quest/Hearts.lnk"] = base64.b64encode(
            m.lnk("C:\\Hearts\\HEARTS.EXE")).decode()
        files["Hearts/HEARTS.EXE"] = files["Quest/QUEST.EXE"]
        self.play(creates=files)
        self.start(self.setup)
        self.play()
        count = len(self.calls(".exe"))
        self.start("--entry", self.ident("Hearts"), "--uninstall")
        self.assertEqual(len(self.calls(".exe")), count)
        self.assertIn("/drive_c/Hearts\n", self.said(self.shown()[-1]))

    def test_the_folder_of_several_programs_is_not_named(self):
        """Without an uninstaller the user deletes the files himself."""
        exe = base64.b64encode(b.pe()).decode()

        def link(target):
            return base64.b64encode(m.lnk(target)).decode()

        self.play(creates={
            "Sports/CHESS.EXE": exe, "Sports/GOLF.EXE": exe,
            "Race/RACE.EXE": exe, "Race/SETUP.EXE": exe,
            "Maker/MAKER.EXE": exe, "Maker/Maze/MAZE.EXE": exe,
            "Program Files/Common Files/COMMON.EXE": exe,
            self.PROGRAMS + "/Common.lnk": link(
                "C:\\Program Files\\Common Files\\COMMON.EXE"),
            self.PROGRAMS + "/Chess.lnk": link("C:\\Sports\\CHESS.EXE"),
            self.PROGRAMS + "/Race.lnk": link("C:\\Race\\RACE.EXE"),
            self.PROGRAMS + "/Maker.lnk": link("C:\\Maker\\MAKER.EXE"),
            self.PROGRAMS + "/Maze.lnk": link("C:\\Maker\\Maze\\MAZE.EXE")})
        self.start(self.setup)
        self.play()
        for name, place, shared in (
                ("Chess", "Sports/CHESS.EXE", True), ("Race", "Race", False),
                ("Maker", "Maker/MAKER.EXE", True),
                ("Common", "Program Files/Common Files/COMMON.EXE", True),
                ("Maze", "Maker/Maze", False)):
            with self.subTest(name):
                self.start("--entry", self.ident(name), "--uninstall")
                said = self.said(self.shown()[-1])
                self.assertIn("%s has no uninstaller" % name, said)
                self.assertIn("%s/drive_c/%s\n" % (self.prefix, place), said)
                self.assertEqual("do not delete the whole folder" in said,
                                 shared)

    def test_a_program_for_intel_processors_beside_its_setup(self):
        """D: is the folder of the setup. The entry stays with our Wine."""
        path = self.program("INTEL.EXE", machine=b.I386)
        self.write(self.bin + "/xdg-open", DIALOG, 0o755)
        self.play(creates={self.PROGRAMS + "/Play.lnk": base64.b64encode(
            m.lnk("D:\\INTEL.EXE")).decode()})
        self.start(self.setup)
        self.play()
        ident = self.ident("Play")
        self.assertEqual(self.start("--entry", ident).returncode, 0)
        self.assertEqual(self.calls(".exe")[-1]["words"][-1],
                         "D:\\INTEL.EXE")
        self.write(path, "no program any more")
        self.assertEqual(self.start("--entry", ident).returncode, 120)
        self.assertIn("is another file now", self.shown()[-1][-1])

    def test_a_program_gets_the_drive_of_its_setup_again(self):
        """It needs a file that lies beside its own folder."""
        self.program("TOOLS/TOOL.EXE")
        self.write(self.games + "/DATA/LEVEL.DAT", b"x")
        needs = ["D:\\DATA\\LEVEL.DAT"]
        places = {"Root": ("D:\\", "D:\\"), "Own": ("D:\\TOOLS", "D:\\TOOLS"),
                  "Data": ("D:\\data", "D:\\DATA"), "None": ("", "D:\\TOOLS"),
                  "Away": ("D:\\AWAY", "D:\\TOOLS"),
                  "Out": ("D:\\..\\..", "D:\\TOOLS")}
        self.play(creates={
            self.PROGRAMS + "/%s.lnk" % name: base64.b64encode(m.lnk(
                "D:\\TOOLS\\TOOL.EXE", "/" + name, folder)).decode()
            for name, (folder, _) in places.items()})
        self.start(self.setup)
        self.play(needs=needs)
        for name, (_, wanted) in places.items():
            with self.subTest(name):
                self.assertEqual(self.start(
                    "--entry", self.ident(name)).returncode, 0)
                words = self.calls(".exe")[-1]["words"]
                self.assertEqual(self.last("line")["line"],
                                 '"D:\\TOOLS\\TOOL.EXE" /' + name)
                self.assertEqual(words[words.index("/dir") + 1], wanted)
                self.assertEqual(self.last("finds")["finds"], needs)
        # By a double-click it sees its own folder, like every program.
        self.start(self.games + "/TOOLS/TOOL.EXE")
        self.assertEqual(self.last("finds")["finds"], [])
        self.assertNotIn("--warningyesno", str(self.shown()))

    def disc_tool(self):
        """A setup that leaves its program on its own drive, which is D:."""
        self.program("TOOLS/TOOL.EXE")
        self.write(self.games + "/DATA/LEVEL.DAT", b"x")
        self.play(creates={self.PROGRAMS + "/Tool.lnk": base64.b64encode(
            m.lnk("D:\\TOOLS\\TOOL.EXE", "/level D:\\DATA\\LEVEL.DAT",
                  "D:\\TOOLS")).decode()})
        self.start(self.setup)
        self.play(needs=["D:\\DATA\\LEVEL.DAT"])
        return self.ident("Tool")

    def runs_from_d(self, ident):
        """The entry starts the program as on the first day."""
        self.assertEqual(self.start("--entry", ident).returncode, 0)
        words = self.calls(".exe")[-1]["words"]
        self.assertEqual(self.last("line")["line"], '"D:\\TOOLS\\TOOL.EXE" '
                         "/level D:\\DATA\\LEVEL.DAT")
        self.assertEqual(words[words.index("/dir") + 1], "D:\\TOOLS")
        self.assertTrue(self.last("program_exists")["program_exists"])
        self.assertEqual(self.last("finds")["finds"],
                         ["D:\\DATA\\LEVEL.DAT"])

    def test_a_link_lies_where_the_drive_of_the_setup_was(self):
        """The user has moved the folder to another disk."""
        ident = self.disc_tool()
        other = self.base + "/other"
        os.rename(self.games, other)
        os.symlink(other, self.games)
        self.runs_from_d(ident)
        os.unlink(self.games)           # the entry knows the new place now
        self.runs_from_d(ident)

    def test_a_part_of_the_drive_is_a_link(self):
        """The program lies outside the folder then, and needs a letter."""
        ident = self.disc_tool()
        os.rename(self.games + "/TOOLS", self.base + "/other")
        os.symlink(self.base + "/other", self.games + "/TOOLS")
        self.assertEqual(self.start("--entry", ident).returncode, 0)
        self.assertEqual(self.last("line")["line"], '"E:\\TOOL.EXE" '
                         "/level D:\\DATA\\LEVEL.DAT")
        self.assertTrue(self.last("program_exists")["program_exists"])
        self.assertEqual(self.last("finds")["finds"],
                         ["D:\\DATA\\LEVEL.DAT"])

    def test_another_folder_has_got_the_drive_letter(self):
        """axp98 has 22 letters, and the shortcut names one of them."""
        ident = self.disc_tool()
        folder = self.home + "/data/axp98/alpha/drives/"
        table = {letter: "/gone/" + letter
                 for letter in "efghijklmnopqrstuvwxyd"}
        for text in (table, dict(table, e=self.games), {}):
            self.write(folder + "letters.json", json.dumps(text))
            self.runs_from_d(ident)
            with open(folder + "letters.json", encoding="utf-8") as file:
                table = json.load(file)
            self.assertEqual([letter for letter, place in table.items()
                              if place == self.games], ["d"])
        self.assertNotIn("drive letter", str(self.notes()))
        # a program from another folder runs, and has the letter
        self.write(folder + "letters.json", json.dumps({"d": "/gone/d"}))
        with open(folder + "d", "a", encoding="ascii") as held:
            fcntl.flock(held, fcntl.LOCK_SH)
            self.assertEqual(self.start("--entry", ident).returncode, 0)
        self.assertIn("used the drive letter D:", str(self.notes()))
        self.assertTrue(self.last("line")["line"].startswith(
            '"E:\\TOOLS\\TOOL.EXE"'))

    def test_no_uninstaller_on_the_drive_of_the_setup(self):
        """That can be the user's own copy of a disc."""
        ident = self.disc_tool()
        self.assertEqual(self.start("--entry", ident,
                                    "--uninstall").returncode, 120)
        said = self.said(self.shown()[-1])
        self.assertIn(self.games + "/TOOLS/TOOL.EXE\n", said)
        self.assertIn("your copy of one", said)
        self.assertNotIn("delete", said)

    def test_the_drive_of_a_setup_that_shows_too_much(self):
        """The setup lay directly in the home folder."""
        self.write(self.home + "/TOOLS/TOOL.EXE", b.pe(
            imports=("kernel32.dll",)))
        setup = self.write(self.home + "/SETUP.EXE", b.pe())
        self.play(creates={self.PROGRAMS + "/Tool.lnk": base64.b64encode(
            m.lnk("D:\\TOOLS\\TOOL.EXE")).decode()})
        self.start(setup)
        self.play()
        ident = self.ident("Tool")
        self.answer(1)
        count = len(self.calls(".exe"))
        self.assertEqual(self.start("--entry", ident).returncode, 120)
        self.assertIn("was installed from %s and may need" % self.home,
                      self.said(self.shown()[-1]))
        self.assertEqual(len(self.calls(".exe")), count)
        self.answer(0)
        asked = len(self.shown())
        for _ in range(2):
            self.assertEqual(self.start("--entry", ident).returncode, 0)
        self.assertEqual(len(self.shown()), asked + 1)

    def test_what_windows_cannot_take_from_a_shortcut(self):
        """The same limits as for words and folders that the user types."""
        exe = base64.b64encode(b.pe()).decode()
        deep = "\\".join(["x" * 100] * 3)
        long = m.lnk("C:\\Quest\\QUEST.EXE")       # with 40000 narrow letters
        flags = struct.unpack("<I", long[20:24])[0] & ~128 | 32
        long = long[:20] + struct.pack("<I", flags) + long[24:-4] + \
            struct.pack("<H", 40000) + b"a" * 40000 + bytes(4)
        links = {"Device": m.lnk("C:\\aux\\QUEST.EXE", "", "C:\\aux"),
                 "Deep": m.lnk("C:\\%s\\QUEST.EXE" % deep), "Long": long}
        self.play(creates={
            "aux/QUEST.EXE": exe, "Quest/QUEST.EXE": exe,
            deep.replace("\\", "/") + "/QUEST.EXE": exe,
            **{self.PROGRAMS + "/%s.lnk" % name: base64.b64encode(
                data).decode() for name, data in links.items()}})
        self.start(self.setup)
        self.play()
        count = len(self.calls(".exe"))
        for name, wanted in (
                ("Device", "cannot start in the folder C:\\aux."),
                ("Deep", "cannot start in the folder"),
                ("Long", "hands over too many arguments")):
            with self.subTest(name):
                done = self.start("--entry", self.ident(name))
                self.assertEqual(done.returncode, 120)
                self.assertIn("cannot be started from the menu",
                              self.said(self.shown()[-1]))
                self.assertIn(wanted, self.said(self.shown()[-1]))
        self.assertEqual(len(self.calls(".exe")), count)
        self.assertEqual(glob.glob(self.prefix +
                                   "/drive_c/windows/temp/*"), [])

    def test_pipes_in_the_place_of_its_files(self):
        self.install()
        for place in ("data/axp98/menu/.lock", "config/axp98/menu.ini",
                      "data/axp98/menu/runs/1-1.json"):
            place = self.home + "/" + place
            os.makedirs(os.path.dirname(place), exist_ok=True)
            if os.path.lexists(place):
                os.unlink(place)
            os.mkfifo(place)
            done = self.start(self.setup, timeout=20)
            self.assertEqual(done.returncode, 0, (place, done))
            self.assertNotIn("Traceback", done.stderr)
            if os.path.lexists(place):
                os.unlink(place)
        self.assertEqual(list(self.there()), ["Quest"])

    def test_only_showing_writes_nothing(self):
        path = self.program()
        for words in (("--info", path), ("--dry-run", path), ("--info",)):
            self.start(*words)
            self.assertFalse(os.path.exists(self.home + "/data/axp98/menu"))
            self.assertFalse(os.path.exists(self.home + "/data/applications"))
        self.assertEqual(self.start("--dry-run", "--add", path).returncode, 2)
        ident = self.install()
        shutil.rmtree(self.prefix + "/drive_c/Quest")
        self.answer(0)
        self.assertEqual(self.start("--dry-run", "--entry",
                                    ident).returncode, 120)
        self.assertEqual(list(self.there()), ["Quest"])

    def test_a_question_is_asked_once(self):
        path = self.write(self.home + "/GAME.EXE", b.pe(
            imports=("nowhere.dll",)))
        self.start("--dry-run", path)
        self.start(path)
        self.start(path)
        said = [self.said(one) for one in self.shown() if "--yesno" in one or
                "--warningyesno" in one]
        self.assertEqual([one.split(" ")[1] for one in said],
                         ["lies", "lies", "needs"])
        self.start("--entry", self.ident("GAME"))
        self.assertEqual(len([one for one in self.shown()
                              if "--warningyesno" in one]), 3)
        self.write(path, b.pe(imports=("nowhere.dll", "other.dll")))
        self.answer(1)
        self.assertEqual(self.start(path).returncode, 120)  # another program

    def test_a_new_version_of_a_single_program(self):
        path = self.program("GAME.EXE")
        self.start(path)
        ident = self.ident("GAME")
        self.write(path, m.pe(description="The Game 2"))
        self.assertEqual(self.start("--entry", ident).returncode, 0)
        self.assertEqual(self.ident("The Game 2"), ident)
        self.assertEqual(self.calls(".exe")[-1]["env"]["AXP98_APP_ID"], ident)
        self.assertEqual(len(self.there()), 1)

    def test_a_program_on_drive_c_without_a_shortcut(self):
        self.install()
        path = self.write(self.prefix + "/drive_c/Other/OTHER.EXE", b.pe())
        self.start(path)
        self.assertEqual(set(self.there()), {"Quest", "OTHER"})
        self.start("--reset-alpha")
        self.assertEqual(self.there(), {})
        self.assertIn("2 programs are no longer in your menu",
                      self.notes()[-1])

    def test_one_program_without_a_setup(self):
        path = self.program("GAME.EXE")
        self.play(code=0xC0000005)
        self.start(path)
        self.assertEqual(self.there(), {})
        self.play()
        self.start("--dry-run", path)
        self.start("--info", path)
        self.start(self.program("TEXT.EXE", subsystem=b.CONSOLE))
        self.start(self.write(self.base + "/passing/GAME.EXE", b.pe()))
        self.assertEqual(self.there(), {})
        self.start(path)
        ident = self.ident("GAME")
        self.assertEqual(self.start("--entry", ident).returncode, 0)
        os.rename(path, path + ".away")
        self.answer(1)
        self.assertEqual(self.start("--entry", ident).returncode, 120)
        self.assertIn("Connect its drive", self.said(self.shown()[-1]))
        self.assertEqual(self.start("--entry", ident,
                                    "--uninstall").returncode, 120)
        self.assertIn("nothing to uninstall", self.shown()[-1][-1])
        self.assertEqual(self.ident("GAME"), ident)
        self.answer(0)
        self.assertEqual(self.start("--entry", ident).returncode, 120)
        self.assertIn("Remove from Menu", self.shown()[-1])
        self.assertEqual(self.there(), {})

    def test_added_by_hand(self):
        path = self.program("TEXT.EXE", subsystem=b.CONSOLE)
        self.assertEqual(self.start("--add", path).returncode, 0)
        self.assertEqual(list(self.there()), ["TEXT"])
        self.assertEqual(self.calls(".exe"), [])
        self.assertEqual(self.start("--add", path).returncode, 0)
        self.assertIn("already", self.shown()[-1][-1])
        other = self.program("OTHER.EXE", machine=b.I386)
        self.assertEqual(self.start("--add", other).returncode, 120)
        done = subprocess.run(
            [self.base + "/lib/axp98/menu/bin/axp98-menu", "remove", "TEXT"],
            env=self.env, check=False, capture_output=True, text=True)
        self.assertEqual(done.returncode, 1)

    def test_reset_and_back(self):
        ident = self.install()
        self.start("--reset-alpha")
        self.assertEqual(self.there(), {})
        self.assertEqual(self.start("--entry", ident).returncode, 120)
        self.assertIn("Put it back", self.shown()[-1][-1])
        self.assertFalse(os.path.exists(self.prefix))
        old, = glob.glob(self.prefix + "-old-*")
        os.rename(old, self.prefix)
        self.start(self.setup)
        self.assertEqual(self.ident(), ident)

    def test_a_program_that_is_gone(self):
        ident = self.install()
        shutil.rmtree(self.prefix + "/drive_c/Quest")
        self.answer(1)
        self.assertEqual(self.start("--entry", ident).returncode, 120)
        self.assertEqual(list(self.there()), ["Quest"])
        self.answer(0)
        self.assertEqual(self.start("--entry", ident).returncode, 120)
        self.assertEqual(self.there(), {})
        self.assertEqual(self.start("--entry", "../../x").returncode, 120)
        self.assertEqual(self.start("--uninstall").returncode, 2)

    def test_a_setup_that_leaves_two_programs(self):
        data = base64.b64encode(b.pe()).decode()
        self.play(creates={"Two/A.EXE": data, "Two/B.EXE": data})
        self.start(self.setup)
        self.play()
        self.write(self.bin + "/kdialog", DIALOG.replace(
            "sys.exit", "print(2)\nsys.exit"), 0o755)
        self.assertEqual(self.start("--entry", self.ident("Two")).returncode,
                         0)
        self.assertIn("Which program starts Two?", str(self.shown()[-1]))
        self.assertEqual(self.calls(".exe")[-1]["words"][-1],
                         "C:\\Two\\B.EXE")
        count = len(self.shown())
        self.start("--entry", self.ident("Two"))
        self.assertEqual(len(self.shown()), count)

    def test_which_program_and_nobody_to_ask(self):
        data = base64.b64encode(b.pe()).decode()
        self.play(creates={"Two/A.EXE": data, "Two/B.EXE": data})
        self.start(self.setup)
        self.dialogs("notify-send")
        ident, count = self.ident("Two"), len(self.calls(".exe"))
        self.assertEqual(self.start("--entry", ident).returncode, 120)
        self.assertIn("axp98 --entry " + ident, self.notes()[-1])
        self.assertEqual(len(self.calls(".exe")), count)

    def test_a_fault_in_the_menu_part_stops_nothing(self):
        path = self.base + "/lib/axp98/menu/axp98menu/"
        for name, text in (("winfolder.py", "raise OSError('x')\n"),
                           ("safe.py", "class Entries:\n    pass\n"),
                           ("safe.py", "syntax error\n")):
            self.write(path + name, text)
            self.play(code=7)
            self.assertEqual(self.start(self.program()).returncode, 7, name)

    def test_a_test_build_makes_no_entry(self):
        self.env["AXP98_WINE"] = self.wine
        self.play(creates=self.installs())
        self.start(self.setup)
        self.assertEqual(self.there(), {})
        self.env["AXP98_MENU"] = "on"
        self.start(self.setup)
        self.assertEqual(list(self.there()), ["Quest"])


if __name__ == "__main__":
    unittest.main()
