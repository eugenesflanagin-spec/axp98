# Settings, folders and exit codes

This page explains the command `axp98`, which starts Windows programs for DEC Alpha. You need the Wine of axp98 for it. How to
build and install that is in [../wine/README.md](../wine/README.md). Every setting has a value that fits most programs, so
`axp98 PROGRAM.EXE` is enough to begin with. Opening a program with a double-click is not set up by anything yet.

## In short

| I want to | Command |
| --- | --- |
| start a program | `axp98 PROGRAM.EXE` |
| let it use only one processor core | `axp98 --cores 1 PROGRAM.EXE` |
| keep that for this program | `axp98 --cores 1 --remember PROGRAM.EXE` |
| let it open files in another folder | `axp98 --share ~/letters PROGRAM.EXE` |
| see what a file is, and start nothing | `axp98 --info FILE` |
| see what would be done | `axp98 --dry-run PROGRAM.EXE` |
| see which programs axp98 has put into the menu | `axp98-menu` |
| begin with a new Windows folder | `axp98 --reset-alpha` |
| save a report about the last error | `axp98 --save-report`, or with a file name behind it |

Options of axp98 stand before the program and are written in full. Everything after the program is given to the program. If
the name of a program begins with `-`, put `--` before it: `axp98 --cores 1 -- -GAME.EXE`.

Quotation marks that are part of an argument are handed over with a backslash before them. Programs that use the usual C
library take the backslash away again. Tools that read their line themselves, such as `find` of Windows NT, do not. There is
no way around it yet.

Messages appear in the terminal. Without a terminal, for example in a script that runs in the background, they appear in a
window of `kdialog` or `zenity`, and axp98 waits until you close it.

If a file is not for Alpha and does not lie on drive C: of axp98, axp98 says what it is and opens it with the program that
your desktop has for such files. That program works with its own settings, as if you had opened the file without axp98. **If
it is your own Wine, it uses your own Windows folder, for example `~/.wine`.** `axp98 --dry-run FILE` shows which program it
would be, and starts nothing. If there is none, nothing is started.

Some desktops start a program through a shell, the part of Linux that carries out typed commands. Then a sign such as `$` or
`;` in the name of the file could be taken for a command. axp98 does not use such a program for a file whose name, or whose
folder, has a blank or a special sign in it. It takes the next one, or tells you.

To end all Alpha programs at once, also those that no longer answer, type this. Work that is not saved is lost:

    WINEPREFIX=~/.local/share/axp98/alpha/prefix ~/.local/lib/axp98/wine/bin/wineserver -k

## All options

| Option | What it does | When you would use it |
| --- | --- | --- |
| `--cores N` | the program sees and uses only N processor cores. `all` takes back a smaller number | an old program stops or behaves strangely on a PC with many cores |
| `--windows VERSION` | the Windows version that the program is told, see [Settings](#settings) | a program says that it needs another Windows |
| `--display SYSTEM` | `wayland` or `x11` instead of the desktop's own system | a window looks or behaves wrongly |
| `--share FOLDER` | the program also sees this folder; can be used more than once | you want to open a file that is not in the folder of the program |
| `--own-library FILE` | the program uses this library of yours; it is copied and remembered | see [Your own libraries](#your-own-libraries) |
| `--remember` | keeps the options of this start for this program | an option helps, and you do not want to type it again |
| `--console WHERE` | `terminal`: a text program writes into the terminal; `window`: it gets a window of its own; `auto`: axp98 chooses | the choice of axp98 does not fit |
| `--info` | shows what a file is; without a file, which Wine, display system and folders axp98 uses. Starts nothing | before the first start, or for a report |
| `--dry-run` | shows what would be done and changes nothing | to see all settings of a program and the folders it can see |
| `--prepare` | only makes the Windows folder, or brings it up to date | you want to wait now, and not at the first start |
| `--reset-alpha` | begins with a new Windows folder. The old one is kept under another name | something in the Windows folder is broken |
| `--add FILE` | puts a program into the menu and does not start it | a program has no entry, for example a text program |
| `--entry ID` | starts the program of an entry in the menu. The entries use this themselves | - |
| `--uninstall` | only behind `--entry ID`: starts the uninstaller of that program, or else the list of all installed programs. The entries use this themselves | - |
| `--save-report [FILE]` | saves the report about the last error, see [Reports](#reports) | you want to tell us about it |
| `--debug CHANNELS` | shows messages of Wine, as in its variable `WINEDEBUG` | a developer asks for it |
| `--jit MODE` | **has no effect yet**: there is no translator, and nothing reads this value | - |
| `--version`, `--help` | show the version, or a short help, and stop | |

## Your programs in the menu

Install an Alpha program, and it is in the menu of your desktop, like any other program. axp98 looks for new programs while
a setup program runs, every three seconds, and once more at its end. When a program is uninstalled, its entry goes away.

- **Which programs:** those that the setup puts into the Start Menu or on the Desktop of Windows. If it makes no shortcut to
  the program, axp98 looks for the new program on drive C:. If it is not clear which one is meant, the first click asks once.
- **A program without a setup** gets an entry when it has run once and ended without an error, or after ten seconds. Text
  programs, and files in a temporary folder, in the Trash or on a CD, get none by themselves. Some programs report an
  error at their end although nothing is wrong. `axp98 --add FILE` makes an entry for all of these.
- **A new version** of such a program at the same place keeps the entry. So does a program that you move or rename, when you
  start it once at its new place. If you delete its file, the entry goes away at the next start of axp98.
- **Right-click** an entry for **Remove from Menu** and **Uninstall**. If axp98 is not sure which uninstaller belongs to the
  program, the list of all installed programs opens. If that list is empty, axp98 tells you which folder to delete. When
  other programs lie in the same folder, or when the program is not on drive C:, it names only the program file.
- **A program that stays on the drive of its setup**, for example in a folder beside the setup program, gets the same drive
  again when you start it from the menu, with everything that the setup program could see. So it finds files that lie
  outside its own folder. If you started the setup from your home folder, axp98 asks first. If you open the program
  file itself and not its entry, it sees only its own folder. You can move the folder to another disk if you leave a link at
  its old place, and start the program once from the menu. axp98 then remembers the new place.
- **`axp98-menu`** lists all entries. It also hides and renames them, and `axp98-menu off` switches them off. All its
  commands are in [../../menu/README.md](../../menu/README.md).
- **Programs for Intel processors** on drive C: of axp98, and those that a setup puts into the menu, run in the Wine of
  axp98, too. The program that your desktop has for such files does not know this drive C:.
- **Limits of Windows:** an entry is not started when its shortcut names a folder with more than 258 letters or with the
  name of a device, or hands over more than about 32000 letters. A message says so.
- **`--reset-alpha`** takes the entries of the old Windows folder out of the menu. They come back when you put that folder
  back or install the programs again.

axp98 only touches entries that it has made itself. Entries of your own Wine and of other programs stay as they are.

If you want to delete axp98 completely, type `axp98-menu off` first. It takes all entries out.

## What a program can see

- **Drive C:** is a folder that belongs to axp98 alone.
- **Its own folder** gets a drive letter from D: to Y: while it runs. The same folder gets the same letter next time. For a
  program in the menu that stays on the drive of its setup, this is the folder of the setup program.
- **Folders that you name** with `--share` get a letter too.

There is no drive for the whole disk and no link to your documents. If a program lies directly in your home folder, axp98
asks first, because the program would see everything there. It asks once for each program.

**This is no protection against harmful programs.** It only prevents that an old program changes your other files by
accident. A program that knows Wine can still reach every file that you can reach, and every program can use the network.
Start only programs that you trust. Two more limits:

- Alpha programs that run at the same time share drive C: and can see each other's folders.
- A letter stays in the list of drives until all Alpha programs are closed. Its folder can no longer be opened.

## Names and lengths that Windows does not allow

Windows has some limits that Linux does not have. axp98 checks these before the start. A message names the reason, and nothing
is started:

- **Names of devices.** Windows keeps `con`, `prn`, `aux`, `nul`, `com1` to `com9`, `lpt1` to `lpt9`, `conin$` and `conout$` for
  devices such as a printer, also with an ending, as in `con.exe`. A program cannot have such a name, and the current folder
  cannot have it either. The current folder is the one in which your terminal is.
- **A long current folder.** Its Windows name can have 258 letters at most, for example `D:\` and 255 more. The folder of the
  program itself may have a longer name on Linux, because it gets a drive letter of its own.
- **Long arguments.** All that you type behind the program can have about 32000 letters together.

If Windows refuses a program for another reason, the message is `could not be started (Windows error N)`. The number is the one
of Microsoft's list of system error codes. These are some of them:

| Number | Meaning |
| --- | --- |
| 2, 3 | a file or a folder was not found |
| 5 | the access was refused |
| 8, 1455 | there is not enough memory |
| 123, 267 | the name of a file or a folder is not valid |

## Settings

Settings are looked for in this order. The first place that has a value wins:

1. an option of the command,
2. the file of the program, `~/.config/axp98/programs/SHA256.ini`,
3. the file for all Alpha programs, `~/.config/axp98/alpha.ini`.

`share`, `libraries`, `without` and `agreed` are lists. Here the values of all places count together.

`SHA256` is the checksum of the program file, so the settings stay when the file is moved or renamed. `axp98 --info PROGRAM`
shows the name of the file. `--remember` writes it for you. A folder whose name has a line break in it or a blank at its end
can be shared but not remembered. Both files look the same:

```ini
[run]
cores = 1
windows = nt40
share = /home/me/letters
```

| Name | Values | Meaning |
| --- | --- | --- |
| `cores` | `all` (default) or a number | processor cores that the program sees and uses |
| `jit` | `on`, `off`, `verify`, `guard` | how Alpha code is translated. **Without effect today**: the engine has no translator yet |
| `windows` | `win2000` (default), `nt40`, `nt351`, `wine` | the Windows version that the program is told. `wine` leaves it to Wine |
| `display` | `auto` (default), `wayland`, `x11` | `auto` is the desktop's own system |
| `share` | folders, one on each line | folders that the program may see |
| `libraries` | names, one on each line | your own libraries for this program, see below |
| `without` | names, one on each line | libraries beside the program that are for another processor; the one of axp98 is used |
| `agreed` | folders and names, one on each line | what axp98 has asked about this program and you have answered with **Start anyway**: a folder that is too large, or missing libraries. axp98 writes it. Take a line out, and it asks again |

`display` is one value for all programs that run at the same time. It changes when the first one starts.

`cores` can be larger than the number that your PC has. Then it changes nothing. How many processors a program is told is
decided when the first one starts, and cannot change until all have ended. How many it may use counts for each program.

### Your own libraries

Some programs need a library exactly as Microsoft or another maker delivered it. `axp98 --own-library MSVCRT.DLL
PROGRAM.EXE` copies it to a folder of this program and uses it from then on. Other programs keep the one of axp98. To go
back, remove the name from `libraries`. Only the names on this list count, not the files in the folder.

Libraries that must work together with Wine cannot be replaced, for example `ntdll`, `kernel32`, `user32` and `gdi32`. If an
old disc has such a file beside the program, it is ignored. If you name one yourself, with `--own-library` or under
`libraries`, axp98 tells you so and does not start the program. The full list is `ALWAYS_OURS` in
`launcher/src/axp98/libs.py`. The name of your own library must not have a blank in it, nor one of `; , = * \ / : ? " < > |`.

## Missing libraries

Many programs need a library that is neither beside them nor in Wine, such as `mfc42u.dll`. axp98 finds that out before the
start and names all of them. Then it asks whether to start the program all the same. After a yes it does not ask again for
this program, unless another library is missing.

If the library came with the program, put it into the program's folder. Libraries of Windows are on your own disc of Windows
NT or Windows 2000 for Alpha. `axpdlls` takes them from there; `install.py` has put it beside the launcher. The message shows
the command, which looks like this. `DISC` is a folder, a disc or an image file of it:

    ~/.local/lib/axp98/tools/axpdlls DISC --for PROGRAM.EXE

The copies go to `C:\windows\alphadlls`, where all Alpha programs find them. A library that Wine has itself is never replaced.
The run-time libraries of Visual C++, such as `mfc42.dll`, are also put into the system folder of the Alpha programs
(`C:\windows\sysalpha`), because installation programs look for them there. To remove a library again, delete it in both folders.
Older versions of `axpdlls` did not do that. If an installation program does not find a library that you have taken already,
give the command again, with the name of the installation program. It puts the libraries of this kind into the system folder.
`axpdlls` needs `bsdtar` for an image file and `cabextract` for most compressed files.

## Folders

| Folder | Content |
| --- | --- |
| `~/.config/axp98/` | settings |
| `~/.local/share/axp98/alpha/prefix/` | the Windows folder with drive C: |
| `~/.local/share/axp98/alpha/prefix-old-DATE/` | put aside by `--reset-alpha`; delete it when you no longer need it |
| `~/.local/share/axp98/alpha/own/` | your own libraries, one folder for each program |
| `~/.local/share/axp98/alpha/drives/` | which folder has which letter |
| `~/.local/share/axp98/alpha/logs/` | the last messages of Wine, eight files at most |
| `~/.local/share/axp98/alpha/last-error.txt` | the report about the last error, until the next one takes its place. Saving it makes a copy |
| `~/.local/share/axp98/alpha/reports/` | saved error reports |
| `~/.local/share/axp98/menu/` | what axp98 remembers about its entries in the menu. The entries are in `~/.local/share/applications/` |
| `~/.config/axp98/menu.ini` | whether axp98 makes entries: `on`, `off` or `ask` |

`XDG_CONFIG_HOME` and `XDG_DATA_HOME` are respected. For Alpha programs, axp98 never uses `~/.wine`, your own Wine, your
Proton or their settings. A file that is not for Alpha is opened by the program of your desktop, and that can be your own Wine
with your own Windows folder, see [above](#in-short).

You can delete all of these folders when no Alpha program is running. What your programs have saved on drive C: is in
`prefix/drive_c`; copy it first if you want to keep it.

## Reports

A report is saved only when you ask for it and is never sent. A file that is there already is never replaced. The report
holds the versions of axp98, Wine and Linux, the number of processor cores, the checksum, size and libraries of the
program, the exit code, the address of the error and the settings. Apart from the names of these libraries, it holds no name
of a file, folder, person or computer. The files in `logs/` can hold names. Read them before you give them to anybody.

## Exit codes

axp98 ends with the code of the program. Linux keeps only the lowest 8 bits. If those are 0 but the full code is not, axp98
returns 1, so that an error never looks like success. These codes are its own:

| Code | Meaning |
| --- | --- |
| 2 | the command was typed wrongly, for example with an option that does not exist. A short text shows how it is used |
| 120 | nothing was started, and a message told why |
| 121 | axp98 is not installed or prepared completely, or the system refused it a file or folder |
| 122 | the program stopped with an error, for example C0000005 |
| 123 | axp98 itself made an error. A message names the error and its place |

A program can use these numbers too. Only the message shows for certain which case it was. For a file that is not for Alpha,
axp98 ends with the code of the program that opened it.

## For developers

### Variables between the launcher and Wine

The launcher removes every variable that begins with `WINE`, `AXP98_` or `AXP_`, then sets its own:

| Variable | Set by the launcher to | Read by |
| --- | --- | --- |
| `WINEPREFIX` | the Windows folder above | Wine |
| `WINEDLLOVERRIDES` | see `libs.py` | Wine |
| `WINEDEBUG` | `-all,err+axp`, or the value of `--debug` | Wine |
| `AXP98_CPUS` | `cores`; not set for `all` | `ntdll`, number of processors |
| `AXP98_OWN_DLLS` | `C:\windows\axp98\own-` and 16 digits of the checksum; only with own libraries | `ntdll` of the Alpha side |
| `AXP98_APP_ID` | the ID of the entry in the menu, or a similar name for a program without one | the display drivers of Wine, as the name of every window |
| `AXP_JIT` | `jit`; not set by default | nothing yet; meant for `wow64axp.dll` |

`cores` also sets the affinity of the program. Wine writes one field, `ActiveProcessorCount` in the memory page that all
programs share, when the first program starts. It cannot differ between programs.

`AXP98_WINE` is read from the user's environment. It names another Wine folder, with `bin/wine` and `share/wine/wine.inf`,
and is meant for tests. No menu entries are made then.

`AXP98_MENU` is read from the user's environment, too. `off`, `on` or `ask` changes the setting of the menu entries for one
start. `on` makes entries also for a Wine that `AXP98_WINE` names.

### Codes between Wine and the launcher

| Code | Meaning |
| --- | --- |
| `E0A80001` | the engine found an error of its own and ended the process. Planned; `wow64axp.dll` does not use it yet |
| `C00000E5` | the same. This is what `wow64axp.dll` uses today |

`wow64axp.dll` also writes a line with `defect in the CPU engine` and `at pc ADDRESS`. The launcher takes the address from it.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
