# The launcher

`axp98 PROGRAM.EXE` checks what the file is, prepares a Windows folder of its own, and starts the program in it. How to use
it is in [../docs/settings.md](../docs/settings.md). This page is about the code.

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
| `src/axp98/ui.py`, `messages.json` | messages in a terminal, or with kdialog, zenity or notify-send |
| `src/axp98/cli.py` | puts it together |
| `axpcon/` | helper inside Wine: all 32 bits of the exit code, console window, new drive letters |

It needs only Python 3 and its standard library (tested with 3.14). The helper is built with MinGW-w64: `axpcon/build.sh`.

## Where it looks for its parts

`bin/axp98` may be reached through a link. Beside the folder `launcher/` it expects `wine/`, or else `/usr/lib/axp98/wine`:

    /usr/bin/axp98 -> /usr/lib/axp98/launcher/bin/axp98
    /usr/lib/axp98/launcher/{bin,src,axpcon,messages.json}
    /usr/lib/axp98/wine/{bin,lib,share}

## Messages in other languages

`messages.json` has one group for each language, now only `en`. Add a group such as `de`. A text that is missing there is
shown in English. Words in `{}` are filled in and must stay. The line `copyright` is not a message.

## Tests

    python3 -m unittest discover alpha/launcher/tests

They use a stand-in for Wine and for the dialog programs and a home folder of their own. Nothing of the user is read or
changed. `tests/guest/` has a small program for the Alpha side that tells what it can see. It is for tests with the real
Wine and is built with `tests/guest/build.sh`.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
