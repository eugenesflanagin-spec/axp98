#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""The judge of power_cut.py: does it find what is wrong, and only that? It needs no virtual machine.

    python3 test_power_cut.py
"""

import unittest

import power_cut

END = ["the end", "[    4.288988] reboot: Power down"]
GOOD = ["0 1", "1 1", "2 1", "again 3"]


class Machine:
    """Says what a virtual machine would say."""

    def __init__(self, *disks, end=()):
        self.lines = ["booting", ""]
        for number, lines in enumerate(disks):
            self.lines += ["disk /dev/vd" + "abc"[number], *lines]
        self.lines += end or END

    def run(self, _act, _images, _log=None):
        yield from self.lines


def story():
    """Three disks get version 1 and then version 2. Then they go back to version 1."""
    out = power_cut.Story()
    for at, line in enumerate(["wrote %d %d" % (disk, version) if act == "wrote" else "saved %d %d" % (disk, version)
                               for version in (1, 2) for disk in range(3) for act in ("wrote", "saved")]):
        out.add(line, 100 + at)
    out.add("going back", 200)
    for disk in range(3):
        out.add("saved %d 1" % disk, 210)
    out.add("gone back", 220)
    return out


class Judge(unittest.TestCase):
    def look(self, kind, *disks, at=105, end=()):
        images = ["image %d" % number for number in range(len(disks))]
        return power_cut.look_at(Machine(*disks, end=end), kind, images, [(at, image) for image in images], story())

    def test_whole_disks(self):
        self.assertEqual(self.look("ext4", GOOD, GOOD), (0, 0, 0))

    def test_no_title_yet(self):
        """Also as the last disk, after which the kernel says that the virtual machine ends."""
        for kind in "ext4", "vfat":
            self.assertEqual(self.look(kind, ["no title yet"], at=1), (0, 1, 0))
            self.assertEqual(self.look(kind, ["no title yet"], ["no title yet"], at=1), (0, 2, 0))
            kernel = "[    3.100000] vda: a word of the kernel"
            self.assertEqual(self.look(kind, [kernel, "no title yet"], ["no title yet", kernel], at=1), (0, 2, 0))

    def test_everything_that_is_wrong_is_found(self):
        for lines, at in (
                (["no title yet"], 105),                                         # a save had been reported
                (["0 1", "1 1", "2 1"], 105),                                    # it does not work any more
                (["0 1", "1 1", "2 1", "again 0"], 105),
                (["0 1", "1 0", "2 1", "again 3"], 105),                         # a reported save is lost
                (["0 1", "1 1", "again 3"], 105),                                # a disk is gone
                (["BROKEN /d/title/media/x.hdm", *GOOD], 105),
                (["NOT MOUNTED"], 105),
                ([*GOOD, "BROKEN LATER"], 105),
                ([*GOOD, "NOT UNMOUNTED"], 105),
                (["error Other something", *GOOD], 105),
                ([*GOOD, "needs repair"], 105),                                  # ext4 repairs itself
                (["0 1", "1 2", "2 2", "again 3"], 215)):                        # disks of two days
            for disks in ([lines], [GOOD, lines], [lines, GOOD]):
                if at == 215 and len(disks) > 1:
                    continue
                with self.subTest(lines), self.assertRaises(power_cut.Broken):
                    self.look("ext4", *disks, at=at)
        with self.assertRaises(power_cut.Broken):
            power_cut.look_at(Machine(GOOD), "ext4", ["one", "two"], [(105, "one"), (105, "two")], story())


if __name__ == "__main__":
    unittest.main()
