#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Tests stand_in_font.py with a font that is made here: every letter must come out as it went in.

python3 -B panel/tools/test_stand_in_font.py

Needs Pillow and fontTools (https://github.com/fonttools/fonttools, MIT licence). Without them the test is skipped.
"""

import pathlib
import subprocess
import sys
import tempfile
import unittest

try:
    import PIL  # noqa: F401
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
except ImportError as error:
    FontBuilder = None
    MISSING = str(error)

TOOL = pathlib.Path(__file__).with_name("stand_in_font.py")
# Invented letters with what goes wrong first at a small size: steep strokes, single points, pairs of rows, full boxes.
SHAPES = {
    "W": [0, 0, 0, 0, 0x42, 0x42, 0x42, 0x42, 0x5A, 0x5A, 0x66, 0x66, 0x42, 0x42, 0, 0],
    "M": [0, 0, 0, 0, 0x42, 0x42, 0x66, 0x66, 0x5A, 0x5A, 0x42, 0x42, 0x42, 0x42, 0, 0],
    "x": [0, 0, 0, 0, 0, 0, 0x42, 0x42, 0x24, 0x18, 0x18, 0x24, 0x42, 0x42, 0, 0],
    "#": [0xAA, 0x55] * 8,
    "@": [0xFF] * 16,
    "\N{HALFWIDTH KATAKANA LETTER A}": [1 << (row % 8) for row in range(16)],
    "\N{HIRAGANA LETTER A}": [0x8001 | 1 << row for row in range(16)],
    "\N{CJK UNIFIED IDEOGRAPH-4E9C}": [0xAAAA, 0x5555] * 8,
}


def make_font(path, shapes, slant=0):
    """A font of 16 points with 64 units for a point. Each point is a square of its own."""
    names = {letter: f"u{ord(letter):04X}" for letter in shapes}
    glyphs, widths = {".notdef": TTGlyphPen(None).glyph()}, {".notdef": (512, 0)}
    for letter, rows in shapes.items():
        wide = 16 if ord(letter) > 0xFF and not 0xFF61 <= ord(letter) <= 0xFF9F else 8
        pen = TTGlyphPen(None)
        for row, points in enumerate(rows):
            for column in range(wide):
                if points >> (wide - 1 - column) & 1:
                    x, y = column * 64, (13 - row) * 64
                    pen.moveTo((x, y))
                    for corner in [(x + slant, y + 64), (x + 64 + slant, y + 64), (x + 64, y)]:
                        pen.lineTo(corner)
                    pen.closePath()
        glyphs[names[letter]] = pen.glyph()
        first = min(wide - points.bit_length() for points in rows if points)
        widths[names[letter]] = (wide * 64, first * 64)
    font = FontBuilder(1024, isTTF=True)
    font.setupGlyphOrder(list(glyphs))
    font.setupCharacterMap({ord(letter): name for letter, name in names.items()})
    font.setupGlyf(glyphs)
    font.setupHorizontalMetrics(widths)
    font.setupHorizontalHeader(ascent=896, descent=-128)
    font.setupNameTable({"familyName": "axp98 test", "styleName": "Regular"})
    font.setupOS2(sTypoAscender=896, sTypoDescender=-128, usWinAscent=896, usWinDescent=128)
    font.setupPost()
    font.save(path)


@unittest.skipIf(FontBuilder is None, "Pillow or fontTools is not there")
class StandInFont(unittest.TestCase):
    def run_tool(self, folder, **how):
        source, out = pathlib.Path(folder) / "font.ttf", pathlib.Path(folder) / "font.v98"
        make_font(source, SHAPES, **how)
        done = subprocess.run([sys.executable, "-B", TOOL, source, out], capture_output=True, text=True, check=False)
        return done, out.read_bytes()

    def test_every_point_is_where_it_was(self):
        with tempfile.TemporaryDirectory() as folder:
            done, data = self.run_tool(folder)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(len(data), 0x46800)
        half = {letter: ord(letter) for letter in "WMx#@"} | {"\N{HALFWIDTH KATAKANA LETTER A}": 0xB1}
        for letter, code in half.items():
            at = 0x800 + code * 16
            self.assertEqual(list(data[at:at + 16]), SHAPES[letter], letter)
            self.assertEqual(list(data[code * 8:code * 8 + 8]), SHAPES[letter][::2], letter)
        # Rows 4 and 16 of JIS X 0208, characters 2 and 1.
        for letter, row, column in [("\N{HIRAGANA LETTER A}", 4, 2), ("\N{CJK UNIFIED IDEOGRAPH-4E9C}", 16, 1)]:
            at = 0x1800 + (row - 1) * 0xC00 + column * 32
            left, right = data[at:at + 16], data[at + 16:at + 32]
            self.assertEqual([a << 8 | b for a, b in zip(left, right)], SHAPES[letter], letter)

    def test_a_font_of_another_kind_is_named(self):
        with tempfile.TemporaryDirectory() as folder:
            done, _ = self.run_tool(folder, slant=20)
        self.assertEqual(done.returncode, 1)
        self.assertIn("not made of whole points", done.stderr)


if __name__ == "__main__":
    if FontBuilder is None:
        print(f"skipped: {MISSING}")
    unittest.main()
