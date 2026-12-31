# Settings, folders and exit codes

This page is for people who want to change how an Alpha program runs, and for those who build the parts of axp98 that have
to agree on these names. Nobody has to read it to start a program: a double-click is enough, and every setting has a value
that fits most programs.

## In short

| I want to | Command |
| --- | --- |
| start a program | `axp98 PROGRAM.EXE` |
| let it use only one processor core | `axp98 --cores 1 PROGRAM.EXE` |
| keep that for this program | `axp98 --cores 1 --remember PROGRAM.EXE` |
| let it open files in another folder | `axp98 --share ~/letters PROGRAM.EXE` |
| see what a file is, and start nothing | `axp98 --info FILE` |
| see what would be done | `axp98 --dry-run PROGRAM.EXE` |
| begin with a new Windows folder | `axp98 --reset-alpha` |
| save a report about the last error | `axp98 --save-report`, or with a file name behind it |

Options of axp98 stand before the program and are written in full. Everything after the program is given to the program. If
the name of a program begins with `-`, put `--` before it: `axp98 --cores 1 -- -GAME.EXE`.

## What a program can see

- **Drive C:** is a folder that belongs to axp98 alone.
- **Its own folder** gets a drive letter from D: to Y: while it runs. The same folder gets the same letter next time.
- **Folders that you name** with `--share` get a letter too.

There is no drive for the whole disk and no link to your documents. If a program lies directly in your home folder, axp98
asks first, because the program would see everything there.

**This is no protection against harmful programs.** It keeps old programs away from your files by accident. A program that
knows Wine can still reach every file that you can reach. Start only programs that you trust. Two more limits:

- Alpha programs that run at the same time share drive C: and can see each other's folders.
- A letter stays in the list of drives until all Alpha programs are closed. Its folder can no longer be opened.

## Settings

Settings are looked for in this order. The first place that has a value wins:

1. an option of the command,
2. the file of the program, `~/.config/axp98/programs/SHA256.ini`,
3. the file for all Alpha programs, `~/.config/axp98/alpha.ini`.

`share`, `libraries` and `without` are lists. Here the values of all places count together.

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
| `jit` | `on`, `off`, `verify`, `guard` | how Alpha code is translated, for finding errors. Not set: the engine decides |
| `windows` | `win2000` (default), `nt40`, `nt351`, `wine` | the Windows version that the program is told. `wine` leaves it to Wine |
| `display` | `auto` (default), `wayland`, `x11` | `auto` is the desktop's own system |
| `share` | folders, one on each line | folders that the program may see |
| `libraries` | names, one on each line | your own libraries for this program, see below |
| `without` | names, one on each line | libraries beside the program that are for another processor; the one of axp98 is used |

`display` is one value for all programs that run at the same time. It changes when the first one starts.

### Your own libraries

Some programs need a library exactly as Microsoft or another maker delivered it. `axp98 --own-library MSVCRT.DLL
PROGRAM.EXE` copies it to a folder of this program and uses it from then on. Other programs keep the one of axp98. To go
back, remove the name from `libraries`. Only the names on this list count, not the files in the folder.

Libraries that must work together with Wine cannot be replaced, for example `ntdll`, `kernel32`, `user32` and `gdi32`. If an
old disc has such a file beside the program, it is ignored. If you name one yourself, with `--own-library` or under
`libraries`, axp98 tells you so and does not start the program. The full list is `ALWAYS_OURS` in
`launcher/src/axp98/libs.py`. The name of your own library must not have a blank in it, nor one of `; , = * \ / : ? " < > |`.

## Folders

| Folder | Content |
| --- | --- |
| `~/.config/axp98/` | settings |
| `~/.local/share/axp98/alpha/prefix/` | the Windows folder with drive C: |
| `~/.local/share/axp98/alpha/prefix-old-DATE/` | put aside by `--reset-alpha`; delete it when you no longer need it |
| `~/.local/share/axp98/alpha/own/` | your own libraries, one folder for each program |
| `~/.local/share/axp98/alpha/drives/` | which folder has which letter |
| `~/.local/share/axp98/alpha/logs/` | the last messages of Wine, eight files at most |
| `~/.local/share/axp98/alpha/reports/` | saved error reports |

`XDG_CONFIG_HOME` and `XDG_DATA_HOME` are respected. axp98 never uses `~/.wine`, your Wine, your Proton or their settings.

## Reports

A report is saved only when you ask for it and is never sent. A file that is there already is never replaced. The report
holds the versions of axp98, Wine and Linux, the number of processor cores, the checksum, size and libraries of the
program, the exit code, the address of the error and the settings. It holds no name of a file, folder, person or
computer. The files in `logs/` can hold names. Read them before you give them to anybody.

## Exit codes

axp98 ends with the code of the program. Linux keeps only the lowest 8 bits. If those are 0 but the full code is not, axp98
returns 1, so that an error never looks like success. These codes are its own:

| Code | Meaning |
| --- | --- |
| 120 | nothing was started, and a message told why |
| 121 | axp98 is not installed or prepared completely, or the system refused it a file or folder |
| 122 | the program stopped with an error, for example C0000005 |
| 123 | axp98 itself made an error |

A program can use these numbers too. Only the message shows for certain which case it was.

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
| `AXP_JIT` | `jit`; not set by default | `wow64axp.dll` |

`cores` also sets the affinity of the program. Wine writes one field, `ActiveProcessorCount` in the memory page that all
programs share, when the first program starts. It cannot differ between programs.

`AXP98_WINE` is read from the user's environment. It names another Wine folder, with `bin/wine` and `share/wine/wine.inf`,
and is meant for tests.

### Codes between Wine and the launcher

| Code | Meaning |
| --- | --- |
| `E0A80001` | the engine found an error of its own and ended the process |
| `C00000E5` | the same, from `wow64axp.dll` as long as it does not use the new code |

`wow64axp.dll` also writes a line with `defect in the CPU engine` and `at pc ADDRESS`. The launcher takes the address from it.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
