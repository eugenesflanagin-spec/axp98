# pc98run

Open a PC-98 disk image, DOS program or folder, and it starts in its own window. pc98run works out what the files are, finds the other disks of the same title, chooses an emulator that you have installed, and writes the settings for it.

> **Status: early version, 0.2.0.** 14 titles were tried with version 0.1.0 and 13 of them started. Version 0.2.0 was tried with free test disks and test programs only. See [What was tested](#what-was-tested).
>
> New in 0.2.0: a title that you have started gets [its own entry in the menu](#your-titles-in-the-menu) of your desktop, a folder is recognised [by its files](#how-a-title-in-a-folder-is-recognised), and questions and error messages also get a window without PySide6. Settings and saves of older versions are kept.

pc98run contains no emulator, BIOS, font, game or disk image. The emulation is the work of other projects, which are named in [CREDITS.md](../CREDITS.md).

## What you need

- Linux and Python 3 (tested with 3.14). No extra Python packages.
- At least one of these emulators:
  - **Neko Project II kai** (`xnp21kai`), used first for disk images.
  - **Neko Project II** (`xnp2`), also for disk images.
  - **DOSBox-X** (`dosbox-x`), for programs in a folder and for disks without DOS.
  - **Neetan** (`neetan`) is supported from its documentation and source code only. **This has never been tested.** See [Neetan and hard disk images](#neetan-and-hard-disk-images).
- DOSBox-X also brings a free PC-98 font, which pc98run gives to the other emulators. Without it an installed Japanese font may be used.
- For questions and error messages when pc98run was not started from a terminal: **PySide6**, **kdialog** or **zenity**. One of them is enough, and most desktops bring kdialog or zenity. Without any of them, messages go to the notifications of the desktop, and questions can only be answered in a terminal. If the desktop takes no notification within five seconds, the message is printed.

## Using it

```
pc98run/bin/pc98run "Game (Disk 1 of 3).fdi"     # finds disks 2 and 3 itself
pc98run/bin/pc98run disk1.d88 disk2.d88          # your own choice and order
pc98run/bin/pc98run game.hdi                     # a hard disk image
pc98run/bin/pc98run GAMEDIR                      # a folder with a DOS program
pc98run/bin/pc98run GAMEDIR/GAME.EXE
```

**Which disks belong together** is decided by their names. The files lie in one folder and have the same ending. pc98run takes these for one set:

| Names | Example |
|---|---|
| The word "disk" with a number or a letter, and the same text before it | `Game (Disk 1 of 3).fdi`, `Game (Disk 2 of 3).fdi` |
| The same text, then a number or a letter | `game_1.hdm`, `game_2.hdm` or `gamea.d88`, `gameb.d88` |
| A long common beginning, then at most three other characters | `quest98sy.hdm`, `quest98d1.hdm`, `quest98us.hdm` |
| Only a number or a letter, counted from the first on without a gap, at most 20 disks | `1.hdm`, `2.hdm`, `3.hdm` |

When the word "disk" is not in the names, two disks that both start by themselves with DOS are two titles. With other names, name all the disks yourself. If you open a folder and pc98run does not use all disk images in it, it names the others.

To look without starting anything:

| Command | Shows |
|---|---|
| `pc98run --dry-run FILE` | Emulator, command and settings that would be used. Writes nothing. |
| `pc98run --info FILE` | What the file is, and why pc98run thinks so |
| `pc98run --info` | Display route and graphics driver for each emulator |
| `pc98run --list-engines` | Which emulators were found |

### Two starting points

| You open | What starts |
|---|---|
| Disk images that start by themselves | The disk in drive 1, else the hard disk. A program on such a disk cannot be started directly: the disk decides what runs. With `--start` pc98run tells you so. |
| A folder, or a DOS program in it | The program, from a private copy of the whole folder. This needs DOSBox-X, which has a DOS of its own. See [names of programs](#names-of-dos-programs). |
| A disk without DOS that holds a program | The program, in DOSBox-X. Without DOSBox-X, or with a kind of image that it cannot open, pc98run says what you can do. |

### Names of DOS programs

DOS knows only short names: up to 8 Latin letters or digits, and perhaps a dot and up to 3 more, such as `GAME.EXE`. Some other signs work too, but no blank and no `=`. When you start a program in a folder, its file and the folders between the one that you opened and the program need such a name. DOSBox-X does not find the others, so pc98run says so and starts nothing. Give the file another name. The opened folder itself, disk images and titles may have any name.

DOSBox-X can also know long names, with `dos.lfn = true` and `dos.ver = 7.1`. If the [profile](#settings) of the title already has these lines under `[dosbox-x]`, pc98run does not check the names. A title has a profile only after it was started once, so this helps when another program in the same folder has a short name.

### Your titles in the menu

Open a title once. When it has run for ten seconds, or has ended earlier without an error, it is in the menu of your desktop under *Games*, with its own icon and its own place in the task bar. From then on you start it there.

- **You do not need the original files for that.** The entry starts the private copy, with your saves. Only with `--saves original` or `--saves overlay`, or when the copy is incomplete, the original files must be there. If they are not, pc98run names the missing file. It starts a title with `--saves original` without a user disk that is missing, and says so.
- **No entry** for installation disks, for disks that do not start, for programs called SETUP or INSTALL, and for a title that fails to start. A disk that only shows an error message of its own does get one after ten seconds, because pc98run cannot see that. `pc98run --add FILE` makes an entry without starting the title.
- **The name** comes from the disk files. It comes from their folder when the files are only called `DISK1` or have a very short name, and the folder belongs to this title alone. A folder such as `Downloads` or `PC98 Games` never gives the name. When a folder holds several versions of a title, each in a folder of its own, the entries are called `Star Saga (Original)` and `Star Saga (Patched)`. A program in a folder has the name of its folder, or of its own file when the folder has a general name such as `Games`. The window has the same name as the entry. `axp98-menu rename NAME NEW` changes both.
- **A folder with several programs** has one entry. It starts the program that you opened first. To change that: `pc98run --entry ID --start OTHER.EXE --remember`. `axp98-menu` shows the ID.
- **Right-click the entry** for **Remove from Menu** or **Uninstall**. *Uninstall* asks first. Then the entry goes, and the private copy with your saves moves to `~/.local/share/pc98run/titles/.removed-DATE/`. Your original files are not touched. To get the saves back, move the folder in there back to `titles/`, and the `.ini` file to `~/.config/pc98run/titles/`.
- **`axp98-menu`** lists all entries. It also hides and renames them, and `axp98-menu off` switches them off: see [../menu/README.md](../menu/README.md). In the source folder it is `menu/bin/axp98-menu`.

The entry names the place of pc98run. So leave the source folder where it is. If you have moved it, open any title once with pc98run at its new place. That puts all entries right.

An entry cannot name every folder. If pc98run lies in a folder whose name holds one of the signs `=`, `%`, `"`, `$`, `` ` `` or `\`, a line break, a tab or a letter that is not in UTF-8, there are no entries. A message says so once, and again at each `--add`. Everything else works. Give the folder another name, and open a title once. Names of titles and of their folders may hold any sign.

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

**Disks that you use with `--saves original` may be moved.** Their contents change with each save, so pc98run notes a new check sum when the title has ended. Open them once at their new place, all disks of the title together: it is the same title, and its entry in the menu works again. If one of its disks is not there any more, open the others once with `--saves original`. If pc98run could not make this note, for example because of a power failure, disks that you move are a new title with a new entry. Their saves are not lost, because they are in the disks themselves.

**A second copy of such disks is not changed**, for example a backup in another folder. The disks that you open together count as one set: when one of them is not the disk that the title saves into, none of them is changed. They get a private copy, as a title of their own or with the saves of this title. In the second case a message names the disk that is not changed. Two things let the program write into the second copy: `--saves original` when you open it, and `saves = original` in the settings for all titles.

**When the disks are not at their place**, for example because their drive is not connected, pc98run cannot tell disks that you have moved from an exact copy of them. So it takes a complete set that holds exactly what the title left in its own disks for the moved ones, and the title saves into it from then on. A backup from before the last save is not changed then either. To keep a newer one as it is, connect the drive first, or open the backup with `--saves copy`. If it has happened, and the disks at the old place are the right ones, open them once with `--saves original`.

**After an update from version 0.1.0 or 0.1.1**: these versions wrote into every copy that you opened. Now a title with `--saves original` saves into the disks that you opened last with the old version, and other copies are not changed any more. These versions did not note what the title left in its disks. So if you have moved the disks since then, they are not changed at first. Open them once with `--saves original --remember`, and the title saves into them again.

**Two titles that share a disk**, for example a data disk, and that both use `--saves original`: after you have moved all their files, only the title that you open first is found again. Open the other one with `--saves original --remember`. It gets a new entry and goes on with the saves in its disks. Without this option it also finds its saves, but goes on in a private copy.

**Links in a folder:** the private copy holds the file that a link leads to. Links to folders, links that lead nowhere, pipes and devices are left out, and a message names them when the copy is made. If a program needs the files behind a link to a folder, put a real folder in its place and use `--reset-saves`. When a link leads to a file that cannot be read or reached, nothing is copied or started. pc98run does not copy a folder that holds its own private copies, such as your whole home folder. Put the program and its files into a folder of their own.

**All emulators use the same private copy**, so your saves go with the title when you change from one to another. A private copy, an overlay and the original are separate from each other. If a title has saves in another of these places than the one you use, pc98run tells you at every start where they are. A folder that was started with an overlay stays with it, until you choose `--saves copy --remember`.

### How a title on disks is recognised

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

pc98run remembers the answer. `--choose-saves` asks again. It also offers the saves that you did not choose. If nobody can be asked, because pc98run was not started in a terminal and nothing can show a window, or because of `--no-ask`, the disks get saves of their own for the time being. The message names the earlier folder, and the question comes at the next start that can ask it. If you saved in the meantime, the question says so. The saves that you do not choose are kept, and a message names their folder. If you cancel the question, nothing is started.

### How a title in a folder is recognised

pc98run knows such a title by **the files in the folder and by its place**. The name of the folder does not matter. Beside the private copy there is a list with the size, the time and a check sum of each file of the original, `folder.json`.

| You open | What happens |
|---|---|
| The same folder at the same place | The same title with its saves |
| The folder after you renamed or moved it, or a second copy of it | The same title with the same saves. For a second copy, `--choose-saves` can make a title of its own. |
| A folder in which some files differ, such as a translation, while the first folder is still there | Two titles with two sets of saves, even when the names and the programs are the same |
| The same, but the first folder is not there any more | pc98run asks whether it is the same title |
| The same place, but most of the files that were there have gone, and the program that was started is gone or changed, too | pc98run asks |
| The same place, and some files were changed, for example by a patch | The same title. The private copy is still the old one: pc98run says how many files differ and names one. `--reset-saves` takes the new files. |

If nobody can be asked, the folder gets saves of its own for the time being, as with disks. Folders above 512 MB or 5000 files are compared by the sizes and times of the files only, because reading them would take too long.

Versions 0.1.0 and 0.1.1 kept no such list. They knew a folder by its name and by the names and sizes of the programs in it. **So an original and its translation could share one private copy**, and then the second one was not started with its own files. pc98run makes the list at the next start. If the private copy does not fit the folder, it says so once. `--choose-saves` then gives the folder a title of its own. A folder that was renamed gets its earlier saves back.

### Saves of version 0.1.0

Version 0.1.0 had two faults. A save made with one disk open was not found when the full set was opened. And a title was known by its first disk only, so another first disk gave another title. **The saves were not lost.** They were in another file or folder.

Version 0.1.1 reads the old folders and finds these saves:

- When there are two copies of one disk, the copy that differs from the original holds the save and is used. The other copy stays in the folder with `.old-` and the date in its name. If it holds a save too, `--choose-saves` can bring it back.
- When one set of disks became several titles, the title that has saves is used. The other folders stay as they are.
- When more than one copy or title has saves, pc98run asks which one to use. If nobody can be asked, it starts nothing and names them.
- When version 0.1.0 took two versions of one disk into one title, pc98run asks once for each version whether the saves belong to it. A title without saves goes to the version that is opened first.

Nothing is deleted or mixed together. If you go back to version 0.1.0, it does not find the saves in folders that a later version made, but they stay where they are. Versions 0.1.1 and 0.2.0 use each other's folders, in both directions.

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
saves = copy              # where a folder title keeps its changes
```

Write the values without the notes after them. A name that begins with `[`, `#` or `;`, or that holds `=` or a line break, stands in quotation marks under `[programs]`, with the signs of JSON, for example `"#A.EXE" = pc98` for `#A.EXE`. `\u003d` stands for `=`. pc98run writes it so by itself. The value of `start` may stand in quotation marks in the same way. A `[run]` section in `~/.config/pc98run/settings.ini` sets defaults for all titles.

These names in `[run]` are kept free for later versions and do nothing yet: `cores`, `disk`, `dos`, `font`, `fullscreen`, `keys`, `language`, `machine`, `pad`, `panel_key`, `scale`, `shape`, `smooth`, `volume`.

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

When pc98run was not started from a terminal, a message that says why nothing runs stands in a window until you have read it. `--no-ask` prevents such windows.

If pc98run itself is ended by force, the emulator may go on. As long as it does, the same title does not start a second time, so two emulators never write to the same disks.

If there is no room on the drive, or pc98run may not write in its folder, it says which folder that is, starts nothing and ends with exit code 1. No save is changed, and nothing of the failed start is left. After `--reset-saves` the old copy is put back.

With `--no-ask`, or when nobody can be asked, a question ends with exit code 3. The message then names the possible answers and the option that gives one, such as `--start` or `--platform`.

## The window

| | Neko Project (both) | DOSBox-X |
|---|---|---|
| X11 session | Yes | Yes |
| Wayland session | Through Xwayland | Through Xwayland. A build with SDL 2 could use Wayland directly; this is untested |
| Drawing | By the processor. It has no GPU output | OpenGL when a graphics driver works, otherwise by the processor, with a message |
| Window title | Name of the title and the inserted disks | "DOSBox-X:" and the name of the title |
| Icon in the task bar | That of the title's own menu entry; the emulator may show its own icon. Without an entry that of pc98run, once its menu entry is installed | The same |
| Clipboard | No | The emulator has a clipboard function; not tested |
| Game controllers | Set up in the emulator's menu; not tested | Found by the emulator; not tested |
| Japanese input | Only what the PC-98 program brings itself | The emulator has a setting for it; not tested |

## What it cannot do

- CD images are not supported yet.
- Titles that must first be installed on a hard disk are recognised, but pc98run does not install them. It tells you.
- N88-BASIC programs may need the BASIC ROM of a real PC-98. pc98run tells you, and does not look for one.
- Windows programs are refused with a hint to use Wine.
- Some DCP and DCU images are read wrongly from the middle of the disk on: those that hold every track although their own list names only some. If such a title stops with an error, use an image of another kind.

## What was tested

### Version 0.2.0

**No commercial title was started with this version**, only free test disks and small test programs made for axp98. They ran in Neko Project 21/W kai, Neko Project II and DOSBox-X on private test screens, without sound and without a graphics card: on X11, and on a Wayland desktop (Wayfire) through Xwayland. Each of these steps was done by a script, with a simulated keyboard and mouse:

- Three disks were opened by naming the first one. The program on them saved, the third disk was put into drive 1, it saved there too, and the window was closed. The second start went on with the saved number.
- The title got its entry. Then the original files were deleted, and the entry started the title from its private copy with the same saves. The script started the entry with `gio launch`, which reads it as a desktop does. No menu was on the screen. *Uninstall* asked, took the entry away and kept the saves.
- The same title was opened in one emulator after the other. Each went on with the number that the one before had saved.
- A hard disk image (not in Neko Project II) and a DOS program in a folder (in DOSBox-X) were started, closed, started from their entries and uninstalled.
- PySide6, kdialog and zenity each showed an error message and two questions, and were answered with the keyboard.
- Folders that the real versions 0.1.0 and 0.1.1 had written were opened with version 0.2.0, and those of 0.1.1 again with 0.1.1. Settings and saves were all there. Stand-ins took the place of the emulators here.

**Not tested with this version:** titles that you can buy, a real graphics card, sound, a real desktop such as KDE Plasma or GNOME with its own menu, game controllers, a start by double click, and Neetan.

### Version 0.1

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

The tests make their own tiny disk images and start no emulator. `test_detect.py` is about recognising files, `test_launcher.py` about starting, `test_saves.py` about finding saves again, `test_folders.py` about the same for folders and about starts that fail, and `test_menu.py` about entries in the menu. `test_player.py` and parts of the last two use a stand-in for the project's own player. That player cannot run titles yet ([pc98/player](../pc98/player/README.md)), so pc98run does not use it.

```
pc98run/tests/emulators.sh x11
pc98run/tests/emulators.sh xwayland
```

These start free test disks in the emulators that you have installed, in a closed box with a screen of its own. Nothing appears on your desktop, and your titles, settings and menu are not touched. The head of the script says what it needs. Emulators that are not installed are left out.

```
python3 pc98run/tests/upgrade.py /path/to/older/pc98run/bin/pc98run
```

This writes folders with an older version of pc98run and opens them with this one, in temporary folders and with stand-ins for the emulators.

## Licence

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU Lesser General Public License, version 2.1 or later. See [LICENSE](../LICENSE) and [CREDITS.md](../CREDITS.md).
