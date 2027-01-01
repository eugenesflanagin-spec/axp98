# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
# Licensed under LGPL-2.1-or-later.
"""A save is found again, whatever disks are opened and in whatever order.

The disks are made here and no emulator is started: a small stand-in takes its
place, and the tests write into the private copies themselves."""

import errno
import functools
import glob
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, os.pardir, "src")]

import builders as b  # noqa: E402
from pc98run import (ask, cli, engines, images, manifest,  # noqa: E402
                     profiles)
from test_launcher import DOS, Home, tree  # noqa: E402

PLACE = 700000                  # where the tests write a "save" on a disk
COMMAND = os.path.join(HERE, os.pardir, "bin", "pc98run")
with open(os.path.join(HERE, os.pardir, os.pardir, "pc98", "contract",
                       "manifest.schema.json"), encoding="utf-8") as SCHEMA:
    DESCRIBED = json.load(SCHEMA)["properties"]


def floppy(mark, starts=False):
    """A disk with content of its own. Without `starts` it is a data disk."""
    data = bytearray(b.plain_floppy(b.LOADER if starts else b""))
    text = (mark.encode() + b" ") * 200
    data[16384:16384 + len(text)] = text
    return bytes(data)


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


class Case(Home):
    def setUp(self):
        super().setUp()
        self.install("xnp21kai", "dosbox-x")
        self.titles = self.base + "/data/pc98run/titles"

    def set(self, folder="saga", names="123", form=bytes, ending=".hdm",
            marks=None):
        """Disks saga_1, saga_2, ... of which the first starts."""
        return [self.file("%s/saga_%s%s" % (folder, name, ending),
                          form(floppy((marks or {}).get(name, "disk " + name),
                                      starts=name == names[0])))
                for name in names]

    def start(self, *arguments, code=0):
        found, _, err = self.run_cli("--no-ask", *arguments)
        self.assertEqual(found, code, err)
        return err

    def answer(self, wanted, *arguments):
        """Start and answer one question, with a number or with a word of
        the wanted choice. Returns (text, choices)."""
        def choose(_title, _text, choices):
            return wanted if isinstance(wanted, int) else next(
                n for n, choice in enumerate(choices) if wanted in choice)

        with mock.patch.object(ask, "choose", side_effect=choose) as asked:
            code, _, err = self.run_cli(*arguments)
        self.assertEqual(code, 0, err)
        self.assertEqual(asked.call_count, 1, err)
        return asked.call_args[0][1:]

    def unasked(self, *arguments):
        """Start; a question would be an error."""
        with mock.patch.object(ask, "choose", side_effect=AssertionError):
            code, _, err = self.run_cli(*arguments)
        self.assertEqual(code, 0, err)
        return err

    def plan(self, *arguments):
        code, out, err = self.run_cli("--dry-run", *arguments)
        self.assertEqual(code, 0, err)
        return out

    def title(self, *arguments):
        return re.search(r"^profile: .*/(.*)\.ini", self.plan(*arguments),
                         re.MULTILINE).group(1)

    def copy(self, original, *arguments):
        """The private copy of one original when these files are opened."""
        out = self.plan(*(arguments or (original,)))
        stem = os.path.splitext(os.path.basename(original))[0]
        title = re.search(r"^profile: .*/(.*)\.ini", out, re.MULTILINE)
        found = [name for name in re.findall(r"^disk \d+: +(.*)$", out,
                                             re.MULTILINE) if stem in name]
        self.assertEqual(len(found), 1, out)
        return os.path.join(self.titles, title.group(1), "media", found[0])

    def save(self, copy, text=b"MY SAVE"):
        with open(copy, "r+b") as out:
            out.seek(PLACE)
            out.write(text)

    def assertSaved(self, copy, text=b"MY SAVE"):
        self.assertTrue(os.path.exists(copy), copy)
        self.assertEqual(read(copy)[PLACE:PLACE + len(text)], text, copy)

    def folders(self):
        return sorted(name for name in os.listdir(self.titles)
                      if not name.startswith("."))

    def manifest(self, title):
        with open(os.path.join(self.titles, title, "manifest.json"),
                  encoding="utf-8") as handle:
            return json.load(handle)


class Lists(Case):
    foreign = set()             # keys that a test adds as a later version

    def tearDown(self):
        """The lists of disks live for years. So whatever a test did, the
        contract describes every key in them."""
        for path in glob.glob(glob.escape(self.titles) + "/*/manifest.json"):
            with open(path, encoding="utf-8") as handle:
                found = json.load(handle)
            if found["format"] > 1:
                continue
            self.assertEqual(set(found) - set(DESCRIBED) - self.foreign, set())
            self.assertEqual({name for line in found["disks"] for name in line}
                             - set(DESCRIBED["disks"]["items"]["properties"])
                             - self.foreign, set())
        super().tearDown()


class SameTitle(Lists):
    """The two faults of version 0.1.0, and what belongs to them."""

    def test_save_of_one_disk_is_there_with_the_full_set(self):
        one, two, _ = self.set()
        for disk in (one, two):
            with self.subTest(os.path.basename(disk)):
                self.start("--no-siblings", disk)
                self.save(self.copy(disk, "--no-siblings", disk))
                self.start(one)
                self.assertSaved(self.copy(disk, one))
        self.assertEqual(len(self.folders()), 1)

    def test_save_is_there_when_another_disk_comes_first(self):
        one, two, three = self.set()
        self.start(one, two, three)
        self.save(self.copy(two, one, two, three))
        for order in ((two, one, three), (three, two, one), (two, three)):
            self.start("--no-siblings", *order)
            self.assertSaved(self.copy(two, "--no-siblings", *order))
        self.assertEqual(len(self.folders()), 1)

    def test_a_name_never_changes(self):
        one, two, three = self.set()
        self.start("--no-siblings", two)
        first = self.copy(two, "--no-siblings", two)
        self.start(three, two, one)
        self.assertEqual(self.copy(two, one), first)
        names = [os.path.basename(self.copy(disk, one))
                 for disk in (one, two, three)]
        self.start(two, three, one)
        self.assertEqual(names, [os.path.basename(self.copy(disk, one))
                                 for disk in (one, two, three)])
        self.assertEqual(sorted(os.listdir(os.path.dirname(first))),
                         sorted(names))
        numbers = [disk["n"] for disk in
                   self.manifest(self.folders()[0])["disks"]]
        self.assertEqual(sorted(numbers), [1, 2, 3])

    def test_disk_numbers_for_the_drives_stay(self):
        one, two, three = self.set()
        self.start(one)
        out = self.plan("--drives", "3,1", two, one, three)
        command = re.search(r"^command: (.*)$", out, re.MULTILINE).group(1)
        self.assertLess(command.index("saga_3"), command.index("saga_1"))
        self.assertNotIn("saga_2", command)

    def test_other_form_and_other_place(self):
        one, two, _ = self.set()
        self.start(one)
        self.save(self.copy(two, one))
        for number, (form, ending) in enumerate((
                (bytes, ".hdm"), (b.fdi, ".fdi"), (b.d88, ".d88"),
                (b.dcp, ".dcp"))):
            other = self.set("place%d" % number, form=form, ending=ending)
            self.unasked(other[0])
            self.assertSaved(self.copy(other[1], other[0]))
        self.assertEqual(len(self.folders()), 1)

    def test_original_files_stay_as_they_are(self):
        disks = self.set()
        before = tree(self.games)
        self.start(disks[1])
        self.save(self.copy(disks[1]))
        self.start(disks[0])
        self.assertEqual(tree(self.games), before)

    def test_private_copy_that_was_deleted_comes_back(self):
        one, two, _ = self.set()
        self.start(one)
        copy = self.copy(two, one)
        os.remove(copy)
        self.start(one)
        self.assertEqual(read(copy), read(two))

    def test_reset_keeps_the_names_and_the_old_copy(self):
        one, two, _ = self.set()
        self.start("--no-siblings", two)
        copy = self.copy(two, "--no-siblings", two)
        self.save(copy)
        self.start("--reset-saves", one)
        self.assertEqual(self.copy(two, one), copy)
        self.assertEqual(read(copy), read(two))
        old, = glob.glob(self.titles + "/*/media.old-*/*saga_2*")
        self.assertSaved(old)

    def test_two_resets_in_one_second(self):
        one, _, _ = self.set()
        self.start(one)
        with mock.patch("pc98run.workdir.time.time", return_value=1e9):
            for text in (b"FIRST", b"SECOND"):
                self.save(self.copy(one, one), text)
                self.start("--reset-saves", one)
        old = glob.glob(self.titles + "/*/media.old-*/*saga_1*")
        self.assertEqual({read(path)[PLACE:PLACE + 5] for path in old},
                         {b"FIRST", b"SECON"})

    def test_reset_with_another_kind_of_image(self):
        one, two, _ = self.set()
        self.start(one)
        other = self.set("other", form=b.d88, ending=".d88")
        self.unasked(other[0])
        self.assertTrue(self.copy(two, one).endswith(".hdm"))
        self.start("--reset-saves", other[0])
        copy = self.copy(two, other[0])
        self.assertTrue(copy.endswith(".d88"))
        self.assertEqual(read(copy), read(other[1]))

    def test_disk_with_nothing_but_unknown_start_up_code(self):
        """It is nearly empty, but it is not a blank disk."""
        code = bytes([0xfb]) + bytes(range(1, 60))
        tiny = self.file("a/tiny.hdm", code + bytes(1261568 - len(code)))
        self.start("--no-siblings", tiny)
        self.save(self.copy(tiny))
        moved = self.file("b/tiny.hdm", read(tiny))
        self.unasked(moved)
        self.assertSaved(self.copy(moved))

    def test_set_of_nothing_but_blank_disks(self):
        one, two = [self.file("a/blank_%d.hdm" % number, bytes(1261568))
                    for number in (1, 2)]
        self.start("--no-siblings", one)
        self.save(self.copy(one, "--no-siblings", one))
        self.start(one)
        self.assertSaved(self.copy(one, one))
        self.assertEqual(len(self.folders()), 1)
        # The same blank disk with a game is no reason to mix the two.
        game = self.file("b/quest.hdm", floppy("quest", True))
        self.start(game, two)
        self.assertEqual(len(self.folders()), 2)
        self.assertSaved(self.copy(one, one))

    def test_a_second_blank_disk_for_saves(self):
        game = self.file("a/quest.hdm", floppy("quest", True))
        blank = [self.file("a/%s.hdm" % name, bytes(1261568))
                 for name in ("mine", "yours")]
        self.start(game, blank[0])
        self.save(self.copy(blank[0], game, blank[0]))
        self.start(game, blank[1])
        self.assertEqual(read(self.copy(blank[1], game, blank[1])),
                         read(blank[1]))
        self.assertSaved(self.copy(blank[0], game, *blank))
        self.assertEqual(len(self.folders()), 1)

    def test_settings_stay_with_the_title(self):
        one, two, _ = self.set()
        self.start("--remember", "--sound", "26k", one)
        self.assertIn("SNDboard=02", self.plan(two, one))

    def test_saves_in_the_original_are_found_by_place(self):
        one, _, _ = self.set()
        self.start("--saves", "original", "--remember", one)
        title = self.title(one)
        self.save(one)
        self.assertEqual(self.title(one), title)
        self.unasked(one)
        self.save(one, b"ANOTHER")
        self.unasked(one)
        self.assertEqual(self.folders(), [title])

    def test_saves_in_the_original_are_found_after_a_move(self):
        """The disks are known by what the title left in them, also when it
        wrote nothing."""
        for script in ("exit 0", "printf SAVED | /bin/dd conv=notrunc bs=1 "
                       "seek=%d of=%s/saga/saga_2.hdm 2>/dev/null"
                       % (PLACE, self.games)):
            with self.subTest(script):
                self.install("xnp21kai", script=script)
                disks = self.set()
                self.start("--saves", "original", "--remember", disks[0])
                title = self.title(disks[0])
                self.install("xnp21kai")
                os.rename(self.games + "/saga", self.games + "/moved")
                moved = [path.replace("/saga/", "/moved/") for path in disks]
                self.answer("Yes", moved[0])
                self.assertEqual(self.title(moved[0]), title)
                self.assertEqual(self.folders(), [title])
                os.symlink(self.games + "/moved", self.games + "/link")
                self.unasked(self.games + "/link/saga_1.hdm")
                self.assertEqual(self.folders(), [title])
                subprocess.run(["/bin/rm", "-r", self.base + "/data",
                                self.base + "/config", self.games + "/link",
                                self.games + "/moved"], check=True)

    def test_a_file_that_got_shorter_while_the_title_ran(self):
        """Only the first of its two disks is left."""
        first = b.d88(floppy("one", True))
        path = self.file("two.d88", first + b.d88(floppy("two")))
        self.start("--saves", "original", "--remember", path)
        title = self.title(path)
        self.install("xnp21kai", script="/usr/bin/truncate -s %d %s" % (
            len(first), path))
        self.start(path)
        self.assertEqual(len(read(path)), len(first))
        self.assertEqual(self.title(path), title)

    def test_another_user_disk_for_disks_that_hold_their_saves(self):
        """The message names the disk that has the saves, and no private copy
        when there is none."""
        game = self.file("a/quest.hdm", floppy("quest", True))
        mine, yours = (self.file("a/%s.hdm" % name, bytes(1261568))
                       for name in ("mine", "yours"))
        self.start("--saves", "original", "--remember", game, mine)
        self.save(mine)
        self.assertIn("is kept with its saves: %s\n" % mine,
                      self.start(game, yours))
        os.remove(mine)
        third = self.file("a/third.hdm", bytes(1261568))
        said = self.start(game, third)
        self.assertIn("is kept with its saves: %s/" % self.titles, said)
        self.assertNotIn(mine + "\n", said)

    def test_back_from_the_original_to_a_private_copy(self):
        """The copy is made of the disk with the save, and nothing has been
        saved in the copy itself."""
        one, _, _ = self.set()
        self.install("xnp21kai", script="printf SAVED | /bin/dd conv=notrunc "
                     "bs=1 seek=%d of=%s 2>/dev/null" % (PLACE, one))
        self.start("--saves", "original", one)
        title = self.title(one)
        line = self.manifest(title)["disks"][0]
        self.assertNotEqual(line["in_place_sha256"], line["sectors_sha256"])
        self.install("xnp21kai")
        self.start(one)
        self.assertSaved(self.copy(one), b"SAVED")
        self.assertEqual(manifest.load(title).changed(), [])
        self.save(self.copy(one))
        self.assertEqual(len(manifest.load(title).changed()), 1)
        self.assertEqual(self.folders(), [title])

    def test_two_starts_at_once_make_one_folder(self):
        disks = self.set()
        self.install("xnp21kai", script="exec /bin/sleep 2")
        for number in range(3):
            running = [subprocess.Popen(
                [sys.executable, COMMAND, "--no-ask", "--display", "x11",
                 *names], stderr=subprocess.PIPE)
                for names in (disks[:1], disks[1:2], disks[::-1], disks[2:])]
            errors = [process.communicate()[1] for process in running]
            codes = sorted(process.returncode for process in running)
            self.assertEqual(codes, [0] + [cli.CANNOT] * 3, errors)
            self.assertEqual(len(self.folders()), 1)
            for name in self.folders():
                subprocess.run(["/bin/rm", "-r", os.path.join(
                    self.titles, name)], check=True)

    def test_nothing_is_left_when_nothing_was_started(self):
        one, _, _ = self.set()
        os.remove(self.bin + "/xnp21kai")
        os.remove(self.bin + "/dosbox-x")
        self.start(one, code=cli.CANNOT)
        self.assertEqual(self.folders(), [])


class Played(Lists):
    """Titles that save into the last disk that they get."""

    def setUp(self):
        super().setUp()
        self.number = 0

    def play(self, *arguments, answer=None):
        """Start, and answer one question if there is an answer. Returns (the
        last disk, what was saved in it)."""
        self.number += 1
        saved = b"SAVE %d" % self.number
        self.install("xnp21kai", script='for f in "$@"; do case "$f" in '
                     '*.hdm|*.d88) echo "$f";; *np2rc) /usr/bin/sed -n '
                     "'s/^HDD1FILE *= *//p' \"$f\";; esac; done | "
                     'while read -r f; do /usr/bin/realpath "$f"; done > '
                     "%s/disks; "
                     "printf '%s' | /bin/dd conv=notrunc bs=1 seek=%d "
                     'of="$(/usr/bin/tail -n 1 %s/disks)" 2>/dev/null' % (
                         self.base, saved.decode(), PLACE + 8 * self.number,
                         self.base))
        self.said, self.asked = "", None
        with open(self.base + "/disks", "w", encoding="ascii"):
            pass                                 # those of the last start
        if answer:
            self.asked = self.answer(answer, *arguments)
        else:
            self.said = self.unasked(*arguments)
        self.disks = read(self.base + "/disks").decode().splitlines()
        return self.disks[-1], saved

    def game(self, folder, second=None, name="us"):
        """A game disk, and a second disk with this content: a user disk,
        unless it has another name."""
        return [self.file("%s/quest_%s.hdm" % (folder, name), data)
                for name, data in (("d1", floppy("quest", True)),
                                   (name, second)) if data]

    def forget(self, *folders):
        """Remove every title, and these folders of the user."""
        for name in ("data", "config") + folders:
            shutil.rmtree(os.path.join(self.base, name), ignore_errors=True)

    def saves(self, path):
        """The numbers of the saves in a disk."""
        found = read(path)[PLACE:PLACE + 400]
        return [int(one) for one in re.findall(rb"SAVE (\d+)", found)]

    def entry_of(self, title):
        return "axp98-pc98-" + title

    def assertInPlace(self, disks, *arguments, **more):
        """This start uses exactly these disks of the user. The emulator gets
        the first two, and hears nothing of the others."""
        self.play(*arguments, **more)
        self.assertEqual(self.disks, disks[:2], self.said)
        if len(disks) > 1 and self.said:
            self.assertRegex(self.said, r"\b%d disks: " % len(disks))

    def assertPrivate(self, *arguments, **more):
        self.play(*arguments, **more)
        self.assertTrue(self.disks, self.said)
        for path in self.disks:
            self.assertIn("/media/", path, self.said)


def each_kind(test):
    """Run a test for titles of every kind, as new files in a folder."""
    first, user = floppy("one", True), b.fat_floppy({"A": b"s" * 3000})
    two = b.d88(first) + b.d88(floppy("two"))
    kinds = ({"saga.hdm": first},
             {"saga_1.hdm": first, "saga_2.hdm": floppy("two")},
             {"saga_d1.hdm": first, "saga_us.hdm": user},
             {"saga_d1.hdm": first, "saga_us.hdm": bytes(1261568)},
             {"saga.d88": two}, {"saga_d1.d88": two, "saga_us.d88": b.d88(
                 user)},
             {"saga.hdi": b.hdi(b.hard_disk_body(DOS))})

    @functools.wraps(test)
    def run(self):
        for number, files in enumerate(kinds):
            with self.subTest(sorted(files), number=number):
                self.number = 0
                try:
                    test(self, [self.file("play/" + name, data)
                                for name, data in files.items()])
                finally:
                    self.forget("games")
    return run


class OwnDisks(Played):
    """`saves = original` in the profile of a title: it saves into the files
    in its list `own`, and into no other file of the user."""

    USER = b.fat_floppy({"A": b"s" * 3000})

    def own(self, title):
        return self.manifest(title)["own"]

    def begin(self, disks):
        """The user lets a title save into these disks. Returns its id."""
        self.assertInPlace(disks, "--saves", "original", "--remember", *disks)
        title = self.title(*disks)
        self.assertEqual(self.own(title), disks)
        return title

    def copied(self, disks, folder):
        """A second copy of these disks in another folder."""
        os.makedirs(os.path.join(self.games, folder), exist_ok=True)
        return [shutil.copy(path, os.path.join(self.games, folder))
                for path in disks]

    def moved(self, disks, folder):
        """Move the disks. Returns where they are now."""
        new = self.copied(disks, folder)
        for path in disks:
            os.remove(path)
        return new

    def assertRefused(self, other, *arguments):
        """None of the files is written, and the message names `other`."""
        before = [read(path) for path in arguments if path[0] == "/"]
        self.assertPrivate(*arguments)
        self.assertIn(other + " is not one of the disks that this title "
                      "saves into", self.said)
        self.assertIn("--saves original", self.said)
        self.assertEqual([read(path) for path in arguments if path[0] == "/"],
                         before)

    def assertEntry(self, title, disks):
        self.assertInPlace(disks, "--entry", self.entry_of(title))

    # ---- who writes the list

    def test_a_start_with_saves_original_writes_the_whole_list(self):
        one, two, three = self.set("play")
        title = self.begin([one, two, three])
        # also without --remember, for a part, and in another order
        for disks in [one], [three, two], [one, two, three]:
            self.assertInPlace(disks, "--saves", "original", "--no-siblings",
                               *disks)
            self.assertEqual(self.own(title), disks)
            self.assertEntry(title, disks)
        other = self.copied([one, two, three], "backup")
        self.assertInPlace(other, "--saves", "original", *other)
        self.assertEqual(self.own(title), other)
        self.assertRefused(one, one, two, three)

    def test_a_shorter_list_is_told(self):
        """The user may have wanted only this one start to be so."""
        own = self.game("play", self.USER)
        self.begin(own)
        self.assertInPlace(own[:1], "--no-siblings", own[0])
        self.assertNotIn("fewer", self.said)
        code, out, _ = self.run_cli("--dry-run", "--saves", "original",
                                    "--no-siblings", own[0])
        self.assertEqual(code, 0)
        self.assertIn("would save into fewer files than before: ", out)
        self.assertInPlace(own[:1], "--saves", "original", "--no-siblings",
                           own[0])
        self.assertIn("now saves into fewer files than before: " + own[0] +
                      ". ", self.said)
        for _ in range(2):
            self.assertInPlace(own, "--saves", "original", *own)
            self.assertNotIn("fewer", self.said)
        own = self.moved(own, "moved")
        self.assertInPlace(own[:1], "--no-siblings", own[0], answer="Yes")
        self.assertRefused(own[1], *own)

    def test_nothing_else_writes_the_list(self):
        own = self.set("play", "12")
        title = self.begin(own)
        backup = self.copied(own, "backup")
        before = [read(path) for path in backup]
        for words in ([backup[0]], ["--saves", "copy", *backup],
                      ["--saves", "auto", *backup], ["--saves", "copy", *own],
                      ["--no-siblings", own[1]], ["--add", *backup],
                      ["--add", *own], ["--reset-saves", *backup],
                      ["--dry-run", "--saves", "original", *backup]):
            with self.subTest(words):
                self.unasked(*words)
                self.assertEqual(self.own(title), own)
        for name in "xnp21kai", "dosbox-x":      # a start that is refused
            os.remove(os.path.join(self.bin, name))
        self.start("--saves", "original", *backup, code=cli.CANNOT)
        self.install("xnp21kai")
        with mock.patch.object(engines.Plan, "write", side_effect=OSError(
                errno.ENOSPC, "full")):
            self.start("--saves", "original", *backup, code=cli.FAILED)
        self.assertEqual(self.own(title), own)
        self.assertEqual([read(path) for path in backup], before)
        self.assertEntry(title, own)
        self.unasked("--add", "--saves", "original", *backup)
        self.assertEqual(self.own(title), backup)

    def test_the_setting_for_all_titles(self):
        own = self.set("play", "12")
        title = self.begin(own)
        backup = self.copied(own, "backup")
        self.file("../config/pc98run/settings.ini",
                  b"[run]\nsaves = original\n")
        self.assertInPlace(backup, backup[0])
        self.assertEqual(self.own(title), backup)
        self.assertEntry(title, backup)
        # A title that the user has given a private copy stays with it.
        self.assertPrivate("--saves", "copy", "--remember", own[0])
        self.assertPrivate(own[0])
        self.assertEqual(self.own(title), backup)

    def test_the_setting_for_all_titles_and_add(self):
        """Nothing is started, so the setting does not write the list."""
        own = self.set("play", "12")
        title = self.begin(own)
        backup = self.copied(own, "backup")
        self.file("../config/pc98run/settings.ini",
                  b"[run]\nsaves = original\n")
        for words in backup, own, ["--no-siblings", own[0]]:
            with self.subTest(words):
                self.unasked("--add", *words)
                self.assertEqual(self.own(title), own)
        self.assertEntry(title, own)
        self.unasked("--add", "--saves", "original", *backup)
        self.assertEqual(self.own(title), backup)
        # A new title has no list yet. Its entry is a start like any other.
        disk = self.file("new/other.hdm", floppy("other", True))
        said = self.unasked("--add", disk)
        self.assertNotIn("private copy", said)
        title = self.title(disk)
        self.assertEqual(self.own(title), [])
        self.assertEntry(title, [disk])
        self.assertEqual(self.own(title), [disk])

    def test_a_profile_that_was_written_by_hand(self):
        """It does not say which disks are meant."""
        own = self.set("play", "12")
        self.assertPrivate(own[0])
        title = self.title(own[0])
        with open(profiles.Profile(title).path, "a", encoding="utf-8") as out:
            out.write("\n[run]\nsaves = original\n")
        before = [read(path) for path in own]
        for words in own, ("--entry", self.entry_of(title)):
            self.assertPrivate(*words)
            self.assertIn("does not know into which disks", self.said)
            self.assertIn("--saves original", self.said)
        self.assertEqual([read(path) for path in own], before)
        self.assertInPlace(own, "--saves", "original", *own)
        self.assertInPlace(own, own[0])

    # ---- which files a plain start may write

    @each_kind
    def test_a_part_of_the_disks_and_other_ways_to_them(self, own):
        title = self.begin(own)
        os.symlink(os.path.dirname(own[0]), self.games + "/link")
        for path in own:
            if "_us" not in path:                # that one starts nothing
                self.assertInPlace([path], "--no-siblings", path)
        self.assertInPlace(own, own[0].replace("/play/", "/link/"))
        self.assertEqual(self.own(title), own)
        self.assertEntry(title, own)
        self.assertEqual(len(self.folders()), 1)

    @each_kind
    def test_one_other_disk_decides_for_all(self, own):
        """Exact copies and older ones, whole sets and mixed ones."""
        older = self.copied(own, "older")
        title = self.begin(own)
        exact = self.copied(own, "exact")
        for other in older, exact:
            for disks in [other, own[:1] + other[1:],
                          other[:1] + own[1:]]:
                if disks == own:
                    continue
                if other is exact:
                    self.copied(own, "exact")
                first = next(path for path in disks if path not in own)
                self.assertRefused(first, "--no-siblings", *disks)
                self.assertIn(own[0], self.said)
                self.assertEqual(self.own(title), own)
                self.assertInPlace(own, own[0])
                self.assertEntry(title, own)
        self.assertEqual(self.folders(), [title])
        # The user may choose the other ones, and come back.
        self.copied(own, "exact")
        self.assertInPlace(exact, "--saves", "original", *exact)
        self.assertEntry(title, exact)
        self.assertRefused(own[0], *own)
        self.assertInPlace(own, "--saves", "original", *own)
        self.assertRefused(exact[0], *exact)

    def test_an_archive_that_was_opened_before(self):
        """Then it has a private copy with saves, and goes on with that."""
        archive, own = (self.set(name, "12") for name in ("archive", "play"))
        private, _ = self.play(archive[0])
        title = self.title(archive[0])
        self.assertEqual(self.begin(own), title)
        for _ in range(2):
            self.assertRefused(archive[0], *archive)
            self.assertEqual(self.disks[-1], private)
            self.assertEntry(title, own)
        self.assertEqual(self.saves(private), [1, 3, 5])
        self.assertEqual(self.saves(own[1]), [2, 4, 6])

    def test_the_disks_are_at_their_place_and_were_changed(self):
        """By another emulator, after one start with a private copy. They are
        the title all the same, and nobody is asked."""
        own = self.set("play", "12")
        title = self.begin(own)
        self.assertPrivate("--saves", "copy", own[0])
        for path in own:
            self.save(path, b"FROM ELSEWHERE")
        self.assertInPlace(own, own[0])
        self.assertEntry(title, own)
        self.assertEqual(self.folders(), [title])

    # ---- the disks are not at their place

    @each_kind
    def test_moved_disks_and_yes(self, own):
        """Again and again, and the entry goes with them."""
        title = self.begin(own)
        for folder in "moved", "moved again":
            old, own = own, self.moved(own, folder)
            self.assertInPlace(own, own[0], answer="Yes")
            self.assertIn(old[0], self.asked[0])
            # kdialog and zenity do not break long lines
            self.assertLess(max(len(line) for line in self.asked[0].split(
                "\n") + self.asked[1] if old[0] not in line), 90)
            self.assertIn("private copy", self.asked[1][0])
            self.assertEqual(self.own(title), own)
            self.assertInPlace(own, own[0])
            self.assertEntry(title, own)
        self.assertEqual(self.folders(), [title])

    @each_kind
    def test_moved_disks_without_a_yes(self, own):
        """That may also be a backup, and the drive with the disks is away.
        Nothing is written, and the question comes again."""
        title = self.begin(own)
        backup = self.copied(own, "backup")
        before = [read(path) for path in backup]
        away = self.moved(own, "away")
        for _ in range(2):
            self.assertPrivate(backup[0], answer="No")
            self.assertRefused(backup[0], "--no-ask", *backup)
        with mock.patch.object(ask, "choose",
                               side_effect=ask.Cancelled("cancelled")):
            self.assertEqual(self.run_cli(backup[0])[0], cli.NO_ANSWER)
        self.assertIn("would ask: ", self.plan(backup[0]))
        # --add starts nothing, so it does not ask either
        said = self.unasked("--add", backup[0])
        self.assertIn("is not one of the disks that this title", said)
        self.assertEqual(self.own(title), own)
        self.assertEqual([read(path) for path in backup], before)
        os.makedirs(os.path.dirname(own[0]), exist_ok=True)
        self.moved(away, os.path.relpath(os.path.dirname(own[0]),
                                         self.games))
        self.assertInPlace(own, own[0])
        self.assertEntry(title, own)
        self.assertEqual(self.folders(), [title])

    @each_kind
    def test_saves_after_a_no_and_then_a_yes(self, own):
        """The two sets of saves are not joined. The message says how to get
        at the others, and that is true."""
        self.begin(own)
        own = self.moved(own, "moved")
        private, first = self.play(own[0], answer="No")
        _, second = self.play(own[0], answer="No")
        self.assertInPlace(own, own[0], answer="Yes")
        self.assertInPlace(own, own[0])
        self.assertIn("are not joined with those in your disks. --saves copy "
                      "uses them", self.said)
        for text in first, second:
            self.assertNotIn(text, read(own[-1]))
            self.assertIn(text, read(private))
        self.assertPrivate("--saves", "copy", own[0])
        self.assertEqual(self.disks[-1], private)
        self.assertInPlace(own, own[0])

    @each_kind
    def test_no_emulator_and_moved_disks(self, own):
        """No answer could help, so nobody is asked."""
        self.begin(own)
        own = self.moved(own, "moved")
        for name in os.listdir(self.bin):
            os.remove(os.path.join(self.bin, name))
        with mock.patch.object(ask, "choose", side_effect=AssertionError):
            code, _, said = self.run_cli(own[0])
        self.assertEqual(code, cli.CANNOT)
        self.assertIn("no emulator can run this", said)

    def test_disks_that_were_changed_elsewhere_and_moved(self):
        """They are not known again. The entry says what helps then, and that
        is true."""
        own = self.set("play", "12")
        title = self.begin(own)
        for path in own:
            self.save(path, b"FROM ELSEWHERE")
        own = self.moved(own, "moved")
        self.assertPrivate(own[0])
        said = self.start("--entry", self.entry_of(title), code=cli.CANNOT)
        self.assertIn("If nothing is asked there, another program", said)
        self.assertIn("once with --saves original --remember", said)
        self.assertInPlace(own, "--saves", "original", "--remember", own[0])
        self.assertInPlace(own, own[0])
        self.assertEntry(self.title(own[0]), own)

    def test_only_some_of_the_disks_were_moved(self):
        """Nobody is asked then. The message says what to do, and it helps,
        also when a disk is gone for good."""
        for second in "d2", "us":
            with self.subTest(second):
                own = self.game("play", self.USER if second == "us" else
                                floppy("two"), second)
                title = self.begin(own)
                other = self.moved(own[:1], "moved") + own[1:]
                self.assertRefused(other[0], "--no-siblings", *other)
                said = self.start("--entry", self.entry_of(title),
                                  code=cli.CANNOT)
                self.assertIn(own[0] + " is not there", said)
                self.assertIn("--saves original", said)
                self.assertNotIn("Yes", said)
                self.assertInPlace(other, "--saves", "original",
                                   "--no-siblings", *other)
                self.assertEntry(title, other)
                os.remove(other.pop())
                self.assertInPlace(other, "--saves", "original", *other)
                self.assertEntry(title, other)
                self.assertNotIn("is not there", self.said)
                self.assertInPlace(other, *other)
                self.forget("games")

    def test_a_disk_for_saves_that_was_changed_elsewhere_and_moved(self):
        """Nobody can know it again. It leaves nothing behind that stops the
        next move."""
        own = self.game("play", self.USER)
        title = self.begin(own)
        self.save(own[1], b"FROM ELSEWHERE")
        for folder in "two", "three", "four":
            own = self.moved(own, folder)
            self.assertInPlace(own, own[0], answer="Yes")
            self.assertEqual(self.own(title), own)
            self.assertEntry(title, own)
            self.assertNotIn("is not there", self.said)

    def test_a_backup_while_only_the_game_disk_is_away(self):
        """The disk with the saves is at its place."""
        for names in ("d1",), ("d1", "d2"):
            with self.subTest(names):
                files = {name: floppy(name, name == "d1") for name in names}
                own = [self.file("play/quest_%s.hdm" % name, data)
                       for name, data in {**files, "us": self.USER}.items()]
                title = self.begin(own)
                backup = self.copied(own, "backup")
                self.save(own[-1])
                away = self.moved(own[:-1], "away")
                self.assertRefused(backup[0], *backup)
                self.assertIn("is not there", self.start(
                    "--entry", self.entry_of(title), code=cli.CANNOT))
                self.moved(away, "play")
                self.assertEntry(title, own)
                self.forget("games")

    @each_kind
    def test_a_backup_that_was_opened_before_the_disks_were_moved(self, own):
        """Nothing was saved into the disks since it was made. It does not
        take the place of the title."""
        title = self.begin(own)
        backup = self.copied(own, "backup")
        self.assertRefused(backup[0], *backup)
        own = self.moved(own, "moved")
        self.assertInPlace(own, own[0], answer="Yes")
        self.assertEntry(title, own)
        self.assertEqual(self.folders(), [title])

    # ---- the entry in the menu

    def test_the_entry_and_a_disk_for_saves_that_is_gone(self):
        game, = self.game("play")
        mine, yours = (self.file("play/%s.hdm" % name, bytes(1261568))
                       for name in ("mine", "yours"))
        title = self.begin([game, mine, yours])
        os.remove(mine)
        self.assertEntry(title, [game, yours])
        self.assertNotIn("is not there", self.said)
        os.remove(yours)
        self.assertEntry(title, [game])
        for path in mine, yours:
            self.assertIn(path + " is not there, so the title starts without",
                          self.said)
        os.rename(game, game + ".away")
        said = self.start("--entry", self.entry_of(title), code=cli.CANNOT)
        self.assertIn(game + " is not there", said)
        self.assertIn('answer "Yes"', said)

    def test_the_entry_does_not_shorten_the_list(self):
        """The drive with the disk for saves comes back."""
        own = self.game("play", self.USER)
        title = self.begin(own)
        away = self.moved(own[1:], "away")
        for words in (), ("--saves", "original"):
            self.assertInPlace(own[:1], "--entry", self.entry_of(title),
                               *words)
            self.assertEqual(self.own(title), own)
        self.moved(away, "play")
        self.assertEntry(title, own)

    def test_the_entry_leaves_out_disks_of_the_private_copy(self):
        """The user disk of the archive is not the one that is played."""
        archive = self.game("archive", self.USER)
        own = self.game("play", b.fat_floppy({"B": b"o" * 3000}))
        self.assertPrivate(archive[0])
        title = self.begin(own)
        self.assertEntry(title, own)

    def test_the_entry_with_saves_original(self):
        """For a title with a private copy it means the files that the user
        opened, when that is clear."""
        one = self.set("play", "12")
        self.assertPrivate(one[0])
        title = self.title(one[0])
        other = self.copied(one, "backup")
        self.assertPrivate(other[0])
        words = "--entry", self.entry_of(title), "--saves", "original"
        self.assertIn("does not know into which disks",
                      self.start(*words, code=cli.CANNOT))
        self.forget()
        self.assertPrivate(one[0])
        self.assertInPlace(one, *words)
        self.assertEqual(self.own(title), one)

    def test_the_entry_and_the_setting_for_all_titles(self):
        """A title without a list cannot ask whether its disks have moved."""
        own = self.set("play", "12")
        self.assertPrivate(own[0])
        title = self.title(own[0])
        self.file("../config/pc98run/settings.ini",
                  b"[run]\nsaves = original\n")
        self.moved(own, "away")
        said = self.start("--entry", self.entry_of(title), code=cli.CANNOT)
        self.assertIn(own[0] + " is not there", said)
        self.assertIn("once with --saves original", said)
        self.assertNotIn("Yes", said)

    # ---- lists of older versions

    def as_version_011(self, title, own=(), other=()):
        """Its lists do not say into which files a title saves, and the check
        sum is that of the last start. `other`: where the disks were opened
        as well."""
        found = self.manifest(title)
        del found["own"]
        for line in found["disks"]:
            line.pop("last", None)
            line["sectors_sha256"] = line.pop(
                "in_place_sha256", line["sectors_sha256"])
            if other:
                line["also"] = [{"index": line["index"], "source": dict(zip(
                    own, other))[line["source"]]}]
        with open(os.path.join(self.titles, title, "manifest.json"), "w",
                  encoding="utf-8") as out:
            json.dump(found, out)

    @each_kind
    def test_an_old_list_with_one_place_for_each_disk(self, own):
        """The title goes on in its disks, whatever is opened first."""
        for first in (), ("--saves", "copy"), ("--add",), None:
            title = self.begin(own)
            self.as_version_011(title)
            backup = self.copied(own, "backup")
            before = [read(path) for path in backup]
            if first is not None:
                self.unasked(*first, *backup)
                self.assertEqual(self.own(title), own)
            self.assertInPlace(own, own[0])
            self.assertEqual(self.own(title), own)
            self.assertEntry(title, own)
            self.assertEqual([read(path) for path in backup], before)
            self.forget()

    @each_kind
    def test_an_old_list_with_several_places(self, own):
        """Nobody knows into which of them the title saved."""
        backup = self.copied(own, "backup")
        title = self.begin(own)
        self.as_version_011(title, own, backup)
        self.assertUnknown(title, own, backup)

    @each_kind
    def test_an_old_list_and_saves_in_a_private_copy(self, own):
        """Nobody knows whether the title saves there or into its disks."""
        title = self.begin(own)
        private, _ = self.play("--saves", "copy", own[0])
        self.assertInPlace(own, own[0])
        self.as_version_011(title)
        self.assertIn("/media/", private)
        before = [read(path) for path in own]
        for words in ("--entry", self.entry_of(title)), own:
            self.assertPrivate(*words)
            self.assertIn("does not know into which disks", self.said)
            self.assertEqual(self.disks[-1], private)
        self.assertEqual([read(path) for path in own], before)
        self.assertInPlace(own, "--saves", "original", *own)
        self.assertEntry(title, own)

    def test_an_old_list_for_a_file_with_two_disks(self):
        """Version 0.1.1 marked only the first, and the title saves on the
        second."""
        own = [self.file("play/saga.d88", b.d88(floppy("one", True)) +
                         b.d88(floppy("two")))]
        title = self.begin(own)
        self.as_version_011(title)
        found = self.manifest(title)
        del found["disks"][1]["in_place"]
        with open(os.path.join(self.titles, title, "manifest.json"), "w",
                  encoding="utf-8") as out:
            json.dump(found, out)
        data = read(own[0])
        with open(own[0], "wb") as out:
            out.write(data[:-1] + bytes([data[-1] ^ 1]))
        for words in ("--no-ask", *own), own:
            self.assertInPlace(own, *words)
        self.assertEqual(self.folders(), [title])
        self.assertEntry(title, own)

    def test_another_file_in_the_place_of_one_that_was_used_once(self):
        """Without --remember the title goes on in its private copy, so what
        the file holds counts as for every other title."""
        own = [self.file("play/saga.hdm", floppy("one", True))]
        self.assertInPlace(own, "--saves", "original", *own)
        self.assertPrivate(*own)
        self.file("play/saga.hdm", floppy("another", True))
        self.assertPrivate(*own, answer="Yes")
        self.assertIn("is not the same file as before", self.asked[0])

    def test_a_backup_that_was_changed_does_not_hide_the_moved_disks(self):
        """What the title left in its own disk stays noted."""
        own = [self.file("play/saga.hdm", floppy("one", True))]
        self.assertPrivate(*own)                  # the copy is of these days
        self.begin(own)
        backup = self.copied(own, "backup")
        self.assertRefused(backup[0], *backup)
        with open(backup[0], "r+b") as out:
            out.seek(PLACE)
            out.write(b"CHANGED")
        self.assertRefused(backup[0], *backup)
        moved = self.moved(own, "moved")
        self.assertInPlace(moved, *moved, answer="Yes")

    def test_the_entry_when_only_a_disk_for_saves_is_in_the_list(self):
        """Without it there is nothing to start."""
        disk, user = self.game("play", floppy("user"))
        title = self.begin([disk, user])
        self.assertInPlace([user], "--saves", "original", "--no-siblings",
                           user)
        os.remove(user)
        said = self.start("--entry", self.entry_of(title), code=cli.CANNOT)
        self.assertIn(user + " is not there", said)

    def test_a_backup_with_a_title_of_its_own(self):
        """It was taken for these contents. But the disks of the first title
        are at their place, so they and the entry belong to that one, until
        the user says something else about these files."""
        disk, user = self.game("play", self.USER)
        own = [disk, user, self.file("play/quest_d2.hdm",
                                     floppy("data", True))]
        title = self.begin(own)
        backup = self.copied(own, "backup")
        self.assertPrivate("--no-ask", "--no-siblings", *backup[:0:-1])
        other, = set(self.folders()) - {title}
        self.assertPrivate(*backup)
        self.assertIn(other + " is used", self.said)
        self.assertInPlace(own, *own)
        self.assertEntry(title, own)
        for words in ("--choose-saves", *own), own:
            self.assertPrivate(*words, answer="folder " + other
                               if words != own else None)
            self.assertEqual(self.title(*own), other)
            self.assertEntry(title, own)
        self.assertEqual(self.own(title), own)

    def assertUnknown(self, title, own, *others):
        """Until the user names these disks once with --saves original."""
        disks = [path for one in (own, *others) for path in one]
        before = [read(path) for path in disks]
        entry = "--entry", self.entry_of(title)
        said = self.start(*entry, code=cli.CANNOT)
        self.assertIn("does not know into which disks", said)
        self.assertIn("once with --saves original", said)
        for words in *others, own, entry if others else own:
            self.assertPrivate("--no-ask", *words)
            self.assertIn("does not know into which disks", self.said)
            self.assertIn("--saves original", self.said)
            self.assertEqual(self.own(title), [])
        self.assertEqual([read(path) for path in disks], before)
        self.assertInPlace(own, "--saves", "original", *own)
        self.assertInPlace(own, *own)
        self.assertEntry(title, own)
        for one in others:
            self.assertRefused(one[0], *one)

    def test_an_old_list_in_which_one_disk_is_not_marked(self):
        """`--saves copy` with one disk of the set took its mark away. Without
        this disk the list would not be the whole set."""
        for number in range(3):
            with self.subTest(number):
                own = self.game("play", floppy("data"), "d2") + [
                    self.file("play/quest_us.hdm", self.USER)]
                title = self.begin(own)
                self.as_version_011(title)
                found = self.manifest(title)
                del found["disks"][number]["in_place"]
                with open(os.path.join(self.titles, title, "manifest.json"),
                          "w", encoding="utf-8") as out:
                    json.dump(found, out)
                before = [read(path) for path in own]
                for words in ("--entry", self.entry_of(title)), own:
                    self.assertPrivate(*words)
                    self.assertIn("does not know into which disks", self.said)
                    self.assertEqual(self.own(title), [])
                self.assertEqual([read(path) for path in own], before)
                self.assertInPlace(own, "--saves", "original", *own)
                self.assertEntry(title, own)
                self.forget("games")

    def test_an_old_list_with_two_entries_for_one_disk(self):
        """A disk was changed and moved with version 0.1.1, which took it for
        another one. --saves copy took the mark away from the first."""
        for where, both in itertools.product((
                "moved/quest_us.hdm", "play/quest_new.hdm",
                "moved/quest_d2.hdm"), (True, False)):
            with self.subTest(where, both=both):
                own = self.game("play", floppy("data"), "d2") \
                    if "d2" in where else self.game("play", self.USER)
                title = self.begin(own)
                found = self.manifest(title)
                self.as_version_011(title)
                other = self.file(where, read(own[1]))
                os.remove(own[1])
                line = {**found["disks"][1], "n": 3, "file": "Disk 03.hdm",
                        "source": other}
                found = self.manifest(title)
                if not both:
                    del found["disks"][1]["in_place"]
                found["disks"].append(line)
                with open(os.path.join(self.titles, title, "manifest.json"),
                          "w", encoding="utf-8") as out:
                    json.dump(found, out)
                self.assertUnknown(title, [own[0], other])
                # Version 0.1.1 reads these marks. They stay as it left them.
                line = self.manifest(title)["disks"][1]
                self.assertEqual("in_place" in line, both)
                self.forget("games")


class TwoTitles(Lists):
    """Sets that share disks but are not the same title."""

    def patched(self):
        """The same game twice; disk 2 was not touched by the patch."""
        plain = self.set("japanese")
        english = self.set("english", marks={"1": "patched 1",
                                             "3": "patched 3"})
        return plain, english

    def test_patched_and_unpatched_set(self):
        for turn in (0, 1):
            with self.subTest(turn):
                sets = self.patched()[::-1 if turn else 1]
                for number, disks in enumerate(sets):
                    self.start(disks[0])
                    self.save(self.copy(disks[1], disks[0]),
                              b"SAVE %d" % number)
                for number, disks in enumerate(sets):
                    self.unasked(disks[2])
                    self.assertSaved(self.copy(disks[1], disks[0]),
                                     b"SAVE %d" % number)
                self.assertEqual(len(self.folders()), 2)
                self.assertEqual(len(os.listdir(
                    self.base + "/config/pc98run/titles")), 2)
                subprocess.run(["/bin/rm", "-r", self.base + "/data",
                                self.base + "/config"], check=True)

    def test_patch_far_behind_the_start_of_the_first_disk(self):
        """Version 0.1.0 looked only at the first 256 KiB of disk 1."""
        plain = self.set("japanese")
        self.start(plain[0])
        first = bytearray(read(plain[0]))
        first[900000:900007] = b"ENGLISH"
        english = [self.file("english/saga_1.hdm", bytes(first))] + [
            self.file("english/" + os.path.basename(path), read(path))
            for path in plain[1:]]
        self.assertNotEqual(self.title(english[0]), self.title(plain[0]))

    def test_shared_disk_opened_alone(self):
        plain, english = self.patched()
        self.start(plain[0])
        self.start(english[0])
        for disks in (plain, english):
            self.assertEqual(self.title("--no-siblings", disks[1]),
                             self.title(disks[0]))

    def versions(self, *names):
        """Three files in one folder: disk 1, its translation, and disk 2,
        which both versions share."""
        return [self.file("one/" + name, floppy(mark, mark != "two"))
                for name, mark in zip(names, ("plain", "english", "two"))]

    def test_two_versions_in_one_folder(self):
        for number, names in enumerate((
                ("game_1.hdm", "game_1_en.hdm", "game_2.hdm"),
                ("Game (Disk 1).hdm", "Game (Disk 1) [T-En].hdm",
                 "Game (Disk 2).hdm"),
                ("game_a.hdm", "game_a_eng.hdm", "game_b.hdm"))):
            for turn in (0, 1):
                with self.subTest(names[0], turn=turn):
                    plain, english, two = self.versions(*names)
                    first, second = (english, plain) if turn else (
                        plain, english)
                    self.assertIn("another version", self.start(first))
                    self.save(self.copy(two, first), b"FIRST")
                    self.start("--no-siblings", second, two)
                    self.assertEqual(read(self.copy(
                        two, "--no-siblings", second, two)), read(two))
                    self.save(self.copy(two, second), b"SECOND")
                    for disk, text in ((first, b"FIRST"),
                                       (second, b"SECOND")) * 2:
                        for files in ((disk,), (disk, two), (two, disk),
                                      ("--no-siblings", disk, two)):
                            self.unasked(*files)
                            self.assertSaved(self.copy(two, *files), text)
                            self.assertEqual(self.plan(*files).count(
                                "\ndisk "), 2)
                    self.assertEqual(len(self.folders()), 2)
                    subprocess.run(["/bin/rm", "-r", self.base + "/data",
                                    self.base + "/config",
                                    self.games + "/one"], check=True)

    def test_both_versions_named_together(self):
        """That is a title of its own. The others keep their saves."""
        plain, english, two = self.versions("game_1.hdm", "game_1_en.hdm",
                                            "game_2.hdm")
        self.start(plain)
        self.save(self.copy(two, plain))
        err = self.start(plain, english, two)
        self.assertIn("two versions of one disk", err)
        self.assertEqual(len(self.folders()), 2)
        self.assertEqual(read(self.copy(two, plain, english, two)), read(two))
        for files in ((plain,), (two, plain)):
            self.unasked(*files)
            self.assertSaved(self.copy(two, *files))
        self.assertEqual(len(self.folders()), 2)

    def test_shared_disk_alone_when_both_titles_have_saves(self):
        plain, english, two = self.versions("game_1.hdm", "game_1_en.hdm",
                                            "game_2.hdm")
        for number, disk in enumerate((plain, english)):
            self.start(disk)
            self.save(self.copy(two, disk), b"SAVE %d" % number)
        err = self.start("--no-siblings", two, code=cli.NO_ANSWER)
        self.assertIn("belong to more than one title", err)
        self.assertNotIn("were started as", err)
        text, choices = self.answer("game_1_en", "--no-siblings", two)
        self.assertIn("Which title", text)
        self.assertEqual(len(choices), 2)
        self.unasked("--no-siblings", two)
        self.assertSaved(self.copy(two, "--no-siblings", two), b"SAVE 1")
        self.assertSaved(self.copy(two, plain), b"SAVE 0")

    def test_shared_disk_alone_when_one_title_has_saves(self):
        """That title is used and named. It is no choice of the user, so the
        question comes when the other one has saves as well."""
        plain, english, two = self.versions("game_1.hdm", "game_1_en.hdm",
                                            "game_2.hdm")
        self.start(plain)
        self.start(english)
        self.save(self.copy(two, plain))
        for _ in range(2):
            err = self.start("--no-siblings", two)
            self.assertIn("belong to 2 titles", err)
            self.assertIn(self.title(plain), err)
            self.assertIn("--choose-saves", err)
            self.assertSaved(self.copy(two, "--no-siblings", two))
        self.save(self.copy(two, english), b"OTHER")
        self.start("--no-siblings", two, code=cli.NO_ANSWER)

    def test_blank_user_disk_shared_by_two_titles(self):
        blank = self.file("user.hdm", bytes(1261568))
        first = self.file("a/quest.hdm", floppy("quest", True))
        second = self.file("b/dragon.hdm", floppy("dragon", True))
        for number, disk in enumerate((first, second)):
            self.start(disk, blank)
            self.save(self.copy(blank, disk, blank), b"SAVE %d" % number)
        for number, disk in enumerate((first, second)):
            self.assertSaved(self.copy(blank, disk, blank),
                             b"SAVE %d" % number)
        self.assertEqual(len(self.folders()), 2)

    def test_user_disk_that_was_used_elsewhere(self):
        """The set with another user disk is still the same title. The user
        disk is another disk, though, and both copies are kept."""
        names = ("sy", "d1", "us")
        here = [self.file("here/saga_%s.hdm" % name,
                          floppy(name, name == "sy")) for name in names]
        self.start(here[0])
        self.save(self.copy(here[2], here[0]))
        there = [self.file("there/" + os.path.basename(path), read(path))
                 for path in here[:2]]
        there.append(self.file("there/saga_us.hdm", floppy("other user")))
        self.assertIn("kept", self.start(there[0]))
        self.assertEqual(self.title(there[0]), self.title(here[0]))
        self.assertEqual(read(self.copy(there[2], there[0])), read(there[2]))
        self.assertSaved(self.copy(here[2], here[0]))


class Asking(Lists):
    """One set contains the other, but nothing shows that they belong
    together."""

    def setUp(self):
        super().setUp()
        self.here = self.set("here", "12")
        self.start(self.here[0])
        self.save(self.copy(self.here[1], self.here[0]))
        self.old = self.title(self.here[0])
        self.there = self.set("there", "123")

    def test_yes_is_remembered(self):
        text, choices = self.answer(0, self.there[0])
        self.assertIn("saga", text + choices[0])
        self.assertSaved(self.copy(self.there[1], self.there[0]))
        self.unasked(self.there[0])
        self.unasked("--no-siblings", self.there[0])
        self.unasked(self.here[0])
        self.assertEqual(self.folders(), [self.old])

    def test_no_is_remembered(self):
        self.answer(1, self.there[0])
        copy = self.copy(self.there[1], self.there[0])
        self.assertEqual(read(copy), read(self.there[1]))
        self.save(copy, b"OTHER")
        self.unasked(self.there[0])
        self.unasked(self.here[0])
        self.unasked("--no-siblings", self.there[1])
        self.assertSaved(copy, b"OTHER")
        self.assertSaved(self.copy(self.here[1], self.here[0]))
        self.assertEqual(len(self.folders()), 2)

    def test_nobody_to_ask_keeps_both_and_asks_later(self):
        err = self.start(self.there[0])
        self.assertIn(self.old, err)
        self.assertEqual(len(self.folders()), 2)
        self.assertIn(self.old, self.start(self.there[0]))
        self.answer(0, self.there[0])
        self.assertSaved(self.copy(self.there[1], self.there[0]))
        self.unasked(self.there[0])
        self.assertEqual(len(self.folders()), 2)

    def meanwhile(self):
        """The title that these disks get when nobody can be asked."""
        self.start(self.there[0])
        waiting, = set(self.folders()) - {self.old}
        return waiting

    def test_saves_made_while_nobody_could_be_asked(self):
        """Both are kept, and pc98run says so before and after the answer."""
        waiting = self.meanwhile()
        copy, = glob.glob(self.titles + "/%s/media/*saga_2*" % waiting)
        self.save(copy, b"MEANWHILE")

        def choose(_title, text, choices):
            self.assertIn("since then", text)
            self.assertIn(self.old, choices[0])
            self.assertIn("1 disk with changes", choices[1])
            self.assertIn(waiting, choices[1])
            return 0

        with mock.patch.object(ask, "choose", side_effect=choose) as asked:
            code, _, err = self.run_cli(self.there[0])
        self.assertEqual((code, asked.call_count), (0, 1), err)
        self.assertIn(waiting, err)
        self.assertIn("--choose-saves", err)
        self.assertSaved(copy, b"MEANWHILE")
        self.assertSaved(self.copy(self.there[1], self.there[0]))
        self.answer("folder " + waiting, "--choose-saves", self.there[0])
        self.unasked(self.there[0])
        self.assertSaved(self.copy(self.there[1], self.there[0]),
                         b"MEANWHILE")

    def test_nothing_was_saved_while_nobody_could_be_asked(self):
        waiting = self.meanwhile()
        text, _ = self.answer(0, self.there[0])
        self.assertNotIn("since then", text)
        self.assertNotIn(waiting, self.unasked(self.there[0]))

    def test_choosing_again_after_a_reset(self):
        """The old copies are no other title, but they are not nothing."""
        self.start("--reset-saves", self.here[0])
        err = self.unasked("--choose-saves", self.here[0])
        self.assertIn("media.old-", err)

    def test_cancel_starts_nothing(self):
        with mock.patch.object(ask, "choose",
                               side_effect=ask.Cancelled("cancelled")):
            code, _, _ = self.run_cli(self.there[0])
        self.assertEqual(code, cli.NO_ANSWER)
        self.assertEqual(self.folders(), [self.old])

    def test_dry_run_shows_the_question(self):
        before = tree(self.base)
        self.assertIn("would ask", self.plan(self.there[0]))
        self.assertEqual(tree(self.base), before)

    def test_choosing_again(self):
        self.answer(1, self.there[0])
        new = self.title(self.there[0])
        for title in (self.old, new, self.old):
            _, choices = self.answer("folder " + title, "--choose-saves",
                                     self.there[0])
            self.assertEqual(len(choices), 2)
            self.unasked(self.there[0])
            self.assertEqual(self.title(self.there[0]), title)
        self.assertSaved(self.copy(self.there[1], self.there[0]))
        # The other set was not part of the question.
        self.unasked(self.here[0])
        self.assertEqual(self.title(self.here[0]), self.old)

    def test_choosing_without_a_choice(self):
        self.assertIn("no other saves",
                      self.unasked("--choose-saves", self.here[0]))
        other = self.file("other/quest.hdm", floppy("quest", True))
        self.assertIn("no other saves",
                      self.unasked("--choose-saves", other))

    def test_file_that_was_replaced(self):
        """The same place, other contents: patched where it lies, or another
        game with the same file name."""
        self.change(self.here[0], b"ENGLISH")
        self.answer(1, self.here[0])
        self.assertEqual(read(self.copy(self.here[0])), read(self.here[0]))
        self.unasked(self.here[0])
        self.assertEqual(len(self.folders()), 2)

    def change(self, path, text):
        with open(path, "r+b") as out:
            out.seek(200000)
            out.write(text)

    def test_file_that_changes_again_and_again(self):
        """Another emulator writes into the original: one question is
        enough."""
        self.change(self.here[0], b"ONE")
        self.answer(0, self.here[0])
        for text in (b"TWO", b"THREE"):
            self.change(self.here[0], text)
            self.assertIn("copy is still used", self.unasked(self.here[0]))
            self.assertSaved(self.copy(self.here[1], self.here[0]))
        self.assertEqual(self.folders(), [self.old])


class Version010(Played):
    """Title folders that version 0.1.0 left behind, without a manifest."""

    def old(self, first, copies, name="saga", settings=""):
        """`copies`: name in media/ -> (original, save or None)."""
        image = images.open_image(first)
        title = profiles.make_id(name, image.format, os.path.getsize(first),
                                 image.disks[0].read(0, 1 << 18))
        folder = os.path.join(self.titles, title)
        os.makedirs(folder + "/media")
        record = {}
        for target, (source, text) in copies.items():
            info = os.stat(source)
            record[source] = [info.st_size, info.st_mtime_ns]
            path = os.path.join(folder, "media", target)
            with open(path, "wb") as out:
                out.write(read(source))
            if text:
                self.save(path, text)
        if copies:
            with open(folder + "/copied-from.json", "w",
                      encoding="utf-8") as out:
                json.dump(record, out, indent=1)
        else:
            os.rmdir(folder + "/media")
        with open(folder + "/lock", "w", encoding="ascii"):
            pass
        os.makedirs(self.base + "/config/pc98run/titles", exist_ok=True)
        with open(self.base + "/config/pc98run/titles/%s.ini" % title, "w",
                  encoding="utf-8") as out:
            out.write("[title]\nname = %s\nsource = %s\n\n[run]\n"
                      "sound = 26k\n%s" % (name, first, settings))
        return title

    def full(self, disks, saved=None, **more):
        return self.old(disks[0], {
            "Disk %02d - %s" % (number, os.path.basename(path)):
            (path, b"MY SAVE" if number == saved else None)
            for number, path in enumerate(disks, 1)}, **more)

    def test_opens_with_its_saves_and_settings(self):
        disks = self.set()
        title = self.full(disks, saved=2)
        self.unasked(disks[0])
        self.assertEqual(self.folders(), [title])
        self.assertSaved(self.copy(disks[1], disks[0]))
        self.assertIn("SNDboard=02", self.plan(disks[0]))
        found = self.manifest(title)
        self.assertEqual(found["format"], 1)
        self.assertEqual([disk["n"] for disk in found["disks"]], [1, 2, 3])
        self.assertEqual(found["disks"][1]["file"], "Disk 02 - saga_2.hdm")
        self.assertEqual(found["disks"][1]["source"], disks[1])

    def test_dry_run_changes_nothing(self):
        disks = self.set()
        self.old(disks[0], {
            "saga_1.hdm": (disks[0], b"MY SAVE"),
            "Disk 01 - saga_1.hdm": (disks[0], None)})
        before = tree(self.base)
        self.plan(disks[0])
        self.assertEqual(tree(self.base), before)

    def test_two_copies_of_one_disk_the_older_with_the_save(self):
        disks = self.set()
        copies = {"saga_1.hdm": (disks[0], b"MY SAVE")}
        copies.update({"Disk %02d - saga_%d.hdm" % (n, n): (path, None)
                       for n, path in enumerate(disks, 1)})
        title = self.old(disks[0], copies)
        media = os.path.join(self.titles, title, "media/")
        os.utime(media + "saga_1.hdm", (1e9, 1e9))
        err = self.unasked(disks[0])
        self.assertIn("saga_1.hdm", err)
        self.assertSaved(self.copy(disks[0], disks[0]))
        kept, = glob.glob(glob.escape(media) + "Disk 01 - saga_1.hdm.old-*")
        self.assertEqual(read(kept), read(disks[0]))
        self.unasked(disks[1])
        self.assertSaved(self.copy(disks[0], disks[1]))

    def test_two_copies_of_one_disk_both_with_a_save(self):
        disks = self.set()
        title = self.old(disks[0], {
            "saga_1.hdm": (disks[0], b"OLDER"),
            "Disk 01 - saga_1.hdm": (disks[0], b"NEWER"),
            "Disk 02 - saga_2.hdm": (disks[1], None),
            "Disk 03 - saga_3.hdm": (disks[2], None)})
        media = os.path.join(self.titles, title, "media")
        before = tree(media)
        err = self.start(disks[0], code=cli.NO_ANSWER)
        self.assertIn("Disk 01 - saga_1.hdm", err)
        self.assertEqual(tree(media), before)
        _, choices = self.answer(0, disks[0])
        self.assertEqual(len(choices), 2)
        used = self.copy(disks[0], disks[0])
        wanted = b"OLDER" if choices[0].startswith("saga_1") else b"NEWER"
        self.assertSaved(used, wanted)
        self.unasked(disks[0])
        self.assertEqual(sorted(found[0] for found in before.values()),
                         sorted(found[0] for found in tree(media).values()))

    def test_choice_between_two_copies_can_be_taken_back(self):
        disks = self.set()
        title = self.old(disks[0], {
            "saga_1.hdm": (disks[0], b"ALONE"),
            "Disk 01 - saga_1.hdm": (disks[0], b"INSET"),
            "Disk 02 - saga_2.hdm": (disks[1], None),
            "Disk 03 - saga_3.hdm": (disks[2], None)})
        media = os.path.join(self.titles, title, "media")
        before = sorted(found[0] for found in tree(media).values())
        self.answer("Disk 01", disks[0])
        copy = self.copy(disks[0], disks[0])
        self.assertSaved(copy, b"INSET")
        for text in (b"ALONE", b"INSET", b"ALONE", b"ALONE"):
            now = read(copy)[PLACE:PLACE + 5]
            question, choices = self.answer(
                0 if text == now else 1, "--choose-saves", disks[0])
            self.assertIn("saga_1", question)
            self.assertEqual(len(choices), 2)
            self.assertIn("in use", choices[0])
            self.assertEqual(self.copy(disks[0], disks[0]), copy)
            self.assertSaved(copy, text)
            self.unasked(disks[0])
            self.assertEqual(before, sorted(
                found[0] for found in tree(media).values()))
        os.remove(copy)
        _, choices = self.answer(1, "--choose-saves", disks[0])
        self.assertIn("missing", choices[0])
        self.assertSaved(copy, b"INSET")
        # No question about the copies of a disk that is not open.
        text, _ = self.answer(0, "--choose-saves", "--no-siblings", disks[1])
        self.assertIn("Which saves", text)

    def mixed(self, saved):
        """Version 0.1.0 put two versions of disk 1 into one title."""
        files = [self.file("one/" + name, floppy(mark, mark != "two"))
                 for name, mark in (("game_1.hdm", "plain"),
                                    ("game_1_en.hdm", "english"),
                                    ("game_2.hdm", "two"))]
        return files, self.full([files[0], files[2], files[1]], saved=saved,
                                name="game")

    def test_title_with_two_versions_of_one_disk(self):
        (plain, english, two), old = self.mixed(saved=2)
        text, choices = self.answer(0, plain)
        self.assertIn("two versions of one disk", text)
        self.assertIn("game_1_en", text)
        self.assertEqual(len(choices), 2)
        self.assertEqual(self.title(plain), old)
        self.assertSaved(self.copy(two, plain))
        self.answer(1, "--no-siblings", english, two)
        self.assertEqual(read(self.copy(two, english)), read(two))
        for _ in range(2):
            self.unasked(english)
            self.unasked(plain)
        self.assertSaved(self.copy(two, plain))
        self.assertEqual(len(self.folders()), 2)

    def test_title_with_two_versions_and_nobody_to_ask(self):
        (plain, _, two), old = self.mixed(saved=2)
        self.assertIn(old, self.start(plain))
        waiting, = set(self.folders()) - {old}
        copy, = glob.glob(self.titles + "/%s/media/*game_2*" % waiting)
        self.assertEqual(read(copy), read(two))
        self.answer(0, plain)
        self.assertSaved(self.copy(two, plain))

    def test_title_with_two_versions_and_no_saves(self):
        """The first version that is opened takes it with its settings."""
        (plain, english, two), old = self.mixed(saved=None)
        self.unasked(plain)
        self.assertEqual(self.title(plain), old)
        self.assertIn("SNDboard=02", self.plan(plain))
        self.unasked(english)
        self.assertNotEqual(self.title(english), old)
        self.save(self.copy(two, plain))
        self.unasked(english)
        self.unasked(plain)
        self.assertEqual(read(self.copy(two, english)), read(two))
        self.assertEqual(len(self.folders()), 2)

    def test_two_titles_of_one_set_one_with_the_save(self):
        """Another first disk gave another title in version 0.1.0."""
        disks = self.set()
        for saved in (0, 1):
            with self.subTest(saved):
                titles = [self.full(order, saved=1 if n == saved else None)
                          for n, order in enumerate((disks, disks[::-1]))]
                self.unasked(disks[0])
                used = self.title(disks[0])
                self.assertEqual(used, titles[saved])
                self.assertEqual(self.title(disks[2], disks[1]), used)
                self.assertEqual(self.folders(), sorted(titles))
                subprocess.run(["/bin/rm", "-r", self.base + "/data"],
                               check=True)

    def test_two_titles_of_one_set_both_with_a_save(self):
        disks = self.set()
        titles = [self.full(disks, saved=1),
                  self.full(disks[::-1], saved=1)]
        before = tree(self.titles)
        self.start(disks[0], code=cli.NO_ANSWER)
        after = {path: state for path, state in tree(self.titles).items()
                 if os.path.basename(path) not in (".lock", "manifest.json")}
        self.assertEqual(after, before)
        _, choices = self.answer(1, disks[0])
        self.assertEqual(len(choices), 2)
        used = self.title(disks[0])
        self.assertIn(used, choices[1])
        self.unasked(disks[0])
        self.unasked(disks[1])
        self.assertEqual(self.folders(), sorted(titles))
        for path, state in before.items():
            self.assertEqual(tree(self.titles)[path][0], state[0])

    def test_folder_in_which_one_copy_is_missing(self):
        disks = self.set()
        title = self.full(disks, saved=2)
        os.remove(self.titles + "/%s/media/Disk 03 - saga_3.hdm" % title)
        self.unasked("--no-siblings", disks[0])
        self.assertTrue(all(disk["file"] for disk in
                            self.manifest(title)["disks"]))
        self.unasked(disks[2])
        self.assertEqual(self.folders(), [title])
        self.assertSaved(self.copy(disks[1], disks[0]))
        self.assertEqual(read(self.copy(disks[2], disks[0])), read(disks[2]))
        self.assertFalse([name for name in tree(self.titles)
                          if "damaged" in name])

    def test_clear_folders_are_read_only_once(self):
        """Reading them takes seconds when there are many."""
        clear, absent, twice, other = [
            self.set(name, marks={"1": name, "2": name + "2", "3": name + "3"})
            for name in ("clear", "absent", "twice", "other")]
        titles = [self.full(clear, saved=2, name="clear"),
                  self.full(absent, saved=2, name="absent"),
                  self.old(twice[0], {
                      "saga_1.hdm": (twice[0], b"MY SAVE"),
                      "Disk 01 - saga_1.hdm": (twice[0], None)},
                      name="twice")]
        folder = os.path.dirname(absent[0])
        os.rename(folder, folder + "-away")
        before = tree(self.titles)
        self.start(other[0])

        def known():
            return [os.path.exists("%s/%s/manifest.json" % (self.titles, one))
                    for one in titles]

        self.assertEqual(known(), [True, False, False])
        for path, state in before.items():
            self.assertEqual(tree(self.titles)[path], state)
        with mock.patch.object(manifest, "from_old_folder",
                               return_value=None) as again:
            self.start(other[0])
        self.assertEqual({call.args[0] for call in again.call_args_list},
                         set(titles[1:]))
        os.rename(folder + "-away", folder)
        for disks, title in zip((clear, absent, twice), titles):
            self.unasked(disks[0])
            self.assertEqual(self.title(disks[0]), title)
            save = disks[0] if disks is twice else disks[1]
            self.assertSaved(self.copy(save, disks[0]))

    def test_save_of_a_disk_that_was_opened_alone(self):
        """Disk 2 alone, then the full set: two titles in version 0.1.0."""
        disks = self.set()
        alone = self.old(disks[1], {"saga_2.hdm": (disks[1], b"MY SAVE")},
                         name="saga_2")
        self.full(disks)
        self.unasked(disks[0])
        self.assertEqual(self.title(disks[0]), alone)
        self.assertSaved(self.copy(disks[1], disks[0]))

    def test_choice_between_a_part_and_the_whole_stays(self):
        """The save is with the larger set. The smaller one fits better, but
        it must not come back at the next start."""
        disks = self.set()
        part = self.full(disks[1:], name="part")
        whole = self.full(disks, saved=2)
        for _ in range(3):
            self.unasked("--no-siblings", *disks[1:])
            self.assertEqual(self.title("--no-siblings", *disks[1:]), whole)
        self.assertEqual(self.folders(), sorted((part, whole)))

    def test_patched_set_with_the_same_first_disk(self):
        disks = self.set()
        old = self.full(disks, saved=2)
        other = self.set("english", marks={"2": "patched 2"})
        self.unasked(other[0])
        self.assertNotEqual(self.title(other[0]), old)
        self.assertEqual(read(self.copy(other[1], other[0])), read(other[1]))
        self.assertEqual(self.title(disks[0]), old)

    def test_originals_were_moved(self):
        """What an unchanged copy holds shows which disk it was."""
        disks = self.set()
        old = self.full(disks, saved=2)
        os.rename(self.games + "/saga", self.games + "/moved")
        moved = [path.replace("/saga/", "/moved/") for path in disks]
        self.answer(0, moved[0])
        self.assertEqual(self.title(moved[0]), old)
        self.assertSaved(self.copy(moved[1], moved[0]))
        self.unasked(moved[0])

    def test_moved_disk_with_a_save_opened_first_alone(self):
        disks = self.set()
        old = self.full(disks, saved=2)
        os.rename(self.games + "/saga", self.games + "/moved")
        moved = [path.replace("/saga/", "/moved/") for path in disks]
        self.answer(0, "--no-siblings", moved[0])
        self.answer(0, moved[0])
        self.unasked(moved[0])
        self.assertEqual(self.title(moved[0]), old)
        self.assertSaved(self.copy(moved[1], moved[0]))

    def test_title_that_saves_into_the_original(self):
        """Its only disk is known from the profile."""
        disks = self.set(names="1")
        old = self.old(disks[0], {}, settings="saves = original\n")
        self.save(disks[0])
        self.assertInPlace(disks, disks[0])
        self.assertEqual(self.title(disks[0]), old)
        self.assertIn("SNDboard=02", self.plan(disks[0]))
        self.assertInPlace(disks, "--entry", self.entry_of(old))

    def test_title_of_several_disks_that_saves_into_the_originals(self):
        """Only the first of them is known, so the user has to say it once."""
        disks = self.set()
        old = self.old(disks[0], {}, settings="saves = original\n")
        before = [read(path) for path in disks]
        for words in disks[0], "--entry=" + self.entry_of(old):
            self.assertPrivate(words)
            self.assertIn("does not know into which disks", self.said)
        self.assertEqual(self.title(disks[0]), old)
        self.assertEqual([read(path) for path in disks], before)
        self.assertInPlace(disks, "--saves", "original", disks[0])
        self.assertInPlace(disks, disks[0])
        self.assertInPlace(disks, "--entry", self.entry_of(old))

    def test_title_with_a_copy_of_a_disk_that_nobody_knows(self):
        disk, = self.set(names="1")
        old = self.full([disk], settings="saves = original\n")
        with open(os.path.join(self.titles, old, "media",
                               "Disk 02 - lost.hdm"), "wb") as out:
            out.write(floppy("lost"))
        self.assertPrivate(disk)
        self.assertIn("does not know into which disks", self.said)
        self.assertEqual(self.title(disk), old)

    def test_title_that_saved_into_its_private_copy_before(self):
        """Then once into the game disk alone. The user disk was never named
        with --saves original, also when its copy holds no save."""
        for saved in 2, None:
            own = self.game("play", b.fat_floppy({"A": b"s" * 3000}))
            old = self.full(own, saved, name="quest",
                            settings="saves = original\n")
            before = [read(path) for path in own]
            for words in own, ("--entry", self.entry_of(old)):
                self.assertPrivate(*words)
                self.assertIn("does not know into which disks", self.said)
                if saved:
                    self.assertSaved(self.disks[-1])
            self.assertEqual([read(path) for path in own], before)
            self.assertInPlace(own, "--saves", "original", *own)
            self.assertInPlace(own, *own)
            self.forget("games")

    def test_title_that_saves_into_a_second_copy(self):
        """The private copy is of other files than those that it was opened
        with last. Then nobody knows which ones it saves into."""
        for name, second in (("d2", floppy("data")), (
                "us", b.fat_floppy({"A": b"s" * 3000}))):
            with self.subTest(name):
                archive, own = (self.game(name + folder, second, name)
                                for folder in ("/archive", "/play"))
                before = [read(path) for path in archive]
                old = self.full(archive, settings="saves = original\n",
                                name="quest")
                path = self.base + "/config/pc98run/titles/%s.ini" % old
                text = read(path).decode().replace(archive[0], own[0])
                with open(path, "w", encoding="utf-8") as out:
                    out.write(text)
                self.save(own[1])
                mine = [read(path) for path in own]
                for words in own[0], archive[0], "--entry=" + \
                        self.entry_of(old):
                    self.assertPrivate(words)
                    self.assertIn("does not know into which", self.said)
                self.assertEqual([read(path) for path in own], mine)
                self.assertInPlace(own, "--saves", "original", own[0])
                self.assertPrivate(archive[0])
                self.assertInPlace(own, own[0])
                self.assertInPlace(own, "--entry", self.entry_of(old))
                self.assertEqual(self.folders(), [old])
                self.assertEqual([read(path) for path in archive], before)
                self.forget()

    def test_several_disks_in_one_file(self):
        path = self.file("set.d88", b.d88(floppy("one", True)) +
                         b.d88(floppy("two")))
        title = self.old(path, {"Disk 01 - set (1).d88": (path, None),
                                "Disk 02 - set (2).d88": (path, None)},
                         name="set")
        media = os.path.join(self.titles, title, "media/")
        half = len(read(path)) // 2
        for number in (1, 2):
            with open(media + "Disk 0%d - set (%d).d88" % (number, number),
                      "wb") as out:
                out.write(read(path)[(number - 1) * half:number * half])
        self.save(media + "Disk 02 - set (2).d88")
        self.unasked(path)
        found = self.manifest(title)["disks"]
        self.assertEqual([disk["index"] for disk in found], [0, 1])
        self.assertEqual(self.folders(), [title])
        self.assertSaved(media + "Disk 02 - set (2).d88")

    def test_file_that_belongs_to_no_known_original(self):
        disks = self.set()
        title = self.full(disks, saved=2)
        os.remove(os.path.join(self.titles, title, "copied-from.json"))
        self.answer(0, disks[0])
        self.assertEqual(self.title(disks[0]), title)
        self.assertSaved(self.copy(disks[1], disks[0]))

    def test_folder_titles_are_left_alone(self):
        self.file("g/GAME.EXE", b.exe(b.PC98_CODE))
        self.start(self.games + "/g")
        before = self.folders()
        disks = self.set()
        self.start(disks[0])
        self.assertEqual(len(self.folders()), 2)
        self.assertFalse(os.path.exists(os.path.join(
            self.titles, before[0], "manifest.json")))


class TheFile(Lists):
    """manifest.json itself."""

    def test_contents(self):
        disks = self.set()
        self.start(disks[0])
        title = self.title(disks[0])
        found = self.manifest(title)
        self.assertEqual((found["format"], found["title"], found["own"]),
                         (1, title, []))
        first = found["disks"][0]
        self.assertEqual({key: first[key] for key in (
            "n", "file", "label", "role", "source", "index")},
            {"n": 1, "file": "Disk 01 - saga_1.hdm", "label": "saga_1",
             "role": "system", "source": disks[0], "index": 0})
        for key in ("container_sha256", "sectors_sha256"):
            self.assertRegex(first[key], "^[0-9a-f]{64}$")

    def test_unknown_entries_are_kept(self):
        disks = self.set()
        self.start(disks[0])
        path = os.path.join(self.titles, self.title(disks[0]),
                            "manifest.json")
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["later"] = data["disks"][1]["note"] = "x"
        self.foreign = {"later", "note"}
        with open(path, "w", encoding="utf-8") as out:
            json.dump(data, out)
        other = self.set("place")
        self.start(other[0])
        again = self.manifest(self.title(disks[0]))
        self.assertEqual((again["later"], again["disks"][1]["note"]),
                         ("x", "x"))

    def test_damaged_file_is_made_again(self):
        disks = self.set()
        self.start(disks[0])
        self.save(self.copy(disks[1], disks[0]))
        title = self.title(disks[0])
        path = os.path.join(self.titles, title, "manifest.json")
        for text in ("{ damaged", "[]", '{"format": 1}',
                     '{"format": 1, "disks": [{"n": 1}]}'):
            with self.subTest(text):
                with open(path, "w", encoding="utf-8") as out:
                    out.write(text)
                self.unasked(disks[0])
                self.assertEqual(self.title(disks[0]), title)
                self.assertSaved(self.copy(disks[1], disks[0]))
        self.assertEqual(self.folders(), [title])

    def test_wrong_kind_of_value_stops_no_title(self):
        disks = self.set()
        other = self.set("other", marks={"1": "x", "2": "y", "3": "z"})
        self.start(other[0])
        self.start(disks[0])
        title, save = self.title(disks[0]), self.copy(disks[1], disks[0])
        self.save(save)
        path = os.path.join(self.titles, title, "manifest.json")
        good = self.manifest(title)
        for place, key, value in (
                (0, "also", "x"), (0, "also", [1]), (0, "also", None),
                (0, "also", [{"source": "x"}]),
                (0, "unsure_sha256", 5), (0, "unsure_sha256", [[]]),
                (0, "kept", 5), (0, "kept", ["../x"]), (0, "file", ".."),
                (0, "file", "a\0b"), (0, "file", good["disks"][1]["file"]),
                (0, "role", []), (0, "label", 5), (0, "last", 5),
                (0, "in_place_sha256", []),
                (None, "own", 5), (None, "own", [1]),
                (None, "not_asked", 5), (None, "not_asked", None),
                (None, "chosen_for", {}), (None, "chosen_for", [1])):
            with self.subTest(key, value=value):
                data = json.loads(json.dumps(good))
                (data if place is None else data["disks"][place])[key] = value
                with open(path, "w", encoding="utf-8") as out:
                    json.dump(data, out)
                self.unasked(other[0])
                self.unasked("--choose-saves", disks[0])
                self.assertEqual(self.title(disks[0]), title)
                self.assertSaved(self.copy(disks[1], disks[0]))
        self.assertEqual(len(self.folders()), 2)

    def test_file_of_a_later_version_is_not_touched(self):
        disks = self.set()
        self.start(disks[0])
        path = os.path.join(self.titles, self.title(disks[0]),
                            "manifest.json")
        with open(path, "w", encoding="utf-8") as out:
            json.dump({"format": 2}, out)
        before = tree(self.titles)
        self.assertIn("later version", self.start(disks[0]))
        for name, state in before.items():
            self.assertEqual(tree(self.titles)[name], state)


if __name__ == "__main__":
    unittest.main()
