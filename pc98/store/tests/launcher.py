#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""The store and the launcher pc98run (0.1.1) work on the same titles, in turn and in both directions.

    AXP98_PROGRAMS=FOLDER-OF-THE-PROGRAMS python3 launcher.py

pc98run makes the titles here, in a home of its own. Its disks are built by its own tests, and a small stand-in takes
the place of the emulators. So this needs no original and starts no window.
"""

import json
import os
import shutil
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
LAUNCHER = os.path.join(HERE, *[os.pardir] * 3, "pc98run")
PROGRAMS = os.path.abspath(os.environ.get("AXP98_PROGRAMS", os.path.join(HERE, os.pardir, os.pardir, "target", "debug")))
sys.path[:0] = [os.path.join(LAUNCHER, "tests"), os.path.join(LAUNCHER, "src")]

import builders as b  # noqa: E402
import test_saves  # noqa: E402
from pc98run import images, manifest  # noqa: E402

PLACE = test_saves.PLACE


class Together(test_saves.Case):
    def store(self, *words, stdin=b"", code=0):
        done = subprocess.run([os.path.join(PROGRAMS, "pc98-store"), *words], input=stdin, capture_output=True)
        self.assertEqual(done.returncode, code, done.stderr.decode())
        return done.stdout.decode()

    def folder(self, title):
        return os.path.join(self.titles, title)

    def copy(self, original, *arguments):
        """The private copy of a floppy or a hard disk, from the list of the title."""
        title = self.title(*(arguments or (original,)))
        lines = [line for line in manifest.load(title).disks if line["source"] == original]
        self.assertEqual(len(lines), 1)
        return os.path.join(self.folder(title), "media", lines[0]["file"])

    def played(self, path, text):
        """The image as the machine leaves it."""
        data = bytearray(test_saves.read(path))
        data[PLACE:PLACE + len(text)] = text
        return bytes(data)

    def store_save(self, title, path, text, *first):
        self.store(*first, "save", self.folder(title), path, stdin=self.played(path, text))

    def sessions(self, title):
        return [line for line in self.store("list", self.folder(title)).splitlines() if line[:1].isdigit()]

    def list_of_disks(self, title):
        return test_saves.read(os.path.join(self.folder(title), "manifest.json"))

    def both_ways(self, disks):
        """pc98run makes the title, the store saves, an emulator of pc98run saves, the store goes back."""
        others = set(self.folders()) if os.path.isdir(self.titles) else set()
        self.start(*disks)
        title = self.title(*disks)
        copy = self.copy(disks[-1], *disks)
        before, originals = self.list_of_disks(title), [test_saves.read(disk) for disk in disks]

        self.store_save(title, copy, b"SAVED BY THE STORE")
        self.assertEqual(self.list_of_disks(title), before)
        self.unasked("--no-siblings", *reversed(disks))
        self.assertEqual(self.copy(disks[-1], "--no-siblings", *reversed(disks)), copy)
        self.assertSaved(copy, b"SAVED BY THE STORE")
        self.assertEqual(set(self.folders()) - others, {title})
        changed = manifest.load(title).changed()
        self.assertEqual([line["file"] for line in changed], [os.path.basename(copy)])

        # An emulator writes into the copy itself. The history does not change with it, and goes on.
        self.save(copy, b"SAVED BY AN EMULATOR")
        self.store_save(title, copy, b"SAVED BY THE STORE AGAIN")
        first, second = self.sessions(title)
        self.store("go-back", self.folder(title), second)
        self.assertSaved(copy, b"SAVED BY AN EMULATOR")
        self.store("go-back", self.folder(title), first)
        self.assertEqual(manifest.load(title).changed(), [])
        self.unasked(*disks)
        self.assertEqual([test_saves.read(disk) for disk in disks], originals)
        self.assertEqual(json.loads(self.list_of_disks(title))["disks"], json.loads(before)["disks"])
        return title, copy

    def test_floppies(self):
        for form, ending in ((bytes, ".hdm"), (b.d88, ".d88"), (b.fdi, ".fdi")):
            with self.subTest(ending):
                self.both_ways(self.set(folder="set" + ending[1:], form=form, ending=ending, marks={
                    name: ending + " disk " + name for name in "123"}))

    def test_hard_disk_with_4_heads_and_17_sectors(self):
        for form, ending in ((b.hdi, ".hdi"), (b.nhd, ".nhd")):
            with self.subTest(ending):
                body = b.hard_disk_body({"GAME.EXE": b"MZ" + ending.encode()}, heads=4, sectors=17, cylinders=80)
                self.assertGreater(len(body), PLACE + 100)
                disk = self.file("hard%s/game%s" % (ending, ending), form(body, heads=4, sectors=17, cylinders=80))
                _, copy = self.both_ways([disk])
                shape = images.open_image(copy).hard_disk
                self.assertEqual((shape.heads, shape.sectors), (4, 17))

    def test_every_key_of_the_list_stays(self):
        disks = self.set()
        self.start(*disks)
        title, copy = self.title(*disks), self.copy(disks[1], *disks)
        path = os.path.join(self.folder(title), "manifest.json")
        data = json.loads(self.list_of_disks(title))
        line = data["disks"][1]
        line.update(also=[{"source": disks[1] + ".other", "index": 0}], in_place=True, same_place=True,
                    unsure_sha256=["0" * 64], kept=["Disk 02 - old.hdm"], a_later_key={"x": [1, None]})
        data.update(chosen_for=[{"disks": ["1" * 64], "at": 5.5}], not_asked=["another title"], later=True)
        with open(path, "w", encoding="ascii") as out:
            json.dump(data, out)
        before = self.list_of_disks(title)
        kept = os.path.join(self.folder(title), "media", "Disk 02 - old.hdm")
        shutil.copy(copy, kept)
        self.store_save(title, copy, b"SAVED BY THE STORE")
        self.store_save(title, kept, b"THE OTHER ONE")
        self.store("go-back", self.folder(title), self.sessions(title)[0])
        self.store_save(title, copy, b"SAVED AGAIN")
        self.assertEqual(self.list_of_disks(title), before)
        loaded = manifest.load(title)
        self.assertEqual(loaded.data, data)
        self.assertSaved(copy, b"SAVED AGAIN")

    def test_original_in_place(self):
        disk = self.set(names="1")[0]
        self.start("--saves=original", disk)
        title = self.title("--saves=original", disk)
        before = test_saves.read(disk)
        self.assertEqual(self.store("save", self.folder(title), disk, stdin=self.played(disk, b"NO"), code=1), "")
        self.assertEqual(test_saves.read(disk), before)
        self.store_save(title, disk, b"SAVED IN PLACE", "--originals")
        self.assertSaved(disk, b"SAVED IN PLACE")
        self.start("--saves=original", disk)
        self.assertEqual(self.title("--saves=original", disk), title)
        self.store("--originals", "go-back", self.folder(title), self.sessions(title)[0])
        self.assertEqual(test_saves.read(disk), before)

    def test_what_the_store_leaves_beside_the_disks(self):
        """After a stop, an unfinished file can be in media. pc98run takes it for no disk."""
        disks = self.set()
        self.start(*disks)
        title, copy = self.title(*disks), self.copy(disks[0], *disks)
        self.store_save(title, copy, b"SAVED BY THE STORE")
        shutil.copy(copy, os.path.join(self.folder(title), "media", ".axp98-0123456789abcdef.part"))
        shutil.copy(copy, os.path.join(self.folder(title), "media", ".axp98-twin-1.part"))
        self.unasked(*disks)
        self.assertEqual(self.copy(disks[0], *disks), copy)
        self.assertSaved(copy, b"SAVED BY THE STORE")

    def test_reset_saves(self):
        """pc98run puts media aside and makes new copies. The way back to the saves of the store stays open."""
        disks = self.set()
        self.start(*disks)
        title, copy = self.title(*disks), self.copy(disks[1], *disks)
        self.store_save(title, copy, b"FIRST")
        self.store_save(title, copy, b"SECOND")
        self.start("--reset-saves", *disks)
        self.assertEqual(manifest.load(title).changed(), [])
        self.store("go-back", self.folder(title), self.sessions(title)[1])
        self.assertSaved(copy, b"FIRST")
        self.unasked(*disks)
        self.assertSaved(copy, b"FIRST")

    def test_not_both_at_once(self):
        disks = self.set()
        self.start(*disks)
        title = self.title(*disks)
        with subprocess.Popen([os.path.join(PROGRAMS, "pc98-practice"), "run", self.folder(title), "1", "20000", "0",
                               "20"], stdout=subprocess.PIPE) as player:
            while player.stdout.readline() != b"ready\n":
                self.assertIsNone(player.poll())
            code, _, told = self.run_cli("--no-ask", *disks)
            player.terminate()
            player.stdout.read()
        self.assertNotEqual(code, 0)
        self.assertIn("running", told)
        # pc98run holds its lock while an engine runs. The command line then changes nothing, because the engine may
        # write into the disks themselves. The player saves all the same, because pc98run waits for it.
        self.install("xnp21kai", "dosbox-x", script="sleep 2")
        code = "import sys; from pc98run import cli; sys.exit(cli.main(sys.argv[1:]))"
        environment = dict(os.environ, PYTHONPATH=os.path.join(LAUNCHER, "src"), PATH=self.bin + ":/usr/bin:/bin")
        with subprocess.Popen([sys.executable, "-B", "-c", code, "--no-ask", *disks], env=environment,
                              stderr=subprocess.DEVNULL) as launcher:
            time.sleep(1)
            copy = self.copy(disks[0], *disks)
            before = test_saves.read(copy)
            self.store("list", self.folder(title), code=4)
            self.store("save", self.folder(title), copy, stdin=self.played(copy, b"NOT NOW"), code=4)
            self.assertEqual(test_saves.read(copy), before)
            player = subprocess.run([os.path.join(PROGRAMS, "pc98-practice"), "run", self.folder(title), "1", "20000",
                                     "3"], capture_output=True)
            self.assertEqual((player.returncode, player.stdout.count(b"saved")), (0, 3), player.stdout)
            self.assertIsNone(launcher.poll(), "the launcher was to run all the time")
            self.assertEqual(launcher.wait(), 0)
        self.store_save(title, copy, b"AFTER THE LAUNCHER")
        self.assertSaved(copy, b"AFTER THE LAUNCHER")


if __name__ == "__main__":
    unittest.main()
