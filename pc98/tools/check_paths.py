#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""File names that are not UTF-8 go from Python to Rust and back without a change.

usage: check_paths.py --program PATH/TO/pc98-check

Linux file names are bytes. The launcher writes them into a job with json.dumps(os.fsdecode(name)), pc98play reads
them. This script makes jobs with every possible byte and some random names, lets the program read them and print them
again, and compares.
"""
import argparse
import json
import os
import random
import subprocess
import sys
import tempfile


def names(count):
    yield bytes(set(range(1, 256)) - {ord("/")})
    yield "日本語 \N{GRINNING FACE} ü".encode()
    yield "ユーザーディスク".encode("cp932")
    yield b"\xed\xb2\x83"                     # UTF-8 form of a lone surrogate, which is not UTF-8
    yield b'"quote" \\ back\n\ttab'
    chance = random.Random(1)
    for _ in range(count):
        yield bytes(chance.choice(b"\x01 a\\\"\x7f\x80\x81\x9f\xc3\xa9\xe3\x81\x82\xed\xa0\xf0\x9f\x98\x80\xff")
                    for _ in range(chance.randint(1, 12)))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--program", required=True, help="the program pc98-check")
    options = parser.parse_args()
    faults = count = 0
    with tempfile.TemporaryDirectory() as folder:
        for number, name in enumerate(names(300)):
            path = b"/disks/" + name
            job = {"format": 1, "title": {"id": "test", "name": "Test"}, "title_folder": "/titles/test",
                   "machine": {"model": "pc9801ra", "boot": "fdd1"},
                   "floppies": [{"number": 1, "file": os.fsdecode(path), "label": "Test", "drive": "fdd1"}]}
            for style, ascii_only in (("ascii", True), ("unicode", False)):
                text = json.dumps(job, ensure_ascii=ascii_only)
                try:
                    data = text.encode()
                except UnicodeEncodeError:
                    continue                  # such a name can only be written in the first way
                count += 1
                file = os.path.join(folder, "%d-%s.json" % (number, style))
                with open(file, "wb") as out:
                    out.write(data)
                done = subprocess.run([options.program, "--print", "job", file], capture_output=True, timeout=60,
                                      check=False)
                back = os.fsencode(json.loads(done.stdout)["floppies"][0]["file"]) if not done.returncode else None
                if back != path:
                    faults += 1
                    print("%r became %r %s" % (path, back, done.stderr.decode(errors="replace")))
    print("%d jobs with unusual file names, %d faults" % (count, faults))
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
