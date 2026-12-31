#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Makes a font file in V98 order from a TrueType font of 16 points, for looking at the panel.

stand_in_font.py FONT.ttf OUT

It is a stand-in until pc98/assets has the real font of axp98, and a way to see that the panel works with any font.
A good source is GNU Unifont JP (unifont_jp.ttf), which is free software (OFL 1.1, or GPL 2 with the font exception).
The result belongs to that font's licence. It is not a part of axp98 and must not be committed. Needs Pillow.
"""

import pathlib
import sys

from PIL import Image, ImageDraw, ImageFont

SIZE = 0x46800
JIS = pathlib.Path(__file__).resolve().parent.parent / "src" / "jis.txt"


def rows(font, letter, width):
    """16 rows of a letter, `width` points wide, the leftmost point in the highest bit."""
    picture = Image.new("1", (width, 16))
    ImageDraw.Draw(picture).text((0, 0), letter, font=font, fill=1)
    data = picture.tobytes()
    step = width // 8
    return [data[row * step:row * step + step] for row in range(16)]


def main():
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    font = ImageFont.truetype(sys.argv[1], 16)
    out = bytearray(SIZE)
    half = {code: chr(code) for code in range(0x21, 0x7F)}
    half[0x5C] = "\N{YEN SIGN}"
    half.update({code: chr(0xFF61 + code - 0xA1) for code in range(0xA1, 0xE0)})
    for code, letter in half.items():
        lines = b"".join(rows(font, letter, 8))
        out[0x800 + code * 16:0x800 + code * 16 + 16] = lines
        out[code * 8:code * 8 + 8] = lines[::2]
    for first, line in enumerate(JIS.read_text(encoding="utf-8").splitlines()[:92]):
        for second, letter in enumerate(line, 1):
            if letter in ".\N{IDEOGRAPHIC SPACE}":
                continue
            lines = rows(font, letter, 16)
            at = 0x1800 + first * 0xC00 + second * 32
            out[at:at + 16] = bytes(line[0] for line in lines)
            out[at + 16:at + 32] = bytes(line[1] for line in lines)
    pathlib.Path(sys.argv[2]).write_bytes(out)
    return 0


sys.exit(main())
