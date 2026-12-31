# Credits

axp98 stands on the work of other people. This page lists every project whose code, documentation or files it uses or learned from, what exactly was used, and the licence.

If something is missing or wrong here, please open an [issue](https://github.com/eugenesflanagin-spec/axp98/issues). It will be corrected.

## Code from other projects inside this repository

None so far. Every file in `alpha/` and `pc98run/` was written for this project. When code from another project is added, it will keep its original copyright lines, changes to it will be marked, and it will be listed here with its licence.

## Alpha interpreter, disassembler and loader (`alpha/`)

The code is our own. It was written from these public sources:

- *Alpha Architecture Reference Manual*, 4th edition, and *Alpha Architecture Handbook*, version 4 (Compaq): instruction encodings and behaviour, load locked and store conditional.
- *Microsoft Portable Executable and Common Object File Format Specification*, revision 6.0 (Microsoft, 1999): file headers, relocations, imports, exports and `.pdata`.

Facts about Windows NT that no document gives, such as the place of the software floating point enables, were observed in the original programs. None of those programs is included.

## Alpha floating point (`alpha/src/fp.c`)

The code is our own. It was written from these public sources:

- *Alpha Architecture Reference Manual*, 4th edition (Compaq, 2002), and *Compiler Writer's Guide for the 21264/21364* (Compaq): the behaviour of every instruction, the FPCR and the traps.
- Descriptions of [QEMU](https://www.qemu.org/) commits `05dfa5efc8`, `c5a643809b`, `188001b290` and `4b2f134dbd` by Matt Turner: results measured on a real AlphaServer ES47, used to confirm how the manual is to be read on underflow, NaN choice and integer overflow. No QEMU code was used.

The test program can use [GNU MPFR](https://www.mpfr.org/) (LGPL-3.0-or-later) as a second opinion when it is installed. It is not included and not needed.

## Programs used to test the Alpha engine

These are separate programs. None of them is included here, and no code was taken from them.

- **[QEMU](https://www.qemu.org/)** (`qemu-alpha`), by Fabrice Bellard and the QEMU contributors, GPL-2.0: the results of our engine are compared with it.
- **[nt31toolchain](https://github.com/nt31toolchain)**, a version of [LLVM, Clang and LLD](https://llvm.org/) that can build Windows programs for Alpha: used to compile the C test programs. LLVM is under the Apache-2.0 licence with LLVM exceptions; nt31toolchain's own parts are under the MIT licence.

## Projects pc98run learned from

| Project | Made by | Licence | What was used |
|---|---|---|---|
| [Neko Project II kai (NP2kai)](https://github.com/AZO234/NP2kai) | AZO and the contributors; based on [Neko Project II](http://www.yui.ne.jp/np2) by Yui, with parts by NONAKA Kimihiro and from [Neko Project 21/W](https://sites.google.com/site/np21win/home) | MIT (parts of the program have other licences) | Its source files were read to learn the layout of D88, NFD, VFDD, DCP and Anex86 disk images, the DCP disk types, and the names of its settings. `images.py`, `workdir.py` and `engines.py` use these facts in newly written Python code. |
| [DOSBox-X](https://github.com/joncampbell123/dosbox-x) | Jonathan Campbell and the DOSBox-X team; based on DOSBox by the DOSBox team | GPL-2.0-or-later | Its documentation, reference configuration and source were read to learn its PC-98 settings and commands. No code was copied. |
| [Neetan](https://github.com/neetandev/neetan) | The Neetan developers | BSD-3-Clause | Its documentation and source code were read for facts: options, model names and clocks, the hard disk sizes and sector sizes it accepts. No code was copied. |

The licence notice of Neko Project II kai, whose source was the main reference for the disk image formats:

> MIT License. Copyright (c) 2017 AZO
>
> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## Programs pc98run starts

pc98run is a launcher. The emulation is entirely the work of these projects. They are separate programs that you install yourself; none of them is included here.

- **Neko Project II kai** (`xnp21kai`), see above.
- **[Neko Project II](http://nonakap.org/np2)** for X11 (`xnp2`), by Yui, with the X11 version by NONAKA Kimihiro. BSD licence.
- **DOSBox-X** (`dosbox-x`), see above.
- **Neetan** (`neetan`), see above. The adapter has not been tested with it.

## Files used from your computer when pc98run runs

- **FREECG98.BMP**, the free PC-98 font that is installed with DOSBox-X. pc98run gives it to the emulator. For Neko Project II it makes a private copy with one missing value in the file header filled in. The font is not included here.
- If that font is missing, a Japanese font that is already installed, such as the IPA fonts, IBM Plex Sans JP or Noto Sans CJK.

## Libraries

- [Python](https://www.python.org/) and its standard library (PSF licence).
- [PySide6](https://doc.qt.io/qtforpython-6/) (Qt for Python, LGPL-3.0), only if it is installed, for the question window.

## File formats

The disk image formats were created by the authors of the programs they come from: D88 (the D88 emulators), FDI and HDI (Anex86), NFD and NHD (T98-Next), and VFDD (Virtual98). DCP, FIM and DIP come from disk copying programs of the time; the names of their authors are not known here, and corrections are welcome.

## The guide (`docs/`)

The text, the drawings and the two scripts are our own. Two free programs turn the text into the PDF. They are not included:

- **[pandoc](https://pandoc.org/)** by John MacFarlane and its contributors, GPL-2.0-or-later.
- **[WeasyPrint](https://weasyprint.org/)** by its developers, BSD-3-Clause.

The PDF contains the shapes of the letters that it uses. They are from the **[DejaVu fonts](https://dejavu-fonts.github.io/)**, which are based on Bitstream Vera: fonts (c) Bitstream, Inc.; glyphs imported from Arev fonts (c) Tavmjong Bah; the changes made by DejaVu are in the public domain. The [licence text](https://dejavu-fonts.github.io/License.html) allows everyone to use, copy and pass on the fonts.
