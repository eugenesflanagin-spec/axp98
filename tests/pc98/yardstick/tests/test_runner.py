#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""yard.scm in the real neetan-auto, with a boot disk made here.

Needs NEETAN_AUTO=/path/of/neetan-auto and is skipped without it. The disk
holds only the few instructions below, so everybody can run this test.
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import yardstick                                            # noqa: E402

RUNNER = os.environ.get("NEETAN_AUTO", "")

# Ten rows of "A" in blue and red text; after a key, all of them in green.
BOOT = bytes.fromhex(
    "b800a0 8ec0"               # mov ax,0A000h / mov es,ax
    "31ff b84100 b92003 f3ab"   # xor di,di / mov ax,'A' / mov cx,800 / stosw
    "bf0020 b82100 b99001 f3ab"     # attributes: 400 characters blue
    "b84100 b99001 f3ab"            # 400 characters red
    "30e4 cd18"                 # xor ah,ah / int 18h: wait for a key
    "bf0020 b88100 b92003 f3ab"     # 800 characters green
    "f4 ebfd")                  # hlt, for ever

SCRIPT = """(yard 'floppy
  '((boot-device . fdd1) (media . ((floppy 0 "media/free/1.hdm"))))
  '((8 shot) (8.5 shot) (9 key return) (12 shot)))
"""


@unittest.skipUnless(RUNNER, "NEETAN_AUTO does not name neetan-auto")
class RunnerTest(unittest.TestCase):
    def test_a_picture_before_and_after_a_key(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as base:
            disk, work = os.path.join(base, "all", "free.hdm"), base + "/work"
            os.makedirs(os.path.join(base, "plan", "scripts"))
            os.makedirs(os.path.dirname(disk))
            with open(disk, "wb") as out:
                out.write(BOOT.ljust(1261568, b"\0"))
            with open(base + "/plan/scripts/free.scm", "w",
                      encoding="utf-8") as out:
                out.write(SCRIPT)
            with open(base + "/plan/plan.json", "w", encoding="utf-8") as out:
                json.dump({"format": 1, "titles": [{"id": "free", "disks": [
                    {"from": disk, "as": "1.hdm"}]}]}, out)
            plan = yardstick.load_plan(base + "/plan/plan.json")
            yardstick.prepare(plan, work)
            models = {"slow": "pc9801vx", "normal": "pc9801ra",
                      "fast": "pc9821as"}
            for speed in yardstick.SPEEDS:
                with self.subTest(speed):
                    with contextlib.redirect_stdout(io.StringIO()):
                        yardstick.run_neetan(plan, work, (), RUNNER, [speed],
                                             120)
                    shots = os.path.join(work, "shots", "neetan", "free", speed)
                    colours = []
                    self.assertEqual(
                        sorted(f for f in os.listdir(shots) if "png" in f),
                        ["0008.png", "0008_2.png", "0012.png"])
                    for name in ("0008.png", "0008_2.png", "0012.png"):
                        with Image.open(os.path.join(shots, name)) as picture:
                            colours.append({rgb for _, rgb in picture.convert(
                                "RGB").getcolors(1 << 20)})
                    self.assertEqual(colours, [
                        {(0, 0, 0), (0, 0, 255), (255, 0, 0)},
                        {(0, 0, 0), (0, 0, 255), (255, 0, 0)},
                        {(0, 0, 0), (0, 255, 0)}])
                    with open(work + "/results.jsonl", encoding="utf-8") as f:
                        line = json.loads(f.readlines()[-1])
                    self.assertEqual(line["engine"], "neetan-auto")
                    self.assertRegex(line["version"], r"^[0-9.]+$")
                    self.assertEqual(line["settings"], {
                        "speed": speed, "model": models[speed]})
                    self.assertAlmostEqual(line["emulated_seconds"], 12,
                                           delta=0.1)
                    self.assertEqual(line["disks"], [{
                        "file": "free.hdm", "sha256": yardstick.sha256(disk)}])
            self.assertEqual(yardstick.changed_originals(plan, work), [])


if __name__ == "__main__":
    unittest.main()
