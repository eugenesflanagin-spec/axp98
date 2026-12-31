# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Tests of the yardstick. They start no emulator and need no disk image."""

import contextlib
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import headless                                             # noqa: E402
import yardstick                                            # noqa: E402


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as out:
        out.write(data)


class EventTest(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(headless.parse_event("12:shot"), (12.0, "shot", ""))
        self.assertEqual(headless.parse_event("3.5:key:ctrl+F1"),
                         (3.5, "key", "ctrl+F1"))
        self.assertEqual(headless.parse_event("4:type:a:b"),
                         (4.0, "type", "a:b"))

    def test_refused(self):
        for bad in ("shot", "x:shot", "1:dance", "-1:shot", "1:key:",
                    "nan:shot", "inf:shot"):
            with self.assertRaises(ValueError, msg=bad):
                headless.parse_event(bad)

    def test_sorted_by_time_and_stable(self):
        got = headless.parse_events(["9:shot", "1:key:a", "1:key:b"])
        self.assertEqual([e[2] for e in got], ["a", "b", ""])


class EnvironmentTest(unittest.TestCase):
    def test_nothing_of_the_user_reaches_the_program(self):
        user = {"HOME": "/users/own", "DISPLAY": ":0",
                "WAYLAND_DISPLAY": "wayland-0", "XDG_CONFIG_HOME": "/users/c",
                "XDG_RUNTIME_DIR": "/run/u", "WINEPREFIX": "/users/w",
                "PULSE_SERVER": "unix:/x", "DBUS_SESSION_BUS_ADDRESS": "u",
                "PATH": "/opt/odd", "LD_PRELOAD": "x.so"}
        with tempfile.TemporaryDirectory() as base:
            env = headless.private_environment(base, ":77", user)
            for name, value in user.items():
                self.assertNotEqual(env.get(name), value, name)
            self.assertEqual(env["DISPLAY"], ":77")
            self.assertEqual(env["SDL_AUDIODRIVER"], "dummy")
            self.assertEqual(env["LIBGL_ALWAYS_SOFTWARE"], "1")
            for name in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                         "XDG_CACHE_HOME", "XDG_STATE_HOME",
                         "XDG_RUNTIME_DIR"):
                self.assertTrue(env[name].startswith(base), name)
                self.assertTrue(os.path.isdir(env[name]), name)
            self.assertEqual(
                os.stat(env["XDG_RUNTIME_DIR"]).st_mode & 0o777, 0o700)


class StopTest(unittest.TestCase):
    """Whatever the started program leaves behind is stopped as well."""

    def left_behind(self, script):
        """(first process, number of its child) for a shell script that
        starts a child, writes its number to the file $1 and may end."""
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        note = os.path.join(base.name, "number")
        first = subprocess.Popen(["/bin/sh", "-c", script, "sh", note],
                                 start_new_session=True)
        number, end = "", time.monotonic() + 10
        while not number.endswith("\n") and time.monotonic() < end:
            time.sleep(0.02)
            if os.path.exists(note):
                with open(note, encoding="ascii") as source:
                    number = source.read()
        self.addCleanup(self.end, int(number))
        return first, int(number)

    @staticmethod
    def end(number):
        with contextlib.suppress(ProcessLookupError):
            os.kill(number, signal.SIGKILL)

    def assert_gone(self, number):
        end = time.monotonic() + 5
        while os.path.exists("/proc/%d" % number) and time.monotonic() < end:
            time.sleep(0.02)
        self.assertFalse(os.path.exists("/proc/%d" % number))

    def test_the_first_process_ended_by_itself(self):
        first, child = self.left_behind("sleep 300 & echo $! > $1")
        while not headless.ended(first):
            time.sleep(0.02)
        headless.stop(first)
        self.assert_gone(child)
        self.assertEqual(first.returncode, 0)

    def test_the_first_process_still_runs(self):
        first, child = self.left_behind("sleep 300 & echo $! > $1; wait")
        headless.stop(first)
        self.assert_gone(child)
        self.assertEqual(first.returncode, -signal.SIGTERM)

    def test_a_child_that_ignores_the_request(self):
        first, child = self.left_behind(
            "(trap '' TERM; exec sleep 300) & echo $! > $1")
        with unittest.mock.patch.object(headless, "PATIENCE", 0.3):
            headless.stop(first)
        self.assert_gone(child)

    def test_a_child_gets_time_to_finish(self):
        """An emulator may still write a disk when its launcher is gone."""
        with tempfile.TemporaryDirectory() as base:
            done = os.path.join(base, "done")
            first, child = self.left_behind(
                "(trap 'sleep 0.5; echo > %s; exit' TERM; while :; do "
                "sleep 0.1; done) & echo $! > $1; wait" % done)
            time.sleep(0.3)
            headless.stop(first)
            self.assertTrue(os.path.exists(done))
            self.assert_gone(child)


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.TemporaryDirectory()
        self.addCleanup(self.base.cleanup)
        self.disk = os.path.join(self.base.name, "own", "disk é 1.fdi")
        write(self.disk, b"original" * 100)
        self.packed = os.path.join(self.base.name, "own", "set.zip")
        with zipfile.ZipFile(self.packed, "w") as z:
            z.writestr("inner/hd.hdi", b"packed" * 50)
        self.work = os.path.join(self.base.name, "work")

    def plan(self, **more):
        title = {"id": "t01", "disks": [
            {"from": self.disk, "as": "1.fdi"},
            {"from": self.packed, "member": "inner/hd.hdi", "as": "hd.hdi",
             "for": ["neetan"]}]}
        title.update(more)
        path = os.path.join(self.base.name, "titles.json")
        with open(path, "w", encoding="utf-8") as out:
            json.dump({"format": 1, "titles": [title]}, out)
        return yardstick.load_plan(path)

    def test_copies_are_real_files_and_originals_stay(self):
        plan = self.plan()
        before = yardstick.checksums(plan)
        yardstick.prepare(plan, self.work)
        copy = os.path.join(self.work, "neetan", "media", "t01", "1.fdi")
        self.assertFalse(os.path.islink(copy))
        self.assertNotEqual(os.stat(copy).st_ino, os.stat(self.disk).st_ino)
        with open(copy, "r+b") as out:
            out.write(b"changed")
        self.assertEqual(yardstick.checksums(plan), before)

    def test_version_1_sees_the_original_names(self):
        plan = self.plan()
        yardstick.prepare(plan, self.work)
        self.assertEqual(os.listdir(os.path.join(self.work, "v1", "t01")),
                         ["disk é 1.fdi"])

    def test_member_of_a_zip(self):
        plan = self.plan()
        yardstick.prepare(plan, self.work)
        with open(os.path.join(self.work, "neetan", "media", "t01",
                               "hd.hdi"), "rb") as f:
            self.assertEqual(f.read(), b"packed" * 50)

    def test_prepare_gives_a_fresh_copy_every_time(self):
        plan = self.plan()
        copy = os.path.join(self.work, "neetan", "media", "t01", "1.fdi")
        yardstick.prepare(plan, self.work)
        write(copy, b"changed by an emulator")
        yardstick.prepare(plan, self.work)
        with open(copy, "rb") as f:
            self.assertEqual(f.read(), b"original" * 100)

    def test_changed_original_is_found(self):
        plan = self.plan()
        yardstick.prepare(plan, self.work)
        self.assertEqual(yardstick.changed_originals(plan, self.work), [])
        write(self.disk, b"other")
        self.assertEqual(yardstick.changed_originals(plan, self.work),
                         [self.disk])

    def test_second_prepare_keeps_the_first_checksums(self):
        plan = self.plan()
        yardstick.prepare(plan, self.work)
        write(self.disk, b"other")
        with self.assertRaises(yardstick.PlanError):
            yardstick.prepare(plan, self.work)

    def test_work_folder_inside_the_collection_is_refused(self):
        plan = self.plan()
        with self.assertRaises(yardstick.PlanError):
            yardstick.prepare(plan, os.path.join(self.base.name, "own", "w"))

    def test_names_cannot_leave_the_folder(self):
        for bad in ("../x", "/x", "a/b", "", "."):
            with self.assertRaises(yardstick.PlanError, msg=bad):
                self.plan(id=bad)
        with self.assertRaises(yardstick.PlanError):
            self.plan(disks=[{"from": self.disk, "as": "../1.fdi"}])


    def test_version_1_opens_nothing_but_copies(self):
        good = {"open": ["disk é 1.fdi"], "events": ["1:shot"],
                "options": ["--engine", "xnp21kai", "--no-siblings"]}
        self.plan(v1=good)
        for bad in ({"open": [self.disk]}, {"open": ["../own/disk é 1.fdi"]},
                    {"open": ["hd.hdi"]}, {"open": []}, {"open": "a"},
                    {"options": [self.disk]}, {"options": ["../x.fdi"]},
                    {"options": ["--start=/x"]}, {"options": "--no-ask"}):
            with self.assertRaises(yardstick.PlanError, msg=bad):
                self.plan(v1=dict(good, **bad))

    def test_two_disks_with_one_name_are_refused(self):
        """They would overwrite each other without a word."""
        other = os.path.join(self.base.name, "own", "b", "disk é 1.fdi")
        write(other, b"another disk")
        first = {"from": self.disk, "as": "1.fdi"}
        with self.assertRaisesRegex(yardstick.PlanError, "disk é 1.fdi"):
            self.plan(disks=[first, {"from": other, "as": "2.fdi"}])
        with self.assertRaisesRegex(yardstick.PlanError, "1.fdi"):
            self.plan(disks=[first, {"from": self.packed, "as": "1.fdi"}])
        self.plan(disks=[first, {"from": other, "as": "2.fdi",
                                 "for": ["neetan"]}])

    def test_another_name_for_version_1(self):
        other = os.path.join(self.base.name, "own", "b", "disk é 1.fdi")
        write(other, b"another disk")
        plan = self.plan(disks=[
            {"from": self.disk, "as": "1.fdi"},
            {"from": other, "as": "2.fdi", "name": "disk é 2.fdi"}])
        yardstick.prepare(plan, self.work)
        folder = os.path.join(self.work, "v1", "t01")
        self.assertEqual(sorted(os.listdir(folder)),
                         ["disk é 1.fdi", "disk é 2.fdi"])
        with open(os.path.join(folder, "disk é 2.fdi"), "rb") as f:
            self.assertEqual(f.read(), b"another disk")

    def test_an_original_without_checksum_is_named(self):
        yardstick.prepare(self.plan(), self.work)
        late = os.path.join(self.base.name, "own", "late.fdi")
        write(late, b"late")
        plan = self.plan(disks=[{"from": self.disk, "as": "1.fdi"},
                                {"from": late, "as": "2.fdi"}])
        self.assertEqual(yardstick.changed_originals(plan, self.work), [])
        self.assertEqual(yardstick.unrecorded(plan, self.work), [late])
        yardstick.prepare(plan, self.work)
        self.assertEqual(yardstick.unrecorded(plan, self.work), [])


class CommandTest(unittest.TestCase):
    """The commands as a user calls them."""

    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.base = box.name
        for name in ("1.d88", "2.d88"):
            write(os.path.join(self.base, "own", name), name.encode())
        self.work = os.path.join(self.base, "work")

    def plan(self, *disks, **more):
        return self.text(json.dumps({"format": 1, "titles": [dict({
            "id": "a", "disks": [{"from": os.path.join(self.base, "own", d),
                                  "as": d} for d in disks]}, **more)]}))

    def text(self, text):
        path = os.path.join(self.base, "plan.json")
        write(path, text.encode())
        return path

    def call(self, *arguments):
        """(exit code, standard output, standard error)"""
        out, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(errors):
            try:
                code = yardstick.main(list(arguments))
            except SystemExit as end:
                code = end.code
        return code, out.getvalue(), errors.getvalue()

    def test_check(self):
        plan = self.plan("1.d88")
        self.assertEqual(self.call("prepare", plan, self.work)[0], 0)
        self.assertEqual(self.call("check", plan, self.work)[:2], (
            0, "1 originals, 0 changed, 0 without a checksum\n"))
        code, out, _ = self.call("check", self.plan("1.d88", "2.d88"),
                                 self.work)
        self.assertEqual(code, 1)
        self.assertRegex(out, "NO CHECKSUM .*/own/2.d88\n"
                              "2 originals, 0 changed, 1 without a checksum")
        write(os.path.join(self.base, "own", "1.d88"), b"other")
        code, out, _ = self.call("check", self.plan("1.d88"), self.work)
        self.assertEqual(code, 1)
        self.assertRegex(out, "CHANGED .*/own/1.d88\n1 originals, 1 changed")

    def assert_refused(self, words, *arguments):
        code, _, errors = self.call(*arguments)
        self.assertEqual(code, 2, arguments)
        self.assertRegex(errors, words)
        self.assertTrue(errors.startswith(("yardstick: ", "usage: ")), errors)

    def test_mistakes_in_the_plan(self):
        self.assert_refused("none.json", "prepare",
                            os.path.join(self.base, "none.json"), self.work)
        title = '{"format": 1, "titles": [%s]}'
        disk = '{"id": "a", "disks": [%s]}'
        for text, words in (
                ("{bad", "plan.json"), ("[]", "format"), ("{}", "format"),
                ('{"format": 1}', "titles"), (title % "7", "title"),
                (title % '{"disks": []}', "id"),
                (title % '{"id": "a"}', "disks"), (title % disk % "", "disks"),
                (title % disk % '{"as": "1"}', "from"),
                (title % disk % '{"from": "/x"}', "as|name"),
                (title % disk % '{"from": "/x", "as": "1", "for": ["v3"]}',
                 "for"),
                (title % disk % '{"from": "/x", "as": "1", "for": [[]]}',
                 "for")):
            with self.subTest(text):
                self.assert_refused(words, "prepare", self.text(text),
                                    self.work)
        self.assert_refused("wrong time|no time", "prepare", self.plan(
            "1.d88", v1={"open": ["1.d88"], "events": ["shot"]}), self.work)

    def test_mistakes_with_the_files(self):
        self.assert_refused("none.d88", "prepare", self.plan("none.d88"),
                            self.work)
        self.assert_refused("prepare", "check", self.plan("1.d88"), self.work)
        packed = os.path.join(self.base, "own", "set.zip")
        with zipfile.ZipFile(packed, "w") as z:
            z.writestr("a.d88", b"a")
        for source, member in ((packed, "b.d88"), (
                os.path.join(self.base, "own", "1.d88"), "a.d88")):
            self.assert_refused(member, "prepare", self.plan(disks=[
                {"from": source, "member": member, "as": "1.d88"}]), self.work)

    def test_unknown_title(self):
        plan = self.plan("1.d88")
        for command in ("prepare", "v1", "neetan"):
            self.assert_refused("not in the plan.*zzz", command, plan,
                                self.work, "zzz", "--runner", "/bin/true")
        self.assertFalse(os.path.exists(self.work))

    def test_a_run_without_its_parts(self):
        plan = self.plan("1.d88")
        runner = ("--runner", "/bin/true")
        self.assert_refused("a.scm", "neetan", plan, self.work, *runner)
        write(os.path.join(self.base, "scripts", "a.scm"), b"(yard)")
        self.assert_refused("prepare", "neetan", plan, self.work, *runner)
        self.assert_refused('"v1"', "v1", plan, self.work)
        plan = self.plan("1.d88", v1={"open": ["1.d88"], "events": []})
        self.assert_refused("prepare", "v1", plan, self.work)

    def test_mistakes_with_a_sheet(self):
        out = os.path.join(self.base, "out.png")
        self.assert_refused("none.png", "sheet", out, "none.png")
        self.assert_refused("no pictures", "sheet", out)
        for area in ("1,2", "5,0,5,9", "a,b,c,d"):
            self.assert_refused("is not x1,y1,x2,y2", "sheet", out, "none.png",
                                "--area", area)
        self.assert_refused("above 0", "sheet", out, "none.png",
                            "--columns", "0")
        self.assertFalse(os.path.exists(out))


class ExampleTest(unittest.TestCase):
    def test_the_example_plan_is_accepted(self):
        plan = yardstick.load_plan(os.path.join(
            os.path.dirname(HERE), "plan.example.json"))
        self.assertEqual([len(t["v1"]["events"]) for t in plan["titles"]],
                         [4, 1])

    def test_a_script_is_joined_with_the_helper(self):
        with tempfile.TemporaryDirectory() as base:
            write(os.path.join(base, "t.scm"), b"(yard 'floppy '() '())")
            yardstick.join_script(os.path.join(base, "t.scm"),
                                  os.path.join(base, "all.scm"))
            with open(os.path.join(base, "all.scm"), encoding="utf-8") as f:
                text = f.read()
        self.assertIn("(define (yard kind", text)
        self.assertTrue(text.rstrip().endswith("(yard 'floppy '() '())"))
        self.assertEqual(text.count("("), text.count(")"))


class ResultTest(unittest.TestCase):
    def test_one_line_at_a_time(self):
        with tempfile.TemporaryDirectory() as base:
            path = os.path.join(base, "results.jsonl")
            yardstick.add_result(path, {"title": "t01"})
            yardstick.add_result(path, {"title": "t02"})
            with open(path, encoding="utf-8") as f:
                rows = [json.loads(line) for line in f]
            self.assertEqual([r["title"] for r in rows], ["t01", "t02"])
            self.assertTrue(all(r["format"] == 1 for r in rows))


class PictureTest(unittest.TestCase):
    def setUp(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")
        self.image = Image

    def measure(self, picture):
        with tempfile.TemporaryDirectory() as base:
            path = os.path.join(base, "p.png")
            picture.save(path)
            return yardstick.measure(path)

    def test_empty_screen_does_not_draw(self):
        got = self.measure(self.image.new("RGB", (640, 400)))
        self.assertEqual(got["colours"], 1)
        self.assertFalse(got["draws"])

    def test_white_text_alone_does_not_count_as_drawing(self):
        picture = self.image.new("RGB", (640, 400))
        picture.paste((255, 255, 255), (0, 0, 400, 100))
        self.assertFalse(self.measure(picture)["draws"])

    def test_three_colours_draw(self):
        picture = self.image.new("RGB", (640, 400))
        picture.paste((255, 0, 0), (0, 0, 100, 100))
        picture.paste((0, 0, 255), (200, 0, 300, 100))
        self.assertTrue(self.measure(picture)["draws"])


if __name__ == "__main__":
    unittest.main()
