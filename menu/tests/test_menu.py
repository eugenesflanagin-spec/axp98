# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Tests of the menu entries. Run: python3 -B -m unittest discover menu/tests

Every test has a home folder of its own. The menu of the user is neither read
nor changed. Wine is not needed."""

import contextlib
import errno
import hashlib
import io
import json
import os
import random
import re
import resource
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import tracemalloc
import unittest
import zlib
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

import builders as b  # noqa: E402
from axp98menu import (Menu, Watch, command, dialog, entry, icons, lnk,  # noqa
                       names, programs, records, runs, safe, watch, winfolder)
from axp98menu import menu as menu_part  # noqa: E402

EXEC = re.compile(r"^\"?/[^=\"$%\\`]+\"? --entry [a-z0-9-]+$")
USER = "users/somebody/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/"
COMMON = "ProgramData/Microsoft/Windows/Start Menu/Programs/"


def tree(folder):
    """Every file with its contents, and every link."""
    out = {}
    for root, below, files in os.walk(folder):
        for name in files + below:
            path = os.path.join(root, name)
            if os.path.islink(path):
                out[path] = os.readlink(path)
            elif os.path.isfile(path):
                with open(path, "rb") as handle:
                    out[path] = hashlib.sha256(handle.read()).hexdigest()
    return out


def read_png(data):
    """(width, height, the points)"""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    at, body, size = 8, b"", None
    while at < len(data):
        length, kind = struct.unpack_from(">I4s", data, at)
        chunk = data[at + 8:at + 8 + length]
        assert struct.unpack_from(">I", data, at + 8 + length)[0] == \
            zlib.crc32(kind + chunk)
        if kind == b"IHDR":
            size = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"IDAT":
            body += chunk
        at += 12 + length
    raw = zlib.decompress(body)
    line = size[0] * 4 + 1
    return size[0], size[1], b"".join(
        raw[y * line + 1:(y + 1) * line] for y in range(size[1]))


class Home(unittest.TestCase):
    """A scratch home with a Windows folder, and an axp98 in it."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = os.path.realpath(scratch.name)
        patch = mock.patch.dict(os.environ, {
            "HOME": self.home, "XDG_DATA_HOME": self.home + "/data",
            "XDG_CONFIG_HOME": self.home + "/config",
            "XDG_DATA_DIRS": self.home + "/system"})
        patch.start()
        self.addCleanup(patch.stop)
        for name in ("AXP98_MENU", "DISPLAY", "WAYLAND_DISPLAY"):
            os.environ.pop(name, None)
        self.entries = self.home + "/data/applications"
        self.icons = self.home + "/data/icons/hicolor"
        self.drive = self.home + "/prefix/drive_c"
        os.makedirs(self.drive + "/windows/system32")
        self.launcher = self.program_file(self.home + "/bin/axp98")
        self.good = True
        fast = mock.patch.object(watch, "APART", 0)
        fast.start()
        self.addCleanup(fast.stop)

    @staticmethod
    def program_file(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="ascii") as out:
            out.write("#!/bin/sh\n")
        os.chmod(path, 0o755)
        return path

    def file(self, name, data=b"x"):
        path = os.path.join(self.drive, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as out:
            out.write(data)
        return path

    def install(self, name="Quest", folder="Quest", group="Quest Group",
                where=USER, **more):
        """What a setup leaves: a program and a shortcut to it."""
        exe = name.upper().replace(" ", "")[:8] + ".EXE"
        self.file("%s/%s" % (folder, exe), b.pe(pictures=[b.picture()]))
        return self.file("%s%s.lnk" % (where + group + "/" if group
                                       else where, name),
                         b.lnk("C:\\%s\\%s" % (folder.replace("/", "\\"),
                                               exe), **more))

    def menu(self, **more):
        menu = Menu("alpha", self.launcher, **more)
        menu.begin()
        return menu

    def run_once(self, during=None, program="/cdrom/SETUP.EXE", menu=None,
                 drives=(), **more):
        """One start of a program that does `during`."""
        time.sleep(0.02)            # the clock of files is coarse
        menu = menu or self.menu()
        seen = Watch(menu, "alpha", self.drive, dict(drives), program,
                     lambda: self.good)
        if during:
            during()
        seen.finish(**more)
        return menu.news()

    def there(self):
        """{name in the menu: ID}"""
        found = {}
        if os.path.isdir(self.entries):
            for name in os.listdir(self.entries):
                with open(os.path.join(self.entries, name),
                          encoding="utf-8") as handle:
                    found[entry.value(handle.read(), "Name")] = \
                        name.removesuffix(".desktop")
        return found

    def text(self, ident):
        with open(os.path.join(self.entries, ident + ".desktop"),
                  encoding="utf-8") as handle:
            return handle.read()

    def record(self, ident):
        return records.Store().load(ident)

    def command(self, *words):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = command.main(list(words))
        return code, out.getvalue() + err.getvalue()


# ------------------------------------------------------------------- parts

class Names(unittest.TestCase):
    def test_hostile_names_give_a_valid_entry(self):
        fixed = [
            "x\nExec=touch INJECTED", "x\r\n[Desktop Action a]\r\nExec=y",
            "a\\nb", "C:\\new\\table", "%f %u %% %", "$HOME `id` \"q\"",
            "\u202egnp.exe", "\0", "", " \t ", "\u2028Exec=z", "a" * 5000,
            "\ud800x", "\ufeffHi", "=x", "[x]", "#x", ";;;", "~/x",
            "../../etc/x", "デモ & ゲーム１", "ｱﾝｲﾝｽﾄｰﾙ", "<b>x</b>"]
        pool = [chr(code) for code in range(256)] + list(
            "\u202e\u2028\u200bあア漢\ue000\ud800\\\\%%$`\"\n=[];")
        random.seed(98)
        fixed += ["".join(random.choice(pool) for _ in range(
            random.randint(1, 60))) for _ in range(1500)]
        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for number, raw in enumerate(fixed):
                name = names.clean(raw) or "Program"
                text = entry.text({
                    "id": "axp98-alpha-x-0123456789ab", "half": "alpha",
                    "kind": "shortcut", "shown": name, "file": raw,
                    "comment": "Windows program for DEC Alpha",
                    "category": "Utility"}, "/opt/a b/axp98", "/opt/a b/m")
                self.assertEqual(text.count("\nExec="), 3, raw)
                self.assertEqual(len(text.split("\n")), 24, raw)
                self.assertLessEqual(len(name), names.LONGEST)
                self.assertRegex(entry.value(text, "Exec"), EXEC)
                paths.append(os.path.join(folder, "%d.desktop" % number))
                with open(paths[-1], "w", encoding="utf-8") as out:
                    out.write(text)
            if not shutil.which("desktop-file-validate"):
                self.skipTest("desktop-file-validate is not installed")
            for at in range(0, len(paths), 500):
                done = subprocess.run(
                    ["desktop-file-validate", *paths[at:at + 500]],
                    capture_output=True, text=True, check=False)
                self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_paths_that_cannot_stand_in_exec(self):
        for path in ("/a=b/axp98", "/a%b/axp98", '/a"b/axp98', "/a$b/x",
                     "/a`b/x", "/a\\b/x", "/a\nb/x", "axp98", "/a\udcffb/x"):
            self.assertRaises(entry.BadPath, entry.command, path, "x")
        self.assertEqual(entry.command("/a (b)/axp98", "x"), '"/a (b)/axp98" x')
        self.assertEqual(entry.command("/usr/bin/axp98", "x"),
                         "/usr/bin/axp98 x")

    def test_ids(self):
        one = names.id_for("alpha", "Quest", "user/programs/quest.lnk")
        self.assertTrue(names.is_id(one))
        self.assertEqual(one, names.id_for("alpha", "Quest",
                                           "user/programs/quest.lnk"))
        self.assertNotEqual(one, names.id_for("alpha", "Quest", "other"))
        self.assertRegex(names.id_for("alpha", "ゲーム", "x"),
                         r"^axp98-alpha-program-[0-9a-f]{12}$")
        for bad in ("axp98-alpha-", "axp98-other-x", "axp98-alpha-A",
                    "axp98-alpha-a/b", "axp98-alpha-a\n", "quest",
                    "axp98-pc98-" + "a" * 100, "axp98-alpha-../x",
                    "axp98-pc98--a", "axp98-pc98-a-", "axp98-pc98--"):
            self.assertFalse(names.is_id(bad), bad)
        # A long name that was cut off behind a blank.
        self.assertTrue(names.is_id("axp98-pc98-a-long-name--0123456789ab"))

    def test_setups_and_uninstallers(self):
        for name in ("SETUP.EXE", "Install.exe", "setup32.exe", "INST.EXE",
                     "ゲームのインストール"):
            self.assertTrue(names.is_installer(name), name)
        for name in ("Instrument.exe", "Instant.exe", "QUEST.EXE"):
            self.assertFalse(names.is_installer(name), name)
        for name in ("Uninstall Quest", "UNINST.EXE", "unins000.exe",
                     "ｱﾝｲﾝｽﾄｰﾙ", "アンインストール", "IsUninst.exe",
                     "_ISUNINST.EXE", "QuestUninst.exe", "UNWISE32.EXE",
                     "DEISL1.EXE", "Quest deinstallieren", "Remove",
                     "CUNINST.EXE", "GUNINST.EXE", "QUNINST.EXE"):
            self.assertTrue(names.is_uninstaller(name), name)
        for name in ("Uninspired Golf", "Suninst Tennis", "RUNINST.EXE",
                     "Remove Before Flight", "Unwise Choices", "Quest"):
            self.assertFalse(names.is_uninstaller(name), name)
        self.assertFalse(names.is_uninstaller("Quest", "Removal Man.exe"))
        for file, words in (("SETUP.EXE", ""), ("REMOVE.EXE", ""),
                            ("QUEST.EXE", "/u")):
            self.assertTrue(names.is_uninstaller("Remove Quest", file, words))
        self.assertFalse(names.is_uninstaller("Remove Before Flight",
                                              "RBF.EXE", "/full"))

    def test_names_of_disks(self):
        for own, folder, wanted in (
                ("Quest (Disk 1 of 3)", "", "Quest"),
                ("Quest (1990)(Maker)[PC98]", "", "Quest"),
                ("QUESTGM", "Quest of Games (1990)(Maker)", "Quest of Games"),
                ("DISK", "Quest", "Quest"), ("DISK1", "QUEST2", "QUEST2"),
                ("(1992)(MAKER) Quest of Two [T-En by A v1.0]", "",
                 "Quest of Two (English)"),
                ("QUEST", "", "QUEST"), ("Quest_of_Two", "", "Quest of Two"),
                ("ｹﾞｰﾑのなまえ", "", "ゲームのなまえ"),
                ("ゲームのなまえ".encode("cp932").decode("cp437"), "x",
                 "ゲームのなまえ"), ("\0", "", "PC-98 title")):
            self.assertEqual(names.of_disks(own, folder), wanted)

    def test_the_folder_of_many_titles_names_none(self):
        for own, folder, wanted in (
                ("QX2", "PC98 Games", "QX2"), ("MOSSY", "Downloads", "MOSSY"),
                ("月猫", "ゲーム", "月猫"), ("saga", "Elsewhere", "saga"),
                ("A", "Floppy Images (PC-98)", "A"),
                ("hard-1", "PC98 ゲーム集", "hard-1"),
                ("saga", "Star Saga", "Star Saga"),
                ("DISK1", "Quest 2", "Quest 2"), ("GAME", "roms", "GAME")):
            self.assertEqual(names.of_disks(own, folder), wanted)
        self.assertEqual(names.of_disks("saga", "Star Saga", ["other"]),
                         "saga")

    def test_a_folder_of_general_words_for_one_title(self):
        """`alone`: nothing else lies in the folder."""
        for own, folder, wanted in (
                ("DISK1", "Hard Test", "Hard Test"),
                ("A", "The Games", "The Games"),
                ("DISK_A", "Hard Test 2", "Hard Test 2"),
                ("PROGRAM", "Library", "Library"),
                ("SYSTEM", "Original", "Original"),
                ("1", "Japan", "Japan"), ("BOOT", "Hard Drive", "Hard Drive"),
                ("DISK1", "ゲームの集", "ゲームの集"),
                ("HT", "Hard Test", "Hard Test"),
                ("QX2", "Hard Test", "QX2"),
                ("DISK1", "Downloads", "DISK1"), ("GAME", "roms", "GAME"),
                ("A", "PC98 Games", "A"), ("DISK1", "ゲーム", "DISK1")):
            self.assertEqual(names.of_disks(own, folder, alone=True), wanted)
            if wanted == folder:        # unless other titles lie there
                self.assertEqual(names.of_disks(own, folder),
                                 own.replace("_", " "))

    def test_two_versions_of_one_title(self):
        for own, folder, above, wanted in (
                ("DISK1", "Original", "Star Saga", "Star Saga (Original)"),
                ("DISK1", "Patched", "Star Saga", "Star Saga (Patched)"),
                ("DISK1", "2", "Star Saga (1990)(Maker)", "Star Saga (2)"),
                ("SAGA", "Fixed v2", "Star Saga", "Star Saga (Fixed v2)"),
                ("DISK1", "原版", "Hard Test", "Hard Test (原版)"),
                ("DISK1", "Original", "Downloads", "Original"),
                ("QX2", "Original", "Star Saga", "QX2")):
            self.assertEqual(names.of_disks(own, folder, alone=True,
                                            above=above), wanted)
        for name in ("Original", "patched", "Version 2", "3", "日本語版",
                     "English"):
            self.assertTrue(names.is_version(name), name)
        for name in ("Downloads", "roms", "Star Saga", "Games 2", "Disk 1"):
            self.assertFalse(names.is_version(name), name)
        self.assertEqual(names.of_disks("DISK1", "Quest", ["DISK2", "USER"]),
                         "Quest")

    def test_names_of_disks_that_are_no_text(self):
        raw = os.fsdecode("夢の話 (1990)".encode("cp932"))
        self.assertEqual(names.of_disks(raw, "x"), "夢の話")
        self.assertEqual(names.of_disks("DISK1", os.fsdecode(
            "夢の話".encode("cp932"))), "夢の話")
        bad = "\udc810\udcfd\udcfe\udcff\udc82 (1990)"
        self.assertEqual(names.of_disks(bad, "Quest"), "Quest")
        self.assertEqual(names.of_disks(bad, "Downloads"), "PC-98 title")

    def test_names_of_single_programs(self):
        self.assertEqual(names.of_program("Volume Control", "/a/SNDVOL32.EXE"),
                         "Volume Control")
        for text in ("", "Demo MFC Application", "SAMPLE", "quest", "\1"):
            self.assertEqual(names.of_program(text, "/a/QUEST.EXE"), "QUEST")

    def test_equal_names(self):
        self.assertEqual(names.unlike("Quest", {"Other"}, "alpha"), "Quest")
        self.assertEqual(names.unlike("Quest", {"QUEST"}, "alpha"),
                         "Quest (Alpha)")
        self.assertEqual(names.unlike(
            "Quest", {"Quest", "Quest (PC-98)"}, "pc98", "", "Two"),
            "Quest (Two)")
        self.assertEqual(names.unlike("Quest", {"Quest", "Quest (Alpha)"},
                                      "alpha"), "Quest (2)")
        self.assertEqual(names.unlike(
            "quest", {"quest", "quest (PC-98)"}, "pc98", "QUEST", "Two"),
            "quest (Two)")


class Icons(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = scratch.name

    def file(self, name, data):
        path = os.path.join(self.folder, name)
        with open(path, "wb") as out:
            out.write(data)
        return path

    def test_every_kind_of_file_and_depth(self):
        for bits in (1, 4, 8, 24, 32):
            one = b.picture(32, bits)
            for name, data in (("a.exe", b.pe(pictures=[one])),
                               ("b.exe", b.ne([one])),
                               ("c.ico", b.ico([one]))):
                found = icons.from_file(self.file(name, data))
                self.assertEqual(list(found), [32], (name, bits))
                points = found[32].points
                right = points[31 * 4:32 * 4]
                self.assertEqual(right[:3], b"\xc0\0\0", (name, bits))
                self.assertEqual(right[3], 0x80 if bits == 32 else 255)
                self.assertEqual(points[3], 0x80 if bits == 32 else 0)

    def test_sizes_are_enlarged_without_smoothing(self):
        path = self.file("a.exe", b.pe(pictures=[
            b.picture(16), b.picture(32, 4), b.picture(32, 8, b.BLUE)]))
        found = icons.of(None, path, "windows")
        self.assertEqual(sorted(found), [16, 32, 64, 96, 128, 192, 256])
        width, height, points = read_png(icons.png(found[64], "axp98-alpha-a"))
        self.assertEqual((width, height), (64, 64))
        colours = {points[at:at + 4] for at in range(0, len(points), 4)}
        self.assertEqual(colours, {b"\0\0\xc0\0", b"\0\0\xc0\xff"})
        odd = icons.sizes({40: icons.Picture(40, 40, b"\1\2\3\xff" * 1600)})
        self.assertEqual((odd[48].width, sorted(odd)), (48, [48, 96, 192]))
        self.assertEqual(len(odd[48].points), 48 * 48 * 4)

    def test_other_pictures(self):
        path = self.file("QUEST.EXE", b.pe())
        self.assertEqual(sorted(icons.of(None, path, "floppy")),
                         [32, 64, 96, 128, 192, 256])
        self.file("quest.ico", b.ico([b.picture(48)]))
        self.assertIn(48, icons.of(None, path, "floppy"))
        self.file("other.ico", b.ico([b.picture(16)]))
        self.assertIn(48, icons.of(None, path, "floppy"))
        for name in ("floppy", "harddisk", "dos", "windows"):
            self.assertEqual(list(icons.drawing(name)), [32])

    def test_the_number_in_a_shortcut(self):
        path = self.file("a.exe", b.pe(pictures=[b.picture()]))
        self.assertTrue(icons.from_file(path, 0))
        self.assertTrue(icons.from_file(path, -1))
        self.assertEqual(icons.from_file(path, -7), {})
        self.assertTrue(icons.from_file(path, 3))   # the first one

    def test_a_png_in_a_program_is_never_copied(self):
        png = icons.png(icons.drawing("dos")[32], "axp98-alpha-a")
        path = self.file("a.ico", struct.pack(
            "<HHHBBBBHHII", 0, 1, 1, 32, 32, 0, 0, 1, 32, len(png), 22) + png)
        self.assertEqual(icons.from_file(path), {})

    def test_a_file_that_names_one_block_many_times(self):
        """It costs no more than the block, neither memory nor time."""
        one = b.picture(256, 32)
        for name, data in (("a.exe", b.pe(pictures=[one] * 200)),
                           ("a.ico", b.ico([one] * 64)),
                           ("b.exe", b.pe(description="A", filler=bytes(
                               1 << 24)))):
            path = self.file(name, data)
            real = icons._bitmap
            tracemalloc.start()
            with mock.patch.object(icons, "_bitmap", wraps=real) as read:
                icons.from_file(path)
                programs.description(path)
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            self.assertLess(peak, 16 << 20, name)
            self.assertLessEqual(read.call_count, 4, name)

    def test_a_huge_block_of_text(self):
        data = bytearray(b.pe(description="A", filler=bytes(1 << 24)))
        at = data.index(struct.pack("<II", len(b.version("A")), 0))
        data[at:at + 4] = struct.pack("<I", 1 << 24)
        path = self.file("a.exe", data)
        tracemalloc.start()
        self.assertEqual(programs.description(path), "A")
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        self.assertLess(peak, 2 << 20)

    def test_a_file_that_gets_shorter_while_it_is_read(self):
        path = self.file("a.exe", b.pe(filler=bytes(1 << 20)))
        done = subprocess.run([sys.executable, "-B", "-c", (
            "import os, sys; sys.path.insert(0, %r)\n"
            "from axp98menu import programs\n"
            "with programs.opened(%r) as data:\n"
            "    os.truncate(%r, 64)\n"
            "    try:\n        programs.get('I', data, 900000)\n"
            "    except programs.Bad:\n        print('cut off')\n") % (
                os.path.dirname(HERE), path, path)],
            capture_output=True, text=True, check=False)
        self.assertEqual((done.returncode, done.stdout), (0, "cut off\n"))

    def test_the_best_picture_that_shows_something(self):
        empty = bytearray(b.picture(32, 32))
        empty[40:40 + 32 * 32 * 4] = bytes(32 * 32 * 4)
        empty[40 + 32 * 32 * 4:] = b"\xff" * (len(empty) - 40 - 32 * 32 * 4)
        path = self.file("a.exe", b.pe(pictures=[
            b.picture(32, 1), bytes(empty), b.picture(32, 8, b.BLUE)]))
        found = icons.from_file(path)
        self.assertEqual(found[32].points[31 * 4:32 * 4], b"\0\0\xc0\xff")

    def test_damaged_files(self):
        random.seed(5)
        seeds = [b.pe(pictures=[b.picture()], description="A"),
                 b.ne([b.picture()]), b.ico([b.picture(16)])]
        path = os.path.join(self.folder, "a")
        for number in range(3000):
            data = bytearray(random.choice(seeds))
            for _ in range(random.randint(1, 8)):
                at = random.randrange(min(len(data), 0x700))
                data[at] = random.choice((0, 255, 128, random.randrange(256)))
            if random.random() < .3:
                del data[random.randrange(len(data)):]
            name = path + (".ico", ".exe")[number % 2]
            with open(name, "wb") as out:
                out.write(data)
            icons.from_file(name)
            programs.look(name)
            programs.description(name)

    def test_what_a_program_is(self):
        look = programs.look
        found = look(self.file("a.exe", b.pe(description="Volume Control")))
        self.assertTrue(found.windows)
        self.assertEqual(programs.description(found.path), "Volume Control")
        self.assertTrue(look(self.file("a.exe", b.pe(wine=True))).is_wine)
        self.assertFalse(look(self.file("a.exe", b.pe(dll=True))).windows)
        self.assertTrue(look(self.file("a.exe", b.ne())).windows)
        self.assertEqual(look(self.file("a.exe", b.dos())).kind, "dos")
        self.assertEqual(look(self.file("a.com", b"\xc3")).kind, "dos")
        self.assertEqual(look(self.file("a.bat", b"x")).kind, "batch")
        self.assertEqual(look(self.file("a.txt", b"x")).kind, "")


class Shortcuts(Home):
    def look(self, **more):
        return winfolder.WindowsFolder(self.drive, **more).look()

    def test_a_japanese_target_is_found_through_the_list(self):
        self.file("テスト/ゲーム é.exe", b.pe())
        self.file(USER + "ゲーム.lnk", b.lnk(
            "C:\\テスト\\ゲーム é.exe", '/a "b c" テ'))
        one, = self.look().shortcuts.values()
        self.assertEqual(one.path, self.drive + "/テスト/ゲーム é.exe")
        self.assertEqual(one.arguments, '/a "b c" テ')

    def test_short_names_and_letters(self):
        self.assertEqual(lnk.short("Program Files"), "PROG~FBU")
        self.file("Program Files/Two Words/QUEST.EXE", b.pe())
        self.file(USER + "a.lnk", b.lnk(
            "c:\\PROG~FBU\\%s\\quest.exe" % lnk.short("Two Words"),
            listed=False))
        one, = self.look().shortcuts.values()
        self.assertEqual(one.program,
                         "C:\\Program Files\\Two Words\\QUEST.EXE")

    def test_nothing_outside_is_found(self):
        outside = os.path.join(self.home, "secret.exe")
        with open(outside, "wb") as out:
            out.write(b.pe())
        os.symlink(self.home, self.drive + "/link")
        for number, target in enumerate((
                "C:\\link\\secret.exe", "C:\\..\\..\\secret.exe",
                "Z:\\secret.exe", "D:\\secret.exe", "\\\\server\\x.exe")):
            self.file(USER + "%d.lnk" % number, b.lnk(target, listed=False))
        look = self.look()
        self.assertEqual((look.shortcuts, len(look.seen)), ({}, 5))
        look = self.look(drives={"d": self.home})
        self.assertEqual([one.path for one in look.shortcuts.values()],
                         [outside])

    def test_damaged_shortcuts(self):
        seed = b.lnk("C:\\Quest\\QUEST.EXE", "/a", "C:\\Quest", "C:\\a.ico")
        random.seed(6)
        for _ in range(20000):
            data = bytearray(seed)
            for _ in range(random.randint(1, 12)):
                data[random.randrange(len(data))] = random.choice(
                    (0, 255, 128, random.randrange(256)))
            if random.random() < .4:
                del data[random.randrange(len(data)):]
            with contextlib.suppress(lnk.Bad):
                list(lnk.read(bytes(data)).targets())

    def test_what_becomes_an_entry(self):
        self.install()
        self.file("windows/system32/notepad.exe", b.pe(wine=True))
        self.file("windows/system32/cmd.exe", b.pe(wine=True))
        self.file("Quest/README.TXT")
        self.file("Quest/UNINST.EXE", b.pe())
        self.file("Quest/VIEW.EXE", b.pe())
        self.file("Quest/PLAY.BAT")
        self.file("Quest/DOS.EXE", b.dos())
        notepad = "C:\\windows\\system32\\notepad.exe"
        for name, target, words in (
                ("Read Me", "C:\\Quest\\README.TXT", ""),
                ("Notes", notepad, "C:\\Quest\\README.TXT"),
                ("Guide", "C:\\Quest\\VIEW.EXE", "C:\\PROG~FBU\\GUIDE.MVB"),
                ("Help", "C:\\Quest\\VIEW.EXE", '"C:\\Quest\\Q 1.HLP"'),
                ("Level", "C:\\Quest\\VIEW.EXE", "/t C:\\Quest\\A.TXT"),
                ("Bye", "C:\\Quest\\UNINST.EXE", '-f"C:\\x y"'),
                ("Batch", "C:\\windows\\system32\\cmd.exe",
                 "/c C:\\Quest\\PLAY.BAT /x"),
                ("Dos", "C:\\Quest\\DOS.EXE", ""),
                ("Gone", "C:\\Quest\\NOTHERE.EXE", ""),
                ("Folder", "C:\\Quest", "")):
            self.file(USER + "Quest Group/%s.lnk" % name, b.lnk(target, words))
        self.file(USER + "StartUp/Agent.lnk", b.lnk("C:\\Quest\\QUEST.EXE"))
        self.file(USER + "スタートアップ/B.lnk", b.lnk("C:\\Quest\\QUEST.EXE"))
        look = self.look()
        found = {one[0].name: one[0] for one in look.programs()}
        self.assertEqual(set(found), {"Quest", "Batch", "Level"})
        self.assertEqual((found["Batch"].program, found["Batch"].arguments),
                         ("C:\\Quest\\PLAY.BAT", "/x"))
        self.assertEqual(look.uninstaller(found["Quest"]),
                         "user/Programs/Quest Group/Bye.lnk")
        self.assertIn("Dos", {one[0].name for one in self.look(
            dos=True).programs()})

    def uninstallers(self):
        """{name of a program: name of its uninstaller}"""
        look = self.look()
        return {one[0].name: os.path.basename(look.uninstaller(
            one[0]))[:-4] for one in look.programs()}

    def test_two_products_in_one_group(self):
        """"Uninstall" of Mines must never uninstall Hearts."""
        self.install("Mines", "Mines", "Maker Games")
        self.install("Hearts", "Hearts", "Maker Games")
        self.file("Hearts/UNINST.EXE", b.pe())
        self.file(USER + "Maker Games/Uninstall Hearts.lnk", b.lnk(
            "C:\\Hearts\\UNINST.EXE"))
        self.assertEqual(self.uninstallers(), {
            "Mines": "", "Hearts": "Uninstall Hearts"})
        self.file("windows/uninst.exe", b.pe())
        self.file("Mines/DeIsL1.isu")
        self.file(USER + "Maker Games/Remove it.lnk", b.lnk(
            "C:\\windows\\uninst.exe", '-f"C:\\Mines\\DeIsL1.isu"'))
        self.assertEqual(self.uninstallers(), {
            "Mines": "Remove it", "Hearts": "Uninstall Hearts"})
        self.file(USER + "Maker Games/Remove it.lnk", b.lnk(
            "C:\\windows\\uninst.exe",
            "-y -fC:\\Mines\\DeIsL1.isu -cC:\\Mines\\_ISREG32.DLL"))
        self.assertEqual(self.uninstallers()["Mines"], "Remove it")

    def test_uninstallers_that_say_only_a_name_or_nothing(self):
        self.file("windows/uninst.exe", b.pe())
        self.install("Quest", "Quest", "Two")
        self.install("Quest 2", "Quest2", "Two")
        place = USER + "Two/Uninstall Quest 2.lnk"
        self.file(place, b.lnk("C:\\windows\\uninst.exe"))
        self.assertEqual(self.uninstallers(), {
            "Quest": "", "Quest 2": "Uninstall Quest 2"})
        os.rename(self.drive + "/" + place,
                  self.drive + "/" + USER + "Two/Uninstall.lnk")
        self.assertEqual(self.uninstallers(), {"Quest": "", "Quest 2": ""})
        self.install("Third", "Third/Bin", "Third")
        self.install("Editor", "Third/Edit", "Third")
        self.file(USER + "Third/Uninstall.lnk", b.lnk(
            "C:\\windows\\uninst.exe"))
        found = self.uninstallers()
        self.assertEqual((found["Third"], found["Editor"]),
                         ("Uninstall", "Uninstall"))

    def test_the_uninstaller_of_a_shortcut_on_the_desktop(self):
        self.install()
        self.install(where="users/somebody/Desktop/", group="", name="Play",
                     folder="Quest")
        self.file("Quest/UNINST.EXE", b.pe())
        self.file(USER + "Quest Group/Uninstall.lnk", b.lnk(
            "C:\\Quest\\UNINST.EXE"))
        self.assertEqual(self.uninstallers(), {
            "Quest": "Uninstall", "Play": "Uninstall"})

    def test_a_game_that_sounds_like_an_uninstaller(self):
        self.install("Uninspired Golf", "Golf", "Golf")
        self.file(USER + "Golf/Remove Before Flight.lnk", b.lnk(
            "C:\\Golf\\UNINSPIR.EXE", "/2"))
        self.assertEqual(self.uninstallers(), {
            "Uninspired Golf": "", "Remove Before Flight": ""})

    def registry(self, *commands):
        """What setup programs have written into the list of Windows."""
        with open(self.home + "/prefix/system.reg", "w",
                  encoding="ascii") as out:
            out.write("WINE REGISTRY Version 2\n")
            for number, command_ in enumerate(commands):
                out.write(
                    "\n[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion"
                    "\\\\Uninstall\\\\P%d] 1\n#time=1\n\"DisplayName\"=\"P\"\n"
                    '"UninstallString"="%s"\n' % (
                        number, command_.replace("\\", "\\\\").replace(
                            '"', '\\"')))

    def test_which_shortcuts_are_uninstallers(self):
        """Programs whose name sounds like an uninstaller keep their entry,
        and uninstallers with a name of any kind get none."""
        self.registry("C:\\My Tools\\CLEAR.EXE /all",
                      '"C:\\Boats\\BOATS.EXE" /out')
        programs_ = (   # group, name, program, arguments
            ("Golf", "Uninspired Golf", "Golf\\GOLF.EXE", ""),
            ("Golf", "Suninst Tennis", "Golf\\TENNIS.EXE", ""),
            ("Golf", "Suninst Bowling", "Golf\\SUNINST.EXE", ""),
            ("Golf", "Run Game", "Golf\\RUNINST.EXE", ""),
            ("Flight", "Remove Before Flight", "Flight\\RBF.EXE", "/full"),
            ("Flight", "Flight School", "Flight\\SCHOOL.EXE", ""),
            ("Chess", "Chess", "Chess\\CHESS.EXE", ""),
            ("Maker", "Quest 2000", "Quest\\QUEST.EXE", ""),
            ("Maker", "Delete the Dots", "Dots\\DOTS.EXE", ""),
            ("Maker", "My Tools", "My Tools\\TOOLS.EXE", ""),
            ("Maker", "Boats", "Boats\\BOATS.EXE", ""),
            ("", "Tower", "Tower\\TOWER.EXE", ""))
        uninstallers = (
            ("Golf", "Delete Golf", "Golf\\AWAY.EXE", ""),
            ("Golf", "No more Golf", "Golf\\GUNINST.EXE", ""),
            ("Chess", "Chess entfernen", "Chess\\AWAY.EXE", ""),
            ("Chess", "No more Chess", "Chess\\CUNINST.EXE", ""),
            ("Maker", "Remove Quest", "windows\\AWAY.EXE", ""),
            ("Maker", "No more Quest", "Quest\\QUNINST.EXE", ""),
            ("Maker", "Remove Race", "Race\\RUNINST.EXE", ""),
            ("Maker", "No more Race", "Race\\UNWISE.EXE", ""),
            ("Maker", "Remove Hearts", "Hearts\\SETUP.EXE", "/u"),
            ("Maker", "Clear Everything", "My Tools\\CLEAR.EXE", "/all"),
            ("Maker", "Remove Boats", "Boats\\BOATS.EXE", "/out"),
            ("", "Towerを削除", "Tower\\AWAY.EXE", ""))
        for group, name, program, words in programs_ + uninstallers:
            self.file(program.replace("\\", "/"), b.pe())
            self.file(USER + "%s/%s.lnk" % (group, name),
                      b.lnk("C:\\" + program, words))
        found = {one.name: one.uninstalls
                 for one in self.look().shortcuts.values()}
        self.assertEqual(found, {
            **{one[1]: False for one in programs_},
            **{one[1]: True for one in uninstallers}})

    def test_a_shortcut_to_remove_waits_for_the_end_of_the_setup(self):
        """The setup writes it first, and the program later."""
        menu, clock = self.menu(), [1000.0]
        self.file("Maker/AWAY.EXE", b.pe())
        self.file("Maker/QUEST.EXE", b.pe())
        with mock.patch.object(watch.time, "monotonic", lambda: clock[0]):
            seen = Watch(menu, "alpha", self.drive, {}, "/cdrom/SETUP.EXE",
                         lambda: True)
            self.file(USER + "Games/Remove Quest.lnk", b.lnk(
                "C:\\Maker\\AWAY.EXE"))
            for _ in range(3):
                clock[0] += watch.EVERY + 1
                seen.tick()
            self.assertEqual(self.there(), {})
            self.file(USER + "Games/Quest.lnk", b.lnk("C:\\Maker\\QUEST.EXE"))
            seen.finish()
        self.assertEqual(list(self.there()), ["Quest"])
        self.assertEqual(menu.news(), [
            '"Quest" is in your menu now, under Utilities.'])

    def test_an_entry_goes_when_it_is_known_as_an_uninstaller(self):
        self.file("Maker/AWAY.EXE", b.pe())
        self.file(USER + "Games/Remove Quest.lnk", b.lnk(
            "C:\\Maker\\AWAY.EXE"))
        self.run_once()
        self.assertEqual(list(self.there()), ["Remove Quest"])
        self.registry("C:\\MAKER\\away.exe")
        self.assertEqual(self.run_once(), [
            '"Remove Quest" is no longer in your menu.'])
        self.assertEqual(self.there(), {})

    def test_the_list_of_installed_programs(self):
        folder = winfolder.WindowsFolder(self.drive)
        self.assertFalse(folder.lists_programs())
        key = "[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\" \
            "Uninstall%s] 1\n#time=1\n%s\n[Software\\\\Z] 1\n" \
            '"DisplayName"="Z"\n'
        for below, values, wanted in (
                ("", "", False), ("\\\\Quest", '"A"="b"\n', False),
                ("\\\\Quest", '"A"="b"\n"DisplayName"="Quest"\n', True)):
            with open(self.home + "/prefix/system.reg", "w",
                      encoding="ascii") as out:
                out.write("WINE REGISTRY Version 2\n" + key % (below, values))
            self.assertEqual(folder.lists_programs(), wanted, below + values)

    def test_which_folders_belong_to_one_program(self):
        folder = winfolder.WindowsFolder(self.drive)
        own = self.file("Sports/CHESS.EXE", b.pe())
        for name in ("SETUP.EXE", "CUNINST.EXE", "README.EXE", "CHESS.HLP"):
            self.file("Sports/" + name, b.pe())
        self.file("Sports/NOTES.EXE", b.pe(wine=True))
        top = self.drive + "/Sports"
        self.assertFalse(folder.holds_others(top, [own]))
        for name in ("GOLF.EXE", "Golf/Bin/GOLF.EXE", "PLAY.BAT", "OLD.COM"):
            path = self.file("Sports/" + name, b.pe())
            self.assertTrue(folder.holds_others(top, [own]), name)
            self.assertFalse(folder.holds_others(top, [own, path]), name)
            os.unlink(path)
        with mock.patch.object(winfolder, "MOST_FILES", 2):
            self.assertTrue(folder.holds_others(top, [own]))

    def test_the_startup_folder_of_another_language(self):
        self.file(USER + "Autoexec/A.lnk", b.lnk("C:\\Q\\Q.EXE"))
        self.file("Q/Q.EXE", b.pe())
        self.assertTrue(self.look().programs())
        with open(self.home + "/prefix/user.reg", "w",
                  encoding="ascii") as out:
            out.write('[x]\n"Startup"="C:\\\\users\\\\Autoe\\x0078ec"\n')
        self.assertFalse(self.look().programs())

    def test_one_program_in_menu_and_on_desktop(self):
        self.install(where="users/somebody/Desktop/", group="")
        self.install()
        same, = self.look().programs()
        self.assertEqual([one.place for one in same],
                         ["user/Programs/Quest Group/Quest.lnk",
                          "user/Desktop/Quest.lnk"])


# ---------------------------------------------------------- the whole way

class Setups(Home):
    def test_install_start_uninstall_and_again(self):
        news = self.run_once(self.install)
        self.assertEqual(news, [
            '"Quest" is in your menu now, under Utilities.'])
        ident = self.there()["Quest"]
        text = self.text(ident)
        self.assertEqual(entry.value(text, "Exec"),
                         "%s --entry %s" % (self.launcher, ident))
        self.assertEqual(entry.value(text, "StartupWMClass"), ident)
        self.assertTrue(os.path.isfile(
            self.icons + "/32x32/apps/%s.png" % ident))
        self.assertEqual(self.record(ident)["program"],
                         "C:\\Quest\\QUEST.EXE")
        self.assertEqual(self.run_once(), [])
        news = self.run_once(lambda: shutil.rmtree(self.drive + "/" + USER))
        self.assertEqual(news, ['"Quest" is no longer in your menu.'])
        self.assertEqual(self.there(), {})
        self.assertEqual([path for path in tree(self.home + "/data")
                          if path.endswith((".png", ".desktop"))], [])
        self.run_once(self.install)
        self.assertEqual(self.there(), {"Quest": ident})

    def test_the_entry_is_valid(self):
        if not shutil.which("desktop-file-validate"):
            self.skipTest("desktop-file-validate is not installed")
        self.run_once(self.install)
        done = subprocess.run(
            ["desktop-file-validate", os.path.join(
                self.entries, self.there()["Quest"] + ".desktop")],
            capture_output=True, text=True, check=False)
        self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_entries_come_while_the_setup_still_runs(self):
        menu = self.menu()
        seen = Watch(menu, "alpha", self.drive, {}, "/cdrom/SETUP.EXE",
                     lambda: True)
        self.install()
        with mock.patch.object(watch, "EVERY", 0):
            seen.next = 0
            seen.tick()
            self.assertEqual(self.there(), {})      # seen once
            seen.next = 0
            seen.tick()
        self.assertEqual(list(self.there()), ["Quest"])
        os.unlink(self.drive + "/" + USER + "Quest Group/Quest.lnk")
        seen.next = 0
        seen.tick()                     # nothing goes while something runs
        self.assertEqual(list(self.there()), ["Quest"])
        seen.finish()
        self.assertEqual(self.there(), {})

    def test_programs_from_before(self):
        self.install()
        self.install("Other", "Other", "Other Group", COMMON)
        self.assertEqual(self.run_once(program=self.drive + "/x.exe"), [
            "2 programs are in your menu now: Other, Quest."])

    def test_a_folder_that_cannot_be_read_removes_nothing(self):
        self.run_once(self.install)
        self.good = False
        self.run_once(lambda: shutil.rmtree(self.drive))
        self.assertEqual(list(self.there()), ["Quest"])
        self.good = True
        self.assertEqual(self.run_once(), [])
        self.assertEqual(list(self.there()), ["Quest"])

    def test_a_target_on_another_drive_may_be_away(self):
        disc = self.home + "/disc"
        os.makedirs(disc)
        with open(disc + "/PLAY.EXE", "wb") as out:
            out.write(b.pe())
        self.run_once(lambda: self.file(USER + "Play.lnk", b.lnk(
            "D:\\PLAY.EXE")), drives={"d": disc})
        ident = self.there()["Play"]
        self.assertEqual(self.record(ident)["path"], disc + "/PLAY.EXE")
        # The folder that D: meant: files beside that of the program count.
        self.assertEqual(self.record(ident)["base"], disc)
        self.assertEqual(self.run_once(), [])
        self.assertEqual(self.run_once(drives={"d": self.home}), [])
        self.assertEqual(self.record(ident)["base"], disc)
        self.assertIn("Play", self.there())
        os.unlink(self.drive + "/" + USER + "Play.lnk")
        self.run_once()
        self.assertEqual(self.there(), {})

    def test_without_a_shortcut(self):
        """The program folder gets an entry all the same."""
        def setup():
            self.file("QUEST/QUEST.EXE", b.pe())
            self.file("QUEST/SETUP.EXE", b.pe())
            self.file("windows/helper.exe", b.pe())
            self.file("temp/x.exe", b.pe())
            self.file("QUEST/README.TXT")
        news = self.run_once(setup, single={"id": "never", "kind": "single"})
        self.assertEqual(news, [
            '"QUEST" is in your menu now, under Utilities.'])
        record = self.record(self.there()["QUEST"])
        self.assertEqual((record["program"], record["folder"]),
                         ("C:\\QUEST\\QUEST.EXE", "C:\\QUEST"))
        self.assertEqual(self.run_once(), [])
        self.run_once(lambda: shutil.rmtree(self.drive + "/QUEST"))
        self.assertEqual(self.there(), {})

    def test_without_a_shortcut_and_not_clear(self):
        def setup():
            self.file("Program Files/Maker/Two/ONE.EXE", b.pe())
            self.file("Program Files/Maker/Two/TWO.EXE", b.pe(I386))
            self.file("Program Files/Maker/Two/sub/THREE.EXE", b.pe())

        I386 = b.I386
        self.run_once(setup)
        ident = self.there()["Two"]     # the program that is named like it
        self.assertEqual(self.record(ident)["program"],
                         "C:\\Program Files\\Maker\\Two\\TWO.EXE")

        def other():
            self.file("Three/A.EXE", b.pe())
            self.file("Three/B.EXE", b.pe())
            os.makedirs(self.drive + "/" + USER + "Third Quest",
                        exist_ok=True)
        self.run_once(other)
        ident = self.there()["Third Quest"]
        record = self.record(ident)
        self.assertEqual((record["program"], record["choices"]),
                         ("", ["C:\\Three\\A.EXE", "C:\\Three\\B.EXE"]))
        self.menu().choose_program(record, "C:\\Three\\B.EXE",
                                   self.drive + "/Three/B.EXE")
        self.run_once(other)            # installed once more
        self.assertEqual(self.record(ident)["program"], "C:\\Three\\B.EXE")

    def test_only_a_text_and_an_uninstaller(self):
        """The program itself has no shortcut, so its folder gets the entry."""
        def setup():
            self.file("QUEST/QUEST.EXE", b.pe())
            self.file("QUEST/UNINST.EXE", b.pe())
            self.file("QUEST/README.TXT")
            self.file(USER + "Quest/Read Me.lnk", b.lnk(
                "C:\\QUEST\\README.TXT"))
            self.file(USER + "Quest/Uninstall Quest.lnk", b.lnk(
                "C:\\QUEST\\UNINST.EXE"))
        single = {"id": "never", "kind": "single", "path": "/x"}
        self.run_once(setup, single=single)
        record = self.record(self.there()["QUEST"])
        self.assertEqual(record["uninstall"],
                         "user/Programs/Quest/Uninstall Quest.lnk")
        news = self.run_once(lambda: self.file(
            USER + "Quest/Quest.lnk", b.lnk("C:\\QUEST\\QUEST.EXE")))
        self.assertEqual(list(self.there()), ["Quest"])     # one, not two
        self.assertEqual(news, ['"Quest" is in your menu now, under '
                                "Utilities."])

    def test_the_same_letter_means_another_folder_tomorrow(self):
        """D: is the folder of whatever program runs."""
        for name in ("one", "two"):
            path = self.program_file("%s/%s/BIN/START.EXE" % (self.home, name))
            with open(path, "wb") as out:
                out.write(b.pe(description=name))
        one, two = {"d": self.home + "/one"}, {"d": self.home + "/two"}

        def setup():
            self.file(USER + "Quest/Play.lnk", b.lnk("D:\\BIN\\START.EXE"))
        self.run_once(setup, drives=one)
        ident = self.there()["Play"]
        self.run_once(drives=two)
        self.assertEqual(self.record(ident)["path"],
                         self.home + "/one/BIN/START.EXE")
        os.rename(self.home + "/one", self.home + "/three")
        self.run_once(drives={"d": self.home + "/three"})   # it has moved
        self.assertEqual(self.record(ident)["path"],
                         self.home + "/three/BIN/START.EXE")
        self.run_once(lambda: self.file(USER + "Quest/Play.lnk", b.lnk(
            "D:\\BIN\\START.EXE", "/2")), drives=two)       # a new setup
        self.assertEqual(self.record(ident)["path"],
                         self.home + "/two/BIN/START.EXE")

    def test_an_old_shortcut_to_another_drive_makes_no_entry(self):
        """Nobody knows any more which folder its letter meant."""
        disc = self.home + "/disc"
        self.program_file(disc + "/PLAY.EXE")
        with open(disc + "/PLAY.EXE", "wb") as out:
            out.write(b.pe())
        self.file(USER + "Play.lnk", b.lnk("D:\\PLAY.EXE"))
        self.assertEqual(self.run_once(drives={"d": disc}), [])
        self.assertEqual(self.there(), {})

    def test_an_icon_on_a_disc_that_is_away(self):
        disc = self.home + "/disc"
        os.makedirs(disc)
        with open(disc + "/Q.ICO", "wb") as out:
            out.write(b.ico([b.picture(48, 4, b.BLUE)]))
        self.run_once(lambda: self.install(icon="D:\\Q.ICO"),
                      drives={"d": disc})
        icon = self.icons + "/48x48/apps/%s.png" % self.there()["Quest"]
        self.assertTrue(os.path.isfile(icon))
        self.assertEqual(self.run_once(), [])
        self.assertTrue(os.path.isfile(icon))
        os.rename(disc, disc + "-away")
        self.command("rename", "Quest", "Other")
        self.assertTrue(os.path.isfile(icon))

    def test_more_shortcuts_than_are_read(self):
        with mock.patch.object(winfolder, "MOST_LINKS", 5):
            self.run_once(self.install)
            for number in range(20):
                self.file(USER + "0/%d.lnk" % number)
            self.assertEqual(self.run_once(), [])
            self.assertEqual(list(self.there()), ["Quest"])
            self.run_once(lambda: shutil.rmtree(self.drive + "/Quest"))
            self.assertEqual(self.there(), {})
            self.run_once(self.install)     # the newest are read
            self.assertEqual(self.record(self.there()["Quest"])["kind"],
                             "shortcut")
            os.unlink(self.drive + "/" + USER + "Quest Group/Quest.lnk")
            self.run_once()
            self.assertEqual(self.there(), {})

    def test_the_user_is_told_how_many_got_no_entry(self):
        def setup():
            for number in range(12):
                self.install("P %d" % number, "P%d" % number, "Many")
            self.file(USER + "Many/Notes.lnk", b"x")
            self.file(USER + "Many/Uninstall.lnk", b.lnk("C:\\P1\\P1.EXE"))
            for name in ("Notes", "Uninstall"):     # the oldest
                os.utime(self.drive + "/" + USER + "Many/%s.lnk" % name,
                         (1, 1))

        with mock.patch.object(winfolder, "MOST_LINKS", 5):
            said = self.run_once(setup)
            self.assertEqual(len(self.there()), 5)
            self.assertTrue(said[0].startswith(
                "7 programs have a shortcut but no entry in your menu"), said)
            self.assertIn("axp98-menu add FILE", said[0])
            self.assertIn("newest 5 shortcuts", said[0])
            self.assertIn(self.drive, said[0])
            self.assertEqual(self.run_once(), [])
            said = self.run_once(lambda: self.install("Q", "Q", "Many"))
            self.assertEqual(len(said), 1, said)    # as many as before
            said = self.run_once(lambda: [self.install(
                "R %d" % number, "R%d" % number, "Many")
                for number in range(6)])
            self.assertEqual(said[0][:10], "8 programs")
            with mock.patch.object(winfolder, "MOST_COUNTED", 2):
                os.unlink(self.home + "/data/axp98/menu/too-many.txt")
                said = self.run_once(lambda: self.install("S", "S", "Many"))
            self.assertEqual(said[0][:9], "At least ")

    def test_two_programs_at_once(self):
        """One is a setup: the other one gets its entry all the same."""
        os.makedirs(self.home + "/games")

        def program(name, said=""):
            path = self.home + "/games/" + name
            with open(path, "wb") as out:
                out.write(b.pe(description=said))
            return path

        def watch_(path):
            menu = self.menu()
            return Watch(menu, "alpha", self.drive, {}, path,
                         lambda: True), menu.single(path, name_sum(path))

        def name_sum(path):
            return hashlib.sha256(path.encode()).hexdigest()

        def end(seen, single):
            seen.finish(single)
            return seen.menu.news()

        setup, solo = program("SETUP.EXE"), program("SOLO.EXE")
        other, hidden = program("OTHER.EXE"), program("NEW1.EXE", "New Setup")
        for number, (first, second, entries, notes) in enumerate((
                (setup, solo, ["SOLO"], 0), (solo, setup, ["SOLO"], 0),
                (hidden, solo, ["SOLO"], 0), (solo, hidden, ["SOLO"], 0),
                (other, solo, [], 2), (solo, None, [], 0),
                (hidden, None, [], 0))):
            with self.subTest(number):
                shutil.rmtree(self.home + "/data", ignore_errors=True)
                shutil.rmtree(self.drive + "/users", ignore_errors=True)
                time.sleep(0.02)
                one = watch_(first)
                two = second and watch_(second)
                self.install()
                said = []
                if two:
                    said += end(two[0], two[1] if second != setup else None)
                said += end(one[0], one[1] if first != setup else None)
                self.assertEqual(sorted(self.there()),
                                 sorted(["Quest"] + entries))
                hints = [line for line in said if "axp98-menu add" in line]
                self.assertEqual(len(hints), notes, said)
                if notes:
                    self.assertIn("axp98-menu add " + solo, hints[0])
                self.assertFalse(os.path.exists(
                    self.home + "/data/axp98/menu/runs"))
        # A setup that ended before this program began says nothing.
        end(*watch_(setup))
        seen = watch_(other)
        self.install("Golf", "Golf")
        self.assertNotIn("OTHER", "".join(end(*seen)))
        self.assertNotIn("OTHER", self.there())

    def test_a_run_that_was_cut_off_leaves_nothing(self):
        store = records.Store()
        script = (
            "import os, sys; sys.path[:0] = [%r]\n"
            "from axp98menu import records, runs\n"
            "run = runs.start(records.Store(), True)\n"
            "os._exit(3)\n" % os.path.dirname(HERE))
        subprocess.run([sys.executable, "-B", "-c", script], check=False)
        folder = os.path.join(store.folder, runs.FOLDER)
        self.assertEqual(len(os.listdir(folder)), 1)
        for data in ("{", "[]", '{"setup": 1, "begin": "x", "end": []}'):
            with open(folder + "/1.json", "w", encoding="ascii") as out:
                out.write(data)
            self.assertEqual(runs.finish(runs.start(store, False)), [])
            self.assertFalse(os.path.exists(folder))
            os.mkdir(folder)
        with mock.patch.object(runs.Run, "_write", side_effect=OSError):
            self.assertIsNone(runs.start(store, True))
        self.assertEqual(runs.finish(None), [])

    def test_a_program_on_drive_c_without_a_shortcut(self):
        """A setup left it, or the user copied it there."""
        path = self.file("Quest/QUEST.EXE", b.pe())
        self.file("windows/temp/A.EXE", b.pe())
        self.file("windows/notepad.exe", b.pe(wine=True))
        menu = self.menu()
        for name in ("windows/temp/A.EXE", "windows/notepad.exe"):
            other = os.path.join(self.drive, name)
            self.run_once(program=other, single=menu.single(other, "cd" * 32))
        self.assertEqual(self.there(), {})
        self.run_once(program=path, single=menu.single(path, "ab" * 32))
        self.assertEqual(list(self.there()), ["QUEST"])
        self.run_once(lambda: self.file(USER + "Real Quest.lnk", b.lnk(
            "C:\\Quest\\QUEST.EXE")))
        self.assertEqual(list(self.there()), ["Real Quest"])
        self.run_once(program=path, single=menu.single(path, "ab" * 32))
        self.assertEqual(list(self.there()), ["Real Quest"])

    def test_by_hand_and_by_a_setup_without_a_shortcut(self):
        """One program has one entry, whatever came first."""
        path, menu = self.file("Two/A.EXE", b.pe()), self.menu()
        self.run_once(program=path, single=menu.single(path, "ab" * 32))
        self.assertEqual(list(self.there()), ["A"])

        def setup():
            self.file("Two/A.EXE", b.pe())
            self.file("Two/B.EXE", b.pe())
        self.run_once(setup)
        self.assertEqual(list(self.there()), ["Two"])
        self.run_once(program=path, single=menu.single(path, "ab" * 32))
        self.assertEqual(list(self.there()), ["Two"])

    def test_a_program_on_drive_c_is_no_setup(self):
        self.assertEqual(self.run_once(
            lambda: self.file("Out/MADE.EXE", b.pe()),
            program=self.drive + "/Tools/LINK.EXE"), [])

    def test_equal_names(self):
        os.makedirs(self.home + "/system/applications")
        with open(self.home + "/system/applications/calc.desktop", "w",
                  encoding="ascii") as out:
            out.write("[Desktop Entry]\nType=Application\nName=Quest\n"
                      "Exec=quest\n")
        with open(self.home + "/system/applications/not.desktop", "w",
                  encoding="ascii") as out:
            out.write("[Desktop Entry]\nType=Application\nName=Other\n"
                      "Exec=quest\nNoDisplay=true\n")
        self.run_once(self.install)
        self.run_once(lambda: self.install("Other", "Other", "One"))
        self.run_once(lambda: self.install("Other", "Other2", "Two"))
        self.assertEqual(set(self.there()),
                         {"Quest (Alpha)", "Other", "Other (Two)"})

    def test_deleted_by_the_user(self):
        self.run_once(self.install)
        ident = self.there()["Quest"]
        os.unlink(os.path.join(self.entries, ident + ".desktop"))
        self.assertEqual(self.run_once(), [])
        self.assertEqual(self.there(), {})
        self.assertEqual(self.record(ident)["want"], "hidden")
        time.sleep(0.01)
        self.run_once(self.install)             # installed again
        self.assertEqual(self.there(), {"Quest": ident})

    def test_only_a_setup_brings_a_hidden_entry_back(self):
        path = self.drive + "/" + USER + "Quest Group/Quest.lnk"
        self.run_once(self.install)
        ident = self.there()["Quest"]
        self.command("hide", ident)
        os.utime(path, (1, 1))          # a backup, or a file manager
        self.assertEqual(self.run_once(), [])
        self.assertEqual(self.run_once(     # a program that was installed
            lambda: os.utime(path), program=self.drive + "/Quest/A.EXE"), [])
        self.assertEqual(self.there(), {})
        self.assertEqual(self.run_once(), [])
        self.assertEqual(self.there(), {})
        self.run_once(self.install)
        self.assertEqual(self.there(), {"Quest": ident})

    def test_hidden_in_a_menu_editor(self):
        self.run_once(self.install)
        ident = self.there()["Quest"]
        path = os.path.join(self.entries, ident + ".desktop")
        for line in ("NoDisplay=true\n", "Hidden=true\n"):
            text = self.text(ident).replace("Terminal=", line + "Terminal=")
            text = text.replace("Name=Quest\n", "Name=Mine\n", 1)
            with open(path, "w", encoding="utf-8") as out:
                out.write(text)
            self.assertRegex(self.command()[1], r"Mine +hidden +" + ident)
            self.assertEqual(self.run_once(), [])
            self.assertIn(line, self.text(ident))
            self.assertEqual(self.command("show", "mine")[0], 0)
            self.assertNotIn(line, self.text(ident))
            self.assertRegex(self.command()[1], "Mine +in the menu")

    def test_the_folder_of_all_entries_is_gone(self):
        self.run_once(self.install)
        shutil.rmtree(self.entries)
        self.run_once()
        self.assertEqual(list(self.there()), ["Quest"])

    def test_edited_by_the_user(self):
        self.run_once(self.install)
        ident = self.there()["Quest"]
        path = os.path.join(self.entries, ident + ".desktop")
        text = self.text(ident).replace("Categories=Utility;",
                                        "Categories=Game;").replace(
            "Name=Quest\n", "Name=Mine\nName[de]=Meins\n", 1) + "X-Mine=1\n"
        with open(path, "w", encoding="utf-8") as out:
            out.write(text)
        new = self.program_file(self.home + "/new/axp98")
        os.unlink(self.launcher)
        self.launcher = new
        self.menu()
        self.assertEqual(self.text(ident), text.replace(
            self.home + "/bin/axp98", new))
        self.assertEqual(self.command("hide", ident)[0], 0)
        self.assertEqual(self.command("show", ident)[0], 0)
        self.assertIn("Name[de]=Meins", self.text(ident))
        self.assertEqual(self.command("rename", ident, "Third")[0], 0)
        self.assertIn("\nName=Third\n", self.text(ident))
        self.assertNotIn("Name[de]", self.text(ident))
        self.assertIn("Categories=Game;", self.text(ident))

    def test_two_copies_do_not_quarrel(self):
        self.run_once(self.install)
        ident, first = self.there()["Quest"], self.launcher
        self.launcher = self.program_file(self.home + "/two/axp98")
        self.run_once()
        self.assertIn(first, self.text(ident))
        with mock.patch.object(records, "SYSTEM_FOLDER", self.home + "/two/"):
            self.menu()
            self.assertIn(self.launcher, self.text(ident))
            self.launcher = first
            self.menu()
            self.assertNotIn(first, self.text(ident))

    def test_set_aside_and_back(self):
        self.run_once(self.install)
        ident = self.there()["Quest"]
        os.rename(self.home + "/prefix", self.home + "/prefix-old")
        menu = self.menu()
        self.assertEqual(menu.set_aside("alpha"), 1)
        self.assertEqual(menu.news(), ['"Quest" is no longer in your menu.'])
        self.assertEqual(self.there(), {})
        os.makedirs(self.drive)
        self.assertEqual(self.run_once(), [])
        shutil.rmtree(self.home + "/prefix")
        os.rename(self.home + "/prefix-old", self.home + "/prefix")
        self.run_once()
        self.assertEqual(self.there(), {"Quest": ident})

    def test_a_path_that_cannot_be_used_is_said_once(self):
        self.launcher = self.program_file(self.home + "/a=b/axp98")
        news = self.run_once(self.install)
        self.assertEqual(len(news), 1)
        self.assertIn("a=b", news[0])
        self.assertEqual(self.run_once(), [])
        self.assertEqual(self.there(), {})
        self.launcher = self.program_file(self.home + "/a\nb/axp98")
        line, = self.run_once(self.install)
        self.assertIn("/a b/axp98", line)
        self.assertIn("without a line break, a tab", line)
        self.assertEqual(self.there(), {})


class Files(Home):
    """Foreign files, damage and interruptions."""

    def test_foreign_files_stay_as_they_are(self):
        self.run_once(self.install)
        ident = self.there()["Quest"]
        shutil.rmtree(self.home + "/data")
        os.makedirs(self.entries + "/wine/Programs")
        os.makedirs(self.icons + "/32x32/apps")
        for path in (self.entries + "/wine/Programs/Quest.desktop",
                     self.entries + "/%s.desktop" % ident,
                     self.entries + "/axp98-alpha-mine.desktop",
                     self.icons + "/32x32/apps/%s.png" % ident):
            with open(path, "w", encoding="ascii") as out:
                out.write("[Desktop Entry]\nType=Application\nName=Theirs\n"
                          "Exec=wine x\n")
        before = {path: found for path, found in tree(self.home).items()
                  if "/data/" in path}
        news = self.run_once()
        self.assertIn("is not ours", news[0])
        self.assertEqual(self.run_once(), [])
        self.run_once(lambda: shutil.rmtree(self.drive + "/Quest"))
        after = tree(self.home)
        self.assertEqual({path: after.get(path) for path in before}, before)

    def test_a_link_in_the_place_of_an_entry(self):
        self.run_once(self.install)
        ident = self.there()["Quest"]
        path = os.path.join(self.entries, ident + ".desktop")
        os.rename(path, self.home + "/real")
        os.symlink(self.home + "/real", path)
        self.run_once(lambda: shutil.rmtree(self.drive + "/Quest"))
        self.assertTrue(os.path.islink(path))
        self.assertTrue(os.path.isfile(self.home + "/real"))

    def test_links_and_pipes_in_the_place_of_our_files(self):
        """A lock leads nowhere else, and nobody waits for a pipe."""
        store = records.Store()
        victim, lock = self.home + "/victim", store.folder + "/.lock"
        os.makedirs(store.folder)
        os.symlink(victim, lock)
        with self.assertRaises(OSError), store.lock():
            pass
        self.assertFalse(os.path.exists(victim))
        os.unlink(lock)
        os.mkfifo(lock)
        with self.assertRaisesRegex(OSError, "ordinary"), store.lock():
            pass
        os.unlink(lock)
        os.makedirs(self.home + "/config/axp98")
        os.mkfifo(store.settings)
        self.assertEqual(store.setting(), "on")
        store.choose("ask")
        self.assertEqual(store.setting(), "ask")
        self.assertTrue(os.path.isfile(store.settings))

    def test_a_folder_in_the_place_of_a_record(self):
        self.run_once(self.install)
        ident = self.there()["Quest"]
        place = records.Store().place(ident)
        os.unlink(place)
        os.makedirs(place + "/below")
        self.assertEqual(self.command()[0], 0)  # without the lock: only reads
        self.assertTrue(os.path.isdir(place))
        self.run_once()
        self.assertEqual(self.there(), {"Quest": ident})
        self.assertEqual(self.record(ident)["name"], "Quest")
        aside, = [name for name in os.listdir(os.path.dirname(place))
                  if ".damaged-" in name]
        self.assertTrue(os.path.isdir(
            os.path.join(os.path.dirname(place), aside, "below")))
        self.assertFalse(os.path.exists(
            os.path.dirname(place) + "/last-error.txt"))

    def test_cut_off_at_every_step(self):
        """Whatever a crash leaves, the next start makes it whole."""
        class Crash(BaseException):
            pass

        def crashing(real, left):
            def wrapped(*words, **more):
                left[0] -= 1
                if left[0] < 0:
                    raise Crash()
                return real(*words, **more)
            return wrapped

        def start(limit):
            left = [limit]
            with mock.patch.object(records.os, "replace", crashing(
                    os.replace, left)), mock.patch.object(
                        records.os, "unlink", crashing(os.unlink, left)):
                try:
                    self.run_once()
                except Crash:
                    return False
            return True

        steps = 0
        for wanted in (["Quest"], []):
            for limit in range(40):
                shutil.rmtree(self.home + "/data", ignore_errors=True)
                shutil.rmtree(self.home + "/prefix")
                os.makedirs(self.drive)
                self.install()
                if not wanted:
                    self.run_once()
                    shutil.rmtree(self.drive + "/Quest")
                whole = start(limit)
                self.run_once()
                self.assertEqual(list(self.there()), wanted, limit)
                left = [path for path in tree(self.home + "/data")
                        if path.endswith("-new")]
                self.assertEqual(left, [])
                pictures = [path for path in tree(self.icons)]
                self.assertEqual(bool(pictures), bool(wanted), limit)
                if whole:
                    break
                steps += 1
        self.assertGreater(steps, 12)

    def test_an_icon_that_ends_axp98_does_so_only_twice(self):
        class Killed(BaseException):
            pass

        with mock.patch.object(icons, "from_file", side_effect=Killed):
            for wanted in (Killed, Killed, None):
                if wanted:
                    self.assertRaises(wanted, self.run_once, self.install)
                else:
                    self.run_once()
        self.assertEqual(list(self.there()), ["Quest"])
        self.assertEqual(len(tree(self.icons)), 6)

    def own_icon(self):
        """What the icons of the program in install() look like, and a
        drawing of ours."""
        return [{"%dx%d" % (size, size): icons.png(picture, ident)
                 for size, picture in found.items()}
                for ident in self.there().values() for found in (
                    icons.sizes(icons.from_file(self.drive +
                                                "/Quest/QUEST.EXE")),
                    icons.sizes(icons.drawing("windows")))]

    def icons_there(self):
        found = {}
        for path in tree(self.icons):
            with open(path, "rb") as handle:
                found[path.split("/")[-3]] = handle.read()
        return found

    def test_an_interrupted_start_costs_no_icon(self):
        """Only an end while the icon is being read says anything about it."""
        class Killed(BaseException):
            pass

        real = records.write
        for ending in (".png", ".desktop"):
            def killed(path, data, ending=ending):
                if path.endswith(ending):
                    raise Killed
                real(path, data)

            shutil.rmtree(self.home + "/data", ignore_errors=True)
            with mock.patch.object(records, "write", killed):
                self.assertRaises(Killed, self.run_once, self.install)
                for _ in range(4):
                    self.assertRaises(Killed, self.run_once)
            self.run_once()
            self.assertEqual(self.icons_there(), self.own_icon()[0], ending)

    def test_a_crash_while_an_icon_is_read_leaves_no_record(self):
        """Also when the system has set the limit for core files to zero."""
        script = (
            "import ctypes, resource, sys\n"
            "core = resource.RLIMIT_CORE\n"
            "if sys.argv[2] == '0':\n"
            "    resource.setrlimit(core, (0, 0))\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from axp98menu import icons\n"
            "icons.no_crash_record()\n"
            "print(*resource.getrlimit(core), "
            "ctypes.CDLL(None).prctl(3, 0, 0, 0, 0))\n")    # is it dumpable?
        for given in "01":
            done = subprocess.run(
                [sys.executable, "-I", "-B", "-c", script,
                 os.path.dirname(HERE), given], stdout=subprocess.PIPE,
                text=True, check=True)
            self.assertIn(done.stdout.split(), (
                [["1", "1", "1"]] if given == "1" and resource.getrlimit(
                    resource.RLIMIT_CORE)[1] else [["0", "0", "0"]]))

    def test_the_own_icon_comes_back_and_cannot_end_axp98_again(self):
        class Killed(BaseException):
            pass

        bad = self.program_file(self.home + "/bin/python-that-dies")
        with open(bad, "w", encoding="ascii") as out:
            out.write("#!/bin/sh\nulimit -c 0\necho x >>%s/calls\n"
                      "kill -9 $$\n" % self.home)

        def calls():
            with open(self.home + "/calls", encoding="ascii") as handle:
                return len(handle.read().split())

        with mock.patch.object(icons, "from_file", side_effect=Killed), \
                mock.patch.object(icons.sys, "executable", bad):
            self.assertRaises(Killed, self.run_once, self.install)
            self.assertRaises(Killed, self.run_once)
            self.run_once()
            ident, = self.there().values()
            with mock.patch.object(icons, "from_file", return_value={}):
                self.assertEqual(self.icons_there(), self.own_icon()[1])
            self.assertEqual(calls(), 1)
            for _ in range(3):              # not at each start
                self.run_once()
            self.assertEqual(calls(), 1)
            record = self.record(ident)
            self.assertGreater(record["failed"], 0)
            record["failed"] -= records.AGAIN + 9
            records.Store().save(record)
            self.run_once()                 # the next day, no better
            self.assertEqual(calls(), 2)
            record = self.record(ident)
            record["failed"] -= records.AGAIN + 9
            records.Store().save(record)
        self.run_once()
        self.assertEqual(self.icons_there(), self.own_icon()[0])
        self.assertNotIn("failed", self.record(ident))

    def test_the_process_for_an_icon_has_limits(self):
        self.install()
        words = None, self.drive + "/Quest/QUEST.EXE", "windows", \
            "axp98-alpha-a-1"
        self.assertEqual(icons.files_apart(*words), icons.files(*words))
        with mock.patch.object(icons, "TIME", 0.001):
            self.assertEqual(icons.files_apart(*words), {})
        other = self.program_file(self.home + "/bin/other")
        for said in ("x", "[]", '{"32x32": "AAAA"}', '{"../x": ""}'):
            with open(other, "w", encoding="ascii") as out:
                out.write("#!/bin/sh\necho '%s'\n" % said)
            with mock.patch.object(icons.sys, "executable", other):
                self.assertEqual(icons.files_apart(*words), {}, said)

    def test_the_setting_is_written_under_the_lock(self):
        other = records.Store()
        with other.lock(), mock.patch.object(records, "WAIT", 0.1):
            self.assertEqual(self.command("ask")[0], 1)
        self.assertEqual(records.Store().setting(), "on")
        self.command("ask")
        self.assertEqual(records.Store().setting(), "ask")
        self.assertEqual(os.listdir(self.home + "/config/axp98"),
                         ["menu.ini"])

    def test_full_disk_and_folder_without_permission(self):
        with mock.patch.object(records.os, "fsync", side_effect=OSError(
                errno.ENOSPC, "full")):
            self.assertRaises(OSError, self.run_once, self.install)
        self.assertEqual(self.run_once(), [
            '"Quest" is in your menu now, under Utilities.'])

    def test_two_launchers_at_once(self):
        script = (
            "import sys; sys.path[:0] = %r\n"
            "from axp98menu import Menu, Watch\n"
            "menu = Menu('alpha', %r)\nmenu.begin()\n"
            "Watch(menu, 'alpha', %r, {}, '/x', lambda: True).finish()\n"
            "print(len(menu.news()))\n" % (
                [os.path.dirname(HERE)], self.launcher, self.drive))
        for number in range(6):
            self.install("Quest %d" % number, "Q%d" % number)
        runs = [subprocess.Popen([sys.executable, "-B", "-c", script],
                                 stdout=subprocess.PIPE, text=True)
                for _ in range(6)]
        said = [run.communicate()[0].strip() for run in runs]
        self.assertEqual(sorted(said), ["0"] * 5 + ["1"])
        self.assertEqual(len(self.there()), 6)

    def test_somebody_else_holds_the_lock(self):
        self.install()
        store = records.Store()
        with store.lock(), mock.patch.object(records, "WAIT", 0.1):
            self.assertRaises(records.Later, self.run_once, self.install)
        self.run_once()
        self.assertEqual(list(self.there()), ["Quest"])

    def test_damaged_and_later_records(self):
        self.run_once(self.install)
        ident = self.there()["Quest"]
        path = records.Store().place(ident)
        for damage in (b"", b"{", b"[]", b'{"id": 3}', b"\xff", b"[" * 99999,
                       json.dumps({**self.record(ident), "name": 5}).encode(),
                       json.dumps({**self.record(ident),
                                   "icon": ["x"]}).encode()):
            with open(path, "wb") as out:
                out.write(damage)
            self.run_once()
            self.assertEqual(self.there(), {"Quest": ident})
            self.assertEqual(self.record(ident)["name"], "Quest")
        later = json.dumps({"format": 2, "id": ident, "new": True})
        with open(path, "w", encoding="ascii") as out:
            out.write(later)
        self.run_once(lambda: shutil.rmtree(self.drive + "/Quest"))
        with open(path, encoding="ascii") as handle:
            self.assertEqual(handle.read(), later)
        self.assertEqual(self.there(), {"Quest": ident})

    def test_the_home_of_another_user(self):
        with mock.patch.object(records.os, "geteuid", return_value=12345):
            self.assertRaises(records.NotHere, self.run_once, self.install)
        self.assertFalse(os.path.exists(self.home + "/data"))

    def test_switched_off_and_test_builds(self):
        os.environ["AXP98_MENU"] = "off"
        self.assertEqual(self.run_once(self.install), [])
        del os.environ["AXP98_MENU"]
        self.assertEqual(self.run_once(menu=self.menu(test=True)), [])
        self.assertEqual(self.there(), {})
        os.environ["AXP98_MENU"] = "on"
        self.run_once(menu=self.menu(test=True))
        self.assertEqual(list(self.there()), ["Quest"])


class Single(Home):
    def one(self, name="QUEST.EXE", place="/games/"):
        path = self.home + place + name
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as out:
            out.write(b.pe(description="The Quest"))
        return self.menu().single(path, "ab" * 32)

    def test_one_program_without_a_setup(self):
        single = self.one()
        news = self.run_once(program=single["path"], single=dict(single))
        self.assertEqual(news, [
            '"The Quest" is in your menu now, under Utilities.'])
        ident = self.there()["The Quest"]
        self.assertEqual(ident, "axp98-alpha-quest-abababababab")
        self.assertNotIn("uninstall", self.text(ident))
        self.assertEqual(self.run_once(program=single["path"],
                                       single=dict(single)), [])
        os.unlink(single["path"])
        records.Store().save({**self.record(ident), "mount": self.home})
        self.assertEqual(self.run_once(), [])       # its drive is away
        self.assertIn("The Quest", self.there())
        moved = self.one(place="/other/")
        self.run_once(program=moved["path"], single=dict(moved))
        self.assertEqual(self.record(ident)["path"], moved["path"])
        copy = self.one(place="/third/")
        self.run_once(program=copy["path"], single=dict(copy))
        self.assertEqual(self.record(ident)["path"], moved["path"])

    def start(self, path, version=b""):
        """The user starts this file, and it ends well."""
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if version or not os.path.exists(path):
            with open(path, "wb") as out:
                out.write(b.pe(description="The Quest" + version.decode(),
                               filler=version))
        with open(path, "rb") as handle:
            digest = hashlib.sha256(handle.read()).hexdigest()
        single = self.menu().single(path, digest)
        self.run_once(program=path, single=dict(single))
        return single["id"]

    def test_a_new_version_and_a_new_name(self):
        path = self.home + "/games/QUEST.EXE"
        first = self.start(path, b" 1")
        self.assertEqual(self.start(path, b" 2"), first)
        self.assertEqual(self.there(), {"The Quest 2": first})
        os.rename(path, self.home + "/games/PLAY.EXE")
        self.assertEqual(self.start(self.home + "/games/PLAY.EXE"), first)
        self.assertEqual(self.there(), {"The Quest 2": first})
        self.assertEqual(self.record(first)["file"], "PLAY.EXE")
        # The first version, which once had this ID, is a program of its own.
        second = self.start(self.home + "/old/QUEST.EXE", b" 1")
        self.assertNotEqual(first, second)
        self.assertEqual(self.there(), {"The Quest 2": first,
                                        "The Quest 1": second})
        self.assertEqual(self.start(self.home + "/old/QUEST.EXE"), second)

    def test_a_deleted_program(self):
        first = self.start(self.home + "/games/QUEST.EXE", b" 1")
        os.unlink(self.home + "/games/QUEST.EXE")
        self.assertEqual(self.run_once(), [
            '"The Quest 1" is no longer in your menu.'])
        self.assertEqual(self.there(), {})
        self.assertEqual(self.start(self.home + "/games/QUEST.EXE", b" 1"),
                         first)
        self.assertEqual(list(self.there()), ["The Quest 1"])
        shutil.rmtree(self.home + "/games")
        record = self.record(first)
        self.assertEqual((record["mount"], record["drive"]),
                         records.drive_of(self.home + "/x"))
        records.Store().save({**record, "drive": "1"})
        self.run_once()                 # another stick is at its place
        records.Store().save(record)
        with mock.patch.object(records, "mounts", return_value={
                record["mount"]: "nfs4"}):
            self.run_once()             # it could take minutes to look there
        with mock.patch.object(records.os, "lstat",
                               side_effect=PermissionError):
            self.run_once()
        self.assertEqual(list(self.there()), ["The Quest 1"])
        self.run_once(lambda: self.start(self.home + "/games/QUEST.EXE"))
        self.assertEqual(list(self.there()), ["The Quest"])

    def test_added_by_hand_and_there_already(self):
        self.run_once(self.install)
        there = self.there()
        menu = self.menu()
        single = menu.single(self.drive + "/Quest/QUEST.EXE", "ab" * 32)
        self.assertTrue(menu.add(dict(single), force=True))
        self.assertEqual((self.there(), menu.news()), (there, []))
        self.command("hide", "Quest")
        self.assertTrue(menu.add(dict(single), force=True))
        self.assertEqual(self.there(), there)

    def test_nobody_can_be_asked(self):
        os.environ["AXP98_MENU"] = "ask"
        single = self.one()
        news = self.run_once(program=single["path"], single=dict(single),
                             ask=safe.question)
        self.assertEqual(len(news), 1)
        self.assertIn("axp98-menu show " + single["id"], news[0])
        self.assertEqual(self.there(), {})
        self.assertEqual(self.run_once(     # said once
            program=single["path"], single=dict(single), ask=safe.question),
            [])
        self.run_once(program=single["path"], single=dict(single),
                      ask=lambda name: True)    # now somebody is there
        self.assertEqual(list(self.there()), ["The Quest"])

    def test_nobody_could_be_asked_and_then_no_question(self):
        os.environ["AXP98_MENU"] = "ask"
        single = self.one()
        self.run_once(program=single["path"], single=dict(single),
                      ask=safe.question)
        os.environ["AXP98_MENU"] = "on"
        self.run_once(program=single["path"], single=dict(single))
        self.assertEqual(list(self.there()), ["The Quest"])

    def test_a_setup_gets_no_entry_for_itself(self):
        single = self.one("SETUP.EXE")
        self.run_once(self.install, single["path"], single=dict(single))
        self.assertEqual(list(self.there()), ["Quest"])

    def test_the_user_wants_to_be_asked(self):
        os.environ["AXP98_MENU"] = "ask"
        single, asked = self.one(), []

        def no(name):
            asked.append(name)
            return False

        for _ in range(2):
            self.run_once(program=single["path"], single=dict(single), ask=no)
        self.assertEqual((asked, self.there()), (["The Quest"], {}))
        self.assertEqual(self.command("show", "The Quest")[0], 0)
        self.assertEqual(list(self.there()), ["The Quest"])


class Safe(Home):
    """What the launchers use."""

    def part(self):
        return safe.Entries("alpha", self.launcher)

    def words(self, program="/cdrom/SETUP.EXE"):
        return "alpha", self.drive, {}, program, lambda: True

    def test_a_whole_run(self):
        entries = self.part()
        entries.begin(*self.words())
        self.install()
        entries.tick()
        entries.finish()
        self.assertEqual(len(entries.news()), 1)
        path = self.drive + "/Quest/QUEST.EXE"
        ident = self.there()["Quest"]
        self.assertEqual(entries.app_id(path, "ab" * 32), ident)
        self.assertEqual(entries.app_id("/x/OTHER.EXE", "ab" * 32),
                         "axp98-alpha-other-" + "ab" * 6)
        self.assertEqual(entries.find(ident)["name"], "Quest")

    def test_only_looking_writes_nothing(self):
        path = self.install()
        before = tree(self.home), sorted(os.listdir(self.home))
        entries = safe.Entries("alpha", self.launcher, look_only=True)
        entries.refresh(*self.words())
        entries.set_aside("alpha")
        entries.add(entries.menu.single(path, "ab" * 32), force=True)
        self.assertEqual((tree(self.home), sorted(os.listdir(self.home))),
                         before)

    def test_the_name_that_an_entry_will_have(self):
        entries = self.part()

        def title(number, folder):
            return {"id": "axp98-pc98-%d" % number, "kind": "title",
                    "name": "game", "named_by": "disk", "category": "Game",
                    "comment": "PC-98 title on disk images",
                    "path": "/x/%s/game.d88" % folder, "file": "game.d88",
                    "folder_name": folder, "drawing": "floppy"}
        entries = safe.Entries("pc98", self.launcher)
        for number, folder, name in ((1, "One", "game"),
                                     (2, "Two", "game (Two)")):
            self.assertEqual(entries.shown_name(title(number, folder)), name)
            entries.add(title(number, folder))
            self.assertEqual(entries.shown_name(title(number, folder)), name)
        self.assertEqual(set(self.there()), {"game", "game (Two)"})
        # Opened from another folder, where it would be called otherwise.
        entries.add({**title(1, "Three"), "name": "Star Saga"})
        self.assertEqual(set(self.there()), {"game", "game (Two)"})
        raw = os.fsdecode("夢の話".encode("cp932"))
        entries.add({**title(3, raw), "file": raw + " (1990).hdm",
                     "name": "game"})
        self.assertEqual(set(self.there()), {"game", "game (Two)",
                                             "game (夢の話)"})
        # The caller keeps what it gave, and can ask for the name after that.
        facts = title(2, "Two")
        entries.add(facts)
        self.assertEqual((facts, entries.shown_name(facts)),
                         (title(2, "Two"), "game (Two)"))
        entries.title_gone("axp98-pc98-3")
        entries.title_gone("axp98-pc98-1")
        entries.add({**title(1, "Three"), "name": "Star Saga"})
        self.assertEqual(set(self.there()), {"Star Saga", "game (Two)"})

    def test_no_error_gets_out(self):
        self.install()
        with mock.patch.object(records.os, "fsync", side_effect=OSError(
                errno.ENOSPC, "full")):
            entries = self.part()
            entries.begin(*self.words())
            entries.finish()
        self.assertEqual(entries.news(), [])
        with mock.patch.object(menu_part, "Menu", side_effect=KeyError), \
                mock.patch.object(safe, "Menu", side_effect=KeyError("x")):
            entries = self.part()
        entries.begin(*self.words())
        entries.tick()
        entries.finish(entries.single("/x", "ab" * 32))
        self.assertIsNone(entries.find("axp98-alpha-x-1"))
        self.assertFalse(entries.add({}))
        self.assertEqual((entries.set_aside("alpha"), entries.news()), (0, []))
        self.assertTrue(names.is_id(entries.app_id("/x/A.EXE", "ab" * 32)))
        self.assertIn("last-error.txt", self.command()[1])

    def test_places_where_files_do_not_stay(self):
        entries = self.part()
        path = Single.one(self)["path"]
        menu = entries.menu
        # The tests themselves can run in a temporary folder.
        with mock.patch.dict(os.environ, {"TMPDIR": "/nowhere"}), \
                mock.patch.object(menu_part, "PASSING", ()):
            self.assertTrue(entries.single(path, "ab" * 32))
            for name, folder in (("XDG_CACHE_HOME", self.home + "/games"),
                                 ("TMPDIR", self.home + "/games")):
                with mock.patch.dict(os.environ, {name: folder}):
                    self.assertIsNone(entries.single(path, "ab" * 32), name)
            for place, good in (
                    ("data/Trash/files", False), ("stick/Trash", True),
                    ("stick/.Trash-1000/files/games", False),
                    ("stick/.Trash/1000/files", False),
                    ("stick/.Trash-1000", True)):
                one = self.home + "/%s/A.EXE" % place
                os.makedirs(os.path.dirname(one), exist_ok=True)
                shutil.copy(path, one)
                self.assertEqual(bool(entries.single(one, "ab" * 32)), good,
                                 place)
        with mock.patch.dict(os.environ, {"TMPDIR": "/nowhere"}):
            for folder in ("/tmp", "/var/tmp", "/run"):
                self.assertIn(folder, menu_part.PASSING)
            with mock.patch.object(menu, "single", return_value={}), \
                    mock.patch.object(menu_part.os, "statvfs"):
                self.assertIsNone(menu.lasting("/run/user/1/A.EXE", "ab"))
                menu_part.os.statvfs.return_value.f_flag = 0
                self.assertEqual(menu.lasting(
                    "/run/media/me/STICK/A.EXE", "ab"), {})
            for name in ("SETUP.EXE", "UNINST.EXE", "MAZE.SCR"):
                path = Single.one(self, name)["path"]
                self.assertIsNone(entries.single(path, "ab" * 32), name)

    def test_an_entry_without_a_record(self):
        self.run_once(self.install)
        ident = self.there()["Quest"]
        os.unlink(records.Store().place(ident))
        entries = self.part()
        self.assertIsNone(entries.find(ident))
        entries.refresh(*self.words())
        self.assertEqual(entries.find(ident)["name"], "Quest")
        os.unlink(records.Store().place(ident))
        entries.forget(ident)
        self.assertEqual((self.there(), tree(self.icons)), ({}, {}))


class Command(Home):
    def test_the_help_promises_what_pc98run_can_do(self):
        """The pc98run of this folder has the option that `add` needs."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            command.main(["--help"])
        self.assertRegex(out.getvalue(), r"add FILE +put a program into the "
                         r"menu; also a disk image or folder\s+for PC-98\n")
        self.assertIn("--add", subprocess.run(
            [sys.executable, "-B", os.path.join(
                command.ROOT, "pc98run", "bin", "pc98run"), "--help"],
            check=True, capture_output=True, text=True).stdout)

    def test_list_hide_show_rename(self):
        self.assertIn("no programs", self.command()[1])
        self.run_once(self.install)
        ident = self.there()["Quest"]
        self.assertRegex(self.command()[1],
                         r"NAME +STATE +ID\nQuest +in the menu +" + ident)
        self.assertEqual(self.command("hide", "quest")[0], 0)
        self.assertEqual(self.there(), {})
        self.assertIn("hidden", self.command()[1])
        self.assertEqual(self.run_once(), [])
        self.assertEqual(self.command("rename", "Quest", "My\nQuest")[0], 0)
        self.assertEqual(self.command("show", "My Quest")[0], 0)
        self.assertEqual(self.there(), {"My Quest": ident})
        self.run_once(lambda: shutil.rmtree(self.drive + "/Quest"))
        self.run_once(self.install)
        self.assertEqual(self.there(), {"My Quest": ident})

    def test_wrong_words_change_nothing(self):
        self.run_once(self.install)
        self.run_once(lambda: self.install("Quest", "Q2", "Two"))
        before = tree(self.home)
        for words, code in ((["hide", "Nothing"], 1), (["hide"], 2),
                            (["dance"], 2), (["rename", "Quest"], 2),
                            (["rename", "Quest", "\1"], 1),
                            (["hide", "../../x"], 1),
                            (["add", self.home + "/none"], 1)):
            self.assertEqual(self.command(*words)[0], code, words)
        self.assertEqual(tree(self.home), before)

    def test_one_blocked_entry_does_not_stop_the_others(self):
        for number in range(3):
            self.run_once(lambda: self.install("Quest %d" % number,
                                               "Q%d" % number))
        idents = self.there()
        self.command("off")
        blocked = os.path.join(self.entries, idents["Quest 0"] + ".desktop")
        with open(blocked, "w", encoding="ascii") as out:
            out.write("[Desktop Entry]\nName=Theirs\n")
        code, said = self.command("on")
        self.assertEqual((code, "Quest 0" in said), (1, True))
        self.assertEqual(set(self.there()), {"Theirs", "Quest 1", "Quest 2"})
        self.command("hide", "Quest 1")
        self.command("hide", "Quest 2")
        code, said = self.command("show", "all")
        self.assertEqual(code, 1)
        self.assertIn("2 entries are in the menu again", said)
        self.assertEqual(set(self.there()), {"Theirs", "Quest 1", "Quest 2"})
        self.assertIn("blocked", self.command()[1])

    def test_a_name_that_fits_twice(self):
        self.run_once(self.install)
        self.run_once(lambda: self.install("Quest", "Q2", "Two"))
        for ident in self.there().values():
            self.assertEqual(self.command("rename", ident, "Same")[0], 0)
        code, said = self.command("hide", "Same")
        self.assertEqual((code, said.count("axp98-alpha-quest-")), (1, 2))
        self.assertEqual(len(os.listdir(self.entries)), 2)

    def test_off_and_on(self):
        self.run_once(self.install)
        self.command("off")
        self.assertEqual(self.there(), {})
        self.run_once(lambda: self.install("Other", "Other"))
        self.assertEqual(self.there(), {})
        self.assertIn("New entries: off", self.command()[1])
        self.command("on")
        self.assertEqual(list(self.there()), ["Quest"])
        self.run_once()
        self.assertEqual(set(self.there()), {"Quest", "Other"})

    def test_remove_calls_the_launcher(self):
        self.run_once(self.install)
        ident = self.there()["Quest"]
        with open(self.launcher, "w", encoding="ascii") as out:
            out.write('#!/bin/sh\necho "$@" >"$HOME/called"\nexit 7\n')
        self.assertEqual(self.command("remove", "Quest")[0], 7)
        with open(self.home + "/called", encoding="ascii") as handle:
            self.assertEqual(handle.read(), "--entry %s --uninstall\n" % ident)

    def test_a_pc98run_that_makes_no_entries(self):
        """The one of today does not know --add. A later one does."""
        disk, tools = self.file("GAME.HDM"), self.home + "/tools"
        path = self.program_file(tools + "/pc98run")
        with mock.patch.dict(os.environ, {"PATH": tools + ":/usr/bin"}), \
                mock.patch.dict(command.LAUNCHERS, {"pc98run": ()}):
            for text, code in (("usage: pc98run [--info]", 1),
                               ("usage: pc98run [--add] [--info]", 7)):
                with open(path, "w", encoding="ascii") as out:
                    out.write('#!/bin/sh\n[ "$1" = --help ] && echo "%s" && '
                              'exit\necho "$@" >"$HOME/called"\nexit 7\n'
                              % text)
                done = self.command("add", disk)
                self.assertEqual(done[0], code)
                self.assertEqual("does not make entries" in done[1],
                                 code == 1)
                self.assertEqual(os.path.exists(self.home + "/called"),
                                 code == 7)

    def test_missing_file_is_named(self):
        single = Single.one(self)
        self.run_once(program=single["path"], single=dict(single))
        os.unlink(single["path"])
        self.assertIn("file is missing", self.command()[1])
        self.assertIn("nothing to uninstall",
                      self.command("remove", "The Quest")[1])

    def test_dialogs_get_plain_text(self):
        tools = self.home + "/tools"
        self.program_file(tools + "/kdialog")
        with open(tools + "/kdialog", "w", encoding="ascii") as out:
            out.write('#!/bin/sh\nprintf "%s\\n" "$@" >"$HOME/said"\necho 2\n')
        with mock.patch.dict(os.environ, {"PATH": tools + ":/usr/bin",
                                          "DISPLAY": ":nothing"}), \
                mock.patch.object(dialog, "terminal", return_value=False):
            self.assertEqual(dialog.choose("<b>x</b>", ["a", "\\n"]), 1)
            with open(self.home + "/said", encoding="ascii") as handle:
                self.assertEqual(handle.read().splitlines()[-1], "\\n")
            self.assertEqual(dialog.choose("x", ["-X.EXE", "--help"]), 1)
            with open(self.home + "/said", encoding="ascii") as handle:
                # Behind this sign kdialog takes nothing for an option.
                self.assertEqual(handle.read().splitlines()[-5:], [
                    "--", "1", "-X.EXE", "2", "--help"])
            self.assertTrue(dialog.confirm("a", "Yes"))
            self.assertTrue(dialog.can_ask())
            os.rename(tools + "/kdialog", tools + "/zenity")
            with mock.patch.object(dialog, "_tool", return_value="zenity"):
                self.assertEqual(dialog.choose("x", ["-X.EXE", "b"]), 1)
            with open(self.home + "/said", encoding="ascii") as handle:
                # It would show a "--" as a row.
                self.assertEqual(handle.read().splitlines()[-5:], [
                    "--height=320", "1", " -X.EXE", "2", "b"])
        self.assertEqual(dialog.choose("x", ["a"]), None)
        self.assertEqual((dialog.confirm("x", "Yes"), dialog.can_ask()),
                         (None, False))

    def test_a_desktop_that_takes_no_notification(self):
        """It costs some seconds once, and the text still stands somewhere."""
        tools = self.home + "/tools"
        self.program_file(tools + "/notify-send")
        with open(tools + "/notify-send", "w", encoding="ascii") as out:
            out.write('#!/bin/sh\necho x >>"$HOME/said"\nexec sleep 20\n')
        self.addCleanup(dialog._silent.clear)
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"PATH": tools + ":/usr/bin",
                                          "DISPLAY": ":nothing"}), \
                mock.patch.object(dialog, "terminal", return_value=False), \
                mock.patch.object(dialog, "PATIENCE", 0.5), \
                contextlib.redirect_stderr(err):
            start = time.monotonic()
            dialog.note("one")
            dialog.note("two")
            self.assertLess(time.monotonic() - start, 10)
            with open(self.home + "/said", encoding="ascii") as handle:
                self.assertEqual(handle.read(), "x\n")
            dialog._silent.clear()
            with open(tools + "/notify-send", "w", encoding="ascii") as out:
                out.write("#!/bin/sh\nexit 1\n")
            dialog.note("three")
            with open(tools + "/notify-send", "w", encoding="ascii") as out:
                out.write("#!/bin/sh\nexit 0\n")
            dialog.note("four")
        self.assertEqual(err.getvalue(),
                         "axp98: one\naxp98: two\naxp98: three\n")


if __name__ == "__main__":
    unittest.main()
