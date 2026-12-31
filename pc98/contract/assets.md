# Files for the engine (interface I5)

<!-- axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later. -->

A real PC-98 has a font, a BIOS and drum sounds in chips. axp98 has none of NEC's or Yamaha's data. It brings its own
files, and this page says how they are laid out. They are given to the engine when it starts, so a test can change one
of them without building the program again.

| File | Size in bytes | Made in |
|---|---|---|
| Font | 288,768 | `pc98/assets` |
| Drums | 8,192 | `pc98/assets` |
| ROM pieces | different | `pc98/firmware` |

The job file (`roms` in I2) can name other files, for tests and for a user who has a font of his own. In Rust,
`RomSet::load` reads and checks them all, and `Font` in `src/text.rs` finds a character in the font.

`h` after a number means hexadecimal. A *point* is one dot of a character.

## Font

The file has the order that the emulator V98 introduced and that most PC-98 emulators read, so other fonts can be
tried. Every byte holds eight points of one row. The highest bit is the leftmost point.

| From | Bytes | What |
|---|---|---|
| 00000h | 2,048 | 256 half-width characters of 8 x 8 points, 8 bytes each, for the picture with 200 rows |
| 00800h | 4,096 | 256 half-width characters of 8 x 16 points, 16 bytes each |
| 01800h | 282,624 | 92 rows of full-width characters of 16 x 16 points: JIS first bytes 21h to 7Ch |

A row of full-width characters takes 3,072 bytes: 96 places of 32 bytes, for the second bytes 20h to 7Fh. The first
place (20h) and the last (7Fh) are empty. The 32 bytes of a character are first the 16 rows of its left half and then
the 16 rows of its right half. So the character with the JIS code *first*, *second* begins at

    01800h + (first - 21h) * 3072 + (second - 20h) * 32

The JIS rows 9 to 11 (first bytes 29h to 2Bh) hold half-width characters. They use only the left half.

A half-width character has the number that its byte has in Shift-JIS: ASCII, half-width katakana, and NEC's line and
block characters in the places below 20h and from 80h.

## Drums

The sound chip YM2608 plays six drums from a small ROM inside the chip. The addresses are fixed in the chip.

| Drum | From | To (last byte) |
|---|---|---|
| Bass drum | 0000h | 01BFh |
| Snare drum | 01C0h | 043Fh |
| Top cymbal | 0440h | 1B7Fh |
| Hi-hat | 1B80h | 1CFFh |
| Tom | 1D00h | 1F7Fh |
| Rim shot | 1F80h | 1FFFh |

The sounds are in ADPCM-A: 4 bits for each sample, the upper half of a byte first. With the usual clock of the chip,
7.9872 MHz, the first four drums play 18,489 samples in a second (clock / 432), the tom and the rim shot 9,244
(clock / 864).

## ROM pieces

A piece is program code that the machine finds at a fixed address, as if it were in a chip. It consists of two files in
the same folder: a raw file with nothing but the bytes, and a JSON file that describes it. `piece.schema.json` has the
form in full; `examples/piece.json` is an example.

| Key | Meaning |
|---|---|
| `format` | 1 |
| `name`, `version` | for messages and reports |
| `licence` | as an SPDX expression, for example `0BSD` |
| `file`, `sha256` | the raw file and its checksum. The engine does not start with another file |
| `address` | where the first byte lies, for example `"0xF9900"` |
| `vectors` | which interrupts lead into the piece: number, segment and offset |
| `base` | `true` for a complete BIOS |

The engine works in this order, at the start **and after every reset**:

1. Its own BIOS, or the base image if there is one, goes to E8000h.
2. The pieces are laid over it, in the order of the list.
3. After the BIOS has set its interrupt vectors, the vectors of the base image and then those of the pieces are set.

Rules, checked by `RomSet::check`:

- A piece lies between C0000h and FFFFFh.
- Two pieces never share an address or an interrupt. A piece may cover a part of the base image and take over one of
  its interrupts; that is what pieces are for.
- A vector leads into its own piece.
- There is at most one base image, with 98,304 bytes at E8000h.

These pieces are planned:

| Piece | Address | Largest size |
|---|---|---|
| LIO, the graphics functions A0h to AFh | F9900h | 16,128 bytes |
| Sound BIOS, interrupt D2h | CC000h | 16,384 bytes |
| BASIC | E8000h | |
| Complete BIOS (`base`) | E8000h | 98,304 bytes |

Numbers in a piece file are texts with a fixed number of digits in capital letters, because JSON has no hexadecimal
numbers and an address is easier to compare when it always looks the same.
