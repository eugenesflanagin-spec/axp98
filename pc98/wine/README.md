# Windows programs for the PC-98

<!-- axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later. -->

axp98 is Copyright (C) 2026 by Eugene Flanagin. The patches are licensed like Wine, under the GNU LGPL, version 2.1 or later.

NEC sold Windows for the PC-98 too, and programs for it are ordinary Windows programs for x86 processors. They need no emulated computer. They need [Wine](https://www.winehq.org/), and a few repairs in it. This page describes those repairs, the switch that turns them on, and the settings that such programs need.

**One Wine for both halves.** The repairs are part of the series of patches in [`alpha/wine`](../../alpha/wine/README.md), after the patches for Alpha. You build and install that Wine once, and it runs Windows programs for Alpha and Windows programs for the PC-98. It has a folder of its own. The Wine of your system stays as it is.

There is no package, and `pc98run` does not start Windows programs yet. You build this Wine yourself and start programs with commands.

## What was found out first

Before anything was changed, 212 Windows program files from 61 titles for the PC-98 were examined, and 13 titles were run. The result was not what we had expected:

- **None of them asks for PC-98 hardware.** None asks for the type of the keyboard, for a screen with 640 x 400 points, for the PC-98 in the registry, or for NEC's own functions. A package that works on both kinds of computers asks *you* which one you have.
- What stopped them were gaps in Wine that a Windows program from Japan for an ordinary PC would meet too: old programs for Windows 3.1, the Japanese input of that time, the names of floppy disks, and pictures whose colours change.

So this Wine does **not** pretend to be a PC-98. The answers of a real PC-98 (keyboard type, 640 x 400, hard disk as drive A:) were left out on purpose, because no program needed them and one of them could not be proven. If you know a program that needs them, please [tell us](https://github.com/eugenesflanagin-spec/axp98/issues).

## The switch

    AXP98_PC98=1 wine PROGRAM.EXE

`AXP98_PC98=1` turns all repairs on this page on, for this program and for the programs that it starts. Without it, or with any other value, Wine does the same as without these patches. So Alpha programs and all other programs are not touched.

The switch can also be set inside of Windows: after `set AXP98_PC98=1` in `cmd`, it is on for the programs that are started from there, and after `set AXP98_PC98=` it is off for them. A program that is running already keeps its setting. When several programs share a Windows folder, each of them can have its own.

## The patches

| Patch | What was wrong | What it does |
|---|---|---|
| W1-pc98-switch | | the switch, a small file that the other patches use |
| W2-winnls | A program for Windows 3.1 that talks to the Japanese input method (`SendIMEMessage`, `SendIMEMessageEx`) is ended by Wine: "unimplemented function" | Both functions answer "there is no input method" |
| W3-disk-label | An installer asks DOS for the name of the disk with `*.*`, without a drive letter. Wine takes `*` for the drive, finds nothing, and the installer says that the wrong disk is in the drive | A name without a drive means the current drive |
| W4-drawdib-colours | A program draws pictures with Windows' DrawDib functions and then gives them their colours with `DrawDibChangePalette`. Wine ignores the colours. It also draws to the place that the program named at the beginning, even when that is gone. The pictures stay black. A program for Windows 3.1 is even ended when it calls `DrawDibChangePalette` | The colours are used, and the picture goes where the program says now |
| W5-program-end | A small program for Windows 3.1 starts the real one and ends. While it ends, Wine loads a mouse pointer although it can no longer do that, and a lock stays closed. The real program waits forever | A program that is ending does not load the pointer |
| W6-wow64-selectors | Wine's server interrupts a program now and then. If a program for Windows 3.1 is using a disk at that moment, Wine can give it back a wrong stack, and the program crashes. This happens at random, and more often on a busy PC | Wine notes the right stack before the call |

These are faults of Wine 12.0-rc3 itself. We saw all of them in a build without any of our patches too. The repairs could be on all the time, but then we would have to prove that no Alpha program suffers from them. With a switch, everybody who does not use it is safe.

One more fault needs no patch. The Wine that was installed on our PC, a version 11.0 with many changes by others (wine-tkg), gave Windows 3.1 programs wrong values in two registers after a call of DOS, and several programs crashed. Wine 12.0-rc3, the base of axp98, does it right. We did not test an unchanged Wine 11.

## What such programs need besides the patches

These are settings and habits, not changes in Wine. A later version of `pc98run` should do them by itself.

| Do this | Why |
|---|---|
| Make a Windows folder of its own with Japanese settings: `LC_ALL=ja_JP.UTF-8 WINEPREFIX=/new/folder wine wineboot -i` | Text in Japanese code (code page 932) |
| Tell Wine which fonts stand for the Japanese fonts of Windows, see below | Without that an installer refused to run, others showed black blocks instead of characters or cut text |
| Copy each floppy disk into a folder of its own that can be written, and write the name of the disk into a file `.windows-label` in it | Installers look for the name of the disk, and one writes to the disk |
| Start a program from a CD with the CD as the current folder | One game looks for its files there |

The fonts are entries in the registry, in `HKEY_CURRENT_USER\Software\Wine\Fonts\Replacements`. We used the free [IPA fonts](https://moji.or.jp/ipafont/):

| Name in Windows | Font |
|---|---|
| ＭＳ ゴシック, MS Gothic, 標準ゴシック, Terminal | IPAGothic |
| ＭＳ Ｐゴシック, MS PGothic, MS UI Gothic | IPAPGothic |
| ＭＳ 明朝, MS Mincho, 標準明朝 | IPAMincho |
| ＭＳ Ｐ明朝, MS PMincho | IPAPMincho |

## Tests

The folder [`tests`](tests) has ten small programs of our own. They need MinGW-w64 for i386 and Python 3. Seven of them are 16-bit programs for Windows 3.1, for which `makene.py` writes the program file.

| Program | What it does |
|---|---|
| `regs` | calls DOS and looks at two registers, for the fault that needs no patch |
| `label` | looks for the name of a disk in three ways |
| `ime` | calls the two functions of the input method |
| `many` | asks for the name of a floppy disk 500 times |
| `starter`, `second` | the first shows Windows two pictures, starts the second program and ends; the second must still be able to work |
| `drawdib`, `dib16` | draw a picture and change its colours; `dib16` is for Windows 3.1 |
| `cursor` | asks what Windows answers when a mouse pointer is given back. W5 must not change that |
| `entry` | shows which way into Wine a 32-bit program uses. W6 has one of its own |

They run in the closed box of the [tests of Wine](../../alpha/tests/wine/README.md), with a private screen. That text tells what you need, how to build Wine for it, and what the variable `AXP98_WORK` is. In the folder of this repository, in `bash` or `zsh` (if you use another shell, for example `fish`, start `bash` first):

    pc98/wine/tests/build.sh $AXP98_WORK/run/pc98
    box() { alpha/tests/wine/wbox.sh env WINEPREFIX=/work/run/prefix-pc98 wsession.sh "$@"; }
    box mkprefix.sh
    box /axp98/pc98/wine/tests/check.sh /work/run/pc98

`check.sh` runs every program without the switch and with it. Without the switch the faults must be there, as in Wine without the patches. That is how we know that the switch is really off.

The fault of W6 is random. Without the switch, `many` usually crashes, but not in every start, and the other programs for Windows 3.1 crash now and then too. So `check.sh` starts such a program up to 20 times then, until it has shown what is asked for. If `many` never crashes on your PC, the script says so and does not count it as an error; `entry` shows without luck whether W6 is on.

### What was tested

On 31 December 2026, on one PC, in closed boxes with a private screen:

- **The build:** Wine was built from fresh source with the commands of the two pages about Alpha.
- **Our own programs:** 20 of 20 checks passed, 11 with the switch and 9 without it, in 10 of 10 runs of `check.sh`. In Wine 12.0-rc3 without any patches, and with the Alpha patches alone, the 9 checks without the switch passed too, in 5 of 5 runs each. So the faults are there without our patches.
- **Is the switch really off?** The patches change 8 of 2337 program and library files of the finished Wine. (Two separate builds were compared. The time of the build, which is written into most files, was not counted.) All tests of Alpha programs passed with these patches. Of Wine's own tests for windows, drawing, files and video (86 groups), no line failed in all runs with the patches and in none without them, or the other way round. In a few groups, mostly about windows and messages, single lines change from run to run, with the patches and without them. After the last changes to W1, W4 and W5 all 86 groups were run again without the switch, and those with differences three more times: the same result. With the switch on, only the 14 groups about pointers, icons, window classes, resources, palettes, images and video were run: no line failed.
- **Old programs from our own disks:** the 13 titles were run again, with and without the patches. Four of them had been stopped by the faults. Two of these games now install from their floppy disks, start, and reach the screen on which you play. The third shows its pictures in colour. The fourth is an installer for Windows 3.1 that crashes at random without the switch: its window opened in 24 of 48 starts, and with the switch in 32 of 32. The other nine showed the same screens as before. After the last changes only these four were started again.
- **An installed copy** in a folder of its own passed the same 20 checks, and two Alpha programs ran in it with the switch on and off.

One of the games stood still at its start a few times: its window was there, but not its first dialog. In all these starts that we could look into, the window manager of our test room (Metacity) had crashed. While it ran, the dialog came in 78 of 78 starts.

### What was not tested

- playing: only the first screens were looked at. Saving a game, printing;
- a real sound device, music, sound from a CD;
- a real graphics card, Wayland, a normal desktop. Full screen was tried with one title only, before these patches were made;
- a comparison with Windows on a real PC-98. What Windows does when a program changes colours without having asked for it before (`DDF_ANIMATE`) is not known; here nothing happens then;
- `SendIMEMessageEx` with an old program. Only the first function was asked for;
- Alpha programs with the switch on, except the two above and three small ones of our own (pictures, pointers, error numbers);
- another PC or another Linux.

## Licence, and a request

The licence is that of Wine, LGPL-2.1-or-later, and changed files keep their copyright lines. The patches were written from public documents and from tests with our own programs, see [CREDITS.md](../../CREDITS.md). No machine code of NEC or Microsoft was read to write them. When the old programs were examined before that, the start code of two of their files was looked at with a disassembler, to see why they crash in the Wine 11.0 of our PC. That code may come from Microsoft's compiler library. None of the patches uses anything from it.

**Please do not send these patches to the Wine project,** and do not report faults of this version there, but [to us](https://github.com/eugenesflanagin-spec/axp98/issues). They were written by AI agents. The reason is on the [page about the Alpha patches](../../alpha/wine/README.md#licence-and-a-request).
