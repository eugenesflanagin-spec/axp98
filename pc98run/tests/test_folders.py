# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
# Licensed under LGPL-2.1-or-later.
"""No save lands in the wrong title when the title is a folder, and no start
that fails leaves anything behind.

A small stand-in takes the place of the program: it adds one to the number in
COUNT.DAT and tells which files it was started with."""

import errno
import glob
import json
import os
import shutil
import stat
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, os.pardir, "src")]

import builders as b  # noqa: E402
from pc98run import ask, profiles  # noqa: E402
from test_launcher import tree  # noqa: E402
from test_player import PC98_PROGRAM, Player  # noqa: E402

COUNT = """
def read(name):
    path = os.path.join(JOB["folder"], name)
    return open(path).read() if os.path.exists(path) else ""
number = int(read("COUNT.DAT") or 0) + 1
with open(os.path.join(JOB["folder"], "COUNT.DAT"), "w") as out:
    out.write(str(number))
with open(HERE + "/shown", "w") as out:
    out.write("%d %s" % (number, read("STORY.DAT")))
"""
ANOTHER_PROGRAM = PC98_PROGRAM[:-3] + b"\xEB\xFE\x90"
OTHER_SAVES = "separate and stay in "


class Folders(Player):
    def setUp(self):
        super().setUp()
        self.act(COUNT)

    def game(self, name, story="Japanese", program=PC98_PROGRAM, **more):
        """A folder with GAME.EXE and STORY.DAT."""
        self.file(name + "/GAME.EXE", program)
        self.file(name + "/STORY.DAT", story.encode())
        for file, text in more.items():
            self.file("%s/%s.DAT" % (name, file), text.encode())
        return os.path.join(self.games, name)

    def shown(self):
        """What the program showed at the last start."""
        path = self.bin + "/shown"
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        os.remove(path)
        return text

    def told(self, *arguments):
        """Start without questions. Returns what pc98run says, but not which
        program it starts and how it draws, which are other matters."""
        return "\n".join(line for line in self.start(*arguments).splitlines()
                         if "pc98run: starting " not in line and
                         "graphics driver" not in line)

    def play(self, *arguments):
        """The same, after what the program shows."""
        said = self.told(*arguments)
        return self.shown(), said

    def answer(self, wanted, *arguments):
        """The same, with one question."""
        def choose(_title, _text, choices):
            return next(number for number, choice in enumerate(choices)
                        if wanted in choice)

        with mock.patch.object(ask, "choose", side_effect=choose) as asked:
            code, _, said = self.run_cli(*arguments)
        self.assertEqual(code, 0, said)
        self.assertEqual(asked.call_count, 1, said)
        return self.shown(), asked.call_args[0][1:]

    def titles_there(self):
        return sorted(name for name in os.listdir(self.titles)
                      if name[0] != ".")

    def forget(self, title=None):
        """What a title of version 0.1.1 and older looks like."""
        for path in glob.glob("%s/%s/folder.json" % (
                self.titles, title or "*")):
            os.remove(path)


class WhichTitle(Folders):
    def test_two_versions_with_the_same_programs(self):
        one = self.game("original/GAME")
        two = self.game("english/GAME", "English", COUNT="5")
        self.assertEqual(self.play(one), ("1 Japanese", ""))
        self.assertEqual(self.play(two), ("6 English", ""))
        self.assertEqual(self.play(one)[0], "2 Japanese")
        self.assertEqual(self.play(two)[0], "7 English")
        self.assertEqual(len(self.titles_there()), 2)

    def test_two_titles_with_japanese_names(self):
        one = self.game("ゲーム/第一巻", "one")
        two = self.game("ゲーム/第二巻", "two", ANOTHER_PROGRAM)
        self.assertEqual([self.play(path)[0] for path in (one, two) * 2],
                         ["1 one", "1 two", "2 one", "2 two"])

    def test_the_same_files_under_another_name(self):
        one = self.game("QZW")
        self.play(one)
        two = os.path.join(self.games, "QZW Stone")
        os.rename(one, two)
        self.assertEqual(self.play(two), ("2 Japanese", ""))
        shutil.copytree(two, self.games + "/copy")
        shown, said = self.play(self.games + "/copy")
        self.assertEqual(shown, "3 Japanese")
        self.assertIn("the files are the same as in " + two, said)
        self.assertEqual(self.play(self.games + "/copy")[1], "")
        self.assertEqual(len(self.titles_there()), 1)

    def test_a_folder_that_was_moved_and_changed(self):
        """Nobody but the user knows whether it is the same title."""
        one, two = self.game("saga"), self.games + "/saga English"
        self.play(one)
        os.rename(one, two)
        self.file("saga English/STORY.DAT", b"English")
        shown, said = self.play(two)
        self.assertEqual(shown, "1 English")
        self.assertIn("this folder may belong to a title that was started "
                      "before", said)
        self.assertIn('"saga" from %s: 1 file with changes' % one, said)
        shown, (text, _) = self.answer("Yes", two)
        self.assertEqual(shown, "2 Japanese")
        self.assertIn("This folder has got other saves since then", text)
        self.assertEqual(self.play(two)[0], "3 Japanese")
        self.assertIn("1 file in %s, STORY.DAT, changed after your working "
                      "copy was made" % two, self.play(two)[1])
        # The other answer is there as well.
        self.assertEqual(self.answer("another title", "--choose-saves",
                                     two)[0], "1 English")
        self.assertEqual(self.play(two)[0], "2 English")

    def test_another_title_at_the_same_place(self):
        one = self.game("disk", "one", A="1", B="2", C="3")
        self.play(one)
        shutil.rmtree(one)
        self.file("disk/PLAY.EXE", ANOTHER_PROGRAM)
        self.file("disk/STORY.DAT", b"two")
        shown, said = self.play(one)
        self.assertEqual(shown, "1 two")
        self.assertIn("nobody could be asked", said)
        self.assertEqual(self.answer("No", one)[0], "2 two")
        self.assertEqual(self.play(one), ("3 two", ""))

    def test_a_yes_is_asked_for_once(self):
        one = self.game("disk", "one", A="1", B="2", C="3", D="4")
        self.play(one)
        for name in "ABCD":
            os.remove("%s/%s.DAT" % (one, name))
        self.file("disk/GAME.EXE", ANOTHER_PROGRAM + b"new")
        self.file("disk/NEW.DAT", b"new")
        self.assertEqual(self.answer("Yes", one)[0], "2 one")
        self.assertEqual(self.play(one)[0], "3 one")

    def test_a_changed_file_is_told(self):
        one = self.game("saga")
        self.play(one)
        self.file("saga/STORY.DAT", b"English")
        shown, said = self.play(one)
        self.assertEqual(shown, "2 Japanese")
        self.assertIn("STORY.DAT, changed after your working copy was made; "
                      "the copy is still used. --reset-saves takes the new",
                      said)
        self.assertEqual(self.play(one, "--reset-saves")[0], "1 English")
        self.assertEqual(self.play(one), ("2 English", ""))

    def test_own_saves_for_a_second_copy(self):
        one, two = self.game("one"), self.game("two")
        self.play(one)
        self.assertEqual(self.answer("another title", "--choose-saves",
                                     two)[0], "1 Japanese")
        self.assertEqual([self.play(path)[0] for path in (one, two)],
                         ["2 Japanese", "2 Japanese"])
        # A third one with the same files: whose saves are they?
        three = self.game("three")
        said = self.start(three, code=3)
        self.assertIn("each has saves of its own", said)
        self.assertEqual(len(self.titles_there()), 2)

    @unittest.skipIf(os.geteuid() == 0, "root may read everything")
    def test_a_file_that_cannot_be_read(self):
        """Nobody knows whether it is the same, so nothing is mixed."""
        one, two = self.game("one"), self.game("two")
        self.play(one)
        os.chmod(two + "/STORY.DAT", 0)
        said = self.start(two, code=4)
        self.assertIn("could not copy the folder", said)
        self.assertEqual(len(self.titles_there()), 1)

    def test_the_original_itself(self):
        one = self.game("saga")
        self.assertEqual(self.play(one, "--saves", "original")[0],
                         "1 Japanese")
        two = self.games + "/moved"
        os.rename(one, two)
        self.assertEqual(self.play(two, "--saves", "original")[0],
                         "2 Japanese")
        self.assertEqual(len(self.titles_there()), 1)

    def test_a_file_of_a_later_version(self):
        one = self.game("saga")
        self.play(one)
        path = self.folder() + "/folder.json"
        with open(path, "w", encoding="ascii") as out:
            json.dump({"format": 2}, out)
        shown, said = self.play(one)
        self.assertEqual(shown, "1 Japanese")
        self.assertIn("written by a later version of pc98run", said)
        with open(path, encoding="ascii") as handle:
            self.assertEqual(json.load(handle), {"format": 2})

    def test_a_damaged_file(self):
        one = self.game("saga")
        self.play(one)
        for text in ("{", '{"format": 1, "files": {"A": 3}}', "[" * 99999):
            with self.subTest(text[:9]):
                with open(self.folder() + "/folder.json", "w",
                          encoding="ascii") as out:
                    out.write(text)
                self.assertNotIn("1 ", self.play(one)[0])
        self.assertEqual(len(glob.glob(
            self.folder() + "/folder.json.damaged-*")), 3)

    def test_dry_run_writes_nothing(self):
        one = self.game("saga")
        self.play(one)
        self.file("saga/STORY.DAT", b"English")
        before = tree(self.base)
        code, out, _ = self.run_cli("--dry-run", one)
        self.assertEqual((code, tree(self.base)), (0, before))
        self.assertIn("changed after your working copy was made", out)


class OfOlderVersions(Folders):
    """These have no list of the original files."""

    def test_they_go_on_at_the_same_place(self):
        one = self.game("saga", COUNT="0")
        self.play(one)
        self.forget()
        shown, said = self.play(one)
        self.assertEqual(shown, "2 Japanese")
        self.assertIn("1 file in %s, COUNT.DAT, differs from the private "
                      "copy" % one, said)
        self.assertEqual(self.play(one), ("3 Japanese", ""))
        self.assertEqual(len(self.titles_there()), 1)

    def test_two_versions_that_shared_one_title(self):
        """What version 0.1.1 made of an original and its translation."""
        one, two = self.game("a/GAME"), self.game("b/GAME", "English")
        self.play(one)
        title, = self.titles_there()
        self.forget()
        profile = profiles.Profile(title)
        profile.set("source", two, "title")
        profile.save()
        shown, said = self.play(two)
        self.assertEqual(shown, "2 Japanese")
        self.assertIn("STORY.DAT, differs from the private copy", said)
        self.assertIn("--choose-saves", said)
        self.assertEqual(self.answer("another title", "--choose-saves",
                                     two)[0], "1 English")
        self.assertEqual(self.answer("Yes", one)[0], "3 Japanese")
        self.assertEqual(self.play(two)[0], "2 English")

    def test_one_that_was_renamed(self):
        one, two = self.game("QZW"), self.games + "/QZW Stone"
        self.play(one)
        self.forget()
        os.rename(one, two)
        self.assertEqual(self.play(two)[0], "2 Japanese")
        self.assertEqual(len(self.titles_there()), 1)

    def test_another_title_with_the_same_programs(self):
        one, two = self.game("a/第一巻", "one"), self.game("a/第二巻", "two")
        self.play(one)
        self.forget()
        self.assertEqual(self.play(two)[0], "1 two")
        self.assertEqual(self.play(one)[0], "2 one")

    def test_a_folder_with_only_a_lock_is_used_again(self):
        one = self.game("saga")
        self.play(one)
        title, = self.titles_there()
        shutil.rmtree(self.titles + "/" + title)
        os.remove(profiles.Profile(title).path)
        os.mkdir(self.titles + "/" + title)
        open(self.titles + "/" + title + "/lock", "w").close()
        self.play(one)
        self.assertEqual(self.titles_there(), [title])


class WhereTheSavesAre(Folders):
    def with_overlay(self):
        self.install("dosbox-x")
        one = self.game("over")
        self.start(one, "--engine", "dosbox-x", "--saves", "overlay")
        overlay = self.folder() + "/overlay"
        with open(overlay + "/COUNT.DAT", "w", encoding="ascii") as out:
            out.write("1")
        return one, overlay

    def test_one_run_with_a_copy_changes_nothing_later(self):
        one, overlay = self.with_overlay()
        shown, said = self.play(one, "--engine", "pc98play", "--saves",
                                "copy")
        self.assertEqual(shown, "1 Japanese")
        self.assertIn(OTHER_SAVES + overlay, said)
        _, out, _ = self.run_cli("--dry-run", one)
        self.assertRegex(out, "engine: +DOSBox-X")
        self.assertIn(OTHER_SAVES + self.folder() + "/drive_c", out)
        self.assertIn("--saves copy uses them", out)
        calls = len(self.calls("--job"))
        self.start(one)
        self.assertEqual(len(self.calls("--job")), calls)

    def test_with_remember_it_stays(self):
        one, overlay = self.with_overlay()
        self.play(one, "--saves", "copy", "--remember")
        shown, said = self.play(one)
        self.assertEqual(shown, "2 Japanese")
        self.assertIn(OTHER_SAVES + overlay, said)

    def test_both_from_an_older_version(self):
        one, overlay = self.with_overlay()
        self.play(one, "--saves", "copy")
        profile = self.profile()
        profile.data.remove_option("state", "saves")
        profile.changed = True
        profile.save()
        shown, said = self.play(one)
        self.assertEqual(shown, "2 Japanese")
        self.assertIn(OTHER_SAVES + overlay, said)

    def test_changed_files_below_an_overlay(self):
        one, _ = self.with_overlay()
        self.file("over/STORY.DAT", b"English")
        self.assertIn("lie over the new files", self.told(one))
        self.assertEqual(self.told(one), "")


class ReadOnly(Folders):
    def test_a_folder_that_nobody_may_write_in(self):
        """As it is after a copy from a CD."""
        one = self.game("cd")
        self.file("cd/SUB/A.DAT", b"a")
        for path, mode in (("SUB/A.DAT", 0o444), ("GAME.EXE", 0o444),
                           ("SUB", 0o555), ("", 0o555)):
            os.chmod(os.path.join(one, path), mode)
        self.addCleanup(os.chmod, one, 0o755)
        self.addCleanup(os.chmod, one + "/SUB", 0o755)
        self.assertEqual(self.play(one)[0], "1 Japanese")
        copy = self.folder() + "/drive_c"
        for path in ("", "SUB", "SUB/A.DAT", "GAME.EXE"):
            self.assertTrue(os.stat(os.path.join(copy, path)).st_mode &
                            stat.S_IWUSR, path)
        self.assertEqual(stat.S_IMODE(os.stat(one).st_mode), 0o555)
        # A copy of version 0.1.1 is put right.
        os.chmod(copy, 0o555)
        self.assertEqual(self.play(one)[0], "2 Japanese")
        # An interrupted copy is in nobody's way.
        shutil.move(copy, copy + ".part")
        os.chmod(copy + ".part/SUB", 0o555)
        os.chmod(copy + ".part", 0o555)
        self.assertEqual(self.play(one)[0], "1 Japanese")
        self.assertFalse(os.path.exists(copy + ".part"))


class FullDrive(Folders):
    """`write` fails as the system does it when a drive is full."""

    def full(self, name):
        real = open

        def fake(path, mode="r", *more, **named):
            handle = real(path, mode, *more, **named)
            if "w" in mode and name in str(path):
                handle.close()
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
            return handle

        return mock.patch("builtins.open", fake)

    def refused(self, *arguments, words="no room left on the drive"):
        said = self.start(*arguments, code=1)
        self.assertIn(words, said)
        self.assertIn("Nothing was started, and no save was changed", said)
        self.assertNotIn("Errno", said)
        return said

    def test_nothing_is_left_of_a_new_title(self):
        one, disk = self.game("saga"), self.floppy("disk.hdm")
        for what, path in (("drive_c.part", one), ("disk.hdm", disk)):
            with self.subTest(what), mock.patch.object(
                    shutil, "copyfile", side_effect=OSError(
                        errno.ENOSPC, "full")), self.full(what):
                self.assertIn(self.base + "/data", self.refused(path))
                self.assertEqual(self.titles_there(), [])
        self.assertEqual(self.play(one)[0], "1 Japanese")

    def test_nothing_is_left_of_a_start(self):
        for path in (self.game("saga"), self.floppy("disk.hdm")):
            with self.subTest(path):
                self.act("")
                self.start(path)
                before = tree(self.titles).keys()
                real = os.replace

                def replace(source, target):
                    if source.endswith(".new"):
                        raise OSError(errno.ENOSPC, "full")
                    real(source, target)

                with mock.patch.object(os, "replace", replace):
                    for speed in ("slow", "fast", "slow"):
                        self.refused(path, "--remember", "--speed", speed)
                self.assertEqual(tree(self.titles).keys(), before)
                # Those that version 0.1.1 has left go away.
                for title in self.titles_there():
                    open("%s/%s/tmpabcd_123.new" % (self.titles, title),
                         "w").close()
                self.start(path)
                self.assertEqual(glob.glob(self.titles + "/%s*/tmp*" %
                                           os.path.basename(path)[:4]), [])

    def test_a_known_folder_starts_on_a_full_drive(self):
        """Nothing has to be written for that. pc98play tells about saves
        that find no room, and they can still be written later."""
        one = self.game("saga")
        self.play(one)
        with mock.patch.object(os, "replace", side_effect=OSError(
                errno.ENOSPC, "full")):
            self.assertEqual(self.play(one)[0], "2 Japanese")

    def test_reset_saves_without_room(self):
        """The saves are as they were, not under another name."""
        one, disk = self.game("saga"), self.floppy("disk.vfd")
        self.play(one)
        self.act("")
        self.start(disk)
        before = tree(self.titles)
        with mock.patch.object(shutil, "copyfile", side_effect=OSError(
                errno.ENOSPC, "full")), self.full("disk"):
            self.refused("--reset-saves", one)
            self.refused("--reset-saves", disk)
        after = tree(self.titles)
        self.assertEqual({path: after[path][0] for path in after
                          if "/drive_c/" in path or "/media/" in path},
                         {path: before[path][0] for path in before
                          if "/drive_c/" in path or "/media/" in path})
        self.act(COUNT)
        self.assertEqual(self.play(one)[0], "2 Japanese")

    @unittest.skipIf(os.geteuid() == 0, "root may write everywhere")
    def test_no_right_to_write(self):
        self.act("")
        disk = self.floppy("disk.hdm")
        self.start(disk)
        os.chmod(self.folder(), 0o555)
        self.addCleanup(os.chmod, self.folder(), 0o755)
        self.refused(disk, words="pc98run may not write in " + self.folder())


class WithoutQuestions(Folders):
    def test_the_programs_and_the_option_are_named(self):
        for name in ("COUNT.EXE", "LAST.EXE"):
            self.file("two/" + name, PC98_PROGRAM)
        said = self.start(self.games + "/two", code=3)
        self.assertIn("[COUNT.EXE / LAST.EXE]", said)
        self.assertIn("--start COUNT.EXE", said)
        self.assertEqual(self.titles_there(), [])
        self.start(self.games + "/two", "--start", "LAST.EXE")

    def test_many_programs(self):
        for number in range(20):
            self.file("many/P%02d.EXE" % number, PC98_PROGRAM)
        said = self.start(self.games + "/many", code=3)
        self.assertIn("P11.EXE / and 8 more]", said)

    def test_the_computer(self):
        path = self.file("g/GAME.COM", b"\xb4\x09\xba\x10\x01\xcd\x21\xc3")
        said = self.start(path, code=3)
        self.assertIn("[PC-98 / IBM PC]", said)
        self.assertIn("--platform", said)


class NumberedDisks(Folders):
    def disks(self, *names, starts=1):
        folder = "".join(name[:-4] for name in names)
        for place, name in enumerate(names):
            self.file("%s/%s" % (folder, name), b.fat_floppy(
                {"DATA": name.encode() * 50},
                b.LOADER if place < starts else b""))
        return os.path.join(self.games, folder)

    def found(self, path):
        code, out, err = self.run_cli("--dry-run", path)
        self.assertEqual(code, 0, err)
        return [line.split(" - ")[-1].split()[-1] for line in
                out.splitlines() if line.startswith("disk ")], out

    def test_disks_that_have_only_a_number(self):
        for names in (("1.hdm", "2.hdm", "3.hdm"), ("0.hdm", "1.hdm"),
                      ("a.hdm", "b.hdm"), ("01.hdm", "02.hdm")):
            with self.subTest(names):
                folder = self.disks(*names)
                for path in (folder, os.path.join(folder, names[0]),
                             os.path.join(folder, names[-1])):
                    self.assertEqual(self.found(path)[0], list(names))

    def test_numbers_with_a_gap(self):
        folder = self.disks("1.hdm", "2.hdm", "7.hdm", starts=3)
        found, out = self.found(folder)
        self.assertEqual(found, ["1.hdm", "2.hdm"])
        self.assertIn("not used from this folder: 7.hdm", out)
        self.assertEqual(self.found(folder + "/7.hdm")[0], ["7.hdm"])

    def test_a_large_collection_is_no_set(self):
        folder = self.disks(*("%02d.hdm" % number for number in range(1, 22)))
        self.assertEqual(self.found(folder + "/01.hdm")[0], ["01.hdm"])

    def test_disks_that_are_not_used_are_named(self):
        found, out = self.found(self.disks("saga.hdm", "other.hdm"))
        self.assertEqual(found, ["saga.hdm"])
        self.assertIn("not used from this folder: other.hdm", out)


if __name__ == "__main__":
    unittest.main()
