# The launcher

`axp98 PROGRAM.EXE` checks what the file is, prepares a Windows folder of its own, and starts the program in it. How to use
it is in [../docs/settings.md](../docs/settings.md). How to build and install it, together with its Wine, is in
[../wine/README.md](../wine/README.md). This page is about the code.

| Part | Task |
| --- | --- |
| `bin/axp98` | the command |
| `src/axp98/peinfo.py` | what kind of file is it, which libraries does it name |
| `src/axp98/passon.py` | files that are not for us go to the program that opened them before |
| `src/axp98/wine.py` | our Wine, its environment and the Windows folder |
| `src/axp98/drives.py` | drive letters: what a program can see |
| `src/axp98/libs.py` | missing libraries, your own libraries |
| `src/axp98/settings.py` | options and settings files |
| `src/axp98/result.py` | exit codes, reports |
| `src/axp98/files.py` | reads and writes the small files of axp98 itself; safe against links, pipes and a full disk |
| `src/axp98/ui.py`, `messages.json` | messages in a terminal, or with kdialog, zenity or notify-send |
| `src/axp98/menu.py` | connection to the folder `menu/`, which puts programs into the menu of the desktop |
| `src/axp98/cli.py` | puts it together |
| `axpcon/` | helper inside Wine: all 32 bits of the exit code, console window, new drive letters |

It needs only Python 3 and its standard library (tested with 3.14). The helper is built with MinGW-w64: `axpcon/build.sh`.
`alpha/wine/install.py` does that for you.

## Where it looks for its parts

`bin/axp98` may be reached through a link. Beside the folder `launcher/` it expects `wine/`, or else `/usr/lib/axp98/wine`.
`alpha/wine/install.py BUILD FOLDER` makes such a folder from a finished build of Wine:

    FOLDER/launcher/{bin,src,axpcon,messages.json}
    FOLDER/wine/{bin,lib,share}
    FOLDER/tools/axpdlls
    FOLDER/menu/{bin,axp98menu,icons}

Without the folder `menu/` everything else works, and no menu entries are made.

The launcher in this folder of the repository finds no Wine, unless the variable `AXP98_WINE` names one.

## Messages in other languages

`messages.json` has one group for each language, now only `en`. Add a group such as `de`. A text that is missing there is
shown in English. Words in `{}` are filled in and must stay. The line `copyright` is not a message.

## Tests

    python3 -B -m unittest discover alpha/launcher/tests

They use a stand-in for Wine and for the dialog programs and a home folder of their own. Nothing of the user is read or
changed. `test_install.py` tests the two scripts in `alpha/wine` that patch and install Wine, also with stand-ins.

`tests/real.sh` tests the launcher with the real Wine in a private session that nobody sees. It checks the first start,
exit codes, messages, settings, what a program can see, the limits of Windows, links and pipes in the place of our own files,
windows, and `--own-library`. It uses `tests/guest/`, a small program for the Alpha side that tells what it can see. If you
have the programs, it also opens `winmine.exe`, `notepad.exe` and `calc.exe` of your own Windows NT 4 for Alpha. The commands, with the names from [the Wine page](../wine/README.md):

    export AXP98_DESKTOP=$WORK AXP98_TOOLS=$COMPILER AXP98_PROGRAMS=/path/to/your/programs
    box=alpha/tests/sessions/box.sh s=/axp98/alpha/tests/sessions
    alpha/wine/install.py $WORK/build $WORK/axp98
    $box /axp98/alpha/launcher/tests/guest/build.sh src build run/probes
    $box $s/session.sh x11 /axp98/alpha/launcher/tests/real.sh axp98 run/probes /orig
    $box $s/session.sh wayland /axp98/alpha/launcher/tests/real.sh axp98 run/probes /orig

`tests/menu.sh` tests the menu entries in the same session. `build.sh` also makes `setup.exe` for it: a setup program, its
uninstaller and the installed program in one, with an icon of its own. The test installs it in six ways (shell links, a
second program that makes them later, a program group, a program that stays on the drive of the setup and needs a file
beside its own folder, no shortcut, two programs and no shortcut), starts the entry with `gio launch`, compares the name of
the window with the entry, and uninstalls again. Its home folder in `run` takes about 840 MB and is deleted at the end;
`KEEP=1` keeps it. It needs a Wine with the patch `L3-axp98-app-id`:

    $box $s/session.sh x11 /axp98/alpha/launcher/tests/menu.sh axp98 run/probes

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
