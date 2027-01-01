# Credits

axp98 stands on the work of other people. This page lists every project whose code, documentation or files it uses or learned from, what exactly was used, and the licence.

If something is missing or wrong here, please open an [issue](https://github.com/eugenesflanagin-spec/axp98/issues). It will be corrected.

## Code from other projects inside this repository

- **[Wine](https://www.winehq.org/)**, by the Wine authors, LGPL-2.1-or-later. The patches in `alpha/wine/patches/` change Wine 12.0-rc3 and contain parts of its files. Some new files in them, and the CPU module in `alpha/wow64axp/`, are based on Wine's code. Details and names are in the section [Alpha programs under Wine](#alpha-programs-under-wine-alphawine-alphawow64axp).

- **[Neetan](https://github.com/neetandev/neetan)** (BSD-3-Clause) and **[sdl3-sys](https://codeberg.org/maia/sdl3-sys-rs)** (Zlib), in the window of the PC-98 player: see the section about `pc98/` below.

Every other file in `alpha/` and `pc98run/` was written for this project. Code from another project keeps its original copyright lines, changes to it are marked, and it is listed here with its licence.

## Alpha interpreter, disassembler and loader (`alpha/`)

The code is our own. It was written from these public sources:

- *Alpha Architecture Reference Manual*, 4th edition, and *Alpha Architecture Handbook*, version 4 (Compaq): instruction encodings and behaviour, load locked and store conditional.
- *Microsoft Portable Executable and Common Object File Format Specification*, revision 6.0 (Microsoft, 1999): file headers, relocations, imports, exports and `.pdata`.

A few facts about Windows NT were first found in the original programs, by running them and by reading their machine code. Where a public document has the same fact, the source files name the document. None of those programs is included. The same is true for the faults that the patches N01 to N20 of Wine repair: they were found by running old tools of Windows NT for Alpha and for i386 side by side. No machine code was read for them. For the part that belongs to Wine, the page [How the Alpha rules were found](docs/how-the-alpha-rules-were-found.md) tells the whole story.

## Alpha floating point (`alpha/src/fp.c`)

The code is our own. It was written from these public sources:

- *Alpha Architecture Reference Manual*, 4th edition (Compaq, 2002), and *Compiler Writer's Guide for the 21264/21364* (Compaq): the behaviour of every instruction, the FPCR and the traps.
- Descriptions of [QEMU](https://www.qemu.org/) commits `05dfa5efc8`, `c5a643809b`, `188001b290` and `4b2f134dbd` by Matt Turner: results measured on a real AlphaServer ES47, used to confirm how the manual is to be read on underflow, NaN choice and integer overflow. No QEMU code was used.

The test program can use [GNU MPFR](https://www.mpfr.org/) (LGPL-3.0-or-later) as a second opinion when it is installed. It is not included and not needed.

## Entries in the menu (`menu/`)

The four drawings are our own. So is the code, except for one function named below. It was written from these public sources:

- [Desktop Entry Specification](https://specifications.freedesktop.org/desktop-entry-spec/latest/), [Desktop Menu Specification](https://specifications.freedesktop.org/menu-spec/latest/) and [Icon Theme Specification](https://specifications.freedesktop.org/icon-theme-spec/latest/) of freedesktop.org: entries, categories and the places of icons.
- *[MS-SHLLINK]: Shell Link (.LNK) Binary File Format* (Microsoft): shortcut files. The item list inside them is not described there.
- **[Wine](https://www.winehq.org/)** (LGPL-2.1-or-later), Copyright the Wine project authors. The function `short` in `menu/axp98menu/lnk.py` follows Wine's `hash_short_file_name` in `dlls/ntdll/unix/file.c` (Copyright 1993 Erik Bos, 2003 Eric Pouech, 1996, 2004 Alexandre Julliard), written again in Python. Facts that we took from Wine: the layout of the item list (`dlls/shell32/pidl.h`, Copyright 1998 Juergen Schmied, 2004 Juan Lang) and the text by which Wine marks its own programs. We also read how Wine makes shortcuts and menu entries itself (`dlls/shell32/shelllink.c`, `dlls/shell32/dde.c`, `programs/winemenubuilder`).
- *Microsoft Portable Executable and Common Object File Format Specification* (Microsoft): resources in programs. The formats of 16-bit programs and of icons are described in many public texts of Microsoft.
- *Portable Network Graphics (PNG) Specification* (W3C): the icon files that we write.
- The page "AddItem" of the *Internet Client SDK* (Microsoft): how a setup program asks the Program Manager for a shortcut. Our test program `alpha/launcher/tests/guest/setup.c` does that.

Before the design was made, the source code of these projects was read, to learn how desktops find entries and icons, and how they tell which entry a window belongs to. We used facts and no code:

- **[KDE](https://invent.kde.org/)**, by the KDE community: KService, KDED, KIO and KConfig (LGPL), the launcher and the task manager of Plasma (GPL and LGPL), and KWin (GPL).
- **[GNOME](https://gitlab.gnome.org/GNOME)**, by the GNOME project: GLib and gnome-menus (LGPL), and GNOME Shell (GPL).
- **[Xfce](https://gitlab.xfce.org/xfce)**, by the Xfce team: Garcon and libxfce4util (LGPL), the panel and Thunar (GPL).
- **[Cinnamon](https://github.com/linuxmint/cinnamon)**, cinnamon-menus and Nemo, by the Linux Mint team (GPL and LGPL).
- **[LXQt](https://github.com/lxqt)**, by the LXQt team: libqtxdg, libfm-qt and the panel (LGPL).
- **[Caja](https://github.com/mate-desktop/caja)**, by the MATE team (GPL and LGPL), and **[Desktop Icons NG](https://gitlab.com/rastersoft/desktop-icons-ng)** by Sergio Costas (GPL-3.0).
- **[SDL](https://libsdl.org/)** and sdl2-compat, by Sam Lantinga and others (zlib licence): how a program tells the desktop its name.
- Lutris, Bottles and the Heroic Games Launcher (GPL), and the documentation of Flatpak: how they name entries.

`desktop-file-validate` of [desktop-file-utils](https://www.freedesktop.org/wiki/Software/desktop-file-utils/) checks the entries in our tests when it is installed. It is not included.

## Alpha programs under Wine (`alpha/wine/`, `alpha/wow64axp/`)

**[Wine](https://www.winehq.org/)** does nearly all of the work here: windows, menus, files, the registry and thousands of other functions of Windows. It is Copyright (C) 1993-2026 the Wine project authors, who are named in Wine's file `AUTHORS`, and licensed under LGPL-2.1-or-later. Our changes to it are Copyright (C) 2026 by Eugene Flanagin and have the same licence. Wine itself is not included: the patches are applied to the source code of Wine 12.0-rc3. The Wine project has not checked these changes and is not responsible for them.

New files that are based on code of Wine:

| New file in Wine | Based on | Copyright of the earlier code |
|---|---|---|
| `dlls/ntdll/signal_alpha.c` | the version for ARM processors | 2002 Marcus Meissner, SuSE Linux AG; 2010-2013, 2015 André Hentschel |
| `dlls/ntdll/compiler_alpha.c` (`setjmp` and `longjmp`) | `signal_x86_64.c` and `libs/winecrt0/setjmp.c` | 1999, 2005, 2010 Alexandre Julliard |
| the same file (`_OtsCSpecificHandler`, in part) | `__C_specific_handler` in `unwind.c` | 1999, 2005, 2019, 2024 Alexandre Julliard; 2021 Martin Storsjö |
| `dlls/rpcrt4/compiler_alpha.c` (reading of the format strings) | `ndr_stubless.c` | 2001 Ove Kåven, TransGaming Technologies; 2003-5 Robert Shearman (for CodeWeavers) |
| `dlls/msvcrt/except_alpha.c` | `except.c` and the versions for other processors | 2000 Jon Griffiths; 2005 Juan Lang; 2002, 2011 Alexandre Julliard; 2013 André Hentschel |
| `dlls/dbghelp/cpu_alpha.c` | the version for ARM processors | 2009 Eric Pouech; 2010, 2011 André Hentschel |

Other parts of Wine that we followed:

- **`server/context_alpha.c` of Wine 1.0**, Copyright (C) 2004 Vincent Béron: which Alpha register belongs to which part of a CONTEXT, the block of data that holds all registers of a thread. Our copies of a CONTEXT use the same groups in the same order (in `alpha/wow64axp/wow64axp.c`, and in `dlls/ntdll/unix/signal_x86_64.c` and `dlls/ntdll/unix/thread.c` of Wine). Early versions of Wine ran on Alpha computers, and that work helped us many years later.
- **`include/winnt.h` of Wine 1.0**, Copyright 1996 Alexandre Julliard: the layout of the Alpha CONTEXT.
- **`wow64cpu.dll` of Wine**, Copyright 2021 Alexandre Julliard: the interface between Wine and a CPU module. `alpha/wow64axp/wow64axp.c` follows it.

**[nt31toolchain](https://github.com/nt31toolchain)** 0.1.0, Copyright (c) 2026 NT 3.1 Toolchain maintainers, MIT licence: its text `internals.md` and its library for C++ exceptions explain how Alpha programs handle C++ exceptions. We used these facts and wrote our own code. Its compiler and linker also build Wine's libraries and our test programs for Alpha. They come from [LLVM, Clang and LLD](https://llvm.org/) (Apache-2.0 with LLVM exceptions). The part of the compiler for Alpha is the one of LLVM 2.9 (University of Illinois/NCSA licence), which [dfyz/llvm-project](https://github.com/dfyz/llvm-project) had kept alive. Without this compiler there would be no Alpha version of Wine's libraries.

Public documents:

- *Windows NT for Alpha Systems Calling Standard*, version 1.11 (Microsoft and Digital, published in the MSDN Library): stack frames, unwinding, exception handlers, passing of arguments.
- *Alpha Architecture Reference Manual*, 4th edition (Compaq, 2002): instructions, traps and the chapters about Windows NT.
- *Microsoft Portable Executable and Common Object File Format Specification*, revision 6.0 (Microsoft, 1999): program files, relocations and unwind tables.
- *Tru64 UNIX Calling Standard for Alpha Systems* (Compaq, later Hewlett-Packard, August 2000): numbers of the traps that a program raises itself.
- The Alpha assembler manual 3.04 in the MSDN Library (Microsoft): behaviour of divisions.
- Two header files, `winfile.h` and `mpr.h`, in the source code of the [File Manager](https://github.com/microsoft/winfile) that Microsoft published under the MIT licence: how many arguments some old network functions have. No text was copied.
- Header files that Microsoft published with Visual C++ 4.0 for Alpha (`SETJMP.H`, `STDARG.H`, `RPCNDR.H`, `KSALPHA.H`): only numbers, declarations and the order of fields. No text was copied and the headers are not included.

Projects that we compared our results with. We used facts from them and no code:

- **[test-windows-dec-alpha-builds](https://github.com/ytrezq/test-windows-dec-alpha-builds)** by ytrezq, MIT licence: arguments of the compiler's helper functions for memory and strings.
- **[gcc-alpha-pe](https://github.com/jfabienke/gcc-alpha-pe)** by jfabienke, GPL-3.0-or-later: arguments of the compiler's helper functions for divisions.
- **[geoip-api-mscom](https://github.com/maxmind/geoip-api-mscom)** by MaxMind, no licence is named there: its file `GeoIpComEx_p.c`, made by Microsoft's MIDL compiler, shows how Alpha programs call the RPC library.
- **[virtuoso-opensource](https://github.com/openlink/virtuoso-opensource)** by OpenLink Software, GPL-2.0: its file `SmtpEvent_p.c`, made by the same compiler, shows one number of an older data format. We used it only to understand a fault. Our code does not contain it.
- **[Chromium](https://github.com/chromium/chromium)** by the Chromium authors, BSD-3-Clause: one of its interface files was read while a fault in calls between programs was repaired. Our code does not contain it.

Some rules are in no public document. How we found them, and what we cannot prove, is on the page [How the Alpha rules were found](docs/how-the-alpha-rules-were-found.md).

## The command axp98 (`alpha/launcher/`)

The code is our own. The helper `axpcon` follows [Wine](https://www.winehq.org/) (LGPL-2.1-or-later) in two places:

- **`include/ddk/mountmgr.h`**, Copyright 2007 Alexandre Julliard: the request that tells Wine about a new drive letter. The helper declares the same block of data and the same number for the request.
- **`wineconsole`**, Copyright 2001, 2002 Eric Pouech: how to give a program a new console window. We learned the way from it and wrote our own code.

The launcher needs [Python](https://www.python.org/) and its standard library (PSF licence), and the changed Wine described above. How it finds the program for a file that is not for Alpha was written from the [freedesktop.org](https://specifications.freedesktop.org/) specifications for MIME applications, shared MIME info and desktop entries. The helper is compiled with [MinGW-w64](https://www.mingw-w64.org/), without its C library.

For its messages it starts [kdialog](https://apps.kde.org/kdialog/), [zenity](https://gitlab.gnome.org/GNOME/zenity) or `notify-send` of libnotify, whichever is installed. None of them is included.

## Programs used to test the Alpha part

These are separate programs. None of them is included here, and no code was taken from them.

- **[QEMU](https://www.qemu.org/)** (`qemu-alpha`), by Fabrice Bellard and the QEMU contributors, GPL-2.0: the results of our engine are compared with it.
- **[nt31toolchain](https://github.com/nt31toolchain)**: used to compile the C test programs, and Wine's libraries for Alpha. See [above](#alpha-programs-under-wine-alphawine-alphawow64axp) for its parts and licences.
- For the tests under Wine: [bubblewrap](https://github.com/containers/bubblewrap) (a closed box for the tests), Xvfb, xprop and xwininfo from [X.Org](https://www.x.org/), [xdotool](https://github.com/jordansissel/xdotool), [xclip](https://github.com/astrand/xclip), [ImageMagick](https://imagemagick.org/), the window manager [Metacity](https://gitlab.gnome.org/GNOME/metacity), [GCC](https://gcc.gnu.org/) and [MinGW-w64](https://www.mingw-w64.org/). [FFmpeg](https://ffmpeg.org/) is used for one test if it is installed.
- For the test sessions and the milestone checks also: [Wayfire](https://wayfire.org/), [KWin](https://invent.kde.org/plasma/kwin), [grim](https://gitlab.freedesktop.org/emersion/grim), [PipeWire](https://pipewire.org/), [D-Bus](https://www.freedesktop.org/wiki/Software/dbus/) with the Python modules dbus-python and PyGObject, [Pillow](https://python-pillow.org/), Fontconfig, 7-Zip, and Tesseract and Poppler for the privacy scan.
- `alpha/tools/axpdlls` uses [cabextract](https://www.cabextract.org.uk/), and bsdtar from [libarchive](https://www.libarchive.org/), to take libraries from the user's own Windows disc.

## Windows programs for the PC-98 under Wine (`pc98/wine/`, patches W1 to W6)

The patches W1 to W6 in `alpha/wine/patches/` change these files of **[Wine](https://www.winehq.org/)** (LGPL-2.1-or-later). The changes and the new file `include/wine/pc98.h` are Copyright (C) 2026 by Eugene Flanagin and have the same licence.

| File of Wine | Copyright of the earlier code |
|---|---|
| `dlls/winnls.dll16/winnls.c` | 2001 Andreas Mohr |
| `dlls/krnl386.exe16/int21.c` | 1993, 1994 Erik Bos; 1996 Alexandre Julliard; 1997 Andreas Mohr; 1998 Uwe Bonnes; 1998, 1999 Ove Kaaven; 2003 Thomas Mertes |
| `dlls/msvfw32/drawdib.c` | 2000 Bradley Baetz |
| `dlls/msvideo.dll16/msvideo16.c` | 1998 Marcus Meissner; 2000 Bradley Baetz |
| `dlls/wow64cpu/cpu.c` | 2021 Alexandre Julliard |
| `dlls/win32u/cursoricon.c` | 1995 Alexandre Julliard; 1996 Martin Von Loewis; 1997 Alex Korobka; 1998 Turchanov Sergey; 2007 Henri Verbeet; 2009 Vincent Povirk for CodeWeavers; 2016 Dmitry Timoshkov |
| `dlls/win32u/sysparams.c` | 1994 Alexandre Julliard; 2019 Zhiyi Zhang for CodeWeavers; 2021 Jacek Caban for CodeWeavers |
| `dlls/win32u/ntuser_private.h` | 1993 Alexandre Julliard; 2022 Jacek Caban |

Three lists of Wine without copyright lines are changed too: `include/Makefile.in`, `dlls/winnls.dll16/winnls.dll16.spec` and `dlls/msvideo.dll16/msvideo.dll16.spec`.

Public documents of Microsoft, used for facts. No text was copied:

- the pages about [DrawDibChangePalette](https://learn.microsoft.com/en-us/windows/win32/api/vfw/nf-vfw-drawdibchangepalette), DrawDibBegin, DrawDibDraw, DrawDibRealize and DrawDibSetPalette, and ["Animating a Palette"](https://learn.microsoft.com/en-us/windows/win32/multimedia/animating-a-palette): how a picture gets other colours;
- the page about [SendIMEMessageEx](https://learn.microsoft.com/en-us/windows/win32/api/ime/nf-ime-sendimemessageexa): the answer when there is no input method;
- *Executable-File Header Format*: the program files of Windows 3, for `pc98/wine/tests/makene.py`.

The test programs in `pc98/wine/tests/` are our own and are built with [MinGW-w64](https://www.mingw-w64.org/) and GNU as. The free [IPA fonts](https://moji.or.jp/ipafont/) of the Information-technology Promotion Agency, Japan (IPA Font License 1.0) stand in for the Japanese fonts of Windows when they are installed. They are not included.

## PC-98 player, still without an engine (`pc98/`, `tests/pc98/`)

Code from other projects that is in this repository:

- **[Neetan](https://github.com/neetandev/neetan)**, by Nils Hasenbanck and the Neetan developer team, BSD-3-Clause ([licence text](pc98/present/LICENSE)), commit `fe9cca4736f3090c93dc55ef7bda036915142ae6`: `pc98/present/crates/sdl3` is its crate `sdl3` with our changes, `pc98/present/crates/present` was made after its crate `sdl3_backend`, and the shader for sharp pixels follows its `filter.slang`. Its lists of ROM checksums are data in `tests/pc98/ci/known.json`. Facts from it are used in the contract, the disk images and the key tables.
- **[sdl3-sys](https://codeberg.org/maia/sdl3-sys-rs)** 0.7.4, by Maia S Ravn, with comments from the SDL documentation by Sam Lantinga and others, Zlib licence ([licence text](pc98/vendor/sdl3-sys/LICENSE.md)): the whole crate, unchanged, in `pc98/vendor/sdl3-sys`.

Used as a library of the system, not included:

- **[SDL 3](https://libsdl.org/)**, by Sam Lantinga and others, zlib licence: windows, drawing, sound, keyboard and controllers. Its small letters (font8x8 by Daniel Hepper, public domain) appear when no other font is there. The names of keys and controller buttons follow it.
- Xlib and libwayland-client: used to notice that the desktop has gone away.

Facts, tables and methods, no code:

- **[Neko Project II kai](https://github.com/AZO234/NP2kai)**, by AZO and the contributors: layouts of D88, NFD, Virtual98 FDD, DCP and Anex86 images, learned through pc98run. The unnamed authors of the D88, Anex86, T98-Next and Virtual98 formats made these forms.
- **[PC98_Open_BIOS](https://github.com/Elrinth/PC98_Open_BIOS)**, by Elrinth, 0BSD: the order of the font file and of the half-width characters, and the fixed addresses of the ROM pieces.
- **[ymfm](https://github.com/aaronsgiles/ymfm)**, by Aaron Giles, BSD-3-Clause: addresses and speed of the drum sounds, read in the version that Neetan contains.
- **[Python](https://www.python.org/)**, Python Software Foundation, PSF licence: the character table of code page 932, which Python makes from the [mapping tables](https://www.unicode.org/Public/MAPPINGS/) of the Unicode Consortium (Unicode License).
- **[BLAKE3](https://github.com/BLAKE3-team/BLAKE3-specs)**, by Jack O'Connor, Jean-Philippe Aumasson, Samuel Neves and Zooko Wilcox-O'Hearn: `tests/pc98/ci/blake3_plain.py` was written from the published specification.
- "Pixel Art AA" by t3ssel8r: the idea behind the sharp scaling, reached through Neetan's shader.
- NEC's *PC-9800 series Technical Data Books* and *UNDOCUMENTED 9801/9821* volume 2: scan codes, ports, the text screen, the work area and disk calls.
- The [Wayland protocol](https://gitlab.freedesktop.org/wayland/wayland) (MIT licence), the USB HID Usage Tables, FIPS 180-4 (SHA-256), RFC 8259 (JSON), PEP 383, and the [Web Content Accessibility Guidelines 2.2](https://www.w3.org/TR/WCAG22/) of the W3C (contrast of text).
- The BPS patch format by Near (byuu), and the IPS format, whose author is not known.
- Random numbers in tests: George Marsaglia, [*Xorshift RNGs*](https://www.jstatsoft.org/article/view/v008i14) (2003), and Sebastiano Vigna (xorshift64*). Calculation of dates: Howard Hinnant.
- The log format of [dm-log-writes](https://docs.kernel.org/admin-guide/device-mapper/log-writes.html) in the Linux kernel, as written by QEMU: read by the test that imitates power failures.

Programs that only tests or optional tools start: QEMU, BusyBox, strace, cpio, zstd, e2fsprogs, btrfs-progs, xfsprogs, dosfstools, exfatprogs, mtools, 7-Zip, [Flips](https://github.com/Alcaro/Flips), [NASM](https://www.nasm.us), Neetan and Neko Project II kai, and the Python packages Pillow, fontTools, numpy and jsonschema. [GNU Unifont JP](https://unifoundry.com/unifont/), by Paul Hardy, Roman Czyborra and others, can serve as a stand-in font for looking at the panel.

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
- [PySide6](https://doc.qt.io/qtforpython-6/) (Qt for Python, LGPL-3.0), only if it is installed, for the question window. Without it, [kdialog](https://apps.kde.org/kdialog/) or [zenity](https://gitlab.gnome.org/GNOME/zenity), whichever is installed.

## File formats

The disk image formats were created by the authors of the programs they come from: D88 (the D88 emulators), FDI and HDI (Anex86), NFD and NHD (T98-Next), and VFDD (Virtual98). DCP, FIM and DIP come from disk copying programs of the time; the names of their authors are not known here, and corrections are welcome.

## The guide (`docs/`)

The text, the drawings and the two scripts are our own. Two free programs turn the text into the PDF. They are not included:

- **[pandoc](https://pandoc.org/)** by John MacFarlane and its contributors, GPL-2.0-or-later.
- **[WeasyPrint](https://weasyprint.org/)** by its developers, BSD-3-Clause.

The PDF contains the shapes of the letters that it uses. They are from the **[DejaVu fonts](https://dejavu-fonts.github.io/)**, which are based on Bitstream Vera: fonts (c) Bitstream, Inc.; glyphs imported from Arev fonts (c) Tavmjong Bah; the changes made by DejaVu are in the public domain. The [licence text](https://dejavu-fonts.github.io/License.html) allows everyone to use, copy and pass on the fonts.
