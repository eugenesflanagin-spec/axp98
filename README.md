# axp98

Run Windows programs made for **DEC Alpha** and programs and games made for the **NEC PC-98** on an ordinary x86-64 Linux PC, each in its own window, without setting up an emulated computer first.

> **Status: early development (December 2026). There are no packages to install yet.** The PC-98 side has a first working part, [pc98run](pc98run/README.md), which opens PC-98 disk images and programs in a window with an emulator that you have installed. On the Alpha side the processor engine and program loader exist, and a test tool runs simple text programs. Alpha programs with windows do not run yet.

## The goal

Double-click an old program and it opens like any other program.

| | DEC Alpha (Windows NT / 2000) | NEC PC-98 |
|---|---|---|
| **Processor code** | Alpha instructions, which a PC cannot run, so they have to be translated | x86 instructions, which a PC can already run |
| **What is missing** | A translator, and a bridge between the translated program and Windows functions | NEC's own graphics, sound, keyboard and BIOS functions |
| **Idea being studied** | Let [Wine](https://www.winehq.org/) handle windows, menus and files, and translate only the program's own code | Supply the PC-98 parts in software and start a program or disk image straight into a window; try Windows programs for PC-98 in Wine first |

These ideas may change as the research is finished.

## What works today

Tested on 30 December 2026, on one PC with an AMD Ryzen processor:

| Part | State |
|---|---|
| Alpha processor engine (integer and IEEE floating point) | Works in its tests. Whole-number results match those of QEMU, another Alpha emulator, in millions of random cases. Not compared with a real Alpha computer. |
| Loader for 32-bit Alpha Windows programs and DLLs | Works in its tests, including real Windows NT 4 and Windows 2000 C libraries. |
| Alpha text programs, with the test tool `axprun` | `sleep`, `cat`, `wc` and `now` from the Windows NT 4 Resource Kit ran correctly. Many others stop with a message that names the Windows function they need. |
| Alpha programs with windows, sound or graphics | Not yet. This needs the Wine part. |
| PC-98 disk images and programs, with [pc98run](pc98run/README.md) | First version. 14 titles were tried and 13 started, in a window on a test screen. It needs an installed emulator (Neko Project II kai, Neko Project II or DOSBox-X). Sound, game controllers and double click have not been tested. |
| Our own PC-98 player (`pc98/`) | Not usable yet. The window, disk images, saves and settings panel each pass their tests, but they are not connected and the engine that runs PC-98 programs is not in the repository yet. |

To build the engine and run its tests you need a C compiler and GNU make: `make -C alpha test`. The test tool is then `build/alpha/axprun`. The larger comparison tests also need Python 3 and `qemu-alpha`: `bash alpha/tests/run-all.sh quick`.

## Guide

The guide explains in plain words what axp98 is, what works today and how to try it: [read it here](docs/GUIDE.md) or as a [PDF](docs/axp98-Guide.pdf). You do not need to be a programmer.

## What this project will not include

No games, programs, disk images, BIOS files or fonts that belong to someone else. You will need your own copies.

## Taking part

Ideas, corrections and pointers to earlier work are welcome in the [issues](https://github.com/eugenesflanagin-spec/axp98/issues). Knowledge of Windows NT on Alpha, Wine internals or PC-98 hardware is especially useful. Please do not attach copyrighted programs, disk images or BIOS files.

Contact: eflanagin@pm.me

## Licence

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU Lesser General Public License, version 2.1 or later. See [LICENSE](LICENSE). Any code used from other projects keeps its own licence and is listed in [CREDITS.md](CREDITS.md).

This is an independent project. It is not connected with or endorsed by NEC, Microsoft, HP or the Wine project. Product names belong to their owners.
