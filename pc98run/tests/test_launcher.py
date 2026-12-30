# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Finding disks, profiles, private copies and the plans for each engine.

No emulator is started: small stand-in programs take their place."""

import contextlib
import hashlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, os.pardir, "src")]

import builders as b  # noqa: E402
from pc98run import (ask, cli, detect, display, engines, profiles, siblings,  # noqa
                     titles, workdir)

DOS = {"IO.SYS": b"io", "MSDOS.SYS": b"dos", "COMMAND.COM": b"c",
       "AUTOEXEC.BAT": b"GAME\r\n", "GAME.EXE": b"x"}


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

    def setUp(self):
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
            "PATH": self.bin, "DISPLAY": ":pc98run-test"})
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

    def test_found_again_by_place(self):
        profile = profiles.Profile("a-1")
        profile.set("source", "/games/a", "title")
        profile.save()
        self.assertEqual(profiles.load("b-2", "/games/a").title_id, "a-1")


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

    def test_neetan_command(self):
        plan = engines.BY_NAME["neetan"].plan(self.job(
            floppies=["a", "b", "c"], hard_disks=["h"]))
        command = " ".join(plan.command)
        self.assertIn("--fdd1 a --fdd1 c --fdd2 b", command)
        self.assertIn("--hdd1 h", command)
        self.assertFalse(engines.BY_NAME["neetan"].tested)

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
        work = workdir.Work(os.path.join(folder, os.listdir(folder)[0]))
        work.lock()
        self.addCleanup(work._lock.close)
        code, _, err = self.run_cli("--no-ask", path)
        self.assertEqual(code, cli.CANNOT)
        self.assertIn("already running", err)

    def test_links_to_folders_are_not_followed(self):
        self.file("g/GAME.EXE", b.exe(b.PC98_CODE))
        os.symlink("..", self.games + "/g/UP")
        self.assertEqual(self.run_cli("--no-ask", self.games + "/g")[0], 0)


if __name__ == "__main__":
    unittest.main()
