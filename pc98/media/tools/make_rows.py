#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Writes src/rows.txt, the table between JIS X 0208 and Unicode, or checks it.

usage: make_rows.py [--check] [--iconv]

The characters come from the codec cp932 of Python. Each line of the file is one row of the character set: its number,
a space, and 94 characters. U+FFFD stands for a place without a character. Rows 9 to 12 are left out, because cp932
does not have them; src/sjis.rs adds rows 9 to 11 by rule. The rows above 92 are left out too: no PC-98 can show them.

--check   compares the file with what Python says now
--iconv   compares it with the converter CP932 of the C library as well, as a second opinion
"""
import argparse
import os
import subprocess
import sys

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "src", "rows.txt")
NONE = "\N{REPLACEMENT CHARACTER}"
LAST_ROW = 92


def code(row, column):
    """The two bytes of Shift-JIS for a row and a column, both from 1."""
    lead = 0x81 + (row - 1) // 2
    if lead > 0x9F:
        lead += 0x40
    if row % 2 == 0:
        return bytes([lead, column + 0x9E])
    return bytes([lead, column + (0x3F if column < 64 else 0x40)])


def python(data):
    try:
        text = data.decode("cp932")
    except UnicodeDecodeError:
        return NONE
    return text if len(text) == 1 else NONE


def iconv(data):
    done = subprocess.run(["iconv", "-f", "CP932", "-t", "UTF-8"], input=data, capture_output=True, check=False)
    text = done.stdout.decode()
    return text if done.returncode == 0 and len(text) == 1 else NONE


def rows(read):
    for row in range(1, LAST_ROW + 1):
        line = "".join(read(code(row, column)) for column in range(1, 95))
        # A character of the private area is the user's own drawing and has no meaning elsewhere.
        line = "".join(NONE if 0xE000 <= ord(letter) < 0xF900 else letter for letter in line)
        if line.strip(NONE):
            yield "%02d %s\n" % (row, line)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--iconv", action="store_true")
    options = parser.parse_args()
    wanted = "".join(rows(python))
    if not options.check and not options.iconv:
        with open(FILE, "w", encoding="utf-8") as out:
            out.write(wanted)
        return 0
    with open(FILE, encoding="utf-8") as handle:
        found = handle.read()
    faults = 0
    for name, other in [("Python", wanted)] + ([("iconv", "".join(rows(iconv)))] if options.iconv else []):
        if other == found:
            print("rows.txt: the same as in %s" % name)
            continue
        faults += 1
        print("rows.txt: different from %s" % name)
        for one, two in zip(found.splitlines(), other.splitlines()):
            for column, (left, right) in enumerate(zip(one[3:], two[3:]), 1):
                if left != right:
                    print("  row %s column %d: %s in the file, %s there" % (one[:2], column, left, right))
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
