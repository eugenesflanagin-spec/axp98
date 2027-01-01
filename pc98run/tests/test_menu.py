# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
# Licensed under LGPL-2.1-or-later.
"""Titles in the menu of the desktop: which get an entry, and what it starts.

Stand-ins take the place of pc98play and of the emulators that everybody can
install, and all folders are private ones."""

import contextlib
import glob
import io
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
from pc98run import ask, menu, player  # noqa: E402

sys.path.append(os.path.join(HERE, os.pardir, os.pardir, "menu"))
from axp98menu import command, records  # noqa: E402
from test_launcher import DOS, Home, tree  # noqa: E402
from test_player import PC98_PROGRAM, Player  # noqa: E402

VALIDATE = shutil.which("desktop-file-validate")
INSTALLS = {**DOS, "AUTOEXEC.BAT": b"INSTALL\r\n",
            "INSTALL.EXE": b"MZ" + bytes(200)}


class Entries(Home):
    """Looks at the entries in the menu of a scratch home."""

    def setUp(self):
        super().setUp()
        os.environ["AXP98_MENU"] = "on"          # this is a test build
        self.apps = self.base + "/data/applications"

    def entries(self):
        return sorted(glob.glob(self.apps + "/*.desktop"))

    def entry(self):
        """The only one, as (ID, its values)."""
        path, = self.entries()
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().split("\n[Desktop Action")[0].splitlines()
        if VALIDATE:
            done = subprocess.run([VALIDATE, path], capture_output=True,
                                  text=True, check=False)
            self.assertEqual((done.stdout + done.stderr, done.returncode),
                             ("", 0))
        return os.path.basename(path)[:-8], dict(
            line.split("=", 1) for line in lines if "=" in line)


class Case(Entries, Player):
    def last_job(self):
        with open(self.folder() + "/engine-pc98play/job.json",
                  encoding="utf-8") as handle:
            return json.load(handle)


class WithoutOurPlayer(Entries):
    """What everybody has: no pc98play, only the other emulators. Home looks
    that nobody is told about it."""

    def setUp(self):
        super().setUp()
        for name in ("xnp21kai", "dosbox-x"):
            self.install(name, script='printf "%%s\\n" "$0" "$@" '
                         '"$SDL_VIDEO_X11_WMCLASS" > %s/started' % self.base)

    def started(self):
        """The words of the emulator's last start."""
        with open(self.base + "/started", encoding="utf-8") as handle:
            words = handle.read().splitlines()
        os.remove(self.base + "/started")
        return words

    def start(self, *arguments, code=0):
        found, _, err = self.run_cli("--no-ask", *arguments)
        self.assertEqual(found, code, err)
        return err

    def test_disks(self):
        disk = b.fat_floppy(DOS, b.LOADER)
        path = self.file("Star Saga/DISK1.hdm", disk)
        self.file("Star Saga/DISK2.hdm", b.fat_floppy({"A": b"1"}))
        self.assertIn('"Star Saga" is in your menu now', self.start(path))
        ident, facts = self.entry()
        self.assertEqual(facts["Name"], "Star Saga")
        words = self.started()
        self.assertIn("--class=" + ident, words)
        copies = words[-3:-1]
        self.assertEqual([os.path.basename(one) for one in copies],
                         ["Disk 01 - DISK1.hdm", "Disk 02 - DISK2.hdm"])
        with open(copies[0], "r+b") as out:
            out.seek(700000)
            out.write(b"a save")
        before = tree(os.path.dirname(copies[0]))
        shutil.rmtree(self.games)
        self.start("--entry", ident)
        self.assertEqual(self.started()[-3:-1], copies)
        self.assertEqual(tree(os.path.dirname(copies[0])), before)
        with mock.patch.object(ask, "choose", return_value=0):
            self.assertEqual(self.run_cli("--entry", ident,
                                          "--uninstall")[0], 0)
        self.assertEqual(self.entries(), [])
        kept, = glob.glob(self.base + "/data/pc98run/titles/.removed-*/*/"
                          "media/Disk 01 - DISK1.hdm")
        with open(kept, "rb") as handle:
            self.assertEqual(handle.read()[700000:700006], b"a save")

    def test_a_start_writes_nothing_beside_the_program(self):
        """Not even Python's own notes, in the source folder or installed."""
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        top, place = os.path.join(HERE, *[os.pardir] * 2), self.base + "/opt"
        env = {key: value for key, value in os.environ.items()
               if not key.startswith("PYTHON")}
        for to in "menu", "pc98run/menu":
            for source, target in (("pc98run/bin", "pc98run/bin"),
                                   ("pc98run/src", "pc98run/src"),
                                   ("menu", to)):
                shutil.copytree(
                    os.path.join(top, source), os.path.join(place, target),
                    ignore=shutil.ignore_patterns("__pycache__", "tests"))
            before = sorted(os.walk(place))
            done = subprocess.run(
                [sys.executable, place + "/pc98run/bin/pc98run", "--no-ask",
                 "--add", path], env=env, capture_output=True, text=True,
                check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn(" in your menu", done.stderr)
            self.assertEqual(sorted(os.walk(place)), before)
            shutil.rmtree(place)

    def test_a_folder(self):
        path = self.file("Moon Quest/GAME.EXE", PC98_PROGRAM)
        self.start(path)
        ident, facts = self.entry()
        words = self.started()
        self.assertEqual((facts["Name"], words[0], words[-1]), (
            "Moon Quest", self.bin + "/dosbox-x", ident))
        shutil.rmtree(self.games)
        self.start("--entry", ident)
        self.assertEqual(self.started(), words)

    def test_originals_with_saves_were_moved(self):
        """The entry says what to do, and that helps."""
        write = 'for f in "$@"; do :; done; printf SAVED | /bin/dd ' \
            'conv=notrunc bs=1 seek=700000 of="$f" 2>/dev/null'
        for number, script in enumerate(("exit 0", write)):
            self.install("xnp21kai", script='printf "%%s\\n" "$@" > '
                         '%s/started\n%s' % (self.base, script))
            first = self.file("%d/one/saga.hdm" % number, b.fat_floppy(
                {**DOS, "N": b"%d" % number}, b.LOADER))
            self.start(first, "--saves", "original", "--remember")
            ident = next(word for word in self.started()
                         if word.startswith("--class="))[8:]
            places = [first]
            for name in ("two", "three"):
                places.append(first.replace("/one/", "/%s/" % name))
                os.makedirs(os.path.dirname(places[-1]))
                os.rename(places[-2], places[-1])
                said = self.start("--entry", ident, code=4)
                self.assertIn(places[-2] + " is not there", said)
                self.assertIn('at their new place and answer "Yes"', said)
                with mock.patch.object(ask, "choose", return_value=1):
                    self.assertEqual(self.run_cli(places[-1])[0], 0)
                self.started()
                self.start("--entry", ident)
                self.assertIn("--class=" + ident, self.started())
            # A copy does not step in.
            shutil.copy(places[-1], first)
            os.remove(places[-1])
            self.assertIn(places[-1] + " is not there",
                          self.start("--entry", ident, code=4))
            self.assertEqual(len(self.entries()), number + 1)

    def test_a_new_copy_from_a_moved_original(self):
        """--reset-saves takes the original where it is now."""
        first = self.file("one/saga.hdm", b.fat_floppy(DOS, b.LOADER))
        self.start(first)
        ident, _ = self.entry()
        os.rename(self.games + "/one", self.games + "/two")
        self.assertIn(first + " is not there",
                      self.start("--entry", ident, "--reset-saves", code=4))
        self.start(self.games + "/two/saga.hdm")
        self.start("--entry", ident, "--reset-saves")
        os.rename(self.games + "/two", self.games + "/one")
        self.start("--entry", ident, "--reset-saves")
        self.assertEqual(self.entry()[0], ident)

    def test_programs_and_folders_with_unusual_names(self):
        """Nothing in these programs tells for which computer they are."""
        for number, (folder, name) in enumerate((
                ("Odd", "[GAME].EXE"), ("Odd", "#A.EXE"), ("Odd", "@A.EXE"),
                ("Odd", ";A.EXE"), ("Od=d", "-A.EXE"), (" Odd ", "A.EXE"),
                ("Odd\nQuest", "A.EXE"), ('"Odd"', "A.EXE"))):
            with self.subTest(folder=folder, name=name):
                path = self.file("%d/%s/%s" % (number, folder, name),
                                 b.exe(b"\x90" * (number + 1)))
                self.start("--platform", "ibmpc", path)
                ident, _ = self.entry()
                words = self.started()
                # The answer is known, and the original is found again.
                self.start("--entry", ident)
                self.assertEqual(self.started(), words)
                self.start("--entry", ident, "--reset-saves")
                self.assertEqual(self.started(), words)
                self.start(path)
                self.assertEqual(self.started(), words)
                shutil.rmtree(self.games)
                self.start("--entry", ident)
                self.assertEqual(self.started(), words)
                shutil.rmtree(self.base + "/data")

    def test_names_that_dosbox_x_cannot_find(self):
        """That is said at once: no question, no start and no entry."""
        for number, name in enumerate((
                "A=B.EXE", "A B.EXE", "LONGNAME9.EXE", "A.B.EXE",
                "\u65e5\u672c.EXE", "100%.EXE", "A\nB.EXE", "MY DIR/A.EXE")):
            with self.subTest(name), mock.patch.object(
                    ask, "choose", side_effect=AssertionError):
                folder = self.games + "/%d" % number
                self.file("%d/%s" % (number, name), b.exe(b"\x90\x90"))
                self.file("%d/OTHER.BAT" % number, b"\r\n")
                code, _, err = self.run_cli("--start=" + name, folder)
                self.assertEqual(code, 4, err)
                self.assertIn("is no name that DOS knows", err)
                self.assertFalse(os.path.exists(self.base + "/started"))
        self.assertEqual(self.entries(), [])
        # The user has told DOSBox-X to know long names.
        self.start("--platform", "pc98", "--start=SHORT.EXE",
                   self.file("9/SHORT.EXE", b.exe(b"\x91"))[:-10])
        self.started()
        path, = glob.glob(self.base + "/config/pc98run/titles/*.ini")
        with open(path, "a", encoding="utf-8") as out:
            out.write("\n[dosbox-x]\ndos.lfn = true\n")
        self.file("9/LONGNAME9.EXE", b.exe(b"\x92"))
        self.start("--platform", "pc98", "--start=LONGNAME9.EXE",
                   "--reset-saves", self.games + "/9")
        self.assertIn(self.bin + "/dosbox-x", self.started())

    def test_a_user_disk_that_is_gone(self):
        """A title that saves into its own disks starts without it."""
        game = self.file("a/quest.hdm", b.fat_floppy(DOS, b.LOADER))
        mine, yours = (self.file("a/%s.hdm" % name, bytes(1261568))
                       for name in ("mine", "yours"))
        self.start("--saves", "original", "--remember", game, mine, yours)
        ident, _ = self.entry()
        for gone, left in (mine, [game, yours]), (yours, [game]):
            os.remove(gone)
            self.started()
            said = self.start("--entry", ident)
            self.assertEqual(gone + " is not there" in said, left == [game])
            words = self.started()
            self.assertEqual([os.path.realpath(one) for one in words
                              if one.endswith(".hdm")], left)
            self.start("--entry", ident)
        os.rename(game, game + ".away")
        self.assertIn(game + " is not there",
                      self.start("--entry", ident, code=4))

    def test_added_twice(self):
        """Nothing went wrong, and the entry is called as in the menu."""
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        self.start(path)
        ident, _ = self.entry()
        self.assertIn('"a" is in your menu already',
                      self.start("--add", path))
        store = records.Store()
        with contextlib.redirect_stdout(io.StringIO()):
            command.rename(store, ident, "My Own")
        self.assertIn('"My Own" is in your menu already',
                      self.start("--add", path))
        self.assertFalse(os.path.exists(store.folder + "/last-error.txt"))

    def test_a_folder_of_axp98_that_no_entry_can_name(self):
        """Everybody who asks for an entry is told why there is none."""
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        other = self.file("b.hdm", b.fat_floppy({**DOS, "B": b""}, b.LOADER))
        with mock.patch.object(menu, "LAUNCHER", self.base + "/100%/pc98run"):
            for one in (path, path, other):
                said = self.start("--add", one, code=1)
                self.assertIn("/100%/pc98run. Move axp98 to a folder without",
                              said)
            # Nobody has asked now.
            self.assertNotIn("Move axp98", self.start(path))
        self.assertEqual(self.entries(), [])

    def test_a_player_that_is_not_there_is_no_test_build(self):
        """Only the name of one is set, and it is used nowhere."""
        del os.environ["AXP98_MENU"]
        self.start(self.file("a.hdm", b.fat_floppy(DOS, b.LOADER)))
        self.assertEqual(self.entry()[1]["Name"], "a")

    def test_a_menu_that_nobody_may_write_in(self):
        """The title starts, and the reason stands in the terminal."""
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        os.makedirs(self.apps)
        os.chmod(self.apps, 0o500)
        self.addCleanup(os.chmod, self.apps, 0o700)
        if os.access(self.apps, os.W_OK):
            self.skipTest("this user may write everywhere")
        with mock.patch.object(ask, "_terminal", return_value=False), \
                mock.patch.object(ask.subprocess, "run") as notified:
            said = self.start(path)
        self.assertTrue(self.started())
        self.assertIn('"a" got no entry in the menu: Permission denied in '
                      + self.apps + "\n", said)
        notified.assert_not_called()
        self.assertIn('"a" got no entry', self.start("--add", path, code=1))
        os.chmod(self.apps, 0o700)
        self.assertNotIn("no entry", self.start(path))
        self.assertEqual(self.entry()[1]["Name"], "a")

    def test_add_without_the_menu_part(self):
        """Somebody has copied the folder pc98run alone."""
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        before = tree(self.base)
        with mock.patch.object(menu, "PLACES", [self.base + "/none"]):
            self.assertIn('the folder "menu", which has to lie beside the '
                          'folder "pc98run"', self.start("--add", path,
                                                         code=4))
            self.assertEqual(tree(self.base), before)
            self.start(path)
        self.assertEqual(self.entries(), [])

    def test_pc98run_was_moved(self):
        """The next start of any title puts all entries right."""
        old = self.base + "/old/pc98run"
        os.makedirs(os.path.dirname(old))
        shutil.copy(self.bin + "/xnp21kai", old)
        with mock.patch.object(menu, "LAUNCHER", old):
            self.start(self.file("a.hdm", b.fat_floppy(DOS, b.LOADER)))
        ident, facts = self.entry()
        self.assertEqual(facts["Exec"], "%s --entry %s" % (old, ident))
        os.remove(old)
        self.start(self.file("b.hdm", b.fat_floppy({**DOS, "B": b"2"},
                                                   b.LOADER)))
        os.remove(next(path for path in self.entries()
                       if ident not in path))
        self.assertEqual(self.entry()[1]["Exec"], "%s --entry %s" % (
            menu.LAUNCHER, ident))

    def test_it_is_the_default(self):
        """Nobody has to switch the entries on."""
        del os.environ["AXP98_MENU"], os.environ["AXP98_PC98PLAY"]
        with mock.patch.object(player, "find", return_value=""):
            self.start(self.file("a.hdm", b.fat_floppy(DOS, b.LOADER)))
        self.assertEqual(self.entry()[1]["Name"], "a")

    def test_a_start_that_fails_makes_no_entry(self):
        self.install("xnp21kai", script="exit 1")
        self.start(self.file("a.hdm", b.fat_floppy(DOS, b.LOADER)), code=1)
        self.assertEqual(self.entries(), [])


class WhichGetOne(Case):
    def test_a_disk(self):
        said = self.start(self.floppy("Star Saga (1990)(Nobody)(Disk 1).hdm"))
        ident, facts = self.entry()
        self.assertEqual(ident, "axp98-pc98-" + os.path.basename(
            self.folder()))
        self.assertEqual(facts["Name"], "Star Saga")
        self.assertEqual(facts["Exec"], "%s --entry %s" % (menu.LAUNCHER,
                                                           ident))
        self.assertEqual(facts["StartupWMClass"], ident)
        self.assertIn("Game;", facts["Categories"])
        self.assertIn('"Star Saga" is in your menu now, under Games.', said)
        self.assertEqual(self.last_job()["title"]["app_id"], ident)
        self.assertEqual(self.last_job()["title"]["name"], "Star Saga")
        self.assertTrue(glob.glob("%s/data/icons/hicolor/32x32/apps/%s.png" % (
            self.base, ident)))

    def test_the_second_start_says_nothing(self):
        path = self.floppy()
        self.start(path)
        self.assertNotIn("menu", self.start(path))
        self.assertEqual(len(self.entries()), 1)

    def test_not_for_everything(self):
        self.start(self.file("setup.hdm", b.fat_floppy(INSTALLS, b.LOADER)))
        self.start(self.floppy("data.hdm", starts=False), code=None)
        self.start("--dry-run", self.floppy("dry.hdm"))
        self.act("sys.exit(4)")
        self.start(self.floppy("bad.hdm"), code=4)
        self.act("")
        self.start(self.program("tool/INSTALL.EXE"))
        self.assertEqual(self.entries(), [])

    def start(self, *arguments, code=0):
        if code is not None:
            return super().start(*arguments, code=code)
        return self.run_cli("--no-ask", *arguments)[2]

    def test_ten_seconds(self):
        """After that it counts as running, whatever comes later."""
        with mock.patch.object(menu, "LONG", 0.3):
            self.act("import time; time.sleep(1); sys.exit(1)")
            self.start(self.floppy(), code=1)
        self.assertEqual(len(self.entries()), 1)

    def test_a_test_build_and_the_setting(self):
        for value in ("", "off"):
            os.environ["AXP98_MENU"] = value
            self.start(self.floppy())
            self.assertEqual(self.entries(), [])
            self.assertEqual(self.last_job()["title"]["app_id"], "pc98run")

    def test_without_the_menu_part(self):
        with mock.patch.object(menu, "PLACES", []):
            path = self.floppy()
            self.start(path)
            self.assertEqual(self.entries(), [])
            self.assertEqual(self.last_job()["title"]["app_id"], "pc98run")

    def test_an_error_in_the_menu_part(self):
        os.makedirs(os.path.dirname(self.apps), exist_ok=True)
        with open(self.apps, "w", encoding="ascii"):
            pass                                # a file where a folder belongs
        self.start(self.floppy())
        self.assertEqual(len(self.calls("--job")), 1)

    def test_add(self):
        said = self.start("--add", self.program())
        self.assertIn("is in your menu now", said)
        self.assertEqual(self.calls("--job"), [])
        self.start("--entry", self.entry()[0])
        self.assertEqual(len(self.calls("--job")), 1)
        self.assertIn("already", self.start("--add", self.program()))

    def test_other_emulators(self):
        self.install("xnp21kai", "dosbox-x")
        for name in ("xnp21kai", "dosbox-x"):
            _, text, _ = self.run_cli("--no-ask", "--dry-run", "--engine",
                                      name, self.floppy())
            self.assertIn("pc98run", text)
        path = self.floppy()
        self.start(path, "--engine", "dosbox-x")
        ident, _ = self.entry()
        with mock.patch.object(subprocess, "Popen",
                               side_effect=subprocess.Popen) as opened:
            self.start(path, "--engine", "xnp21kai")
            self.assertIn("--class=" + ident, opened.call_args.args[0])
            self.start(path, "--engine", "dosbox-x")
            self.assertEqual(opened.call_args.kwargs["env"][
                "SDL_VIDEO_X11_WMCLASS"], ident)


class Names(Case):
    def name_for(self, path, *more):
        """The name of the entry that this file gets in a new home."""
        shutil.rmtree(self.base + "/data", ignore_errors=True)
        self.start(path, *more)
        return self.entry()[1]["Name"]

    def test_the_folder_of_many_titles_names_none(self):
        for path, name in (
                ("PC98 Games/QX2.hdm", "QX2"), ("Downloads/A7.hdm", "A7"),
                ("Quest of Two/DISK1.hdm", "Quest of Two"),
                ("ゲーム/月猫.hdm", "月猫"), ("roms/DISK1.hdm", "DISK1")):
            self.assertEqual(self.name_for(self.floppy(path)), name)
        self.floppy("Star Saga/other.hdm")
        self.assertEqual(self.name_for(self.floppy("Star Saga/saga.hdm")),
                         "saga")
        self.floppy("Star Quest/quest_2.hdm", starts=False)
        self.floppy("Star Quest/quest_1_en.hdm")
        self.assertEqual(self.name_for(self.floppy("Star Quest/quest_1.hdm")),
                         "Star Quest")

    def test_a_folder_of_general_words_for_one_title(self):
        for path, name in (
                ("Hard Test/DISK1.hdm", "Hard Test"),
                ("The Games/A.hdm", "The Games"),
                ("Old Stuff/Hard Test 2/DISK_A.hdm", "Hard Test 2"),
                ("Library/PROGRAM.hdm", "Library"),
                ("Original/SYSTEM.hdm", "Original"),
                ("Retro/Japan/1.hdm", "Japan"),
                ("ゲームの集/DISK1.hdm", "ゲームの集"),
                ("Downloads/A.hdm", "A")):
            self.assertEqual(self.name_for(self.floppy(path)), name)
        # Another title lies there, too.
        self.floppy("Library/Star Saga/DISK1.hdm")
        self.assertEqual(self.name_for(self.floppy("Library/PROGRAM.hdm")),
                         "PROGRAM")

    def test_two_versions_of_one_title(self):
        def disk(path):
            return self.file(path, b.fat_floppy({
                **DOS, "WHO": path.encode()}, b.LOADER))

        for folder in ("Original", "Patched", "Mark 2"):
            self.start(disk("Star Saga/%s/DISK1.hdm" % folder))
        found = {re.search("^Name=(.*)$", text, re.M).group(1)
                 for text in map(self.text_of, self.entries())}
        self.assertEqual(found, {"Star Saga (Original)",
                                 "Star Saga (Patched)", "Star Saga (Mark 2)"})
        for path, name in (
                ("PC98/Original/DISK2.hdm", "Original"),
                ("Maker/Star Quest/DISK1.hdm", "Star Quest"),
                ("Maker/Moon Quest/DISK1.hdm", "Moon Quest"),
                ("Third Quest/DISK1.hdm", "Third Quest"),
                ("Third Quest/Fixed/DISK1.hdm", "Third Quest (Fixed)")):
            self.assertEqual(self.name_for(disk(path)), name)
        self.assertEqual(self.name_for(self.program(
            "Moon Quest/English/GAME.EXE")), "Moon Quest (English)")

    @staticmethod
    def text_of(path):
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def test_the_home_folder_names_no_title(self):
        with mock.patch.dict(os.environ, {"HOME": self.games + "/eugenia"}):
            self.assertEqual(self.name_for(self.floppy("eugenia/DISK1.hdm")),
                             "DISK1")

    def test_a_name_in_the_code_page_of_the_pc98(self):
        path = self.floppy("x/a.hdm")
        raw = os.path.dirname(path) + "/" + os.fsdecode(
            "夢の話 (1990).hdm".encode("cp932"))
        os.rename(path, raw)
        self.assertEqual(self.name_for(raw), "夢の話")

    def test_a_program_in_a_folder_without_a_name(self):
        for path, name in (("Quest/GAME.EXE", "Quest"),
                           ("game/QUEST.EXE", "QUEST"),
                           ("Downloads/QUEST.EXE", "QUEST")):
            self.assertEqual(self.name_for(self.program(path)), name)

    def test_window_and_entry_have_one_name(self):
        for folder, name in (("One", "story"), ("Two", "story (Two)")):
            self.start(self.file(folder + "/story.hdm", b.fat_floppy(
                {**DOS, folder: b"1"}, b.LOADER)))
            self.assertEqual(self.last_job()["title"]["name"], name)
        found = {}
        for path in self.entries():
            with open(path, encoding="utf-8") as handle:
                found[handle.read().split("\nName=")[1].split("\n")[
                    0]] = os.path.basename(path)[:-8]
        self.assertEqual(set(found), {"story", "story (Two)"})
        with mock.patch.object(ask, "choose", return_value=0) as asked:
            self.run_cli("--entry", found["story (Two)"], "--uninstall")
        self.assertIn('Uninstall "story (Two)"?', asked.call_args.args[1])

    def last_job(self):
        """That of the last start, when there are several titles."""
        path = max(glob.glob(self.titles + "/*/engine-pc98play/job.json"),
                   key=os.path.getmtime)
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)


class WhatItStarts(Case):
    def test_disks_without_their_originals(self):
        first = self.floppy("saga_1.hdm")
        self.floppy("saga_2.hdm", starts=False)
        self.start(first)
        before, ident = self.last_job(), self.entry()[0]
        with open(before["floppies"][0]["file"], "r+b") as out:
            out.seek(700000)
            out.write(b"a save")
        before["notes"] = []                    # "found 1 more disk"
        saved = tree(self.folder() + "/media")
        with open(self.folder() + "/manifest.json",
                  encoding="utf-8") as handle:
            listed = handle.read()
        shutil.rmtree(self.games)
        self.start("--entry", ident)
        self.assertEqual(self.last_job(), before)
        self.assertEqual(tree(self.folder() + "/media"), saved)
        with open(self.folder() + "/manifest.json",
                  encoding="utf-8") as handle:
            self.assertEqual(handle.read(), listed)
        self.assertEqual(self.profile().get("source", section="title"), first)

    def test_kinds_of_images(self):
        body = b.hard_disk_body(DOS)
        disk = b.fat_floppy(DOS, b.LOADER)
        for name, data in (("a.hdi", b.hdi(body)), ("b.nhd", b.nhd(body)),
                           ("c.d88", b.d88(disk) + b.d88(disk[::-1])),
                           ("d.fdi", b.fdi(disk))):
            with self.subTest(name):
                shutil.rmtree(self.base + "/data", ignore_errors=True)
                path = self.file("one/" + name, data)
                self.start(path)
                before, ident = self.last_job(), self.entry()[0]
                with open("%s/data/axp98/menu/%s.json" % (self.base, ident),
                          encoding="utf-8") as handle:
                    self.assertEqual(json.load(handle)["drawing"], "harddisk"
                                     if name[0] in "ab" else "floppy")
                os.remove(path)
                self.start("--entry", ident)
                self.assertEqual(self.last_job(), before)

    def test_the_program_that_was_opened(self):
        self.program("game/OTHER.EXE")
        self.start(self.program())
        self.start(self.games + "/game/OTHER.EXE")
        ident, facts = self.entry()
        self.assertEqual(facts["Name"], "game")
        shutil.rmtree(self.games)
        self.start("--entry", ident)
        self.assertEqual(self.last_job()["program"]["path"], "GAME.EXE")
        self.start("--entry", ident, "--start", "OTHER.EXE", "--remember")
        self.start("--entry", ident)
        self.assertEqual(self.last_job()["program"]["path"], "OTHER.EXE")

    def test_a_program_that_needed_the_platform(self):
        """Nothing in it tells whether it is for the PC-98 or the IBM PC."""
        self.start("--platform", "pc98", self.program(data=b.exe(b"\x90")))
        self.start("--entry", self.entry()[0])
        self.assertEqual(len(self.calls("--job")), 2)

    def test_a_program_with_words(self):
        self.program("game/OTHER.EXE")
        self.program()
        self.start(self.games + "/game", "--start", "OTHER.EXE /P 2")
        self.start("--entry", self.entry()[0])
        self.assertEqual((self.last_job()["program"]["path"],
                          self.last_job()["program"]["arguments"]),
                         ("OTHER.EXE", "/P 2"))

    def test_saves_in_the_original(self):
        path = self.floppy()
        self.start(path, "--saves", "original", "--remember")
        ident, _ = self.entry()
        self.start("--entry", ident)
        self.assertEqual(self.last_job()["saves"], "original")
        os.rename(path, path + ".away")
        said = self.start("--entry", ident, code=4)
        self.assertIn(path, said)
        self.assertIn("Connect its drive", said)
        self.assertEqual(self.entry()[0], ident)
        os.rename(path + ".away", path)
        self.start("--entry", ident)

    def test_a_folder_with_saves(self):
        """A save in the private copy is no change of the original, and the
        folder is known again after a start from the entry."""
        path = self.program()
        self.start(path)
        ident, copy = self.entry()[0], self.folder() + "/drive_c"
        with open(copy + "/SAVE.DAT", "wb") as out:
            out.write(b"level 7")
        kept = self.folder() + "/folder.json"
        with open(kept, encoding="utf-8") as handle:
            before = json.load(handle)
        said = self.start("--entry", ident)
        self.assertNotIn("changed", said)
        with open(kept, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle), before)
        os.rename(self.games + "/game", self.games + "/moved")
        self.start("--entry", ident)
        self.start(self.games + "/moved/GAME.EXE")
        self.assertEqual(self.entry()[0], ident)
        with open(copy + "/SAVE.DAT", "rb") as handle:
            self.assertEqual(handle.read(), b"level 7")
        self.start("--entry", ident, "--reset-saves")   # from the new place
        self.assertFalse(os.path.exists(copy + "/SAVE.DAT"))

    def test_an_overlay(self):
        """It needs the original folder, also when there is a copy as well."""
        self.install("dosbox-x")
        path, engine = self.program(), ("--engine", "dosbox-x")
        self.start(path, *engine, "--saves", "overlay")
        ident = self.entry()[0]
        self.start(path, *engine, "--saves", "copy")
        self.start("--entry", ident, *engine)
        for name, place in (("drive_c", self.games + "/game"),
                            ("changes", self.folder() + "/overlay")):
            self.assertEqual(os.path.realpath(
                self.folder() + "/engine-dosbox-x/" + name),
                os.path.realpath(place))
        shutil.rmtree(self.games)
        self.assertIn("Connect its drive",
                      self.start("--entry", ident, code=4))

    def test_a_folder_of_a_later_version(self):
        self.start(self.program())
        with open(self.folder() + "/folder.json", "w",
                  encoding="utf-8") as out:
            out.write('{"format": 99}')
        self.assertIn("later version",
                      self.start("--entry", self.entry()[0], code=4))

    def test_a_lost_copy_is_made_again(self):
        self.start(self.floppy())
        ident, _ = self.entry()
        shutil.rmtree(self.folder() + "/media")
        self.start("--entry", ident)
        self.assertTrue(os.listdir(self.folder() + "/media"))

    def test_two_starts_at_once(self):
        self.start(self.floppy())
        ident, _ = self.entry()
        work = menu.workdir.Work(self.folder())
        work.lock()
        self.addCleanup(work.unlock)
        self.assertIn("already running",
                      self.start("--entry", ident, code=4))

    def test_wrong_words(self):
        for words in (("--entry", "x", "y"), ("--uninstall",),
                      ("--uninstall", "z"), ()):
            self.assertEqual(self.run_cli(*words)[0], 2)
        for ident in ("x", "axp98-pc98-../../x", "axp98-alpha-a-1"):
            self.start("--entry", ident, code=4)


class HowItGoes(Case):
    def test_uninstall(self):
        path = self.floppy()
        original = tree(self.games)
        self.start(path)
        ident, _ = self.entry()
        folder = self.folder()
        copies = tree(folder + "/media")
        with mock.patch.object(ask, "choose", return_value=1):
            self.assertEqual(self.run_cli("--entry", ident,
                                          "--uninstall")[0], 3)
        self.assertEqual(self.entry()[0], ident)
        with mock.patch.object(ask, "choose", return_value=0) as asked:
            self.assertEqual(self.run_cli("--entry", ident,
                                          "--uninstall")[0], 0)
        self.assertIn("Your original files are not touched",
                      asked.call_args.args[1])
        self.assertEqual(self.entries(), [])
        self.assertEqual(tree(self.games), original)
        kept, = glob.glob(self.titles + "/.removed-*/" +
                          os.path.basename(folder))
        self.assertEqual(sorted(tree(kept + "/media").values()),
                         sorted(copies.values()))
        self.assertIn("no longer installed",
                      self.start("--entry", ident, code=4))
        self.start(path)
        self.assertEqual(self.entry()[0], ident)

    def test_two_titles_in_one_second(self):
        for name in ("one", "two"):
            self.start(self.file(name + ".hdm", b.fat_floppy(
                {**DOS, name: b"1"}, b.LOADER)))
        with mock.patch.object(ask, "choose", return_value=0), \
                mock.patch.object(menu.workdir.time, "time",
                                  return_value=1e9):
            for path in self.entries():
                self.assertEqual(self.run_cli(
                    "--entry", os.path.basename(path)[:-8],
                    "--uninstall")[0], 0)
        self.assertEqual(self.entries(), [])
        self.assertEqual(len(glob.glob(self.titles + "/.removed-*/*")), 4)

    def test_a_message_has_no_tags(self):
        with mock.patch.dict(os.environ, {"DISPLAY": ":nothing"}), \
                mock.patch.object(ask, "_terminal", return_value=False), \
                mock.patch.object(shutil, "which", return_value="/x"), \
                mock.patch.object(ask.subprocess, "run") as run:
            ask.tell("<b>-x</b> & more")
        self.assertEqual(run.call_args.args[0][-3:], [
            "--", "pc98run", "&lt;b&gt;-x&lt;/b&gt; &amp; more"])

    def test_uninstall_when_nobody_can_be_asked(self):
        """A display that does not work is like no display."""
        self.start(self.floppy())
        ident, _ = self.entry()
        said = []
        for changes in ({}, {"DISPLAY": ":pc98run-test"},
                        {"WAYLAND_DISPLAY": "pc98run-test",
                         "XDG_RUNTIME_DIR": self.base}):
            env = {key: value for key, value in os.environ.items()
                   if key not in ("DISPLAY", "WAYLAND_DISPLAY")}
            env["PATH"] = self.bin + ":/usr/bin"
            done = subprocess.run(
                [sys.executable, "-B", os.path.join(
                    HERE, os.pardir, os.pardir, "menu", "bin", "axp98-menu"),
                 "remove", ident], env={**env, **changes}, check=False,
                stdin=subprocess.DEVNULL, capture_output=True, text=True)
            said.append((done.returncode, re.sub(
                r"removed-[0-9-]+", "removed", done.stderr)))
        self.assertEqual(said[0][0], 3)
        self.assertIn("stopped, nothing was started: Uninstall", said[0][1])
        self.assertEqual(said[1:], said[:1] * 2)
        self.assertEqual(self.entry()[0], ident)

    def test_remove_from_menu(self):
        self.start(self.floppy())
        ident, _ = self.entry()
        shutil.rmtree(self.folder())
        with mock.patch.object(ask, "choose", return_value=0) as asked:
            self.assertEqual(self.run_cli("--entry", ident)[0], 4)
        self.assertEqual(asked.call_args.args[2], ["Remove from Menu"])
        self.assertEqual(self.entries(), [])

    def test_a_deleted_entry_stays_away(self):
        path = self.floppy()
        self.start(path)
        os.remove(self.entries()[0])
        self.start(path)
        self.assertEqual(self.entries(), [])


if __name__ == "__main__":
    unittest.main()
