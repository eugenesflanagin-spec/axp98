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
from pc98run import ask, engines, profiles, workdir  # noqa: E402
from test_launcher import tree  # noqa: E402
from test_player import PC98_PROGRAM, Player  # noqa: E402

COUNT = """
if WAY == "--message":               # a window with a text and no start
    sys.exit()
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


class OwnFolder(Folders):
    """`saves = original` in the profile of a title in a folder: it saves
    into the folder in its list `own`, and into no other folder of the user.
    For disks see OwnDisks in test_saves.py."""

    def setUp(self):
        super().setUp()
        # pc98play takes no overlay. This one counts in its drive C: as well.
        self.install("dosbox-x", script="""
d=drive_c; /usr/bin/grep -q "t overlay" dosbox-x.conf && d=changes
n=$(/bin/cat $d/COUNT.DAT 2>/dev/null); printf %d $((n + 1)) > $d/COUNT.DAT""")

    def counts(self):
        """{folder: how often a title has saved in it}"""
        found = {}
        for folder, _, files in os.walk(self.games):
            if "COUNT.DAT" in files:
                with open(folder + "/COUNT.DAT", encoding="ascii") as handle:
                    found[folder] = int(handle.read())
        return found

    def go(self, *words, answer=None, code=0):
        """Start, and answer one question when there is an answer. Another
        question is an error. Returns what pc98run says."""
        self.asked = []

        def choose(_title, text, choices):
            self.asked.append((text, choices))
            return next(number for number, choice in enumerate(choices)
                        if choice.startswith(answer or "no question"))

        with mock.patch.object(ask, "choose", side_effect=choose):
            found, _, said = self.run_cli(*words)
        self.assertEqual((found, len(self.asked)), (code, bool(answer)),
                         (said, self.asked))
        return said

    def assertInPlace(self, folder, *words, **more):
        """This start saves into this folder of the user and no other."""
        wanted = self.counts()
        wanted[folder] = wanted.get(folder, 0) + 1
        said = self.go(*words, **more)
        self.assertEqual(self.counts(), wanted, said)
        return said

    def assertPrivate(self, *words, **more):
        """This start changes nothing of the user, and it saves."""
        def saves():
            return {path: os.stat(path).st_mtime_ns for path in glob.glob(
                self.titles + "/*/[do]*/COUNT.DAT")}

        before, private = tree(self.games), saves()
        said = self.go(*words, **more)
        self.assertEqual(tree(self.games), before, said)
        self.assertNotEqual(saves(), private, said)
        return said

    def assertRefused(self, folder, *words, **more):
        said = self.assertPrivate(*(words or [folder]), **more)
        self.assertIn(folder + " is not the folder that this title saves "
                      "into: ", said)
        self.assertIn("once with --saves original", said)
        self.assertNotIn("same saves", said)
        return said

    def afresh(self):
        for path in self.games, self.titles, self.base + "/config":
            shutil.rmtree(path, ignore_errors=True)

    def begin(self, name="play"):
        """The user lets a title save into a folder. Returns (it, its id)."""
        one = self.game(name)
        self.assertInPlace(one, "--saves", "original", "--remember", one)
        title, = self.titles_there()
        self.assertEqual(self.own(title), [one])
        return one, title

    def own(self, title):
        path = "%s/%s/folder.json" % (self.titles, title)
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)["own"]

    def copied(self, one, name):
        return shutil.copytree(one, os.path.join(self.games, name))

    def moved(self, one, name):
        two = os.path.join(self.games, name)
        os.makedirs(os.path.dirname(two), exist_ok=True)
        os.rename(one, two)
        return two

    def entry(self, title):
        return "--entry", "axp98-pc98-" + title

    # ---- who writes the list

    def test_a_start_with_saves_original(self):
        one, title = self.begin()
        two = self.copied(one, "backup")
        self.assertInPlace(two, "--saves", "original", two)
        self.assertEqual(self.own(title), [two])
        self.assertInPlace(two, two)
        self.assertInPlace(two, *self.entry(title))
        self.assertRefused(one)
        self.assertInPlace(one, "--saves", "original", one)
        # It has changed since then, so there is the question for the title.
        self.assertRefused(two, answer="Yes")
        self.assertRefused(two)
        self.assertEqual(self.titles_there(), [title])

    def test_nothing_else_writes_the_list(self):
        one, title = self.begin()
        two = self.copied(one, "backup")
        before = tree(two)
        overlay = "--engine", "dosbox-x", "--saves", "overlay"
        for words in ([two], ["--saves", "copy", two],
                      ["--saves", "auto", two], [*overlay, two],
                      ["--saves", "copy", one], [*overlay, one],
                      ["--add", two], ["--add", one], ["--reset-saves", two],
                      ["--dry-run", "--saves", "original", two]):
            with self.subTest(words):
                self.go(*words)
                self.assertEqual(self.own(title), [one])
        self.go(*self.entry(title), *overlay)
        with mock.patch.object(engines.Plan, "write", side_effect=OSError(
                errno.ENOSPC, "full")):
            self.go("--saves", "original", two, code=1)
        for name in "pc98play", "dosbox-x":      # a start that is refused
            os.rename(self.bin + "/" + name, self.base + "/" + name)
        self.go("--saves", "original", two, code=4)
        for name in "pc98play", "dosbox-x":
            os.rename(self.base + "/" + name, self.bin + "/" + name)
        self.assertEqual((self.own(title), tree(two)), ([one], before))
        self.assertInPlace(one, *self.entry(title))
        self.assertInPlace(one, one)
        self.go("--add", "--saves", "original", two)
        self.assertEqual((self.own(title), tree(two)), ([two], before))

    def test_the_setting_for_all_titles(self):
        one, title = self.begin()
        two = self.copied(one, "backup")
        setting = self.file("../config/pc98run/settings.ini",
                            b"[run]\nsaves = original\n")
        self.go("--add", two)                    # this starts nothing
        self.assertEqual(self.own(title), [one])
        self.assertInPlace(two, two)
        self.assertEqual(self.own(title), [two])
        self.assertInPlace(two, *self.entry(title))
        os.remove(setting)
        self.assertInPlace(two, two)
        self.assertRefused(one)

    def test_a_profile_that_was_written_by_hand(self):
        """It does not say which folder is meant."""
        one = self.game("play")
        self.assertPrivate(one)
        title, = self.titles_there()
        with open(self.profile().path, "a", encoding="utf-8") as out:
            out.write("\n[run]\nsaves = original\n")
        for words in [one], self.entry(title):
            said = self.assertPrivate(*words)
            self.assertIn("does not know into which folder", said)
        self.assertInPlace(one, "--saves", "original", one)
        self.assertInPlace(one, one)
        self.assertInPlace(one, *self.entry(title))

    # ---- which folder a plain start may write into

    def test_other_ways_to_the_same_folder(self):
        one, title = self.begin()
        os.symlink(one, self.games + "/link")
        for path in (one, one + "/", one + "/GAME.EXE", self.games + "/link",
                     self.games + "/link/GAME.EXE"):
            self.assertInPlace(one, path)
        self.assertInPlace(one, *self.entry(title))
        self.assertEqual((self.own(title), self.titles_there()),
                         ([one], [title]))
        # The list can come from a start with the link, too.
        self.assertInPlace(one, "--saves", "original", self.games + "/link")
        self.assertInPlace(one, one)
        # The link leads to a backup now. That is no folder of the title.
        two = self.copied(one, "backup")
        os.remove(self.games + "/link")
        os.symlink(two, self.games + "/link")
        self.assertRefused(two, self.games + "/link")
        self.assertInPlace(one, one)

    def test_an_exact_copy(self):
        """It is known by its files, so it has the same entry and the same
        private copy. But nobody said that it may be changed."""
        for name in "backup", "other/play":
            with self.subTest(name):
                self.afresh()
                one, title = self.begin()
                two = self.copied(one, name)
                said = self.assertRefused(two)
                self.assertIn(one, said)
                self.assertRefused(two)
                self.assertRefused(two, two + "/GAME.EXE")
                for _ in range(2):
                    said = self.assertInPlace(one, one)
                    self.assertIn("--saves copy uses them", said)
                    self.assertIn("not joined", said)
                    self.assertInPlace(one, *self.entry(title))
                self.assertRefused(two)
                self.assertEqual((self.own(title), self.titles_there()),
                                 ([one], [title]))

    def test_a_copy_that_differs(self):
        """An older backup, or a translation."""
        for name in "backup", "other/play":
            with self.subTest(name):
                self.afresh()
                older = self.game(name, "English")
                one, title = self.begin()
                self.assertPrivate(older)
                self.assertPrivate(older)
                self.assertEqual(self.own(title), [one])
                self.assertInPlace(one, one)
                self.assertInPlace(one, *self.entry(title))
                self.assertEqual(len(self.titles_there()), 2)

    def test_the_folder_was_changed_by_another_program(self):
        """It is at its place, so nobody is asked, also when a backup was
        opened in between."""
        one, title = self.begin()
        two = self.copied(one, "backup")
        self.assertRefused(two)
        for number in range(3):
            self.file("play/STORY.DAT", b"changed %d" % number)
            self.file("play/NEW%d.DAT" % number, b"new")
            self.assertInPlace(one, one)
            self.assertInPlace(one, *self.entry(title))
            self.assertRefused(two)
        self.assertInPlace(two, "--saves", "original", two)
        self.file("backup/STORY.DAT", b"changed as well")
        self.assertInPlace(two, two)
        self.assertEqual(self.titles_there(), [title])

    def test_one_start_with_a_private_copy(self):
        one, title = self.begin()
        said = self.assertPrivate("--saves", "copy", one)
        self.assertNotIn("is not the folder", said)
        self.assertInPlace(one, one)
        self.assertInPlace(one, *self.entry(title))
        self.assertPrivate("--saves", "copy", *self.entry(title))
        self.assertPrivate("--saves", "copy", "--remember", one)
        self.assertPrivate(one)
        self.assertEqual(self.own(title), [one])

    def test_a_large_folder(self):
        """It gets an overlay and no private copy."""
        with mock.patch.object(workdir, "COPY_FILES", 1):
            one, title = self.begin()
            two = self.copied(one, "backup")
            for _ in range(2):
                self.assertRefused(two)
                self.assertFalse(os.path.exists(self.folder() + "/drive_c"))
                said = self.assertInPlace(one, one)
                self.assertIn("--saves overlay uses them", said)
                self.assertInPlace(one, *self.entry(title))
                shutil.rmtree(two)
                self.copied(one, "backup")
            shutil.rmtree(two)
            one = self.moved(one, "moved")
            self.assertRefused(one, "--no-ask", one)
            self.assertInPlace(one, one, answer="Yes")
            self.assertInPlace(one, *self.entry(title))
            self.assertEqual(self.titles_there(), [title])

    # ---- the folder is not at its place

    def test_a_moved_folder_and_yes(self):
        one, title = self.begin()
        for name in "moved", "other/play", "again":
            old, one = one, self.moved(one, name)
            said = self.go(*self.entry(title), code=4)
            self.assertIn(old + " is not there", said)
            self.assertIn('at its new place and answer "Yes"', said)
            self.assertInPlace(one, one, answer="Yes")
            self.assertIn("The folder that this title saves into is not at "
                          "its place:\n" + old, self.asked[0][0])
            self.assertEqual(self.own(title), [one])
            self.assertInPlace(one, one)
            self.assertInPlace(one, *self.entry(title))
        self.assertEqual(self.titles_there(), [title])

    def test_a_moved_folder_without_a_yes(self):
        """That may also be a backup, and the drive with the folder is away.
        Nothing is changed, and the question comes again."""
        one, title = self.begin()
        two = self.copied(one, "backup")
        away = self.moved(one, "away/play")
        for _ in range(2):
            self.assertRefused(two, answer="No")
            self.assertRefused(two, "--no-ask", two)
        before = tree(self.titles)
        with mock.patch.object(ask, "choose",
                               side_effect=ask.Cancelled("cancelled")):
            self.assertEqual(self.run_cli(two)[0], 3)
        self.assertIn("would ask: The folder that this title saves into is "
                      "not at", self.run_cli("--dry-run", two)[1])
        self.assertEqual({path: now for path, now in tree(
            self.titles).items() if now != before.get(path) and
            not path.endswith("/lock")}, {})
        self.assertIn("is not the folder", self.go("--add", two))
        self.assertEqual(self.own(title), [one])
        self.moved(away, "play")
        self.assertInPlace(one, one)
        self.assertInPlace(one, *self.entry(title))

    def test_a_moved_folder_after_other_starts(self):
        """The list of files is that of a private copy then. The folder is
        known again by what the title left in it."""
        for first in "before", "backup":
            with self.subTest(first):
                self.afresh()
                if first == "before":            # the default, then original
                    self.assertPrivate(self.game("play"))
                    self.assertInPlace(self.games + "/play", "--saves",
                                       "original", "--remember",
                                       self.games + "/play")
                    one, (title,) = self.games + "/play", self.titles_there()
                else:
                    one, title = self.begin()
                two = self.copied(one, "backup")
                self.assertRefused(two)
                self.assertInPlace(one, one)
                self.assertInPlace(one, one)
                one = self.moved(one, "moved")
                self.assertRefused(one, "--no-ask", one)
                self.assertInPlace(one, one, answer="Yes")
                self.assertInPlace(one, *self.entry(title))
                self.assertRefused(two, answer="Yes" if first == "before"
                                   else None)
                self.assertEqual(self.titles_there(), [title])

    def test_a_moved_folder_that_was_changed_elsewhere(self):
        """Nobody can know it again when there is a backup. The message of
        the entry says what helps, and that is true."""
        one, title = self.begin()
        self.assertRefused(self.copied(one, "backup"))
        one = self.moved(one, "moved")
        self.file("moved/STORY.DAT", b"from elsewhere")
        self.assertPrivate(one)
        said = self.go(*self.entry(title), code=4)
        self.assertIn("--saves original --remember", said)
        self.assertInPlace(one, "--saves", "original", "--remember", one)
        self.assertInPlace(one, one)
        other, = set(self.titles_there()) - {title}
        self.assertInPlace(one, *self.entry(other))

    def test_no_emulator_and_a_moved_folder(self):
        """No answer could help, so nobody is asked."""
        one, _ = self.begin()
        one = self.moved(one, "moved")
        for name in "pc98play", "dosbox-x":
            os.remove(self.bin + "/" + name)
        self.assertIn("no emulator can run this", self.go(one, code=4))

    # ---- the entry in the menu

    def test_the_entry_starts_the_folder_in_the_list(self):
        """Not the one that was opened last, and not the private copy."""
        one, title = self.begin()
        two = self.copied(one, "backup")
        self.assertRefused(two)
        self.assertInPlace(one, *self.entry(title))
        self.assertInPlace(one, *self.entry(title), "--saves", "original")
        self.moved(one, "away")
        said = self.go(*self.entry(title), code=4)
        self.assertIn(one + " is not there", said)
        self.assertEqual(self.own(title), [one])

    def test_the_entry_with_saves_original(self):
        """For a title with a private copy it means the folder that the user
        opened, when that is clear."""
        one = self.game("play")
        self.assertPrivate(one)
        title, = self.titles_there()
        words = *self.entry(title), "--saves", "original"
        self.assertInPlace(one, *words)
        self.assertEqual(self.own(title), [one])
        two = self.copied(self.game("new", "new"), "new backup")
        for path in two, self.games + "/new":
            self.assertPrivate(path)
        other, = set(self.titles_there()) - {title}
        self.assertIn("does not know into which folder", self.go(
            *self.entry(other), "--saves", "original", code=4))

    # ---- lists of older versions

    def old(self, title, own=True):
        """Without `own`, or as in version 0.1.1 without any list."""
        path = "%s/%s/folder.json" % (self.titles, title)
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        os.remove(path)
        if not own:
            del data["own"]
            with open(path, "w", encoding="utf-8") as out:
                json.dump(data, out)

    def test_an_old_list_with_one_place(self):
        for own in True, False:
            with self.subTest(own):
                self.afresh()
                one, title = self.begin()
                two = self.copied(one, "backup")
                self.old(title, own)
                self.assertRefused(two)
                self.assertInPlace(one, one)
                self.assertInPlace(one, *self.entry(title))
                self.assertEqual(self.own(title), [one])
                self.old(title, own)
                self.assertIn("does not know into which folder",
                              self.assertPrivate(one))

    def test_an_old_list_of_a_title_with_a_private_copy(self):
        """One start with --saves original does not make the folder its own."""
        one = self.game("play")
        self.assertInPlace(one, "--saves", "original", one)
        title, = self.titles_there()
        self.old(title)
        self.assertPrivate(one)
        self.assertEqual(self.own(title), [])

    def test_an_old_list_that_is_not_clear(self):
        """Several places, a private copy or an overlay that can hold saves,
        or a file that is damaged."""
        for kind in "places", "copy", "overlay", "damaged", "own":
            with self.subTest(kind):
                self.afresh()
                one, title = self.begin()
                two = self.copied(one, "backup")
                folder = "%s/%s/" % (self.titles, title)
                if kind in ("copy", "overlay"):
                    self.assertPrivate("--saves", kind, "--engine",
                                       "dosbox-x", one)
                self.old(title, kind in ("copy", "overlay"))
                if kind == "places":
                    with open(folder + "folder.json", "r+",
                              encoding="utf-8") as file:
                        data = json.load(file)
                        data["places"].append({**data["places"][0],
                                               "path": two})
                        file.seek(0)
                        json.dump(data, file)
                if kind in ("damaged", "own"):
                    with open(folder + "folder.json", "w",
                              encoding="utf-8") as file:
                        file.write("{" if kind == "damaged" else json.dumps({
                            "format": 1, "title": title, "own": [1],
                            "places": [], "files": {}}))
                for words in [one], self.entry(title), [two]:
                    said = self.assertPrivate(*words)
                    self.assertIn("does not know into which folder", said)
                    self.assertIn("once with --saves original", said)
                self.assertInPlace(one, "--saves", "original", one)
                self.assertInPlace(one, one)
                self.assertInPlace(one, *self.entry(title))
                self.assertRefused(two, answer="Yes" if kind == "overlay"
                                   else None)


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
        self.assertIn("--start=COUNT.EXE", said)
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
