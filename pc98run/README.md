# pc98run

Open a PC-98 disk image, DOS program or folder, and it starts in its own window. pc98run works out what the files are, finds the other disks of the same title, chooses an emulator that you have installed, and writes the settings for it.

> **Status: early version, 0.1.1.** 14 titles were tried with version 0.1.0 and 13 of them started. See [What was tested](#what-was-tested). Version 0.1.1 cures two faults that made saves disappear from view. See [Saves of version 0.1.0](#saves-of-version-010).

pc98run contains no emulator, BIOS, font, game or disk image. The emulation is the work of other projects, which are named in [CREDITS.md](../CREDITS.md).

## What you need

- Linux and Python 3 (tested with 3.14). No extra Python packages.
- At least one of these emulators:
  - **Neko Project II kai** (`xnp21kai`), used first for disk images.
  - **Neko Project II** (`xnp2`), also for disk images.
  - **DOSBox-X** (`dosbox-x`), for programs in a folder and for disks without DOS.
  - **Neetan** (`neetan`) is supported from its documentation and source code only. **This has never been tested.** See [Neetan and hard disk images](#neetan-and-hard-disk-images).
- DOSBox-X also brings a free PC-98 font, which pc98run gives to the other emulators. Without it an installed Japanese font may be used.
- PySide6 is optional. It shows the question window when pc98run was not started from a terminal.

## Using it

```
pc98run/bin/pc98run "Game (Disk 1 of 3).fdi"     # finds disks 2 and 3 itself
pc98run/bin/pc98run disk1.d88 disk2.d88          # your own choice and order
pc98run/bin/pc98run game.hdi                     # a hard disk image
pc98run/bin/pc98run GAMEDIR                      # a folder with a DOS program
pc98run/bin/pc98run GAMEDIR/GAME.EXE
```

To look without starting anything:

| Command | Shows |
|---|---|
| `pc98run --dry-run FILE` | Emulator, command and settings that would be used. Writes nothing. |
| `pc98run --info FILE` | What the file is, and why pc98run thinks so |
| `pc98run --info` | Display route and graphics driver for each emulator |
| `pc98run --list-engines` | Which emulators were found |

### Opening files with a double click

`data/` holds a menu entry (`pc98run.desktop`), an icon and the file types. **Nothing installs them for you.** To install them for your own user, with `pc98run` in your `PATH`:

```
install -Dm644 pc98run/data/pc98run.desktop ~/.local/share/applications/pc98run.desktop
install -Dm644 pc98run/data/pc98run.svg ~/.local/share/icons/hicolor/scalable/apps/pc98run.svg
install -Dm644 pc98run/data/pc98run-mime.xml ~/.local/share/mime/packages/pc98run-mime.xml
update-mime-database ~/.local/share/mime
update-desktop-database ~/.local/share/applications
```

These files were checked for correctness, but opening a title by double click in a file manager has not been tested yet.

## Your saves and your original files

By default the files you open are **never changed**. Each title gets a private copy in `~/.local/share/pc98run/titles/`, and saves go there.

| `--saves` | What happens |
|---|---|
| `copy` | A private copy. The default. |
| `overlay` | Folders only: the original is read, and only changes are stored privately. The default for folders above 512 MB or 5000 files. |
| `original` | The program writes to your own files. |

`--reset-saves` starts again from the originals. The old copy is kept under a dated name, not deleted.

### How a title is recognised

pc98run knows a title by **all its disks**, not by the first one. For each disk it keeps a check sum of the contents, the place of the file and the name of the private copy. This list is the file `manifest.json` in the title's folder. The names of the copies in it never change.

| You open | What happens |
|---|---|
| The same disks, in any order, from any place | The same title with its saves |
| Only some of the disks, or more disks of the same set | The same title. New disks are added. |
| A set that shares some disks with another one but differs in others, such as a translated and an original version | Two titles with two sets of saves |
| A disk of which two versions lie in one folder, such as `game_1.hdm` and `game_1_en.hdm` | Only the version that you opened is used. If you opened a disk that both versions share, the one with the plain name is used. A message names the file that was left out. |
| A disk that belongs to two titles, alone | If only one of the titles has saves, that one is used, with a message. If both have saves, pc98run asks. |
| Some disks of a known title, but all from another place | pc98run asks whether it is the same title |
| A file that has other contents than before | pc98run asks whether it is still the same title |

Blank disks and user disks do not count in this comparison, because many titles can share them. Each title has its own copy of such a disk.

Two versions of one disk in the same folder are known by their names only: the names are the same except for a word such as `en`, `eng`, `jp` or `[T-En]`, or for any note behind `Disk 1`. With other names, put each version in a folder of its own, or name the disks yourself and add `--no-siblings`. If you name two versions together, they are a title of their own.

pc98run remembers the answer. `--choose-saves` asks again. It also offers the saves that you did not choose. If nobody can be asked, because pc98run was not started in a terminal and PySide6 is missing or has no working display, or because of `--no-ask`, the disks get saves of their own for the time being. The message names the earlier folder, and the question comes at the next start that can ask it. If you saved in the meantime, the question says so. The saves that you do not choose are kept, and a message names their folder. If you cancel the question, nothing is started.

### Saves of version 0.1.0

Version 0.1.0 had two faults. A save made with one disk open was not found when the full set was opened. And a title was known by its first disk only, so another first disk gave another title. **The saves were not lost.** They were in another file or folder.

Version 0.1.1 reads the old folders and finds these saves:

- When there are two copies of one disk, the copy that differs from the original holds the save and is used. The other copy stays in the folder with `.old-` and the date in its name. If it holds a save too, `--choose-saves` can bring it back.
- When one set of disks became several titles, the title that has saves is used. The other folders stay as they are.
- When more than one copy or title has saves, pc98run asks which one to use. If nobody can be asked, it starts nothing and names them.
- When version 0.1.0 took two versions of one disk into one title, pc98run asks once for each version whether the saves belong to it. A title without saves goes to the version that is opened first.

Nothing is deleted or mixed together. If you go back to version 0.1.0, it does not find the saves in folders that version 0.1.1 made, but they stay where they are.

### Neetan and hard disk images

Neetan can change the layout of a hard disk image when it opens one, and another emulator may then not start it. This was read in its source code. So pc98run gives a hard disk image to Neetan only when you name it with `--engine neetan` or in the profile. If your private copy was used by another emulator before, pc98run first keeps a copy of it with `.before-neetan-` and the date in its name. A private copy that is new, or that only Neetan has used, is not copied again. With `--saves original` there is no such copy, only a warning.

## Changing disks

The first two disks are inserted at the start. `--drives 1,3` chooses others.

| Emulator | How to change a disk while it runs |
|---|---|
| Neko Project (both) | Menu *FDD*, then the drive, then *Open*. The window opens at this title's disks, which are numbered. |
| DOSBox-X | All disks are in drive A. Hold **F12** and press **O** for the next one, or use menu *Drive*, *A*, *Swap disk*. Drive B stays empty, so titles that ask for a disk in drive B need Neko Project. |

## PC-98 or IBM PC?

A DOS program does not say which computer it was made for. pc98run looks for evidence, such as calls that only a PC-98 has. When that is not clear, it asks once and remembers the answer. `--platform pc98` or `--platform ibmpc` decides it for one run.

## Settings

Options for one run, such as `--engine`, `--speed`, `--sound`, are listed by `pc98run --help`. Add `--remember` to keep them for this title.

Each title has a text file in `~/.config/pc98run/titles/`:

```
[title]
format = 1                # written by pc98run; see "Speed" below

[run]
engine = xnp21kai         # without this line pc98run chooses each time
speed = fast              # slow, normal, fast or a number of MHz
sound = 86                # 26k, 86, 86+26k, none
saves = copy
start = GAME.EXE
drives = 1,3
display = auto            # auto, x11, wayland
drawing = auto            # auto, gpu, software

[programs]
GAME.EXE = pc98           # the remembered answer

[xnp21kai]                # passed to this emulator unchanged
ExMemory = 7

[state]                   # notes of pc98run; no settings
last_engine = xnp21kai
```

Write the values without the notes after them. A `[run]` section in `~/.config/pc98run/settings.ini` sets defaults for all titles.

These names in `[run]` are kept free for later versions and do nothing yet: `cores`, `scale`, `shape`, `keys`, `pad`, `disk`, `dos`, `machine`, `font`.

The emulators' own settings are not used: every title has its own, in the title's private folder. The folders `engine-NAME` in there hold only what one emulator needs. They may be lost when you change the emulator. Your saves are not in them.

### Speed

| `speed` | Neko Project (both) | DOSBox-X | Neetan |
|---|---|---|---|
| `slow` | 9.8 MHz | 5000 cycles | PC9801VX, 10 MHz |
| `normal` | 19.7 MHz | 15000 cycles | PC9801RA, 20 MHz |
| `fast` | 49.2 MHz | 40000 cycles | PC9821AS, 33 MHz |
| a number of MHz, from 1 to 1000 | The nearest step of 2.4576 MHz | 750 cycles for each MHz, an estimate | The model with the nearest clock: 10, 16, 20, 33 or 66 MHz |

pc98run says which speed the emulator really gets. An emulator's own number goes into its own section, such as `cycles` of DOSBox-X:

```
[dosbox-x]
cpu.cycles = fixed 20000
```

In version 0.1.0 a number in `speed` was the emulator's own. pc98run moves such a number from a title's profile into the emulator's section once, so the title keeps its speed. **A number in `settings.ini` is not changed and now means MHz.**

With a hard disk image that has 512-byte sectors, Neetan needs a model of the PC-9821 class. pc98run then takes PC9821AS, or PC9821AP with `fast`. `machine = NAME` in a `[neetan]` section names a model yourself.

## When an emulator fails

pc98run reports every end with an error or a crash, at once or after hours, with the code or the name of the signal. It then ends with exit code 1. What a title had written to its disks by then is kept.

## The window

| | Neko Project (both) | DOSBox-X |
|---|---|---|
| X11 session | Yes | Yes |
| Wayland session | Through Xwayland | Through Xwayland. A build with SDL 2 could use Wayland directly; this is untested |
| Drawing | By the processor. It has no GPU output | OpenGL when a graphics driver works, otherwise by the processor, with a message |
| Window title | Name of the title and the inserted disks | "DOSBox-X:" and the name of the title |
| Icon in the task bar | That of pc98run, once the menu entry is installed | The same |
| Clipboard | No | The emulator has a clipboard function; not tested |
| Game controllers | Set up in the emulator's menu; not tested | Found by the emulator; not tested |
| Japanese input | Only what the PC-98 program brings itself | The emulator has a setting for it; not tested |

## What it cannot do

- CD images are not supported yet.
- Titles that must first be installed on a hard disk are recognised, but pc98run does not install them. It tells you.
- N88-BASIC programs may need the BASIC ROM of a real PC-98. pc98run tells you, and does not look for one.
- Windows programs are refused with a hint to use Wine.

## What was tested

The titles below were tried with version 0.1.0. Each was started from a private copy, on a virtual screen without sound, and judged by screenshots. "Playing" means that the game itself was on the screen. Nobody has played a title from start to end, and sound was not judged.

| Title | Files | Emulator | Result |
|---|---|---|---|
| Tetris | FDI | Neko kai, Neko, DOSBox-X | Stage selection in all three |
| Thexder | FDI | Neko kai | Playing |
| Super Depth 2 Finalty | FDI | Neko kai | Playing |
| Camel-Zoo | NFD | Neko kai | Playing |
| Star Cruiser 2 | 3 × D88 | Neko kai | Introduction |
| Eiyuu Densetsu 2 | 5 × HDM | Neko kai | New game, then asks for disk 2 |
| E.V.O. (English) | 5 × FDI | Neko kai | Playing, after a disk change |
| Madou Monogatari 1 (English) | 2 × FDI | Neko kai | Playing |
| Farland Story (English) | 5 × FDI | Neko kai | Main menu |
| Touhou bundle (English) | HDI | Neko kai | Menu, then title of the first game |
| Rusty (English) | HDI | Neko kai | Main menu |
| CRW Metal Jacket (English) | folder | DOSBox-X | Title picture |
| The Sword of Kumdor (English) | HDM | Neko kai | Asks for the player's name |
| Gage (English) | 4 × D88 | Neko kai, Neko | **Does not start**: stops at the translation's version line |

Tetris and CRW Metal Jacket were also started in a private Wayland session (KWin with Xwayland). OpenGL output was only tried with Mesa's software driver, not with a real graphics card.

Version 0.1.1 was tested in these ways:

- A test disk made for this purpose saved inside Neko kai, Neko and DOSBox-X with one disk open. All three found the save when the full set was opened.
- Folders were made with the real version 0.1.0, both faults included, and opened with version 0.1.1. Every save was found and no copy was lost.
- For three games, an original and a translated set that share disks were opened in both orders. They stayed two titles with two sets of saves. This was done with each set in a folder of its own, and again with both in one folder and names such as `Quest_1.fdi` and `Quest_1_en.fdi`.
- The three emulators were closed by their window, stopped and made to crash. Only the crash was reported as a failure.
- The question window of PySide6 was opened on a virtual screen and answered with the keyboard.

Not tested: saving inside a real game, and Neetan.

## Tests

```
cd pc98run/tests && python3 -m unittest
```

The tests make their own tiny disk images and start no emulator. `test_detect.py` is about recognising files, `test_launcher.py` about starting, and `test_saves.py` about finding saves again.

## Licence

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU Lesser General Public License, version 2.1 or later. See [LICENSE](../LICENSE) and [CREDITS.md](../CREDITS.md).
