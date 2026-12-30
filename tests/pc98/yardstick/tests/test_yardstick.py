# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Tests of the yardstick. They start no emulator and need no disk image."""

import json
import os
import sys
import tempfile
import unittest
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


class ExampleTest(unittest.TestCase):
    def test_the_example_plan_is_accepted(self):
        plan = yardstick.load_plan(os.path.join(
            os.path.dirname(HERE), "plan.example.json"))
        for title in plan["titles"]:
            headless.parse_events(title["v1"]["events"])
            names = [os.path.basename(d.get("member", d["from"]))
                     for d in title["disks"]]
            self.assertLessEqual(set(title["v1"]["open"]), set(names))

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
            yardstick.add_result(path, {"title": "t01", "level": "L3"})
            yardstick.add_result(path, {"title": "t02", "level": "L0"})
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
