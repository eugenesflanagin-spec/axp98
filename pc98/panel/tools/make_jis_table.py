#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Writes src/jis.txt: which character stands at which JIS code.

make_jis_table.py            writes the file
make_jis_table.py --check    says whether the file is what this script would write

The file has 94 lines with 94 characters each: line 1 is the JIS first byte 21h, the first character of a line the
second byte 21h. A point stands for "nothing here". The table is JIS X 0208 with NEC's row 13 and the rows 89 to 92
that Windows calls "NEC selected IBM extensions". Python's own codec cp932 knows all of them.
"""

import pathlib
import sys

TARGET = pathlib.Path(__file__).resolve().parent.parent / "src" / "jis.txt"


def shift_jis(row, column):
    """The two bytes of Shift-JIS for a row and a column, both from 0."""
    lead = row // 2 + (0x81 if row < 62 else 0xC1)
    if row % 2:
        return bytes([lead, column + 0x9F])
    return bytes([lead, column + (0x40 if column < 63 else 0x41)])


def character(row, column):
    try:
        text = shift_jis(row, column).decode("cp932")
    except UnicodeDecodeError:
        return "."
    # A private character means that the codec only passes the code through.
    return "." if len(text) != 1 or 0xE000 <= ord(text) <= 0xF8FF else text


def main():
    table = "".join("".join(character(row, column) for column in range(94)) + "\n" for row in range(94))
    if "--check" in sys.argv[1:]:
        same = TARGET.read_text(encoding="utf-8") == table
        print("src/jis.txt is", "right" if same else "NOT what this script writes")
        return 0 if same else 1
    TARGET.write_text(table, encoding="utf-8")
    print("%d characters" % sum(not c.isspace() and c != "." for c in table))
    return 0


sys.exit(main())
