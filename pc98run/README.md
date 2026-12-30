# pc98run

Open a PC-98 disk image, DOS program or folder, and it starts in its own window. pc98run works out what the files are, finds the other disks of the same title, chooses an emulator that you have installed, and writes the settings for it.

> **Status: first version, 0.1.0.** 14 titles were tried and 13 of them started. See [What was tested](#what-was-tested).

pc98run contains no emulator, BIOS, font, game or disk image. The emulation is the work of other projects, which are named in [CREDITS.md](../CREDITS.md).

## What you need

- Linux and Python 3 (tested with 3.14). No extra Python packages.
- At least one of these emulators:
  - **Neko Project II kai** (`xnp21kai`), used first for disk images.
  - **Neko Project II** (`xnp2`), also for disk images.
  - **DOSBox-X** (`dosbox-x`), for programs in a folder and for disks without DOS.
  - **Neetan** (`neetan`) is supported from its documentation only. **This has never been tested.**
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
[run]
engine = xnp21kai
speed = fast              # slow, normal, fast or the emulator's own number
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
```

Write the values without the notes after them. A `[run]` section in `~/.config/pc98run/settings.ini` sets defaults for all titles.

The emulators' own settings are not used: every title has its own, in the title's private folder.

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

Each title was started from a private copy, on a virtual screen without sound, and judged by screenshots. "Playing" means that the game itself was on the screen. Nobody has played a title from start to end, and sound was not judged.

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
| The Sword of Kumdor (English) | HDM | Neko kai, started by hand | Asks for the player's name |
| Gage (English) | 4 × D88 | Neko kai, Neko | **Does not start**: stops at the translation's version line |

Tetris and CRW Metal Jacket were also started in a private Wayland session (KWin with Xwayland). OpenGL output was only tried with Mesa's software driver, not with a real graphics card.

## Tests

```
cd pc98run/tests && python3 -m unittest
```

The tests make their own tiny disk images and start no emulator.

## Licence

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU Lesser General Public License, version 2.1 or later. See [LICENSE](../LICENSE) and [CREDITS.md](../CREDITS.md).
