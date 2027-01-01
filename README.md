# axp98

Run Windows programs made for **DEC Alpha** and programs and games made for the **NEC PC-98** on an ordinary x86-64 Linux PC, each in its own window, without setting up an emulated computer first.

> **Status: early development (January 2027). There are no packages to install yet.** The PC-98 side has a first working part, [pc98run](pc98run/README.md), which opens PC-98 disk images and programs in a window with an emulator that you have installed. On the Alpha side, [a changed version of Wine](alpha/wine/README.md) runs the first programs with windows, such as Notepad and Solitaire of Windows NT 4 for Alpha. The command `axp98 PROGRAM.EXE` starts them. **You have to build this Wine yourself, together with a special compiler for Alpha.** It was tested almost only in a closed test box on one PC, and the command has not been tried on a real desktop yet.

## The goal

Double-click an old program and it opens like any other program.

| | DEC Alpha (Windows NT / 2000) | NEC PC-98 |
|---|---|---|
| **Processor code** | Alpha instructions, which a PC cannot run, so they have to be translated | x86 instructions, which a PC can already run |
| **What is missing** | A translator, and a bridge between the translated program and Windows functions | NEC's own graphics, sound, keyboard and BIOS functions |
| **How it works, or is meant to work** | [Wine](https://www.winehq.org/) handles windows, menus and files. Its own libraries are built for Alpha too, and our engine carries out the Alpha instructions | Supply the PC-98 parts in software and start a program or disk image straight into a window; try Windows programs for PC-98 in Wine first |

The PC-98 column, and everything that is not in the next table, may still change.

## What works today

Tested from 30 December 2026 to 1 January 2027, on one PC with an AMD Ryzen processor:

| Part | State |
|---|---|
| Alpha processor engine (integer and IEEE floating point) | Works in its tests. Whole-number results match those of QEMU, another Alpha emulator, in millions of random cases. Not compared with a real Alpha computer. |
| Loader for 32-bit Alpha Windows programs and DLLs | Works in its tests, including real Windows NT 4 and Windows 2000 C libraries. |
| Alpha text programs, with the test tool `axprun` | `sleep`, `cat`, `wc` and `now` from the Windows NT 4 Resource Kit ran correctly. Many others stop with a message that names the Windows function they need. |
| The command [`axp98`](alpha/docs/settings.md), which starts an Alpha program | First version. On private test screens with X11, Wayland and Xwayland it made its Windows folder, passed on exit codes, explained errors, kept settings, and opened Minesweeper, Notepad and Calculator of Windows NT 4. Not tried on a real desktop. |
| Alpha programs with windows, under [Wine with our patches](alpha/wine/README.md) | First version, to be built by yourself. Minesweeper, Solitaire, Calculator, Notepad, Pinball, Paint and WordPad of Windows NT 4 started on a private test screen and looked right. Typing, menus, saving and the clipboard passed their tests with some of them. Nine text programs of Windows NT 4 and its Resource Kit gave the right results. |
| The same on a real desktop | Seen once: Minesweeper ran in its own window on one KDE desktop with Wayland, drawn by the processor. That was an earlier build, started without the command `axp98`. |
| Sound of Alpha programs | The sound recorder of Windows NT 4 played a tone that arrived at a silent test device. More was not tried. |
| Printing, 3D graphics, a real graphics card and a real sound device for Alpha programs | Not tested. The build contains them. |
| PC-98 disk images and programs, with [pc98run](pc98run/README.md) | First version. 14 titles were tried and 13 started, in a window on a test screen. It needs an installed emulator (Neko Project II kai, Neko Project II or DOSBox-X). Its version of today, 0.2.0, was tried with free test disks only. Sound, game controllers and double click have not been tested. |
| Your programs in the menu of the desktop, with [axp98-menu](menu/README.md) | `axp98` makes an entry for each installed Alpha program, and `pc98run` for each PC-98 title that you have opened once. Tested in closed test boxes, not on a real desktop. |
| Windows programs for the PC-98, under [the same Wine](pc98/wine/README.md) | First version. The programs that we examined need no PC-98 hardware, only repairs in Wine for old Japanese programs. `AXP98_PC98=1` turns six patches on. Of 13 titles, four were stopped by faults in Wine. With the patches, two games install and start on a private test screen, one shows its pictures, and one installer opens. The other nine run as far as before. Playing, sound and a real desktop were not tested. `pc98run` does not start such programs yet. |
| Our own PC-98 player (`pc98/`) | Not usable yet. The window, disk images, saves and settings panel each pass their tests, but they are not connected and the engine that runs PC-98 programs is not in the repository yet. |

To build the engine and run its tests you need a C compiler and GNU make: `make -C alpha test`. The test tool is then `build/alpha/axprun`. The larger comparison tests also need Python 3 and `qemu-alpha`: `bash alpha/tests/run-all.sh quick`. **To run Alpha programs with windows,** follow the six steps in [alpha/wine/README.md](alpha/wine/README.md), from the source code to `axp98 PROGRAM.EXE`.

## Guide

The guide explains in plain words what axp98 is, what works today and how to try it: [read it here](docs/GUIDE.md) or as a [PDF](docs/axp98-Guide.pdf). You do not need to be a programmer.

## How we know what Alpha programs expect

Some rules that old Alpha programs follow are in no public document. They were first found by reading the machine code of Windows and of old programs. The code for them was then written again by others, who got a description of the facts and not the machine code. All this was done by AI agents, and there are things that we cannot prove. The page [How the Alpha rules were found](docs/how-the-alpha-rules-were-found.md) tells the whole story.

## What this project will not include

No games, programs, disk images, BIOS files or fonts that belong to someone else. You will need your own copies.

## Taking part

Ideas, corrections and pointers to earlier work are welcome in the [issues](https://github.com/eugenesflanagin-spec/axp98/issues). Knowledge of Windows NT on Alpha, Wine internals or PC-98 hardware is especially useful. Please do not attach copyrighted programs, disk images or BIOS files.

Contact: eflanagin@pm.me

## Licence

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU Lesser General Public License, version 2.1 or later. See [LICENSE](LICENSE). The patches for Wine contain parts of Wine and have the same licence as Wine. Any code used from other projects keeps its own licence and is listed in [CREDITS.md](CREDITS.md).

This is an independent project. It is not connected with or endorsed by NEC, Microsoft, HP or the Wine project. Product names belong to their owners.
