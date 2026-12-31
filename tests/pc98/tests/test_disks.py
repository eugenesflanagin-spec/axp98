#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""The free test disks: built twice, read by the launcher and by mtools, and
started in neetan-auto on all three machines.

Needs nasm. The runs need NEETAN_AUTO=/path/of/neetan-auto (the test runner of
an unchanged Neetan at commit fe9cca4) and are skipped without it.

With AXP98_EMULATOR=xnp21kai the disks are also started in this installed
emulator, by pc98run on a private screen, and must look the same as in Neetan.
That takes about two minutes and needs Xvfb, metacity, xdotool and ImageMagick.
"""

import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
for folder in ("tests/pc98/disks", "tests/pc98/judge", "tests/pc98/yardstick",
               "pc98run/src"):
    sys.path.insert(0, os.path.join(TOP, folder))

import build                                                # noqa: E402
import headless                                             # noqa: E402
from pc98run import detect                                  # noqa: E402

RUNNER = os.environ.get("NEETAN_AUTO", "")
EMULATOR = os.environ.get("AXP98_EMULATOR", "")


@unittest.skipUnless(shutil.which("nasm"), "nasm is missing")
class Disks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = folder.name
        cls.images = build.build(os.path.join(cls.folder, "images"))

    def data(self, name):
        with open(self.images[name], "rb") as source:
            return source.read()


class Images(Disks):
    def test_two_builds_are_equal(self):
        again = build.build(os.path.join(self.folder, "again"))
        for name, path in again.items():
            with open(path, "rb") as source:
                self.assertEqual(source.read(), self.data(name), name)

    def test_sizes(self):
        for name in build.FLOPPIES:
            self.assertEqual(len(self.data(name)), 1261568, name)
        for name, (sector, cylinders, heads, sectors, _) in \
                build.HARD_DISKS.items():
            data = self.data(name)
            size = sector * cylinders * heads * sectors
            self.assertEqual(len(data), 4096 + size)
            self.assertEqual(struct.unpack_from("<8I", data), (
                0, 0, 4096, size, sector, sectors, heads, cylinders))

    def test_the_launcher_would_start_them(self):
        for name, path in self.images.items():
            report = detect.image(path)
            kind = [disk.start for disk in report.disks]
            wanted = "data" if name in ("blank", "fault-back") else \
                "dos" if name in build.HARD_DISKS else "loader"
            self.assertEqual(kind, [wanted], name)

    @unittest.skipUnless(shutil.which("mtype"), "mtools are missing")
    def test_an_independent_reader_reads_the_volumes(self):
        for name, (sector, _, heads, sectors, _) in build.HARD_DISKS.items():
            place = 4096 + sector * heads * sectors
            for file in ("READ_ME.TXT", "IO.SYS"):
                text = subprocess.run(
                    ["mtype", "-i", "%s@@%d" % (self.images[name], place),
                     "::" + file], capture_output=True, check=True,
                    env={"PATH": "/usr/bin:/bin", "MTOOLSRC": "/dev/null"})
                self.assertIn(b"for the tests of axp98", text.stdout)


class Playing(Disks):
    def play(self, names, events, speed="normal", kind="floppy", own=""):
        """{second: text screen}, output of the runner. `own` is a script that
        takes the place of yard.scm."""
        work = tempfile.mkdtemp(dir=self.folder)
        for name in names:
            os.link(self.images[name],
                    os.path.join(work, build.file_name(name)))
        word = "floppy" if kind == "floppy" else "hdd"
        put = " ".join('(%s %d "%s")' % (word, n, build.file_name(name))
                       for n, name in enumerate(names[:2]))
        with open(os.path.join(TOP, "tests/pc98/yardstick/yard.scm"),
                  encoding="utf-8") as source:
            script = source.read()
        script += "(yard '%s '((boot-device . %s) (media . (%s))) '(%s))\n" % (
            kind, "fdd1" if word == "floppy" else "hdd1", put, events)
        with open(os.path.join(work, "run.scm"), "w", encoding="utf-8") as out:
            out.write(own or script)
        self.out = os.path.join(work, "out")
        os.makedirs(self.out)
        done = subprocess.run(
            [RUNNER, "run", os.path.join(work, "run.scm"), "--artifacts",
             self.out, "--", speed],
            env=headless.private_environment(os.path.join(work, "base"), ""),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        texts = {}
        for name in os.listdir(self.out):
            if name.endswith(".txt"):
                with open(os.path.join(self.out, name),
                          encoding="utf-8") as source:
                    texts[int(name[:4])] = source.read().splitlines()
        return texts, done.stdout.decode("utf-8", "replace")


@unittest.skipUnless(RUNNER, "NEETAN_AUTO does not name neetan-auto")
class InNeetan(Playing):
    def test_text_on_all_machines(self):
        for speed in ("slow", "normal", "fast"):
            with self.subTest(speed):
                texts, _ = self.play(
                    ["text"], "(5 shot) (6 key return) (7 shot)", speed)
                self.assertEqual(texts[5][0], "axp98 test disk: text")
                self.assertEqual(texts[5][5], "日本語の文字")
                self.assertEqual(texts[5][24], "Press a key")
                self.assertEqual(texts[7][24], "Key 1C0D")

    def test_colour_leads_through_four_pictures(self):
        from PIL import Image
        for speed in ("slow", "normal", "fast"):
            with self.subTest(speed):
                texts, _ = self.play(["colour"], "(4 shot) (5 key a) (8 shot) "
                                     "(9 key a) (12 shot) (13 key a) (16 shot)",
                                     speed)
                self.assertEqual(
                    [texts[n][0][24:].strip() for n in (4, 8, 12, 16)],
                    ["1, 16 colours", "2, GRCG", "3, 8 colours, 640 x 200",
                     "4, EGC"])
                with Image.open(os.path.join(self.out, "0004.png")) as shot:
                    row = [shot.convert("RGB").getpixel((x, 200))
                           for x in range(20, 640, 40)]
                self.assertEqual(row[:9], [
                    (0, 0, 0), (0, 0, 255), (255, 0, 0), (255, 0, 255),
                    (0, 255, 0), (0, 255, 255), (255, 255, 0),
                    (255, 255, 255), (119, 119, 119)])
                self.assertEqual(len(set(row)), 16)

    def test_drives_see_a_change_and_keep_a_number(self):
        texts, _ = self.play(
            ["drives-a", "drives-b", "drives-c"],
            '(5 eject 1) (8 insert 1 "drives-c.hdm") (12 type "1") '
            '(14 type "1") (15 type "2") (17 shot)')
        self.assertIn("axp98 disk A", texts[17][2])
        self.assertIn("number 00002", texts[17][2])
        self.assertIn("axp98 disk C", texts[17][3])
        self.assertIn("number 00001", texts[17][3])
        self.assertEqual([line[7:] for line in texts[17][6:11]], [
            "drive 1  axp98 disk A", "drive 2  axp98 disk B",
            "drive 2  not ready", "drive 2  axp98 disk C", ""])

    def test_input_shows_characters(self):
        texts, _ = self.play(["input"], '(5 type "Hello 98") (8 key a 20) '
                             "(8.2 shot)")
        self.assertEqual(texts[8][3], "Hello 98a")

    def test_sound_counts_the_pictures(self):
        texts, _ = self.play(["sound"], '(5 shot) (6 type "2") (7 shot) '
                             "(17 shot)")
        count = {n: int(lines[2].split()[-1]) for n, lines in texts.items()}
        self.assertAlmostEqual((count[17] - count[7]) / 10, 56.42, delta=0.15)
        self.assertIn("FM", texts[5][3])
        self.assertIn("square wave", texts[7][3])

    def test_hard_disks(self):
        """Neetan refuses one size and counts the heads of another disk in its
        own way. So these images show whether the patches E8 and E9 work."""
        events = '(6 type "1") (7 type "1") (8 shot)'
        for name, kind, mark in (("hard-310", "sasi", "right"),
                                 ("hard-8-17", "ide", "right"),
                                 ("hard-4-17", "ide", "wrong")):
            with self.subTest(name):
                texts, _ = self.play([name], events, kind=kind)
                self.assertEqual(texts[8][7].split()[-1], mark)
                if mark == "right":
                    self.assertEqual(texts[8][8].split()[-1], "00002")
        texts, said = self.play(["hard-320"], events, kind="sasi")
        self.assertEqual(texts, {})
        self.assertIn("not a standard SASI geometry", said)

    def test_the_faults_fail_as_planned(self):
        for name, wanted in (
                ("halt", "this one stops"), ("black", ""),
                ("message", "Bad command or file name"),
                ("still", "Example Translation"), ("back", "ディスク")):
            with self.subTest(name):
                texts, _ = self.play(["fault-" + name], "(4 shot)")
                text = "\n".join(texts[4])
                self.assertIn(wanted, text)
                if not wanted:
                    self.assertEqual(text.strip(), "")

    def test_the_reset_disk_starts_again_and_again(self):
        _, said = self.play(["fault-reset"], "", own="""
(import (scheme base) (scheme write) (neetan automation 1) (neetan trace 1))
(call-with-machine '((model . pc9801ra) (boot-device . fdd1)
                     (media . ((floppy 0 "fault-reset.hdm"))))
  (lambda (machine)
    (do ((n 1 (+ n 1))) ((> n 3))
      (wait-for-event machine '((class . access)
        (data . ((space . cpu.main.io) (operation . write) (address . 240))))
        '((frames . 600)))
      (display "reset ") (display n) (newline)
      (run-frames! machine 1))
    (execution-result 'OK)))
""")
        self.assertIn("reset 3", said)


@unittest.skipUnless(RUNNER and EMULATOR,
                     "NEETAN_AUTO or AXP98_EMULATOR is not set")
class InAnInstalledEmulator(Playing):
    def test_every_disk_looks_the_same_there(self):
        import look
        for names, kind, second in (
                (["text"], "floppy", 5), (["colour"], "floppy", 4),
                (["input"], "floppy", 5), (["sound"], "floppy", 1),
                (["drives-a", "drives-b"], "floppy", 5),
                (["hard-310"], "sasi", 5), (["hard-8-17"], "ide", 5)):
            with self.subTest(names[0]):
                self.play(names, "(%d shot)" % second, kind=kind)
                wanted = look.load(os.path.join(self.out,
                                                "%04d.png" % second))
                base = tempfile.mkdtemp(dir=self.folder)
                os.makedirs(os.path.join(base, "home"))
                shots, code = headless.run(
                    [sys.executable, "-B", os.path.join(
                        TOP, "pc98run/bin/pc98run"), "--no-ask", "--engine",
                     EMULATOR, *(self.images[name] for name in names)],
                    [(14.0, "shot", "")], base, os.path.join(base, "shot"),
                    "metacity", folder=os.path.join(base, "home"))
                self.assertIsNone(code)
                screen = look.load(shots[0])
                left, top, right, bottom = look.find_area(screen, wanted)
                found = look.compare(screen[top:bottom, left:right], wanted)
                self.assertTrue(found.same, found)


if __name__ == "__main__":
    unittest.main()
