# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Whole runs of both sides, with a small script in place of each emulator."""

import contextlib
import hashlib
import io
import json
import os
import shutil
import signal
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import headless                                             # noqa: E402
import yardstick                                            # noqa: E402

try:
    import PIL
except ImportError:
    PIL = None

# Prints like pc98run and writes down how it was called.
LAUNCHER = """import json, os, sys, time
if "--version" in sys.argv:
    sys.exit(print("stub 1.2"))
if "--dry-run" in sys.argv:
    print("title:   x")
    print("engine:  Stub engine")
    print("command: /bin/sh --config /x/np2rc '/m/Disk 01 - A one.D88' "
          "'/m/Disk 02 - 11.d88'" if "--floppy" in sys.argv else
          "command: /bin/sh --config /x/np2rc")
    sys.exit()
with open(os.environ["HOME"] + "/call.json", "w") as out:
    json.dump([sys.argv[1:], os.getcwd(), dict(os.environ)], out)
if "--quit" in sys.argv:
    sys.exit(3)
time.sleep(60)
"""

RUNNER = """#!%s
import json, os, sys
from PIL import Image
if sys.argv[1] == "--version":
    sys.exit(print("stub-auto 7.8"))
out = sys.argv[sys.argv.index("--artifacts") + 1]
print("[progress]", end="\\r")
print("model pc%%s" %% sys.argv[-1])
with open(out + "/call.json", "w") as f:
    json.dump([sys.argv[1:], os.getcwd(), dict(os.environ)], f)
picture = Image.new("RGB", (64, 40))
picture.save(out + "/0010.png")
picture.paste((255, 0, 0), (0, 0, 30, 30))
picture.paste((0, 255, 0), (30, 0, 60, 30))
picture.save(out + "/0020.png")
if sys.argv[-1] == "slow":
    sys.exit(3)
print("emulated 20.017")
""" % sys.executable


@unittest.skipUnless(PIL, "Pillow is not installed")
class RunTest(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.base = os.path.realpath(box.name)
        self.work = os.path.join(self.base, "work")
        for name, text in (("own/A one.d88", "one"), ("own/1.d88", "two"),
                           ("own/11.d88", "three"), ("launcher.py", LAUNCHER),
                           ("runner", RUNNER), ("scripts/a.scm",
                            '(x "media/a/3.d88" "media/a/1.d88" '
                            '"media/a/3.d88")')):
            path = os.path.join(self.base, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as out:
                out.write(text)
        os.chmod(os.path.join(self.base, "runner"), 0o755)

    def plan(self, *options, events=("0.6:shot",)):
        path = os.path.join(self.base, "plan.json")
        with open(path, "w", encoding="utf-8") as out:
            json.dump({"format": 1, "titles": [{
                "id": "a", "disks": [
                    {"from": self.base + "/own/A one.d88", "as": "1.d88"},
                    {"from": self.base + "/own/1.d88", "as": "2.d88"},
                    {"from": self.base + "/own/11.d88", "as": "3.d88"}],
                "v1": {"open": ["A one.d88"], "options": list(options),
                       "events": list(events)}}]}, out)
        plan = yardstick.load_plan(path)
        yardstick.prepare(plan, self.work)
        return plan

    def lines(self):
        with open(self.work + "/results.jsonl", encoding="utf-8") as source:
            return [json.loads(line) for line in source]

    def disk(self, name, text):
        return {"file": name,
                "sha256": hashlib.sha256(text.encode()).hexdigest()}

    def assert_private(self, call):
        """The program got nothing of the caller's session and no original."""
        arguments, folder, env = call
        for name in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                     "XDG_CACHE_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR"):
            self.assertTrue(env[name].startswith(self.work + "/"), name)
        self.assertNotEqual(env["DISPLAY"], os.environ.get("DISPLAY", "?"))
        self.assertNotIn("WAYLAND_DISPLAY", env)
        self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"], "disabled:")
        for word in arguments:
            self.assertFalse(word.startswith(self.base + "/own"), word)
        return folder

    def neetan(self, *speeds, version=None):
        plan = self.plan()
        with contextlib.redirect_stdout(io.StringIO()):
            yardstick.run_neetan(plan, self.work, (), self.base + "/runner",
                                 speeds, 60, version)

    def test_line_of_neetan(self):
        self.neetan("normal", "slow")
        good, bad = self.lines()
        with open(self.base + "/runner", "rb") as source:
            program = hashlib.sha256(source.read()).hexdigest()
        expected = {
            "format": 1, "side": "neetan", "title": "a",
            "engine": "stub-auto", "version": "7.8", "program": program,
            "settings": {"speed": "normal", "model": "pcnormal"},
            "disks": [self.disk("11.d88", "three"),
                      self.disk("A one.d88", "one")],
            "ended": 0, "cause": "", "emulated_seconds": 20.017,
            "level": None, "state": "not judged",
            "pictures": ["shots/neetan/a/normal/0010.png",
                         "shots/neetan/a/normal/0020.png"],
            "last": {"colours": 3, "share": 0.6484, "draws": True}}
        self.assertEqual({k: good[k] for k in expected}, expected)
        self.assertEqual(len(good["checksum"]), 64)
        self.assertEqual(set(good) - set(expected), {"seconds", "checksum"})
        self.assertEqual((bad["ended"], bad["cause"], bad["emulated_seconds"]),
                         (3, "exit code 3", None))
        with open(self.work + "/shots/neetan/a/normal/call.json",
                  encoding="utf-8") as source:
            self.assert_private(json.load(source))

    def test_a_named_version(self):
        self.neetan("normal", version="7.8, commit abc")
        self.assertEqual(self.lines()[0]["version"], "7.8, commit abc")

    def test_a_script_with_an_unknown_disk(self):
        with open(self.base + "/scripts/a.scm", "w", encoding="utf-8") as out:
            out.write('(x "media/a/9.d88")')
        with self.assertRaisesRegex(yardstick.PlanError, "9.d88"):
            self.neetan("normal")

    def v1(self, *options, **more):
        plan = self.plan(*options, **more)
        with contextlib.redirect_stdout(io.StringIO()):
            yardstick.run_v1(plan, self.work, (), self.base + "/launcher.py",
                             "", "rev. 5")
        with open(self.work + "/v1-home/a/home/call.json",
                  encoding="utf-8") as source:
            return self.lines()[-1], json.load(source)

    @unittest.skipUnless(shutil.which("Xvfb") and shutil.which("import"),
                         "Xvfb or ImageMagick is not installed")
    def test_line_of_version_1(self):
        line, call = self.v1("--floppy")
        expected = {
            "format": 1, "side": "v1", "title": "a", "engine": "Stub engine",
            "version": "rev. 5", "program": yardstick.sha256("/bin/sh"),
            "launcher": "stub 1.2", "settings": {"options": ["--floppy"]},
            "disks": [self.disk("A one.d88", "one"),
                      self.disk("11.d88", "three")],
            "ended": None, "cause": "", "emulated_seconds": None,
            "level": None, "state": "not judged",
            "pictures": ["shots/v1/a/a-000.6.png"]}
        self.assertEqual({k: line[k] for k in expected}, expected)
        self.assertEqual(set(line) - set(expected),
                         {"seconds", "checksum", "last"})
        self.assertEqual(call[0], ["--no-ask", "--floppy",
                                   self.work + "/v1/a/A one.d88"])
        # A bare file name among the options cannot reach a file of the user.
        self.assertEqual(self.assert_private(call),
                         self.work + "/v1-home/a/home")

    @unittest.skipUnless(shutil.which("Xvfb"), "Xvfb is not installed")
    def test_version_1_ends_by_itself(self):
        line, _ = self.v1("--quit", events=["30:shot"])
        self.assertEqual(line["disks"], [self.disk("A one.d88", "one")])
        self.assertEqual((line["ended"], line["cause"], line["pictures"]),
                         (3, "the program ended by itself, exit code 3", []))

    @unittest.skipUnless(shutil.which("Xvfb"), "Xvfb is not installed")
    def test_nothing_stays_when_the_launcher_leaves(self):
        """The first process ends, its child belongs to the run as well."""
        note = self.base + "/number"
        _, code = headless.run(
            ["/bin/sh", "-c", "sleep 300 & echo $! > " + note],
            [(5, "shot", "")], self.base + "/b", self.base + "/o")
        self.assertEqual(code, 0)
        with open(note, encoding="ascii") as source:
            number = source.read().strip()
        stays = os.path.exists("/proc/" + number)
        if stays:
            os.kill(int(number), signal.SIGKILL)
        self.assertFalse(stays)


if __name__ == "__main__":
    unittest.main()
