# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""pc98run with the real emulators and the free test disks: open, change the
disk, save, close, start again, find the entry in the menu, start it as a
desktop does, uninstall.

Only for the closed box: see emulators.sh in this folder. The desktop is asked
which windows there are, and it gets the keys and clicks of a person. What was
saved is read from the private copies."""

import glob
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(TOP, "alpha", "tests", "sessions"))
SESSION = os.environ.get("AXP98_SESSION", "")
if SESSION:
    import desk

RUN = os.path.join(TOP, "pc98run", "bin", "pc98run")
DATA = os.environ.get("XDG_DATA_HOME", "")
TITLES = os.path.join(DATA, "pc98run", "titles")
APPS = os.path.join(DATA, "applications")
PICTURES = "/work/pictures"
GAMES = "/tmp/games"
NUMBER = 2 * 8 * 1024 + 16          # where drives.asm keeps its number

# A DOS program that saves: each start makes its file one letter longer.
SAVER = """
        bits 16
        org 0x100
        mov ax, 0x3D02
        mov dx, file
        int 0x21
        jnc .open
        mov ah, 0x3C
        xor cx, cx
        mov dx, file
        int 0x21
.open:  mov bx, ax
        mov ax, 0x4202
        xor cx, cx
        xor dx, dx
        int 0x21
        mov ah, 0x40
        mov cx, 1
        mov dx, file
        int 0x21
        mov ah, 0x3E
        int 0x21
        mov ah, 9
        mov dx, text
        int 0x21
        mov ah, 8
        int 0x21
        mov ax, 0x4C00
        int 0x21
file    db "SAVE.DAT", 0
text    db "Saved. Any key ends this program.$"
"""


def until(test, seconds, what):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = test()
        if found:
            return found
        time.sleep(0.1)
    raise AssertionError("%s in %d seconds; windows: %s" % (
        what, seconds, [one["title"] for one in desk.windows()]))


def sums(folder):
    out = {}
    for path in glob.glob(folder + "/**", recursive=True):
        if os.path.isfile(path):
            with open(path, "rb") as handle:
                out[path] = hashlib.sha256(handle.read()).hexdigest()
    return out


def entries():
    return glob.glob(APPS + "/*.desktop")


def number(path):
    """The number that the test program has saved on this disk."""
    with open(path, "rb") as handle:
        handle.seek(NUMBER)
        return int.from_bytes(handle.read(2), "little")


@unittest.skipUnless(SESSION, "only in the closed box, see emulators.sh")
class Case(unittest.TestCase):
    def setUp(self):
        for path in (GAMES, DATA, os.environ["XDG_CONFIG_HOME"] + "/pc98run"):
            shutil.rmtree(path, ignore_errors=True)
        os.makedirs(DATA)
        self.started = []
        self.addCleanup(self.end_all)

    def end_all(self):
        for process in self.started:
            if process.poll() is None:
                process.terminate()
                process.wait(20)

    def needs(self, program):
        if not shutil.which(program):
            self.skipTest(program + " is not installed")

    def picture(self, name):
        desk.shot("%s/%s-%s.png" % (PICTURES, SESSION, name))

    def disks(self, folder, *names):
        """Free test disks in a folder with the name of a title."""
        folder = os.path.join(GAMES, folder)
        subprocess.run([sys.executable, "-B", os.path.join(
            TOP, "tests", "pc98", "disks", "build.py"), folder, *names],
            check=True, stdout=subprocess.DEVNULL)
        return folder

    # ---- what a person does

    def open(self, *words):
        """pc98run as a file manager starts it: nobody has a terminal."""
        log = open("/tmp/log-%d.txt" % len(self.started), "w+b")
        self.addCleanup(log.close)
        process = subprocess.Popen([RUN, *words], stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=log)
        process.log = log.name
        self.started.append(process)
        return process

    def said(self, process):
        with open(process.log, encoding="utf-8", errors="replace") as handle:
            return "".join(line for line in handle if line.startswith(
                "pc98run: "))

    def window(self, name):
        """The window of the emulator. Its class is asked, because the title
        also names the disks."""
        def found():
            return [one for one in desk.windows() if name in one["title"] and
                    "pc98" in one["class"]]
        return until(found, 40, "no window")[0]

    def press_until(self, key, test, what):
        """The emulated computer takes a while to start, and it does not hear
        keys before that."""
        def pressed():
            desk.key(key)
            time.sleep(0.8)
            return test()
        until(pressed, 60, what)

    def close(self, process, name):
        window = self.window(name)
        if SESSION == "x11":
            subprocess.run(["xdotool", "windowquit", window["id"]],
                           check=True)
        else:
            desk.wayfire("window-rules/close-view", id=window["id"])
        until(lambda: not [one for one in desk.windows()
                           if "pc98" in one["class"]], 20, "still a window")
        if process:
            self.assertEqual(process.wait(20), 0, self.said(process))

    def from_the_menu(self, entry, name):
        """gio launch reads the entry as a desktop does."""
        subprocess.run(["gio", "launch", entry], check=True, cwd="/",
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        window = self.window(name)
        self.assertEqual(window["class"], os.path.basename(entry)[:-8])
        return window

    def the_entry(self, name):
        entry, = until(entries, 30, "no entry")
        said = subprocess.run(["desktop-file-validate", entry], check=True,
                              capture_output=True, text=True)
        self.assertEqual(said.stdout + said.stderr, "")
        with open(entry, encoding="utf-8") as handle:
            self.assertIn("\nName=%s\n" % name, handle.read())
        return entry

    def uninstall(self, entry, name="uninstall"):
        """The action of the entry, and the question before it."""
        with open(entry, encoding="utf-8") as handle:
            action = handle.read().split("[Desktop Action uninstall]")[1]
        words = re.search("^Exec=(.*)$", action, re.M).group(1).split()
        for key, code, left in (("Escape", 3, 1), ("Return", 0, 0)):
            process = subprocess.Popen(words, stdin=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL)
            self.started.append(process)
            until(desk.windows, 30, "no question")
            time.sleep(1.5)
            self.picture(name)
            desk.key(key)
            self.assertEqual(process.wait(30), code)
            self.assertEqual(len(entries()), left)
        ident = os.path.basename(entry)[:-8]
        self.assertEqual(glob.glob("%s/icons/hicolor/*/apps/%s*" % (
            DATA, ident)), [])
        self.assertFalse(os.path.exists(DATA + "/axp98/menu/last-error.txt"))
        kept, = glob.glob(TITLES + "/.removed-*/" + ident[len("axp98-pc98-"):])
        return kept


class Disks(Case):
    """Three disks. The program on them adds one to a number on the disk in
    drive 1 or 2 when the key 1 or 2 is pressed."""

    def change_disk(self, engine, window):
        """Put the last disk into drive 1, as pc98run explains it."""
        if engine == "dosbox-x":
            desk.key("F12+o")
            desk.key("F12+o")
            return
        # Neko Project: menu FDD, Drive 1, Open, then the name of the file
        left, top = window["client"][:2]
        desk.click(left + 137, top + 14)
        time.sleep(0.5)
        self.picture(engine + "-menu")
        for key in ("Down", "Right", "Return"):
            desk.key(key)
            time.sleep(0.4)
        until(lambda: len(desk.windows()) > 1, 10, "no window for files")
        time.sleep(1)
        self.picture(engine + "-files")
        desk.key("End")
        desk.key("Return")
        until(lambda: len(desk.windows()) == 1, 10, "the window for files "
              "stays")

    def whole_way(self, engine):
        self.needs(engine)
        folder = self.disks("Moon Drives", "drives-a", "drives-b", "drives-c")
        before, begun = sums(folder), time.monotonic()
        first = self.open("--engine", engine, "--remember",
                          folder + "/drives-a.hdm")
        window = self.window("Moon Drives")
        self.assertEqual(entries(), [])
        copies = ["%s/%s/media/Disk %02d - drives-%s.hdm" % (
            TITLES, os.listdir(TITLES)[0] if os.listdir(TITLES)[0][0] != "."
            else os.listdir(TITLES)[1], number, letter)
            for number, letter in enumerate("abc", 1)]
        self.press_until("1", lambda: number(copies[0]), "nothing was saved")
        entry = self.the_entry("Moon Drives")
        self.assertGreater(time.monotonic() - begun, 10)
        self.picture(engine + "-first")
        self.change_disk(engine, window)
        self.press_until("1", lambda: number(copies[2]), "the disk was not "
                         "changed")
        self.picture(engine + "-third-disk")
        self.close(first, "Moon Drives")
        self.assertIn('"Moon Drives" is in your menu now', self.said(first))
        self.assertNotIn("pc98play", self.said(first))
        saved = number(copies[0]), number(copies[2])

        second = self.open(folder + "/drives-a.hdm")
        self.window("Moon Drives")
        self.press_until("1", lambda: number(copies[0]) > saved[0],
                         "nothing was saved at the second start")
        self.close(second, "Moon Drives")
        self.assertNotIn("menu now", self.said(second))
        self.assertEqual(number(copies[2]), saved[1])
        self.assertEqual(sums(folder), before)   # the originals

        shutil.rmtree(GAMES)
        saved = number(copies[0])
        self.from_the_menu(entry, "Moon Drives")
        self.press_until("1", lambda: number(copies[0]) > saved,
                         "nothing was saved after the start from the menu")
        self.picture(engine + "-from-the-menu")
        self.close(None, "Moon Drives")
        saved = number(copies[0])
        kept = self.uninstall(entry)
        self.assertEqual(number(os.path.join(
            kept, "media", "Disk 01 - drives-a.hdm")), saved)

    def test_the_save_goes_from_one_emulator_to_the_next(self):
        engines = [name for name in ("xnp21kai", "dosbox-x", "xnp2")
                   if shutil.which(name)]
        if len(engines) < 2:
            self.skipTest("fewer than two emulators are installed")
        folder = self.disks("Moon Drives", "drives-a")
        saved, disk = 0, TITLES + "/*/media/*.hdm"
        for engine in engines + engines[:1]:
            process = self.open("--engine", engine, folder + "/drives-a.hdm")
            self.window("drives-a")
            copy, = glob.glob(disk)
            self.assertEqual(number(copy), saved)
            self.press_until("1", lambda: number(copy) > saved,
                             engine + " has saved nothing")
            self.close(process, "drives-a")
            saved = number(copy)

    def test_xnp21kai(self):
        self.whole_way("xnp21kai")

    def test_xnp2(self):
        self.whole_way("xnp2")

    def test_dosbox_x(self):
        self.whole_way("dosbox-x")


class OneFile(Case):
    def whole_way(self, engine):
        """A hard disk image: start, entry, start from the entry. Its own name
        says more than that of the folder."""
        self.needs(engine)
        path, = glob.glob(self.disks("Star Disk", "hard-310") + "/*")
        before = sums(GAMES)
        first = self.open("--engine", engine, "--remember", path)
        self.window("hard-310")
        entry = self.the_entry("hard-310")
        time.sleep(3)
        self.picture(engine + "-hard-disk")
        self.close(first, "")
        self.assertEqual(sums(GAMES), before)
        shutil.rmtree(GAMES)
        self.from_the_menu(entry, "")
        time.sleep(3)
        self.close(None, "")
        self.uninstall(entry)

    def test_a_hard_disk_in_xnp21kai(self):
        self.whole_way("xnp21kai")

    def test_a_hard_disk_in_dosbox_x(self):
        self.whole_way("dosbox-x")

    def saver(self):
        """A folder with a small program that makes SAVE.DAT one byte longer
        at each start."""
        self.needs("dosbox-x")
        folder = GAMES + "/Small Saver"
        os.makedirs(folder)
        with open("/tmp/saver.asm", "w", encoding="ascii") as out:
            out.write(SAVER)
        subprocess.run(["nasm", "-f", "bin", "-o", folder + "/SAVER.COM",
                        "/tmp/saver.asm"], check=True)
        return folder

    def test_a_folder_that_the_title_saves_into(self):
        """An exact copy of it is not changed, and when the folder has moved,
        only Yes lets the title save there."""
        one = self.saver()
        two = one + " of yesterday"

        def size(folder):
            found = glob.glob(folder + "/SAVE.DAT")
            return os.path.getsize(found[0]) if found else 0

        def start(folder, *words, answer=()):
            before, process = size(folder), self.open(*words)
            if answer:
                until(desk.windows, 30, "no question")
                time.sleep(1.5)
                self.picture("folder-moved-question")
                for key in answer:
                    desk.key(key)
                    time.sleep(0.5)
            until(lambda: size(folder) == before + 1, 30, "nothing was saved "
                  "into " + folder)
            time.sleep(1)
            desk.key("Return")
            self.assertEqual(process.wait(20), 0, self.said(process))
            return self.said(process)

        start(one, "--saves", "original", "--remember", "--platform", "pc98",
              one)
        entry = self.the_entry("Small Saver")
        shutil.copytree(one, two)
        before = sums(GAMES)
        self.assertIn(two + " is not the folder that this title saves into",
                      start(TITLES + "/*/drive_c", two))
        self.assertEqual(sums(GAMES), before)
        start(one, one)
        os.makedirs(GAMES + "/Moved")
        moved = shutil.move(one, GAMES + "/Moved")
        before = sums(GAMES)
        # The first choice is No.
        start(TITLES + "/*/drive_c", moved, answer=("Down", "Up", "Return"))
        self.assertEqual(sums(GAMES), before)
        start(moved, moved, answer=("Down", "Return"))
        start(moved, "--entry", os.path.basename(entry)[:-8])
        self.assertEqual((size(moved), size(two)), (4, 1))

    def test_a_program_in_a_folder(self):
        """DOSBox-X brings its own DOS. The save goes into the copy."""
        folder = self.saver()
        before = sums(GAMES)

        def size():
            found = glob.glob(TITLES + "/*/drive_c/SAVE.DAT")
            return os.path.getsize(found[0]) if found else 0

        first = self.open("--platform", "pc98", folder + "/SAVER.COM")
        self.window("Small Saver")
        until(size, 30, "nothing was saved")
        entry = self.the_entry("Small Saver")
        self.picture("folder")
        desk.key("Return")                       # the program ends, and with
        self.assertEqual(first.wait(20), 0)      # it the emulator
        self.assertEqual((size(), sums(GAMES)), (1, before))
        shutil.rmtree(GAMES)
        self.from_the_menu(entry, "Small Saver")
        until(lambda: size() == 2, 30, "nothing was saved from the menu")
        desk.key("Return")
        until(lambda: not desk.windows(), 20, "still a window")
        self.assertTrue(os.path.exists(self.uninstall(entry) +
                                       "/drive_c/SAVE.DAT"))


class Windows(Case):
    """Somebody clicked a file, and there is no terminal to read or answer
    in. Each of the three programs that can show a window does it alone."""

    def only(self, way):
        """From now on pc98run finds no other program that shows windows."""
        others = {"PySide6", "kdialog", "zenity"} - {way}
        programs = "/tmp/only-" + way
        shutil.rmtree(programs, ignore_errors=True)
        os.makedirs(programs + "/lib/PySide6")
        for name in os.listdir("/usr/bin"):
            if name not in others:
                os.symlink("/usr/bin/" + name, programs + "/" + name)
        with open(programs + "/lib/PySide6/__init__.py", "w",
                  encoding="ascii") as out:
            out.write("raise ImportError\n")
        more = {} if way == "PySide6" else {"PYTHONPATH": programs + "/lib"}
        patch = mock.patch.dict(os.environ, {"PATH": programs, **more})
        patch.start()
        self.addCleanup(patch.stop)

    def whole_way(self, way):
        self.only(way)
        os.makedirs(GAMES + "/Two Programs")
        with open(GAMES + "/broken.d88", "wb") as out:
            out.write(b"no disk")
        process = self.open(GAMES + "/broken.d88")
        until(desk.windows, 30, "no message")
        time.sleep(1.5)
        self.picture(way + "-message")
        self.assertIsNone(process.poll())
        desk.key("Return")
        self.assertEqual(process.wait(20), 4)
        self.assertIn("broken.d88", self.said(process))

        self.needs("dosbox-x")
        for name in ("NORTH.COM", "SOUTH.COM"):
            with open(GAMES + "/Two Programs/" + name, "wb") as out:
                out.write(b"\xB4\x08\xCD\x21\xCD\x20")   # wait for a key
        for keys, code in ((("Escape",), 3), (("Down", "Return"), None)):
            process = self.open("--platform", "pc98", GAMES + "/Two Programs")
            until(desk.windows, 30, "no question")
            time.sleep(1.5)
            self.picture(way + "-question")
            for key in keys:
                desk.key(key)
                time.sleep(0.5)
            if code:
                self.assertEqual(process.wait(20), code)
        self.window("Two Programs")
        config, = glob.glob(TITLES + "/*/engine-dosbox-x/dosbox-x.conf")
        with open(config, encoding="utf-8") as handle:
            self.assertIn("\nSOUTH.COM\n", handle.read())
        entry = self.the_entry("Two Programs")
        self.close(None, "Two Programs")
        self.uninstall(entry, way + "-uninstall")

    def moved_disks(self, way):
        """A title that saves into the disk of the user, and the disk was
        moved. A backup of it looks the same, so only Yes may change it."""
        self.only(way)
        engine = next(filter(shutil.which, ("xnp21kai", "dosbox-x", "xnp2")),
                      None) or self.skipTest("no emulator is installed")

        def save(path):
            """Save in the running title, and end it. Returns the number."""
            before = number(path)
            self.press_until("1", lambda: number(path) > before,
                             "nothing was saved into " + path)
            self.close(None, "")
            return number(path)

        disk = self.disks("Moon Drives", "drives-a") + "/drives-a.hdm"
        first = self.open("--engine", engine, "--saves", "original",
                          "--remember", disk)
        self.window("")
        entry, = until(entries, 30, "no entry")
        saved = save(disk)
        self.assertEqual(first.wait(20), 0)
        self.assertEqual(glob.glob(TITLES + "/*/media/*"), [])
        os.makedirs(GAMES + "/Moved")
        moved = shutil.move(disk, GAMES + "/Moved")

        ident = os.path.basename(entry)[:-8]
        process = self.open("--entry", ident)
        until(desk.windows, 30, "no message")
        time.sleep(1.5)
        self.picture(way + "-moved-entry")
        desk.key("Return")
        self.assertEqual(process.wait(20), 4)
        self.assertIn(disk + " is not there", self.said(process))

        # Nothing, No, and Yes. The first choice is the one that changes
        # nothing.
        for keys in ("Escape",), ("Down", "Up", "Return"), ("Down", "Return"):
            process = self.open(moved)
            until(desk.windows, 30, "no question")
            time.sleep(1.5)
            self.picture(way + "-moved-question")
            for key in keys:
                desk.key(key)
                time.sleep(0.5)
            if keys[0] == "Escape":
                self.assertEqual(process.wait(20), 3)
                continue
            self.window("")
            if "Up" in keys:
                copy, = glob.glob(TITLES + "/*/media/*")
                self.assertGreater(save(copy), saved)
                self.assertEqual(number(moved), saved)
            else:
                saved = save(moved)
            self.assertEqual(process.wait(20), 0)
        self.from_the_menu(entry, "")
        self.assertGreater(save(moved), saved)

    def pyside6(self):
        if importlib.util.find_spec("PySide6") is None:
            self.skipTest("PySide6 is not installed")
        return "PySide6"

    def test_pyside6(self):
        self.whole_way(self.pyside6())

    def test_kdialog(self):
        self.needs("kdialog")
        self.whole_way("kdialog")

    def test_zenity(self):
        self.needs("zenity")
        self.whole_way("zenity")

    def test_moved_disks_with_pyside6(self):
        self.moved_disks(self.pyside6())

    def test_moved_disks_with_kdialog(self):
        self.needs("kdialog")
        self.moved_disks("kdialog")

    def test_moved_disks_with_zenity(self):
        self.needs("zenity")
        self.moved_disks("zenity")


if __name__ == "__main__":
    unittest.main(verbosity=2)
