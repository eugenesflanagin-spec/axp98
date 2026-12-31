#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Compares the sector sums of pc98-media with those of pc98run, for a folder of images.

usage: compare_sums.py [--convert] PROGRAM FOLDER

PROGRAM is the built pc98-media. The images are only read. --convert also converts every floppy with pc98-media, lets
pc98run read the result, and compares the sums again; the new files go to a folder that is removed at the end.

It prints one line for every difference and a count at the end. Two kinds of differences are known, see README.md.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, os.pardir, os.pardir, os.pardir, "pc98run", "src"))
from pc98run import images, manifest  # noqa: E402  (the path above comes first)


def ours(program, path):
    """The sums of all disks in a file, or the sentence of the error."""
    done = subprocess.run([program, "info", path], capture_output=True, check=False)
    text = done.stdout.decode("utf-8", "replace")
    if done.returncode == 1:
        return text[len(path) + 2:].strip()
    if done.returncode != 0:
        return "it ended with %d" % done.returncode
    return re.findall(r"\b[0-9a-f]{64}$", text, re.M)


def theirs(path):
    try:
        image = images.open_image(path)
        disks = image.disks if image.is_floppy else [image.hard_disk]
        return [manifest.sector_sum(disk) for disk in disks]
    except images.ImageError as error:
        return "error: %s" % error


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--convert", action="store_true")
    parser.add_argument("program")
    parser.add_argument("folder")
    options = parser.parse_args()
    program = os.path.abspath(options.program)
    same = differ = refused = converted = 0
    with tempfile.TemporaryDirectory(prefix="pc98-media-") as work:
        for name in sorted(os.listdir(options.folder)):
            path = os.path.join(options.folder, name)
            if name.lower().endswith(".dat") or not os.path.isfile(path):
                continue
            mine, other = ours(program, path), theirs(path)
            if isinstance(mine, str) and isinstance(other, str):
                refused += 1
            elif mine == other:
                same += 1
            else:
                differ += 1
                show = [value if isinstance(value, str) else " ".join(sum_[:12] for sum_ in value)
                        for value in (mine, other)]
                print("%s: pc98-media: %s | pc98run: %s" % (name, *show))
            if not options.convert or isinstance(mine, str):
                continue
            for number, wanted in enumerate(mine, 1):
                target = os.path.join(work, "disk")
                done = subprocess.run([program, "convert", path, target, str(number)], capture_output=True, check=False)
                kind = done.stdout.decode().strip()
                again = "it failed: %s" % done.stderr.decode().strip()
                if done.returncode == 0:
                    named = target + "." + kind
                    os.rename(target, named)
                    again = theirs(named)
                    os.unlink(named)
                if again == [wanted]:
                    converted += 1
                else:
                    differ += 1
                    print("%s disk %d as %s: the sum is different: %s" % (name, number, kind, again))
    print("%d files with the same sums, %d refused by both, %d converted disks with the same sum, %d differences"
          % (same, refused, converted, differ))
    return 1 if differ else 0


if __name__ == "__main__":
    sys.exit(main())
