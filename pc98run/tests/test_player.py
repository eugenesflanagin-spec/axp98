# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
# Licensed under LGPL-2.1-or-later.
"""pc98run and pc98play: the job file, settings, saves, errors, questions.

A small stand-in takes the place of pc98play, which is no part of a release
yet."""

import fcntl
import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(HERE, os.pardir, "src")]

import builders as b  # noqa: E402
from pc98run import (ask, engines, images, manifest, player,  # noqa: E402
                     profiles)
from test_launcher import DOS, Home, tree  # noqa: E402

try:
    import jsonschema
    import referencing
except ImportError:
    jsonschema = None

STAND_IN = """#!%s
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
if sys.argv[1:] == ["--help"]:
    sys.exit(print("  pc98play --convert FILE NEW"))
WAY, FILE = sys.argv[1:3]
with open(HERE + "/calls", "a") as out:
    out.write(json.dumps(sys.argv[1:]) + "\\n")
JOB = json.load(open(FILE)) if WAY != "--convert" else {}
if WAY == "--convert" and not os.path.exists(HERE + "/convert.py"):
    sys.exit()
exec(open(HERE + ("/convert.py" if WAY == "--convert" else "/act.py")).read())
"""
PC98_PROGRAM = b.exe(b"\xCD\x18\xCD\x18\xB4\x00\xCD\x18" * 8)


def schema(name):
    with open(os.path.join(TOP, "pc98", "contract", name + ".schema.json"),
              encoding="utf-8") as handle:
        return json.load(handle)


def check(name):
    """The rules of the contract for one kind of file."""
    known = referencing.Registry().with_resources([
        (one["$id"], referencing.Resource.from_contents(one))
        for one in map(schema, ("job", "control", "manifest"))])
    return jsonschema.Draft202012Validator(schema(name), registry=known)


class Player(Home):
    has_player = True

    def setUp(self):
        super().setUp()
        with open(self.bin + "/pc98play", "w", encoding="utf-8") as out:
            out.write(STAND_IN % sys.executable)
        os.chmod(self.bin + "/pc98play", 0o755)
        self.act("")
        self.titles = self.base + "/data/pc98run/titles"

    def act(self, code, name="act"):
        """What pc98play does from now on."""
        with open("%s/%s.py" % (self.bin, name), "w",
                  encoding="utf-8") as out:
            out.write(code)

    def calls(self, way):
        try:
            with open(self.bin + "/calls", encoding="utf-8") as handle:
                return [call for call in map(json.loads, handle)
                        if call[0] == way]
        except OSError:
            return []

    def start(self, *arguments, code=0):
        found, _, err = self.run_cli("--no-ask", *arguments)
        self.assertEqual(found, code, err)
        return err

    def folder(self):
        name, = (name for name in os.listdir(self.titles) if name[0] != ".")
        return os.path.join(self.titles, name)

    def job(self, *arguments, check=True):
        """The job file of a start."""
        self.start(*arguments)
        path = self.folder() + "/engine-pc98play/job.json"
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        with open(path, encoding="utf-8") as handle:
            job = json.load(handle)
        if jsonschema and check:
            self.valid(job)
        return job

    def valid(self, data, name="job"):
        """Against the contract."""
        self.assertEqual([str(error) for error in
                          check(name).iter_errors(data)], [])

    def profile(self):
        return profiles.Profile(os.path.basename(self.folder()))

    def floppy(self, name="game.hdm", files=None, starts=True):
        return self.file(name, b.fat_floppy(files or DOS, b.LOADER)
                         if starts else b.fat_floppy(
                             files or {"DATA": b"x" * 5000}))

    def program(self, name="game/GAME.EXE", data=PC98_PROGRAM):
        return self.file(name, data)


class TheJob(Player):
    def test_it_is_used_when_it_is_there(self):
        self.install("xnp21kai", "dosbox-x")
        path = self.floppy()
        self.start(path)
        self.assertEqual(self.profile().get("last_engine", section="state"),
                         "pc98play")
        self.assertEqual(len(self.calls("--job")), 1)
        self.start(path, "--engine", "xnp21kai")
        self.assertEqual(len(self.calls("--job")), 1)
        os.remove(self.bin + "/pc98play")
        self.start(path)
        self.assertEqual(self.profile().get("last_engine", section="state"),
                         "xnp21kai")

    def test_disks(self):
        self.floppy("saga_2.hdm", starts=False)
        self.floppy("saga_3.hdm", {"C": b"c"}, starts=False)
        job = self.job(self.floppy("saga_1.hdm"))
        media = self.folder() + "/media/"
        self.assertEqual(job["machine"], {"model": "pc9801ra",
                                          "boot": "fdd1"})
        self.assertEqual(job["floppies"], [
            {"number": 1, "file": media + "Disk 01 - saga_1.hdm",
             "label": "saga_1", "drive": "fdd1"},
            {"number": 2, "file": media + "Disk 02 - saga_2.hdm",
             "label": "saga_2", "drive": "fdd2"},
            {"number": 3, "file": media + "Disk 03 - saga_3.hdm",
             "label": "saga_3"}])
        self.assertEqual(job["title"], {
            "id": os.path.basename(self.folder()), "name": "saga",
            "app_id": "pc98run"})
        self.assertEqual((job["title_folder"], job["saves"]),
                         (self.folder(), "copy"))
        self.assertNotIn("control", job)
        job = self.job(self.games + "/saga_1.hdm", "--drives", "3,1")
        self.assertEqual([disk.get("drive") for disk in job["floppies"]],
                         ["fdd2", None, "fdd1"])
        self.assertEqual(job["machine"]["boot"], "fdd2")

    def test_a_program_in_a_folder(self):
        path = self.program()
        self.file("game/data/A.DAT", b"a")
        before = tree(self.games)
        job = self.job(os.path.dirname(path), "--start", "GAME.EXE /x 1")
        self.assertEqual(job["program"], {
            "on": "folder", "path": "GAME.EXE", "arguments": "/x 1",
            "at_end": "wait"})
        self.assertEqual(job["folder"], self.folder() + "/drive_c")
        self.assertEqual(job["machine"]["boot"], "dos")
        self.assertTrue(os.path.isfile(job["folder"] + "/data/A.DAT"))
        self.assertEqual(tree(self.games), before)

    def test_programs_that_cannot_be_named_to_dos(self):
        path = self.program()
        err = self.start(path, "--start", "GAME.EXE " + "x" * 127, code=4)
        self.assertIn("longer than the 126 letters", err)

    def test_a_program_for_the_ibm_pc(self):
        path = self.program()
        self.assertIn("program for the IBM PC", self.start(
            path, "--platform", "ibmpc", "--engine", "pc98play", code=4))
        self.install("dosbox-x")
        self.start(path, "--platform", "ibmpc")
        self.assertEqual(self.calls("--job"), [])

    def test_hard_disks_choose_the_machine(self):
        for sector, speed, model in ((256, "normal", "pc9801ra"),
                                     (512, "normal", "pc9821as"),
                                     (512, "slow", "pc9821as"),
                                     (512, "fast", "pc9821ap")):
            with self.subTest(sector=sector, speed=speed):
                body = b.hard_disk_body(DOS, sector=sector)
                name = "disk%d%s.hdi" % (sector, speed)
                self.start(self.file(name, b.hdi(body, sector=sector)),
                           "--speed", speed)
                with open(self.last_job(), encoding="utf-8") as handle:
                    job = json.load(handle)
                self.assertEqual(job["machine"]["model"], model)
                self.assertEqual(job["machine"]["boot"], "hdd1")
                self.assertEqual(job["hard_disks"][0]["drive"], "hdd1")
                self.assertEqual(
                    any("PC-9821 class" in note for note in job["notes"]),
                    sector == 512)

    def last_job(self):
        return self.calls("--job")[-1][1]

    def test_megahertz(self):
        path = self.floppy()
        for speed, model, clock in (("8", "pc9801vx", 8.0),
                                    ("16", "pc9801rs", 16.0),
                                    ("25", "pc9801ra", 25.0),
                                    ("66", "pc9821ap", 66.0)):
            job = self.job(path, "--speed", speed)
            self.assertEqual((job["machine"]["model"], job["machine"]["mhz"]),
                             (model, clock))
        self.assertIn("becomes 20 MHz", self.start(path, "--speed", "25"))
        self.assertIn("MHz, from 1 to 1000", self.start(
            path, "--speed", "4000", code=4))

    def test_a_large_folder(self):
        path = self.program()
        self.assertEqual(self.job(path)["machine"]["model"], "pc9801ra")
        with mock.patch.object(engines.Pc98Play, "SMALL_FOLDER", 1000):
            # Before the copy is made as well as afterwards.
            _, out, _ = self.run_cli("--dry-run", self.program(
                "other/GAME.EXE", PC98_PROGRAM + b"2"))
            self.assertIn('"model": "pc9821as"', out)
            self.assertEqual(self.job(path)["machine"]["model"], "pc9821as")

    def test_names_with_odd_letters(self):
        job = self.job(self.file(os.fsdecode(b"a\xff\x01b.hdm"),
                                 b.fat_floppy(DOS, b.LOADER)), check=False)
        self.assertNotRegex(job["title"]["name"] + job["floppies"][0]["label"],
                            "[\x00-\x1f\udc80-\udcff]")

    def test_dry_run_starts_and_writes_nothing(self):
        path = self.file("a.fdd", b.vfdd(b.fat_floppy(DOS, b.LOADER)))
        before = tree(self.base)
        code, out, _ = self.run_cli("--dry-run", "--set", "scale=3", path)
        self.assertEqual(code, 0)
        self.assertIn('"scale": 3', out)
        self.assertIn("into a form that pc98play can save into", out)
        self.assertEqual({name: value for name, value in
                          tree(self.base).items()}, before)


class Settings(Player):
    def test_on_the_command_line_and_in_the_profile(self):
        path = self.floppy()
        job = self.job(path, "--set", "scale=3", "--set", "fullscreen=on",
                       "--set", "machine=pc9801vm", "--set", "font=~/f.bin",
                       "--set", "machine.adpcm=true", "--set",
                       "panel_key=Left Ctrl", check=False)
        self.assertEqual((job["window"]["scale"], job["window"]["fullscreen"],
                          job["machine"]["model"], job["machine"]["adpcm"],
                          job["roms"]["font"], job["input"]["panel_key"]),
                         (3, True, "pc9801vm", True, self.base + "/f.bin",
                          "Left Ctrl"))
        self.assertNotIn("scale", self.job(path)["window"])
        self.job(path, "--set", "scale=2", "--set", "sound.adpcm_ram=true",
                 "--remember")
        job = self.job(path)
        self.assertEqual((job["window"]["scale"], job["sound"]["adpcm_ram"]),
                         (2, True))

    def test_for_all_titles(self):
        self.file("../config/pc98run/settings.ini",
                  b"[run]\nvolume = 50\ndrawing = opengl\nsmooth = on\n")
        job = self.job(self.floppy())
        self.assertEqual((job["sound"]["volume"], job["window"]["drawing"],
                          job["window"]["smooth"]), (50, "opengl", True))

    def test_wrong_values(self):
        path = self.floppy()
        for word in ("scale", "scala=3", "shape=round", "=3", "scale="):
            with self.subTest(word), self.assertRaises(SystemExit):
                self.run_cli("--set", word, path)
        self.assertIn("a number from 1 to 16", self.start(
            path, "--set", "scale=99", code=4))
        profile = profiles.Profile(os.path.basename(self.folder())) \
            if os.path.isdir(self.titles) and self.has_folder() else None
        self.assertIsNone(profile, "nothing was started")

    def has_folder(self):
        return any(name[0] != "." for name in os.listdir(self.titles))

    def test_other_emulators_do_not_use_them(self):
        self.install("xnp21kai")
        path = self.floppy()
        self.assertIn("does not use: scale", self.start(
            path, "--engine", "xnp21kai", "--set", "scale=3"))

    def test_changes_in_the_window(self):
        path = self.floppy()
        self.job(path)
        self.act("""
json.dump({"format": 1, "settings": {"window.scale": 2, "sound.volume": 7,
    "window.fullscreen": True, "machine.disk": "real", "input.keys": "odd",
    "window.new": 1}}, open(JOB["settings_file"], "w"))
""")
        self.start(path)
        profile = self.profile()
        self.assertEqual([profile.get(key) for key in (
            "scale", "volume", "fullscreen", "disk", "keys")],
            ["2", "7", "on", "real", ""])
        self.act("")
        job = self.job(path)
        self.assertFalse(os.path.exists(job["settings_file"]))
        self.assertEqual((job["window"]["scale"], job["window"]["fullscreen"],
                          job["machine"]["disk"], job["sound"]["volume"]),
                         (2, True, "real", 7))
        # The next start finds them after a forced end, whatever runs then.
        with open(job["settings_file"], "w", encoding="utf-8") as out:
            out.write('{"format": 1, "settings": {"window.scale": "auto"}}')
        self.install("xnp21kai")
        self.start(path, "--engine", "xnp21kai")
        self.assertEqual(self.profile().get("scale"), "auto")
        for text in ("", "{", "[]", '{"format": 1, "settings": 3}'):
            with open(job["settings_file"], "w", encoding="utf-8") as out:
                out.write(text)
            self.start(path)

    def test_a_speed_of_version_0_1_0_is_for_its_own_emulator(self):
        self.install("xnp21kai")
        path = self.floppy()
        self.start(path, "--engine", "xnp21kai")
        profile = self.profile()
        profile.remove("format", "title")
        with open(profile.path, "w", encoding="utf-8") as out:
            out.write("[run]\nspeed = 12\n")
        self.start(path)
        self.assertEqual(self.profile().get("clk_mult", section="xnp21kai"),
                         "12")
        self.assertEqual(self.profile().get("speed"), "")


class Saves(Player):
    def convert_to_hdm(self, data):
        """pc98play makes a plain image with this content."""
        with open(self.bin + "/plain", "wb") as out:
            out.write(data)
        self.act("""
if FILE.endswith(".fdd"):
    with open(sys.argv[3] + ".hdm", "wb") as new:
        new.write(open(HERE + "/plain", "rb").read())
    print(".hdm")
""", "convert")

    def test_another_form_and_back(self):
        """The copy becomes one that pc98play can save into. The other
        emulators use the same one, so a save goes with the title."""
        self.install("xnp21kai")
        plain = b.fat_floppy(DOS, b.LOADER)
        path = self.file("game.fdd", b.vfdd(plain))
        self.convert_to_hdm(plain)
        before = tree(self.games)
        job = self.job(path)
        media = self.folder() + "/media"
        self.assertEqual(os.listdir(media), ["game.hdm"])
        self.assertEqual(job["floppies"][0]["file"], media + "/game.hdm")
        title = manifest.load(os.path.basename(self.folder()))
        self.assertEqual(title.changed(), [])
        with open(media + "/game.hdm", "r+b") as disk:
            disk.seek(700000)
            disk.write(b"a save")
        self.start(path, "--engine", "xnp21kai")
        self.assertEqual(self.job(path)["floppies"][0]["file"],
                         media + "/game.hdm")
        self.assertEqual(os.listdir(media), ["game.hdm"])
        self.start(path, "--reset-saves")
        self.assertEqual(os.listdir(media), ["game.hdm"])
        self.assertEqual(tree(self.games), before)

    def test_a_copy_of_another_emulator_is_kept(self):
        """It holds saves already when pc98play sees it for the first time."""
        self.install("xnp21kai")
        plain = b.fat_floppy(DOS, b.LOADER)
        path = self.file("game.fdd", b.vfdd(plain))
        self.convert_to_hdm(plain)
        self.start(path, "--engine", "xnp21kai")
        media = self.folder() + "/media"
        self.assertEqual(os.listdir(media), ["game.fdd"])
        err = self.start(path)
        new, old = sorted(os.listdir(media), key=len)
        self.assertEqual(new, "game.hdm")
        self.assertRegex(old, r"^game\.fdd\.before-pc98play-\d{8}-\d{6}$")
        self.assertIn(old, err)
        self.assertIn("with the same saves", err)
        self.assertIn("--engine xnp21kai --remember", err)
        self.assertNotIn("with the same saves", self.start(path))
        self.assertEqual(sorted(os.listdir(media), key=len), [new, old])

    def test_what_pc98play_cannot_read(self):
        self.act('sys.exit("pc98play: the disk is damaged") or 4', "convert")
        err = self.start(self.floppy(), code=4)
        self.assertIn("pc98play cannot use game.hdm: the disk is damaged",
                      err)

    def test_the_originals_themselves(self):
        path = self.floppy()
        job = self.job(path, "--saves", "original")
        self.assertEqual((job["saves"], job["floppies"][0]["file"]),
                         ("original", path))
        other = self.file("game2/b.dcp", b.dcp(b.fat_floppy(DOS, b.LOADER)))
        self.assertIn("cannot save into DCP images", self.start(
            other, "--saves", "original", "--engine", "pc98play", code=4))
        both = self.file("game3/c.d88", b.d88(b.fat_floppy(
            DOS, b.LOADER)) * 2)
        self.assertIn("a file with several disks, such as c.d88", self.start(
            both, "--saves", "original", "--engine", "pc98play", code=4))

    def test_separate_saves_are_named(self):
        path = self.floppy()
        copy = self.job(path)["floppies"][0]["file"]
        self.assertNotIn("separate", self.start(path, "--saves", "original"))
        with open(copy, "r+b") as disk:
            disk.write(b"saved")
        self.assertIn("They are separate, stay as they are", self.start(
            path, "--saves", "original"))

    def test_disks_that_came_in_the_window(self):
        """A new save disk is found again, by every emulator."""
        self.install("xnp21kai")
        path = self.floppy()
        self.act("""
import shutil
media = JOB["title_folder"] + "/media"
if not os.path.exists(media + "/User.hdm"):
    shutil.copy(HERE + "/user", media + "/User.hdm")
    open(media + "/.axp98-1.part", "w").close()
    open(media + "/notes.txt", "w").close()
""")
        with open(self.bin + "/user", "wb") as out:
            out.write(b.fat_floppy({"SAVE": b"1"}))
        self.assertEqual(len(self.job(path)["floppies"]), 1)
        disks = self.job(path)["floppies"]
        self.assertEqual([(disk["number"], disk["label"]) for disk in disks],
                         [(1, "game"), (2, "User")])
        # A title of one disk finds its save disk in drive 2.
        self.assertEqual(disks[1]["drive"], "fdd2")
        data = manifest.load(os.path.basename(self.folder())).data
        self.assertEqual(data["disks"][1]["role"], manifest.USER)
        if jsonschema:
            self.valid(data, "manifest")
        _, out, _ = self.run_cli("--dry-run", "--engine", "xnp21kai", path)
        self.assertIn("disk 2:  User.hdm", out)
        self.assertEqual(len(self.job(path, "--no-siblings")["floppies"]), 1)
        self.assertEqual(len(self.job(path, "--drives", "1,2")["floppies"]),
                         2)
        os.remove(os.path.join(self.folder(), "media", "User.hdm"))
        self.act("")
        self.assertEqual(len(self.job(path)["floppies"]), 1)

    def test_an_overlay_stays_with_dosbox_x(self):
        self.install("dosbox-x")
        path = self.program()
        self.start(path, "--saves", "overlay")
        self.assertEqual(self.calls("--job"), [])
        overlay = self.folder() + "/overlay"
        with open(overlay + "/SAVE", "w", encoding="ascii") as out:
            out.write("1")
        self.start(path)
        self.assertEqual(self.calls("--job"), [])
        self.assertIn("keeps only what has changed", self.start(
            path, "--engine", "pc98play", code=4))
        err = self.start(path, "--saves", "copy")
        self.assertIn("separate and stay in " + overlay, err)
        self.assertEqual(len(self.calls("--job")), 1)
        self.assertTrue(os.path.exists(overlay + "/SAVE"))


class Ends(Player):
    def test_one_sentence_for_every_end(self):
        path = self.floppy()
        for act, code, words in (
                ('print("pc98play: The disk is full.", file=sys.stderr)\n'
                 'sys.exit(1)', 1, "something failed: The disk is full. What"),
                ('print("warning: x", file=sys.stderr)\nsys.exit(4)', 4,
                 "cannot run this title: it did not say why"),
                ('print("pc98play: No CD.", file=sys.stderr)\nsys.exit(4)', 4,
                 "cannot run this title: No CD. Another"),
                ('print("pc98play: window.scale: 0", file=sys.stderr)\n'
                 'sys.exit(2)', 1, "does not accept what pc98run gave it: "
                 "window.scale: 0. Look"),
                # prctl: no crash record of the system, see test_launcher.py
                ("import ctypes\nctypes.CDLL(None).prctl(4, 0, 0, 0, 0)\n"
                 "os.kill(os.getpid(), 11)", 1, "crash (SIGSEGV)")):
            with self.subTest(act):
                self.act(act)
                err = self.start(path, code=code)
                self.assertIn(words, err)
                self.assertEqual(err.count(words), 1)

    def test_its_words_reach_the_terminal(self):
        self.act('print("odd \\udcff words", file=sys.stderr)')
        self.assertIn("odd", self.start(self.floppy()))

    def test_messages_and_questions_in_a_window(self):
        with mock.patch.object(ask, "_terminal", return_value=False):
            code, _, _ = self.run_cli(self.file("bad.d88", b"no disk"))
            self.assertEqual(code, 4)
            self.assertEqual(len(self.calls("--message")), 1)
            # Nobody waits when that was forbidden.
            self.start(self.games + "/bad.d88", code=4)
            self.assertEqual(len(self.calls("--message")), 1)
            self.act("print(2)")
            self.assertEqual(ask.choose("T", "Which?", ["a", "b"]), 1)
            self.assertEqual(ask.choose("T", "Which?\n\nx\t", ["a", "b"]), 1)
            with self.assertRaises(ask.Cancelled):
                ask.choose("T", "This one?", ["a"])
            self.act("sys.exit(3)")
            with self.assertRaises(ask.Cancelled):
                ask.choose("T", "Which?", ["a", "b"])
            self.act("sys.exit(1)")
            with self.assertRaises(ask.NoAnswer), mock.patch.object(
                    ask, "_choose_window", side_effect=ImportError):
                ask.choose("T", "Which?", ["a", "b"])

    def test_a_program_on_a_disk_without_dos(self):
        path = self.floppy("tools.hdm", {"TOOL.COM": b"\xCD\x20"}, False)
        err = self.start(path, code=4)
        self.assertIn("TOOL.COM is on a disk without DOS", err)
        self.assertIn("install DOSBox-X", err)
        self.assertIn("into a folder and open the program there", err)
        self.install("dosbox-x")
        self.start(path)
        self.assertEqual(self.calls("--job"), [])
        self.assertIn('without "--engine pc98play"', self.start(
            path, "--engine", "pc98play", code=4))

    def test_a_program_on_a_disk_that_starts_by_itself(self):
        err = self.start(self.floppy(), "--start", "GAME.EXE")
        self.assertIn("GAME.EXE cannot be started directly", err)

    def test_notes_are_in_the_window(self):
        job = self.job(self.floppy(), "--start", "GAME.EXE", "--speed", "25")
        self.assertEqual(len(job["notes"]), 2)
        self.install("notify-send", "xnp21kai",
                     script="echo x >> %s/notified" % self.base)
        with mock.patch.object(ask, "_terminal", return_value=False):
            self.start(self.games + "/game.hdm", "--start", "GAME.EXE")
            self.assertFalse(os.path.exists(self.base + "/notified"))
            self.start(self.games + "/game.hdm", "--start", "GAME.EXE",
                       "--engine", "xnp21kai")
            self.assertTrue(os.path.exists(self.base + "/notified"))

    def test_the_player_that_goes_on_alone(self):
        """pc98run was killed. Nobody may write beside the player."""
        path = self.floppy()
        self.start(path)
        with open(self.folder() + "/writer.lock", "wb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertIn("already running", self.start(path, code=4))
        self.start(path)


class Socket(Player):
    def setUp(self):
        super().setUp()
        # A socket has a short path, also when TMPDIR names a deep folder.
        short = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(short.cleanup)
        self.run_folder = short.name
        os.environ["XDG_RUNTIME_DIR"] = self.run_folder

    def test_a_new_place_each_time(self):
        path = self.floppy()
        self.act('open(JOB["control"]["socket"], "w").close()\n'
                 'os.kill(os.getpid(), 9)')
        err = self.start(path, "--control", code=1)
        place = err.split("control socket: ")[1].split("\n")[0]
        self.assertTrue(place.startswith(self.run_folder + "/pc98run-"))
        # What pc98play left is removed; so is what pc98run could not remove.
        self.assertEqual(os.listdir(self.run_folder), [])
        old = os.path.dirname(player.new_socket(os.path.basename(
            self.folder())))
        other = os.path.dirname(player.new_socket("other-0123456789ab"))
        self.assertEqual(stat.S_IMODE(os.stat(old).st_mode), 0o700)
        self.act("")
        job = self.job(path, "--control", "--set", "control.pace=steps")
        self.assertEqual(job["control"]["pace"], "steps")
        self.assertNotEqual(os.path.dirname(job["control"]["socket"]), old)
        self.assertEqual(os.listdir(self.run_folder),
                         [os.path.basename(other)])

    def test_a_path_that_is_too_long(self):
        long = self.run_folder + "/" + "x" * 90
        os.makedirs(long)
        os.environ["XDG_RUNTIME_DIR"] = long
        self.assertIn("too long", self.start(self.floppy(), "--control",
                                             code=4))
        self.assertEqual(os.listdir(long), [])


class Finding(Player):
    def test_where_it_is_looked_for(self):
        self.assertEqual(player.find(), self.bin + "/pc98play")
        os.environ["AXP98_PC98PLAY"] = "/nowhere/pc98play"
        self.assertEqual(player.find(), "")
        del os.environ["AXP98_PC98PLAY"]
        self.assertEqual(player.find(), self.bin + "/pc98play")

    def test_one_that_cannot_run_a_title_is_not_taken(self):
        """A pc98play without an engine shows a test picture whatever it
        gets. pc98run acts as if it was not there."""
        path = self.floppy()
        self.install("xnp21kai")
        self.has_player = False
        for script in ("echo '  pc98play --job FILE'", "exit 2",
                       "echo '--convert'; exit 1"):
            self.install("pc98play", script=script)
            with self.subTest(script):
                self.assertEqual(player.find(), "")
                self.assertNotIn("pc98play", self.run_cli(
                    "--list-engines")[1])
                self.start(path)
                self.assertEqual(self.profile().get(
                    "last_engine", section="state"), "xnp21kai")
        with mock.patch.dict(os.environ, {"AXP98_PC98PLAY": self.bin +
                                          "/pc98play"}):
            self.assertEqual(player.find(), "")

    def test_information(self):
        code, out, _ = self.run_cli("--list-engines")
        self.assertEqual((code, out.split()[0]), (0, "pc98play"))
        code, out, _ = self.run_cli("--info")
        self.assertIn("chosen by pc98play", out)

    def test_every_setting_has_a_place_in_the_contract(self):
        own = schema("job")
        for key, place in player.SETTINGS.items():
            where = own
            for part in place.split("."):
                where = where["properties"][part]
            words = profiles.CHOICES.get(key)
            if words and "enum" in where:
                self.assertEqual(set(words), set(where["enum"]), key)
        named = {place for place in schema("control")["$defs"]["settings"]
                 ["properties"]["settings"]["properties"]}
        self.assertEqual(named - set(player.SETTINGS.values()), set())

    def test_all_formats_are_known(self):
        play = engines.BY_NAME["pc98play"]
        self.assertEqual(play.formats, images.FLOPPY_FORMATS |
                         images.HARD_DISK_FORMATS)
        self.assertFalse(play.READS & play.CONVERTS)


if __name__ == "__main__":
    unittest.main()
