# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Finding disks, profiles, private copies and the plans for each engine.

No emulator is started: small stand-in programs take their place."""

import contextlib
import glob
import hashlib
import io
import itertools
import os
import resource
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, os.pardir, "src")]

import builders as b  # noqa: E402
from pc98run import (ask, cli, detect, display, engines, profiles, siblings,  # noqa
                     titles, workdir)

DOS = {"IO.SYS": b"io", "MSDOS.SYS": b"dos", "COMMAND.COM": b"c",
       "AUTOEXEC.BAT": b"GAME\r\n", "GAME.EXE": b"x"}


def no_core_dumps():
    """When something crashes here, the system must not keep a record of that.
    When a crash goes to a program such as systemd-coredump, the limit 0 is
    not enough, but 1 byte is. Every stand-in gets this limit from us."""
    with contextlib.suppress(ValueError, OSError):  # it is 0 already
        resource.setrlimit(resource.RLIMIT_CORE, (1, 1))


def crash(number):
    """A stand-in that crashes on purpose. It tells the kernel first that
    there is nothing to keep: a limit of 0 can't be raised to 1."""
    return 'exec "%s" -I -c "import ctypes, os; ctypes.CDLL(None).prctl(4, ' \
        '0, 0, 0, 0); os.kill(os.getpid(), %d)"' % (sys.executable, number)


def tree(folder):
    """Every file below a folder with its check sum and time."""
    out = {}
    for root, _, files in os.walk(folder):
        for name in files:
            path = os.path.join(root, name)
            with open(path, "rb") as handle:
                out[path] = (hashlib.sha256(handle.read()).hexdigest(),
                             os.stat(path).st_mtime_ns)
    return out


class Home(unittest.TestCase):
    """A scratch home, and stand-ins for the emulators."""

    has_player = False              # test_player.py has a stand-in for it

    def setUp(self):
        no_core_dumps()
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = scratch.name
        self.games = os.path.join(self.base, "games")
        self.bin = os.path.join(self.base, "bin")
        os.makedirs(self.games)
        os.makedirs(self.bin)
        patch = mock.patch.dict(os.environ, {
            "XDG_CONFIG_HOME": self.base + "/config",
            "XDG_DATA_HOME": self.base + "/data", "HOME": self.base,
            "PATH": self.bin, "DISPLAY": ":pc98run-test",
            # Without this a program could find your own Wayland desktop.
            "XDG_RUNTIME_DIR": self.base,
            "AXP98_MENU": "off",                # see test_menu.py
            # Never a player that was built in this source folder.
            "AXP98_PC98PLAY": "pc98play"})
        patch.start()
        self.addCleanup(patch.stop)
        for name in ("WAYLAND_DISPLAY",):
            os.environ.pop(name, None)

    def install(self, *names, script="exit 0"):
        for name in names:
            path = os.path.join(self.bin, name)
            with open(path, "w", encoding="utf-8") as out:
                out.write("#!/bin/sh\n%s\n" % script)
            os.chmod(path, 0o755)

    def file(self, name, data=b""):
        path = os.path.join(self.games, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as out:
            out.write(data)
        return path

    def run_cli(self, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(arguments))
        if not self.has_player:     # then nobody is told about it
            self.assertNotIn("pc98play", out.getvalue() + err.getvalue())
        return code, out.getvalue(), err.getvalue()


class Siblings(Home):
    def names(self, first, *others, boots=None):
        paths = [self.file(name) for name in (first,) + others]
        return [os.path.basename(path)
                for path in siblings.find(paths[0], boots)]

    def test_numbered_and_lettered_disks(self):
        self.assertEqual(
            self.names("Game (Disk 2 of 3).fdi", "Game (Disk 1 of 3).fdi",
                       "Game (Disk 3 of 3).fdi", "Other (Disk 1 of 2).fdi"),
            ["Game (Disk 1 of 3).fdi", "Game (Disk 2 of 3).fdi",
             "Game (Disk 3 of 3).fdi"])
        self.assertEqual(self.names("TITLEB.D88", "TITLEA.D88", "ELSE.D88"),
                         ["TITLEA.D88", "TITLEB.D88"])

    def test_system_first_user_last(self):
        self.assertEqual(
            self.names("saga_d2.hdm", "saga_us.hdm", "saga_sy.hdm",
                       "saga_d1.hdm"),
            ["saga_sy.hdm", "saga_d1.hdm", "saga_d2.hdm", "saga_us.hdm"])

    def test_two_titles_that_both_start_stay_apart(self):
        self.assertEqual(self.names("Quest 1.fdi", "Quest 2.fdi",
                                    boots=lambda path: True),
                         ["Quest 1.fdi"])

    def test_other_versions_are_left_out(self):
        self.assertEqual(self.names("Game (Disk 1).fdi", "Game (Disk 2).fdi",
                                    "Game (Disk 2)[a].fdi"),
                         ["Game (Disk 1).fdi", "Game (Disk 2).fdi"])

    def test_two_versions_of_one_disk(self):
        """Only one of them belongs to the set: the one that was opened, or
        the one that fits the opened disk."""
        numbers = ("game_1.hdm", "game_1_en.hdm", "game_2.hdm")
        words = ("Game (Disk 1).hdm", "Game (Disk 1) [T-En].hdm",
                 "Game (Disk 2).hdm")
        both = tuple("Game (Disk %d of 3)%s.d88" % (number, version)
                     for number, version in (
                         (1, ""), (1, " [T-En by A v1.0]"), (2, ""),
                         (2, " [T-En by A v1.0]"), (3, "")))
        letters = ("quest1e.fdi", "quest1j.fdi", "quest2.fdi")
        front = ("valley1.fdi", "valleyen1.fdi", "valley2.fdi")
        master = ("Disk A.fdi", "Disk A (Master).fdi", "Disk B.fdi")
        middle = ("game_1.hdm", "game_2.hdm", "game_2_en.hdm", "game_3.hdm")
        for number, (files, opened, wanted) in enumerate((
                (numbers, 0, (0, 2)), (numbers, 1, (1, 2)),
                (numbers, 2, (0, 2)),
                (words, 0, (0, 2)), (words, 1, (1, 2)), (words, 2, (0, 2)),
                (both, 0, (0, 2, 4)), (both, 1, (1, 3, 4)),
                (both, 2, (0, 2, 4)), (both, 3, (1, 3, 4)),
                (both, 4, (0, 2, 4)),
                (letters, 0, (0, 2)), (letters, 1, (1, 2)),
                (front, 0, (0, 2)), (front, 1, (1, 2)), (front, 2, (0, 2)),
                (master, 0, (0, 2)), (master, 1, (1, 2)), (master, 2, (0, 2)),
                (middle, 0, (0, 1, 3)), (middle, 2, (0, 2, 3)))):
            with self.subTest(files[opened]):
                names = ["%d/%s" % (number, name) for name in files]
                names.insert(0, names.pop(opened))
                self.assertEqual(self.names(*names),
                                 [files[one] for one in wanted])
        self.assertEqual(self.names("e/2E.hdm", "e/2J.hdm"), ["2E.hdm"])

    def test_another_version_that_starts_is_no_other_title(self):
        self.assertEqual(
            self.names("quest_1.fdi", "quest_1_en.fdi", "quest_2.fdi",
                       boots=lambda path: "_1" in path),
            ["quest_1.fdi", "quest_2.fdi"])

    def test_names_that_only_look_like_versions(self):
        for number, files in enumerate((
                ("DISK_D1.FDI", "DISK_D2.FDI"),
                ("Disks101.D88", "Disks102.D88", "Disks103.D88"),
                ("Fair Disk 9 (J) A.FDI", "Fair Disk 9 (J) B.FDI"),
                ("saga_da.hdm", "saga_en.hdm", "saga_op.hdm", "saga_sy.hdm"),
                ("Game (Disk 1).hdm", "Game (Disk 1)(User Disk).hdm"),
                ("game1.hdm", "game1op.hdm", "game2.hdm"),
                tuple("2%s.hdm" % letter for letter in "ABCDEFGHIJ"),
                tuple("Quest4_%s.fdi" % letter for letter in "abcdefghij"),
                tuple("Quest Disk 2%s.fdi" % letter for letter in "ABE"))):
            with self.subTest(files[0]):
                self.assertEqual(sorted(self.names(*(
                    "%d/%s" % (number, name) for name in files))),
                    sorted(files))


class Titles(Home):
    def test_disk_that_starts_goes_first(self):
        self.file("saga1.hdm", b.plain_floppy(b""))
        self.file("saga2.hdm", b.plain_floppy(b.LOADER))
        title = titles.from_paths([os.path.join(self.games, "saga1.hdm")])
        self.assertEqual([os.path.basename(r.path) for r in title.reports],
                         ["saga2.hdm", "saga1.hdm"])

    def test_choosing_a_program(self):
        pick = titles.suggest
        self.assertEqual(pick(["A.EXE", "B.EXE"], "b /x")[:2],
                         ("B.EXE", "/x"))
        self.assertEqual(pick(["A.EXE", "PMD.COM"])[0], "A.EXE")
        self.assertEqual(pick(["A.EXE", "B.EXE"]),
                         ("", "", ["A.EXE", "B.EXE"]))

    def test_messages(self):
        with self.assertRaisesRegex(titles.TitleError, "does not exist"):
            titles.from_paths([self.games + "/none.fdi"])
        with self.assertRaisesRegex(titles.TitleError, "no DOS program"):
            titles.from_paths([self.games])


class Profiles(Home):
    def test_kept_as_text_with_unknown_keys(self):
        profile = profiles.Profile("a-1")
        profile.set("engine", "xnp2")
        profile.set("GAME.EXE", "pc98", "programs")
        profile.set("clk_mult", "12", "xnp2")
        profile.save()
        again = profiles.Profile("a-1")
        self.assertEqual(again.get("engine"), "xnp2")
        self.assertEqual(again.get("GAME.EXE", section="programs"), "pc98")
        self.assertEqual(again.extras("xnp2"), {"clk_mult": "12"})
        self.assertTrue(again.path.startswith(self.base + "/config/pc98run"))

    def test_every_name_of_a_file_comes_back(self):
        """Also one that looks like a part of the profile itself."""
        plain = ["GAME.EXE", "SUB/A B.EXE", "A;B#C[D].EXE", "\u6708\u732b.EXE",
                 'A"B".EXE', "C:\\A.EXE /P", '"', os.fsdecode(b"\x8c\x8e.EXE")]
        odd = ["A=B.EXE", "=.EXE", "[A].EXE", "[run]", "#A.EXE", ";A.EXE",
               " A.EXE", "A.EXE ", "\u3000A.EXE", "A\nB.EXE", "A\r.EXE",
               "\n[run]\nsaves = original", '"A"', '"A=B"', "A\tB.EXE",
               os.fsdecode(b"\x8c\x8e=.EXE")]
        for name in plain + odd:
            with self.subTest(name):
                profile = profiles.Profile("a-1")
                profile.set(name, "ibmpc", "programs")
                profile.set("GAME", "pc98", "programs")
                for key, section in (("source", "title"), ("start", "run"),
                                     ("menu_program", "state")):
                    profile.set(key, name, section)
                profile.save()
                again = profiles.Profile("a-1")
                self.assertEqual(again.get(name, section="programs"), "ibmpc")
                self.assertEqual(again.get("GAME", section="programs"),
                                 "pc98")
                self.assertEqual(again.get("saves"), "")
                for key, section in (("source", "title"), ("start", "run"),
                                     ("menu_program", "state")):
                    self.assertEqual(again.get(key, section=section), name)
                    again.set(key, name, section)
                again.set(name, "ibmpc", "programs")
                self.assertFalse(again.changed)
                with open(again.path, encoding="utf-8",
                          errors="surrogateescape") as handle:
                    text = handle.read()
                # Old versions read those that they could write.
                self.assertEqual("\nstart = %s\n" % name in text and
                                 "\n%s = ibmpc\n" % name in text,
                                 name in plain)
                os.remove(again.path)

    def test_a_file_that_cannot_be_written_leaves_nothing(self):
        path = self.base + "/config/x"
        profiles.write_whole(path, "old")
        with mock.patch.object(profiles.os, "replace",
                               side_effect=OSError(28, "full")):
            with self.assertRaises(OSError):
                profiles.write_whole(path, "new")
        self.assertEqual(os.listdir(self.base + "/config"), ["x"])
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "old")


class Engines(Home):
    def job(self, **settings):
        job = engines.Job("T", self.base + "/engine")
        for key, value in settings.items():
            setattr(job, key, value)
        return job

    def test_choice_by_content(self):
        self.install("xnp21kai", "xnp2", "dosbox-x")
        disks = self.job(floppies=["a.d88"], formats={"D88"})
        self.assertEqual(engines.pick(disks).name, "xnp21kai")
        self.assertEqual(engines.pick(disks, "dosbox-x").name, "dosbox-x")
        self.assertEqual(engines.pick(self.job(root="/g")).name, "dosbox-x")
        self.assertEqual(engines.pick(self.job(
            floppies=["a.d88"], starts=detect.NEEDS_DOS)).name, "dosbox-x")
        with self.assertRaisesRegex(engines.EngineError, "NFD"):
            engines.pick(self.job(formats={"NFD"}), "xnp2")
        with self.assertRaisesRegex(engines.EngineError, "folder"):
            engines.pick(self.job(root="/g"), "xnp21kai")

    def test_nothing_installed(self):
        with self.assertRaisesRegex(engines.EngineError, "not installed"):
            engines.pick(self.job(formats={"D88"}))

    def test_speed_and_paths_are_checked(self):
        with self.assertRaises(engines.EngineError):
            engines.BY_NAME["xnp2"].plan(self.job(speed="quick"))
        with self.assertRaises(engines.EngineError):
            engines.BY_NAME["xnp2"].plan(self.job(hard_disks=["/a\nb=c"]))

    def test_dosbox_batch_lines(self):
        plan = engines.BY_NAME["dosbox-x"].plan(self.job(
            root="/games/x", overlay="/data/o", program="SUB/GO.BAT",
            arguments="/s"))
        text = plan.files["dosbox-x.conf"]
        self.assertIn("machine = pc98", text)
        self.assertIn('/changes" -t overlay', text)
        self.assertIn("cd \\SUB\ncall GO.BAT /s\nexit", text)
        self.assertNotIn("/games/x", text)
        for name in ("#X.COM", "@X.COM", "[X].COM"):
            # These signs have a meaning at the start of a line.
            plan = engines.BY_NAME["dosbox-x"].plan(self.job(
                root="/games/x", program=name))
            self.assertIn("\nc:\n.\\%s\nexit" % name,
                          plan.files["dosbox-x.conf"])

    def test_neetan_command(self):
        plan = engines.BY_NAME["neetan"].plan(self.job(
            floppies=["a", "b", "c"], hard_disks=["h"]))
        command = " ".join(plan.command)
        self.assertIn("--fdd1 a --fdd1 c --fdd2 b", command)
        self.assertIn("--hdd1 h", command)
        self.assertFalse(engines.BY_NAME["neetan"].tested)

    def test_a_number_means_megahertz(self):
        def plan(name, speed):
            return engines.BY_NAME[name].plan(self.job(speed=speed))

        neko = plan("xnp21kai", "12")
        self.assertIn("clk_mult=5\n", neko.files["np2rc"])
        self.assertIn("12 MHz becomes 12.3 MHz", " ".join(neko.notes))
        self.assertIn("clk_mult=1\n", plan("xnp2", "1.5").files["np2rc"])
        dosbox = plan("dosbox-x", "20")
        self.assertIn("cycles = fixed 15000\n",
                      dosbox.files["dosbox-x.conf"])
        self.assertIn("estimate", " ".join(dosbox.notes))
        for speed, model in (("8", "PC9801VX"), ("12.9", "PC9801VX"),
                             ("17", "PC9801RS"), ("25", "PC9801RA"),
                             ("40", "PC9821AS"), ("100", "PC9821AP")):
            self.assertIn(model, plan("neetan", speed).command)
        for name in ("xnp2", "dosbox-x", "neetan"):
            for speed in ("20000", "0", "-5", "1e2", "12 MHz"):
                with self.assertRaisesRegex(engines.EngineError, "MHz"):
                    plan(name, speed)
        with self.assertRaisesRegex(engines.EngineError, "cpu.cycles"):
            plan("dosbox-x", "20000")

    def test_a_wrong_number_is_explained_for_the_emulator_in_use(self):
        for name, key in (("xnp21kai", "clk_mult = "), ("xnp2", "clk_mult = "),
                          ("dosbox-x", "cpu.cycles = fixed "),
                          ("neetan", "machine = PC98")):
            for speed in ("0", "1001"):
                with self.subTest(name + " " + speed):
                    with self.assertRaises(engines.EngineError) as caught:
                        engines.BY_NAME[name].plan(self.job(speed=speed))
                    text = str(caught.exception)
                    self.assertIn("from 1 to 1000", text)
                    self.assertIn('"' + key, text)
                    self.assertIn("[%s]" % name, text)
                    self.assertEqual("dosbox" in text, name == "dosbox-x")

    def neetan(self, *shapes, **settings):
        """(model, notes) for hard disks of these shapes."""
        job = self.job(hard_disks=["h"] * len(shapes), shapes=list(shapes),
                       **settings)
        plan = engines.BY_NAME["neetan"].plan(job)
        return plan.command[plan.command.index("--machine") + 1], \
            " ".join(plan.notes)

    def test_neetan_machine_follows_the_hard_disk(self):
        large, small, odd = (512, 17, 4, 1000), (256, 33, 8, 310), \
            (256, 33, 4, 320)
        for speed, model in (("slow", "PC9801VX"), ("normal", "PC9801RA"),
                             ("fast", "PC9821AS")):
            self.assertEqual(self.neetan(speed=speed)[0], model)
            self.assertEqual(self.neetan(small, speed=speed)[0], model)
        for speed, model in (("slow", "PC9821AS"), ("normal", "PC9821AS"),
                             ("fast", "PC9821AP"), ("10", "PC9821AS"),
                             ("66", "PC9821AP")):
            found, notes = self.neetan(small, large, speed=speed)
            self.assertEqual(found, model)
            self.assertIn("needs the PC-9821 class", notes)
            self.assertIn("another layout", notes)
        self.assertIn("refuse", self.neetan(odd)[1])
        self.assertNotIn("refuse", self.neetan(small)[1])
        named, notes = self.neetan(large, extras={"machine": "PC9801RA"})
        self.assertEqual(named, "PC9801RA")
        self.assertIn("will probably not open it", notes)

    def test_neetan_gets_no_hard_disk_unasked(self):
        self.install("neetan")
        self.assertEqual(engines.pick(self.job(
            floppies=["a"], formats={"D88"})).name, "neetan")
        disk = self.job(hard_disks=["h"], formats={"HDI"})
        with self.assertRaisesRegex(engines.EngineError, "layout"):
            engines.pick(disk)
        self.assertEqual(engines.pick(disk, "neetan").name, "neetan")
        self.install("dosbox-x")
        self.assertEqual(engines.pick(disk).name, "dosbox-x")

    def test_free_font_header(self):
        font = b"BM" + bytes(8) + (62).to_bytes(4, "little") + bytes(48) \
            + b"x" * 100
        self.assertEqual(int.from_bytes(
            engines.complete_bitmap(font)[34:38], "little"), 100)


class View(Home):
    """Display route and way of drawing, with a pretended session."""

    GOOD = display.Driver("Some Card", "4.6")
    SOFT = display.Driver("llvmpipe (LLVM)", "4.6")

    def view(self, engine, session, driver=GOOD, **settings):
        self.install("dosbox-x", "xnp21kai")
        job = engines.Job("T", self.base + "/engine")
        for key, value in settings.items():
            setattr(job, key, value)
        with mock.patch.object(display, "session", return_value=session), \
                mock.patch.object(display, "driver", return_value=driver):
            return engines.BY_NAME[engine].view(job)

    def test_routes(self):
        self.assertEqual(self.view("xnp21kai", ["x11"]).route_text, "X11")
        both = self.view("dosbox-x", ["wayland", "x11"])
        self.assertEqual(both.route, "x11")
        self.assertIn("Xwayland", both.route_text)
        only = self.view("xnp21kai", ["wayland"])
        self.assertEqual(only.route, "")
        self.assertIn("Xwayland", only.route_text)
        with self.assertRaisesRegex(engines.EngineError, "no wayland"):
            self.view("xnp21kai", ["wayland", "x11"], display="wayland")

    def test_build_with_sdl2_can_use_wayland(self):
        self.install("dosbox-x", script="# libSDL2-2.0.so.0")
        with mock.patch.object(self, "install"):
            view = self.view("dosbox-x", ["wayland", "x11"],
                             display="wayland")
        self.assertEqual(view.route, "wayland")

    def test_drawing(self):
        self.assertTrue(self.view("dosbox-x", ["x11"]).gpu)
        soft = self.view("dosbox-x", ["x11"], self.SOFT)
        self.assertFalse(soft.gpu)
        self.assertIn("processor", soft.notes[0])
        self.assertTrue(self.view("dosbox-x", ["x11"], self.SOFT,
                                  drawing="gpu").gpu)
        self.assertFalse(self.view("dosbox-x", ["x11"],
                                   drawing="software").gpu)
        self.assertFalse(self.view("xnp21kai", ["x11"]).gpu)

    def test_info_and_common_settings(self):
        os.makedirs(self.base + "/config/pc98run")
        with open(self.base + "/config/pc98run/settings.ini", "w",
                  encoding="utf-8") as out:
            out.write("[run]\ndrawing = software\n")
        self.install("dosbox-x")
        code, out, _ = self.run_cli("--info")
        self.assertEqual(code, 0)
        self.assertIn("software, as asked", out)

    def test_no_session(self):
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        self.install("xnp21kai")
        del os.environ["DISPLAY"]
        code, _, err = self.run_cli("--no-ask", path)
        self.assertEqual(code, cli.CANNOT)
        self.assertIn("no graphical session", err)

    def test_own_settings_of_the_user_are_not_reached(self):
        job = engines.Job("T", "/private")
        for name in ("xnp21kai", "xnp2", "dosbox-x"):
            env = engines.BY_NAME[name].plan(job).environment
            place = env["HOME" if name == "xnp2" else "XDG_CONFIG_HOME"]
            self.assertEqual(place, "/private/settings")


class Running(Home):
    """The whole command, with a stand-in that writes to its disks."""

    # Appends to every disk image or, for DOSBox-X, to a file on C:.
    WRITES = ('for f in "$@"; do case "$f" in *.fdi|*.hdm|*.d88) '
              'printf SAVED >> "$f";; esac; done\n'
              'test -e drive_c && printf SAVED > drive_c/SAVE.DAT\n'
              'printf "%s\\n" "$@" > arguments; exit 0')

    def setUp(self):
        super().setUp()
        self.install("xnp21kai", "dosbox-x", script=self.WRITES)

    def saved(self, name):
        found = [path for path in tree(self.base + "/data")
                 if os.path.basename(path) == name]
        self.assertEqual(len(found), 1, name)
        with open(found[0], "rb") as handle:
            return handle.read()

    def test_dry_run_writes_nothing(self):
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        before = tree(self.base)
        code, out, _ = self.run_cli("--dry-run", path)
        self.assertEqual(code, 0)
        self.assertEqual(tree(self.base), before)
        self.assertFalse(os.path.exists(self.base + "/data"))
        for text in ("xnp21kai", "[NekoProjectIIkai_IA32]", "command:"):
            self.assertIn(text, out)

    def test_disk_saves_go_to_the_copy(self):
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        before = tree(self.games)
        self.assertEqual(self.run_cli("--no-ask", path)[0], 0)
        self.assertEqual(self.run_cli("--no-ask", path)[0], 0)
        self.assertEqual(tree(self.games), before)
        self.assertTrue(self.saved("a.hdm").endswith(b"SAVEDSAVED"))
        self.assertEqual(self.run_cli("--no-ask", "--reset-saves", path)[0],
                         0)
        kept = [name for name in tree(self.base + "/data")
                if "media.old" in name]
        self.assertEqual(len(kept), 1)

    def test_saves_to_the_original_when_asked(self):
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        self.assertEqual(self.run_cli("--saves", "original", path)[0], 0)
        with open(path, "rb") as handle:
            self.assertTrue(handle.read().endswith(b"SAVED"))

    def test_folder_saves_go_to_the_copy(self):
        self.file("g/GAME.EXE", b.exe(b.PC98_CODE))
        before = tree(self.games)
        self.assertEqual(self.run_cli("--no-ask", self.games + "/g")[0], 0)
        self.assertEqual(tree(self.games), before)
        self.assertEqual(self.saved("SAVE.DAT"), b"SAVED")

    def test_unknown_program_asks_once(self):
        path = self.file("g/GAME.COM", b"\xb4\x09\xba\x10\x01\xcd\x21\xc3")
        code, _, err = self.run_cli("--no-ask", path)
        self.assertEqual(code, cli.NO_ANSWER)
        self.assertIn("IBM PC", err)
        with mock.patch.object(ask, "choose", return_value=1) as question:
            self.assertEqual(self.run_cli(path)[0], 0)
            self.assertEqual(self.run_cli(path)[0], 0)
        self.assertEqual(question.call_count, 1)
        _, out, _ = self.run_cli("--dry-run", path)
        self.assertIn("machine = svga_s3", out)

    def test_windows_program_is_explained(self):
        data = bytearray(256)
        data[:2], data[0x3C], data[0x80:0x84] = b"MZ", 0x80, b"PE\0\0"
        path = self.file("w/W.EXE", bytes(data))
        code, _, err = self.run_cli("--no-ask", path)
        self.assertEqual(code, cli.CANNOT)
        self.assertIn("Wine", err)

    def test_disks_of_one_file_are_split(self):
        path = self.file("set.d88", b.d88(b.plain_floppy()) * 2)
        code, out, _ = self.run_cli("--dry-run", path)
        self.assertEqual(code, 0)
        self.assertIn("Disk 02 - set (2).d88", out)

    def test_odd_names(self):
        path = self.file("a%b \"c\" 'd' $e.hdm", b.fat_floppy(DOS, b.LOADER))
        self.assertEqual(self.run_cli("--no-ask", path)[0], 0)
        path = self.file("x%y 'z' $q/GAME.EXE", b.exe(b.PC98_CODE))
        self.assertEqual(self.run_cli("--no-ask", path)[0], 0)

    def test_same_title_twice_at_once(self):
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        self.run_cli("--no-ask", path)
        folder = os.path.join(self.base, "data/pc98run/titles")
        name, = (one for one in os.listdir(folder) if one[0] != ".")
        work = workdir.Work(os.path.join(folder, name))
        work.lock()
        self.addCleanup(work._lock.close)
        code, _, err = self.run_cli("--no-ask", path)
        self.assertEqual(code, cli.CANNOT)
        self.assertIn("already running", err)

    def profile(self, text=None):
        """Read the only profile, or replace it."""
        folder = self.base + "/config/pc98run/titles/"
        name, = os.listdir(folder)
        if text is not None:
            with open(folder + name, "w", encoding="utf-8") as out:
                out.write(text)
        with open(folder + name, encoding="utf-8") as handle:
            return handle.read()

    def test_number_of_version_010_is_kept_as_it_was(self):
        disk = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        folder = self.file("g/GAME.EXE", b.exe(b.PC98_CODE))
        for path, old, moved, shown in (
                (disk, "12", "[xnp21kai]\nclk_mult = 12", "clk_mult=12\n"),
                (disk, "999", "[xnp21kai]\nclk_mult = 255",
                 "clk_mult=255\n"),
                (folder, "20000", "[dosbox-x]\ncpu.cycles = fixed 20000",
                 "cycles = fixed 20000\n")):
            with self.subTest(old):
                self.assertEqual(self.run_cli("--no-ask", path)[0], 0)
                self.assertIn("format = 1", self.profile())
                self.profile("[title]\nsource = %s\n\n[run]\nspeed = %s\n"
                             % (path, old))
                self.assertIn(shown, self.run_cli("--dry-run", path)[1])
                self.assertEqual(self.run_cli("--no-ask", path)[0], 0)
                self.assertIn(moved, self.profile())
                self.assertNotIn("speed", self.profile())
                self.assertIn(shown, self.run_cli("--dry-run", path)[1])
                # The option of one start is stronger, and does not stay.
                _, out, _ = self.run_cli("--dry-run", "--speed", "slow", path)
                self.assertNotIn(shown, out)
                self.assertIn(moved, self.profile())
                self.assertEqual(self.run_cli("--no-ask", "--remember",
                                              "--speed", "10", path)[0], 0)
                self.assertNotIn(moved, self.profile())
                self.assertIn("speed = 10\n", self.profile())
                self.assertEqual(self.run_cli("--no-ask", path)[0], 0)
                self.assertIn("speed = 10\n", self.profile())
            subprocess.run(["/bin/rm", "-r", self.base + "/config",
                            self.base + "/data"], check=True)

    def test_last_emulator_is_noted_but_not_chosen(self):
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        self.run_cli("--no-ask", "--engine", "dosbox-x", path)
        self.assertIn("[state]\nlast_engine = dosbox-x", self.profile())
        self.assertIn("xnp21kai", self.run_cli("--dry-run", path)[1])

    def test_copy_of_a_hard_disk_before_neetan(self):
        self.install("neetan")
        path = self.file("a.hdi", b.hdi(b.hard_disk_body(DOS)))
        self.assertEqual(self.run_cli("--no-ask", path)[0], 0)

        def kept():
            return [name for name in tree(self.base + "/data")
                    if ".before-neetan-" in name]

        for engine, count in (("neetan", 1), ("neetan", 1)):
            code, _, err = self.run_cli("--no-ask", "--engine", engine, path)
            self.assertEqual(code, 0, err)
            self.assertIn("untested", err)
            self.assertEqual(len(kept()), count)
        self.assertEqual(self.run_cli("--no-ask", path)[0], 0)
        self.assertEqual(len(kept()), 1)

    def test_no_copy_of_a_fresh_one_before_neetan(self):
        """The private copy is made for this start, and later only Neetan
        used it. Another emulator in between changes that."""
        self.install("neetan")
        path = self.file("a.hdi", b.hdi(b.hard_disk_body(DOS)))
        for engine, count in (("neetan", 0), ("neetan", 0), ("xnp21kai", 0),
                              ("neetan", 1), ("xnp21kai", 1), ("neetan", 2)):
            code, _, err = self.run_cli("--no-ask", "--engine", engine, path)
            self.assertEqual(code, 0, err)
            self.assertEqual(len([name for name in tree(self.base + "/data")
                                  if ".before-neetan-" in name]), count)

    def test_every_failure_is_reported(self):
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        clock = itertools.count(step=100)
        answers = mock.patch.object(display, "driver",
                                    return_value=display.Driver())
        answers.start()                 # the display is not the reason
        self.addCleanup(answers.stop)
        for script, late, words in (
                ("exit 3", False, ("at once", "code 3", "--engine")),
                ("exit 3", True, ("code 3", "100 seconds", "--engine")),
                (crash(signal.SIGSEGV), True, ("crash", "SIGSEGV")),
                ("kill -KILL $$", True, ("another program", "SIGKILL"))):
            with self.subTest(script=script, late=late):
                self.install("xnp21kai", script=script)
                with mock.patch.object(
                        cli.time, "monotonic", side_effect=clock) \
                        if late else contextlib.nullcontext():
                    code, _, err = self.run_cli("--no-ask", path)
                self.assertEqual(code, cli.FAILED)
                for word in words + ("Neko Project",):
                    self.assertIn(word, err)
        self.install("xnp21kai")
        self.assertEqual(self.run_cli("--no-ask", path), (0, "", ""))

    def test_a_stand_in_that_crashes_leaves_no_core_dump(self):
        done = subprocess.run(
            [sys.executable, "-c", "import resource; print(*resource."
             "getrlimit(resource.RLIMIT_CORE))"], stdout=subprocess.PIPE,
            check=True, text=True)
        self.assertIn(done.stdout.strip(), ("1 1", "0 0"))

    def test_end_of_the_session_is_no_failure(self):
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        self.install("xnp21kai", script="echo > started; exec /bin/sleep 60")
        for number in (signal.SIGTERM, signal.SIGHUP):
            process = subprocess.Popen(
                [sys.executable, os.path.join(HERE, os.pardir, "bin",
                                              "pc98run"), "--no-ask", path],
                stderr=subprocess.PIPE)
            end = time.monotonic() + 20
            while time.monotonic() < end and not glob.glob(
                    self.base + "/data/pc98run/titles/*/*/started"):
                time.sleep(0.05)
            process.send_signal(number)
            self.assertEqual(process.communicate(timeout=20)[1], b"")
            self.assertEqual(process.returncode, 0)
            subprocess.run(["/bin/rm", "-r", self.base + "/data"], check=True)

    def test_what_is_copied_from_a_folder(self):
        """A link to a file becomes that file, also a relative one. Links to
        folders and into nowhere are left out, and so is what has no end."""
        self.file("g/GAME.EXE", b.exe(b.PC98_CODE))
        self.file("g/SUB/DATA.DAT", b"data")
        self.file("other/SOUND.DAT", b"sound")
        for name, target in (("UP", ".."), ("IN.DAT", "SUB/DATA.DAT"),
                             ("SUB/REL.DAT", "../../other/SOUND.DAT"),
                             ("ABS.DAT", self.games + "/other/SOUND.DAT"),
                             ("GONE.DAT", "nowhere"), ("ZERO.DAT", "/dev/zero"),
                             ("SELF.DAT", "SELF.DAT")):
            os.symlink(target, self.games + "/g/" + name)
        os.mkfifo(self.games + "/g/PIPE.DAT")
        os.mkfifo(self.games + "/g/OTHER.EXE")
        os.mkfifo(self.games + "/g/CONFIG.SYS")
        before = os.stat(self.games + "/other/SOUND.DAT")
        code, _, err = self.run_cli("--no-ask", self.games + "/g")
        self.assertEqual(code, 0, err)
        self.assertIn("not in the private copy: CONFIG.SYS, GONE.DAT, "
                      "OTHER.EXE, PIPE.DAT, SELF.DAT and 2 more. ", err)
        self.assertNotIn("not in the private copy", self.run_cli(
            "--no-ask", self.games + "/g")[2])      # said once
        copy, = glob.glob(self.base + "/data/pc98run/titles/*/drive_c")
        found = {path[len(copy) + 1:] for path in tree(copy)}
        self.assertEqual(found, {
            "GAME.EXE", "SUB/DATA.DAT", "IN.DAT", "SUB/REL.DAT", "ABS.DAT",
            "SAVE.DAT"})
        self.assertFalse(any(os.path.islink(os.path.join(copy, name))
                             for name in found))
        with open(copy + "/SUB/REL.DAT", "rb") as handle:
            self.assertEqual(handle.read(), b"sound")
        self.assertEqual(os.stat(self.games + "/other/SOUND.DAT"), before)
        # Nothing of it counts as changed by the title.
        os.remove(copy + "/SAVE.DAT")
        self.install("dosbox-x")
        _, _, err = self.run_cli("--no-ask", "--saves", "original",
                                 self.games + "/g")
        self.assertNotIn("other changes", err)

    def test_a_link_to_a_file_that_cannot_be_reached(self):
        """The folder is not copied without that file."""
        self.file("g/GAME.EXE", b.exe(b.PC98_CODE))
        self.file("away/IN.DAT", b"in")
        os.symlink(self.games + "/away/IN.DAT", self.games + "/g/IN.DAT")
        os.chmod(self.games + "/away", 0)
        self.addCleanup(os.chmod, self.games + "/away", 0o700)
        code, _, err = self.run_cli("--no-ask", self.games + "/g")
        self.assertEqual((code, glob.glob(
            self.base + "/data/pc98run/titles/*/drive_c")),
            (cli.CANNOT, []), err)
        self.assertRegex(err, "could not copy the folder: .*Permission "
                              "denied: .*/g/IN.DAT")

    def test_a_batch_file_that_names_a_link_into_nowhere(self):
        path = self.file("g/RUN.BAT", b"THING\r\nGAME\r\n")
        self.file("g/GAME.EXE", b.exe(b.PC98_CODE))
        os.symlink("nowhere", self.games + "/g/THING.COM")
        code, _, err = self.run_cli("--no-ask", path)
        self.assertEqual(code, 0, err)

    def test_a_start_that_is_not_there_is_shown_as_it_was_written(self):
        """A profile written by hand, in which JSON sees a line break."""
        path = self.file("g/GAME.EXE", b.exe(b.PC98_CODE))
        self.run_cli("--no-ask", path)
        profile, = glob.glob(self.base + "/config/pc98run/titles/*.ini")
        with open(profile, encoding="utf-8") as handle:
            before = handle.read()
        for value in ('"DATA\\new.exe"', '"GAME" "two"', "DATA\\new.exe"):
            with open(profile, "w", encoding="utf-8") as out:
                out.write("%s\n[run]\nstart = %s\n" % (before, value))
            code, _, err = self.run_cli("--no-ask", self.games + "/g")
            self.assertEqual(code, cli.CANNOT)
            self.assertIn("pc98run: %s is not in " % value, err)

    def test_what_is_no_normal_file(self):
        """Nobody waits for a pipe or reads a device without an end."""
        for number, ending in enumerate((".hdm", ".d88", ".exe", ".bat")):
            pipe, device = (self.games + "/%d%s%s" % (number, kind, ending)
                            for kind in "pd")
            os.mkfifo(pipe)
            os.symlink("/dev/zero", device)
            for path in (pipe, device):
                code, _, err = self.run_cli("--no-ask", path)
                self.assertEqual(code, cli.CANNOT)
                self.assertIn("is not a normal file", err)
                _, out, _ = self.run_cli("--info", path)
                self.assertIn("not a normal file", out)
        # One beside a good disk does no harm.
        self.file("s/saga_1.hdm", b.fat_floppy(DOS, b.LOADER))
        os.mkfifo(self.games + "/s/saga_2.hdm")
        self.assertEqual(self.run_cli("--no-ask",
                                      self.games + "/s/saga_1.hdm")[0], 0)

    def test_a_folder_that_holds_the_private_copies(self):
        """Such as a small home folder. A copy of it would hold itself."""
        path = self.base + "/GAME.EXE"
        with open(path, "wb") as out:
            out.write(b.exe(b.PC98_CODE))
        for more in ((), ("--dry-run",)):
            code, _, err = self.run_cli("--no-ask", *more, path)
            self.assertEqual(code, cli.CANNOT)
            self.assertIn("into a folder of their own", err)
        self.assertEqual(os.listdir(self.base + "/data/pc98run/titles"),
                         [".lock"])
        self.assertEqual(self.run_cli("--no-ask", "--saves", "original",
                                      path)[0], 0)
        # A name that only begins like it is another folder.
        self.assertEqual(self.run_cli("--no-ask", self.file(
            "../dat/GAME.EXE", b.exe(b.PC98_CODE)))[0], 0)

    def test_pc98run_is_ended_by_force(self):
        """The emulator stays. A second one would write into the same disks,
        so the title waits for the end of the first."""
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        self.install("xnp21kai", script='echo $$ > "%s/number"\n'
                     'exec /bin/sleep 30' % self.base)
        process = subprocess.Popen(
            [sys.executable, "-B", os.path.join(
                HERE, os.pardir, "bin", "pc98run"), "--no-ask", path],
            stderr=subprocess.DEVNULL)
        number, end = "", time.monotonic() + 20
        while not number and time.monotonic() < end:
            time.sleep(0.05)
            with contextlib.suppress(OSError), \
                    open(self.base + "/number", encoding="ascii") as handle:
                number = handle.read().strip()
        process.kill()
        process.wait()
        self.install("xnp21kai")
        try:
            code, _, err = self.run_cli("--no-ask", path)
            self.assertEqual(code, cli.CANNOT)
            self.assertIn("already running", err)
        finally:
            os.kill(int(number), signal.SIGKILL)
        end = time.monotonic() + 10
        while self.run_cli("--no-ask", path)[0] and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(self.run_cli("--no-ask", path)[0], 0)

    def test_an_emulator_that_leaves_a_program_behind(self):
        """That one does not keep the title from starting again."""
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        self.install("xnp21kai", script="/bin/sleep 3 >/dev/null 2>&1 &\n"
                     "exit 0")
        for _ in range(2):
            self.assertEqual(self.run_cli("--no-ask", path), (0, "", ""))

    def test_a_display_that_nothing_answers_on(self):
        self.install("xnp21kai", script="exit 1")
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        for error, words in ((display.NO_X11, 'because the X11 display cannot '
                              'be opened: DISPLAY is ":pc98run-test"'),
                             ("", "Try another emulator")):
            with mock.patch.object(display, "driver", return_value=
                                   display.Driver(error=error)):
                code, _, err = self.run_cli("--no-ask", path)
            self.assertEqual(code, cli.FAILED)
            self.assertIn(words, err)


WINDOW = """
import sys
sys.path.insert(0, sys.argv[1])
from pc98run import ask
from PySide6.QtWidgets import QApplication
app = QApplication(["test"])
window, choices = ask._window("Saga", "Which one? " * 30, sys.argv[2:])
window.show()
app.processEvents()
line = choices.fontMetrics().height()
print(choices.horizontalScrollBar().maximum(), choices.wordWrap())
for row in range(choices.count()):
    place = choices.visualItemRect(choices.item(row))
    words = choices.fontMetrics().horizontalAdvance(choices.item(row).text())
    print(place.right() < choices.viewport().width(),
          place.height() >= line * (1 + words // place.width()))
"""


class WithoutOurPlayer(Home):
    """pc98play is no part of a release yet. pc98run does everything with the
    emulators that can be installed, and speaks of no other."""

    def refused(self, *arguments):
        """What the command line says to words that it does not know."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err), \
                self.assertRaises(SystemExit) as found:
            cli.main(list(arguments))
        self.assertEqual(found.exception.code, cli.USAGE)
        return err.getvalue()

    def test_help_and_lists(self):
        text = cli.parser().format_help()
        for word in ("pc98play", "--set", "--control", "opengl"):
            self.assertNotIn(word, text)
        self.install("xnp21kai")
        for words in (("--list-engines",), ("--info",)):
            code, out, _ = self.run_cli(*words)
            self.assertEqual(code, 0)
            self.assertIn("Neko Project 21/W kai", out)

    def test_its_options_are_not_there(self):
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        self.install("xnp21kai")
        self.assertIn("unrecognized arguments: --set",
                      self.refused("--set", "scale=3", path))
        self.assertIn("unrecognized arguments: --control",
                      self.refused("--control", path))
        self.assertIn("invalid choice: 'pc98play'",
                      self.refused("--engine", "pc98play", path))

    def test_settings_of_a_title_that_has_run_in_it(self):
        """They stay in the profile, and the other emulators start. Before
        version 0.2.0 these names were free, so any value can stand there."""
        self.install("xnp21kai")
        path = self.file("a.hdm", b.fat_floppy(DOS, b.LOADER))
        self.run_cli("--no-ask", path)
        folder = self.base + "/config/pc98run/titles/"
        profile = folder + os.listdir(folder)[0]
        with open(profile, "a", encoding="utf-8") as out:
            out.write("[run]\nscale = 3\nmachine = VX\nkeys = mine\n"
                      "drawing = opengl\n"
                      "[state]\nlast_engine = pc98play\n")
        self.assertEqual(self.run_cli("--no-ask", path)[0], 0)
        with open(profile, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("scale = 3", text)
        self.assertIn("last_engine = xnp21kai", text)

    def test_a_profile_that_asks_for_it(self):
        self.install("xnp21kai")
        self.has_player = True                   # the profile names it
        self.file("../config/pc98run/settings.ini",
                  b"[run]\nengine = pc98play\n")
        code, _, err = self.run_cli("--no-ask", self.file(
            "a.hdm", b.fat_floppy(DOS, b.LOADER)))
        self.assertEqual(code, cli.CANNOT)
        self.assertEqual(err, "pc98run: unknown emulator 'pc98play'; known: "
                         "xnp21kai, xnp2, neetan, dosbox-x\n")

    def test_a_disk_without_dos(self):
        """Only DOSBox-X helps, and the message says what there is to do."""
        path = self.file("a.hdm", b.fat_floppy({"TOOL.COM": b"\xCD\x20"}))
        other = self.file("b/b.fdd", b.vfdd(b.fat_floppy({
            "TOOL.COM": b"\xCD\x20\x90"})))
        self.install("xnp21kai")
        for name, words in (
                (path, "itself. What helps: install DOSBox-X, which has a "
                 "DOS of its own\n"),
                (other, "itself. What helps: install DOSBox-X, which has a "
                 "DOS of its own, copy the files")):
            code, _, err = self.run_cli("--no-ask", name)
            self.assertEqual(code, cli.CANNOT)
            self.assertIn(words, err)
        self.install("dosbox-x")
        self.assertEqual(self.run_cli("--no-ask", path)[0], 0)
        code, _, err = self.run_cli("--no-ask", other)
        self.assertEqual(code, cli.CANNOT)
        self.assertIn("DOSBox-X cannot open VFDD images. What helps: copy "
                      "the files of the disk into a folder", err)


CHOOSE = """
import os, sys
sys.path.insert(0, sys.argv[1])
from pc98run import ask
try:
    print("number", ask.choose("Saga", "Which one?", ["a", "b"]))
except ask.NoAnswer as error:
    print(type(error).__name__, error)
"""


class Question(Home):
    def chosen(self, **changes):
        """(exit code, what choose() did) in another process. None takes a
        variable away."""
        env = {key: value for key, value in {**os.environ, **changes}.items()
               if value is not None}
        done = subprocess.run(
            [sys.executable, "-B", "-c", CHOOSE, os.path.join(
                HERE, os.pardir, "src")], env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, text=True, check=False)
        return done.returncode, done.stdout.strip()

    def test_a_display_that_does_not_work_is_like_none(self):
        nobody = 0, "NoAnswer Which one?"
        self.assertEqual(self.chosen(DISPLAY=None), nobody)
        self.assertEqual(self.chosen(DISPLAY=":pc98run-test"), nobody)
        self.assertEqual(self.chosen(
            DISPLAY=None, WAYLAND_DISPLAY="pc98run-test",
            XDG_RUNTIME_DIR=self.base), nobody)

    def test_a_crash_of_the_window_leaves_no_record(self):
        """Also when the system has set the limit for core files to zero. A
        stand-in for PySide6 tells what it sees."""
        os.makedirs(self.base + "/PySide6")
        open(self.base + "/PySide6/__init__.py", "w").close()
        with open(self.base + "/PySide6/QtWidgets.py", "w",
                  encoding="ascii") as out:
            out.write("import ctypes, resource\n"
                      "print(*resource.getrlimit(resource.RLIMIT_CORE), "
                      "ctypes.CDLL(None).prctl(3, 0, 0, 0, 0))\n"
                      "raise SystemExit\n")
        found = []
        for limit in (0, resource.getrlimit(resource.RLIMIT_CORE)[1]):
            found.append(subprocess.run(
                [sys.executable, "-B", "-c", "import resource, sys\n"
                 "limit = int(sys.argv[1])\n"
                 "resource.setrlimit(resource.RLIMIT_CORE, (limit, limit))\n"
                 "sys.path[:0] = sys.argv[2:]\n"
                 "from pc98run import ask\n"
                 "ask.answer('Saga', 'Which one?', ['a', 'b'])\n",
                 str(limit), self.base, os.path.join(HERE, os.pardir, "src")],
                stdout=subprocess.PIPE, text=True,
                check=True).stdout.split())
        self.assertEqual(found[0], ["0", "0", "0"])     # not dumpable
        self.assertIn(found[1], (["1", "1", "1"], found[0]))

    def test_what_the_process_with_the_window_says(self):
        for script, wanted in (("echo 1", 1), ("echo 0", 0),
                               ("echo 2", ask.NoAnswer),
                               ("echo", ask.NoAnswer),
                               ("echo 1; exit 1", ask.NoAnswer),
                               ("exit 3", ask.Cancelled),
                               (crash(signal.SIGABRT), ask.NoAnswer)):
            self.install("python", script=script)
            with self.subTest(script), mock.patch.object(
                    ask, "_terminal", return_value=False), mock.patch.object(
                        ask.sys, "executable", self.bin + "/python"):
                if isinstance(wanted, int):
                    self.assertEqual(ask.choose("T", "?", ["a", "b"]), wanted)
                    continue
                with self.assertRaises(ask.NoAnswer) as found:
                    ask.choose("T", "?", ["a", "b"])
                self.assertIs(type(found.exception), wanted)

    def small_program(self, name, script):
        """Only this program can show a window."""
        for path in ("kdialog", "zenity"):
            with contextlib.suppress(FileNotFoundError):
                os.remove("%s/%s" % (self.bin, path))
        self.install(name, script='printf "%%s\\n" "$@" > %s/words\n%s' % (
            self.base, script))

    def words(self):
        with open(self.base + "/words", encoding="utf-8") as handle:
            return handle.read()

    def test_kdialog_and_zenity(self):
        """What they get, and what each of their ends means. They stand in
        for PySide6, which is not there."""
        with mock.patch.object(ask, "_terminal", return_value=False), \
                mock.patch.object(ask, "_choose_window",
                                  side_effect=ImportError):
            with self.assertRaises(ask.NoAnswer):        # neither is there
                ask.choose("T", "?", ["a", "b"])
            for name in ("kdialog", "zenity"):
                for script, wanted in (
                        ("echo 2", 1), ("echo", ask.Cancelled),
                        ("exit 1", ask.Cancelled), ("echo 3", ask.NoAnswer),
                        ("exit 134", ask.NoAnswer),
                        (crash(signal.SIGABRT), ask.NoAnswer)):
                    self.small_program(name, script)
                    with self.subTest(name=name, script=script):
                        if isinstance(wanted, int):
                            self.assertEqual(ask.choose(
                                "T", "Which?", ["a", "b"]), wanted)
                            # Behind "--" kdialog takes no name for an
                            # option. zenity shows the "--".
                            self.assertIn({
                                "kdialog": "\n--\n1\na\n2\nb\n",
                                "zenity": "\n--height=340\n1\na\n2\nb\n"
                            }[name], self.words())
                            ask.choose("T", "Which?", ["-a", "b-"])
                            self.assertIn({
                                "kdialog": "\n--\n1\n-a\n2\nb-\n",
                                "zenity": "\n--height=340\n1\n -a\n2\nb-\n"
                            }[name], self.words())
                            continue
                        with self.assertRaises(ask.NoAnswer) as found:
                            ask.choose("T", "Which?", ["a", "b"])
                        self.assertIs(type(found.exception), wanted)
                for options in (["Go"], ["Go", "Cancel"]):
                    self.small_program(name, "exit 0")
                    self.assertEqual(ask.choose("T", "?", options), 0)
                    self.assertIn("Go", self.words())
                    self.small_program(name, "exit 1")
                    with self.assertRaises(ask.Cancelled):
                        ask.choose("T", "?", options)
            self.small_program("zenity", "echo Failed to open display >&2\n"
                               "exit 1")
            with self.assertRaises(ask.NoAnswer) as found:
                ask.choose("T", "?", ["a", "b"])
            self.assertIs(type(found.exception), ask.NoAnswer)

    def test_names_with_signs_in_kdialog_and_zenity(self):
        odd = "<b>a</b>\\nb & c"
        with mock.patch.object(ask, "_terminal", return_value=False), \
                mock.patch.object(ask, "_choose_window",
                                  side_effect=ImportError):
            self.small_program("kdialog", "echo 1")
            ask.choose("T", odd, [odd, "x"])
            self.assertIn("&lt;b&gt;a&lt;/b&gt;\\\\nb &amp; c", self.words())
            self.assertIn("\n" + odd + "\n", self.words())
            self.small_program("zenity", "echo 1")
            ask.choose("T", odd, [odd, "x"])
            self.assertIn("--text=&lt;b&gt;a", self.words())
            self.assertIn("\n" + odd + "\n", self.words())
            self.small_program("zenity", "exit 0")
            ask.choose("T", odd, ["x"])
            self.assertIn("--no-markup", self.words())
            self.assertIn("--text=" + odd, self.words())

    def test_why_nothing_runs_stays_in_a_window(self):
        """Without a terminal it is shown until it was read, by what is
        there. Nobody waits for it after --no-ask."""
        bad = self.file("bad.d88", b"no disk")
        with mock.patch.object(ask, "_terminal", return_value=False):
            with mock.patch.object(ask, "_choose_window",
                                   return_value=0) as shown:
                code, _, err = self.run_cli(bad)
                self.assertEqual((code, shown.call_count), (4, 1))
                self.assertEqual(shown.call_args.args[2], [])
                self.assertIn("bad.d88", shown.call_args.args[1])
                self.assertIn("bad.d88", err)
                self.run_cli("--no-ask", bad)
                self.assertEqual(shown.call_count, 1)
            with mock.patch.object(ask, "_choose_window",
                                   side_effect=ImportError):
                for name in ("kdialog", "zenity"):
                    self.small_program(name, "exit 0")
                    self.assertEqual(self.run_cli(bad)[0], 4)
                    self.assertIn("bad.d88", self.words())
            self.install("notify-send", script="echo x >> %s/notified"
                         % self.base)
            with mock.patch.object(ask, "_choose_window",
                                   side_effect=ask.NoAnswer):
                self.assertEqual(self.run_cli(bad)[0], 4)
            self.assertTrue(os.path.exists(self.base + "/notified"))

    def test_a_desktop_that_takes_no_notification(self):
        """The title starts all the same, and only one of them costs time."""
        self.install("notify-send", script="echo x >> %s/notified\n"
                     "exec /usr/bin/sleep 20" % self.base)
        self.install("xnp21kai")
        self.addCleanup(ask._silent.clear)
        for name in "12":
            self.file("saga_%s.hdm" % name, b.fat_floppy(
                {**DOS, "N": name.encode()}, b.LOADER if name == "1" else b""))
        start = time.monotonic()
        with mock.patch.object(ask, "_terminal", return_value=False), \
                mock.patch.object(ask, "PATIENCE", 0.5):
            for _ in range(2):
                code, _, err = self.run_cli(
                    "--no-ask", self.games + "/saga_1.hdm")
                self.assertEqual(code, 0, err)
                self.assertIn("found 1 more disk", err)
        self.assertLess(time.monotonic() - start, 15)
        with open(self.base + "/notified", encoding="ascii") as handle:
            self.assertEqual(handle.read(), "x\n")

    def test_no_question_when_no_answer_can_help(self):
        """There is no emulator for the title, and that is said at once."""
        self.install("xnp21kai")
        unknown = b"\xb4\x09\xba\x10\x01\xcd\x21\xc3"
        two = {"ONE.COM": unknown, "TWO.COM": unknown + b"\x90"}
        for name in two:
            self.file("two/" + name, two[name])
        needs = "no emulator can run this:"
        for path, words in (
                (self.file("g/GAME.COM", unknown), needs),
                (self.games + "/two", needs),
                (self.file("a.hdm", b.fat_floppy(two)), "What helps: install "
                 "DOSBox-X, which has a DOS of its own")):
            with self.subTest(path), mock.patch.object(
                    ask, "choose", side_effect=AssertionError):
                for more in ((), ("--no-ask",)):
                    code, _, err = self.run_cli(path, *more)
                    self.assertEqual(code, cli.CANNOT)
                    self.assertIn(words, err)
        self.install("dosbox-x")
        for path in (self.games + "/g", self.games + "/a.hdm"):
            with mock.patch.object(ask, "choose", return_value=0) as question:
                self.assertEqual(self.run_cli(path)[0], 0)
            self.assertEqual(question.call_count, 1)

    def test_without_pyside6(self):
        """The process for the window says so, and it is not an error."""
        os.makedirs(self.base + "/PySide6")
        with open(self.base + "/PySide6/__init__.py", "w",
                  encoding="ascii") as out:
            out.write("raise ImportError\n")
        with mock.patch.object(sys, "path", [self.base] + sys.path), \
                self.assertRaises(ImportError):
            ask._choose_window("T", "?", ["a", "b"])

    def test_long_choices_can_be_read_in_the_window(self):
        names = [os.path.join(folder, "PySide6") for folder in sys.path]
        if not any(map(os.path.isdir, names)):
            self.skipTest("PySide6 is not installed")
        long = 'Yes: "%s": 12 disks with changes, last written 2026-12-30 ' \
            "12:00 (folder %s-0123456789ab)" % ("A Long Name " * 5, "a" * 40)
        environment = dict(os.environ, QT_QPA_PLATFORM="offscreen",
                           XDG_RUNTIME_DIR=self.base)
        done = subprocess.run(
            [sys.executable, "-B", "-c", WINDOW, os.path.join(
                HERE, os.pardir, "src"), long, "No"], env=environment,
            capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.split(),
                         ["0", "True"] + ["True", "True"] * 2, done.stdout)


if __name__ == "__main__":
    unittest.main()
