#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Makes a font file in V98 order from a TrueType font of 16 points, for looking at the panel.

stand_in_font.py FONT.ttf OUT

It is a stand-in until pc98/assets has the real font of axp98, and a way to see that the panel works with any font.
A good source is GNU Unifont JP (unifont_jp.ttf), which is free software (OFL 1.1, or GPL 2 with the font exception).
The result belongs to that font's licence. It is not a part of axp98 and must not be committed. Needs Pillow
(https://python-pillow.org/, MIT-CMU licence).

The letters are drawn 16 times as large and read point by point. At the size of 16 points the program that draws them
moves lines to where it thinks they look better, and a letter such as "W" loses some of its rows. A letter that is not
made of whole points cannot be read in this way; the tool says how many there are and ends with 1.
"""

import pathlib
import sys

from PIL import Image, ImageDraw, ImageFont

SIZE = 0x46800
TIMES = 16
JIS = pathlib.Path(__file__).resolve().parent.parent / "src" / "jis.txt"


def rows(font, letter, width):
    """16 rows of a letter, `width` points wide, the leftmost point in the highest bit. The second value is false when
    the letter is not made of whole points. `font` has the size 16 * TIMES."""
    def read(x, y):
        """One look at each point, x and y away from its middle."""
        moved = picture.crop((x, y, x + picture.width, y + picture.height))
        return moved.resize((width, 16), Image.Resampling.NEAREST).point(lambda value: 255 * (value > 127))

    picture = Image.new("L", (width * TIMES, 16 * TIMES))
    ImageDraw.Draw(picture).text((0, 0), letter, font=font, fill=255)
    middle = read(0, 0)
    # The edges can be off by a little, so each point is looked at inside its four corners.
    away = TIMES * 5 // 16
    whole = all(read(x, y).tobytes() == middle.tobytes() for x in (-away, away) for y in (-away, away))
    data = middle.convert("1").tobytes()
    step = width // 8
    return [data[row * step:row * step + step] for row in range(16)], whole


def main():
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    font = ImageFont.truetype(sys.argv[1], 16 * TIMES)
    out = bytearray(SIZE)
    broken = []
    half = {code: chr(code) for code in range(0x21, 0x7F)}
    half[0x5C] = "\N{YEN SIGN}"
    half.update({code: chr(0xFF61 + code - 0xA1) for code in range(0xA1, 0xE0)})
    for code, letter in half.items():
        lines, whole = rows(font, letter, 8)
        lines = b"".join(lines)
        broken += [] if whole else [letter]
        out[0x800 + code * 16:0x800 + code * 16 + 16] = lines
        out[code * 8:code * 8 + 8] = lines[::2]
    for first, line in enumerate(JIS.read_text(encoding="utf-8").splitlines()[:92]):
        for second, letter in enumerate(line, 1):
            if letter in ".\N{IDEOGRAPHIC SPACE}":
                continue
            lines, whole = rows(font, letter, 16)
            broken += [] if whole else [letter]
            at = 0x1800 + first * 0xC00 + second * 32
            out[at:at + 16] = bytes(line[0] for line in lines)
            out[at + 16:at + 32] = bytes(line[1] for line in lines)
    pathlib.Path(sys.argv[2]).write_bytes(out)
    if broken:
        print(f"{len(broken)} letters are not made of whole points, so they can look wrong: {''.join(broken[:40])}",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
