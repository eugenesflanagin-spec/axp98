# Test sessions for the desktop build

These scripts run the desktop build of axp98's Wine in private desktop sessions that nobody sees, inside a closed box. They never touch your screen, your settings, your Wine or your home folder. Everything is drawn by the processor, never by the graphics card. The one exception is `desktop-run.sh --yes`, see [below](#on-your-own-desktop).

You need them only if you change the desktop parts of this Wine or the launcher. To use an Alpha program, follow [alpha/wine/README.md](../../wine/README.md).

| File | What it does |
|---|---|
| `box.sh` | the closed box: no network, no home folder, no graphics card, no sound device, neutral user and computer name |
| `session.sh` | starts a private session in the box: `wayland`, `xwayland`, `x11` or `kwin`, on request with a silent sound server |
| `desk.py` | asks the desktop for its windows, takes pictures, sends mouse and keyboard input |
| `deskinput.c` | simulated input for KWin; `desk.py` builds it when needed |
| `prefix.sh` | makes a fresh Windows folder for the tests |
| `show.sh` | the original `winver` and `winmine`: display driver, window, picture, mouse, keyboard, exit code |
| `sound.sh` | plays a tone in a program, checks what arrives at the sound server and whether the program ends by itself |
| `wine-tests.sh` | runs Wine's own tests as Alpha and as i386 programs and compares the results |
| `wine-env.sh` | settings that these scripts share |
| `parts.py` | checks the finished build: is each driver there for Alpha programs and for Linux? |
| `desktop-run.sh` | opens a program on your real desktop. Without `--yes` it only shows what it would do |
| `test_scripts.py` | tests of these scripts themselves. It needs no Wine and opens no window |

## How to use them

You need a Wine source tree with the axp98 changes and the Alpha compiler, which are made with steps 1 to 3 of [the Wine page](../../wine/README.md), and what step 4 needs to be built. Also `bwrap`, Wayfire, Xvfb, KWin for X11, `grim`, ImageMagick, `xdotool`, `xprop`, PipeWire and Python 3 with Pillow. KWin sessions also need the Python modules `dbus` and `gi`.

```bash
export AXP98_DESKTOP=/path/to/work        # holds src/ (Wine), build/ and run/
export AXP98_TOOLS=/path/to/toolchain     # holds bin/clang for Alpha
export AXP98_PROGRAMS=/path/to/programs   # your own Alpha programs, read-only
box=alpha/tests/sessions/box.sh s=/axp98/alpha/tests/sessions

$box /axp98/alpha/wine/configure-desktop.sh src build
$box make -C build -k -j2      # ends with an error, because a few parts do not build for Alpha
$box /axp98/alpha/wow64axp/build.sh src build build/dlls/wow64axp/x86_64-windows
alpha/tests/sessions/parts.py $AXP98_DESKTOP/build
$box $s/session.sh none $s/prefix.sh
$box $s/session.sh wayland $s/show.sh run/show
$box $s/session.sh x11 $s/show.sh run/show
$box env SOUND=1 "ANSWER=Sound Recorder:Return" $s/session.sh wayland $s/sound.sh /orig/sndrec32.exe /play /close @WAV
$box $s/session.sh x11 $s/wine-tests.sh run/tests gdi32:dib opengl32:opengl
```

This build must be made in the box. A Wine that runs from its build folder remembers the names of its folders, and in the box they are `/work/src` and `/work/build`.

`show.sh` needs `winver.exe` and `winmine.exe` from your own Windows NT 4 disc for Alpha. They may lie anywhere in the folder `AXP98_PROGRAMS`; files for other processors are passed over. If you have several versions, put `env ORIG_PART=nt4` in front of `session.sh`, with a part of the path of the right one. `ORIG` names another folder, as seen in the box. Without the files the script ends with code 77, which means skipped.

`ANSWER` is there because the NT 4 sound recorder asks a question and stays open until it has an answer.

`wine-tests.sh` says `same`, `DIFF`, `TIME` (stopped by the time limit) or `NONE` (no test program, no complete result, or nothing tested) for each test. Only `same` counts as passed. A test that was stopped or that broke off can leave the session damaged, so begin a new session after `TIME` or `NONE`.

After a change of these scripts run `python3 -B alpha/tests/sessions/test_scripts.py`.

## On your own desktop

The usual way to open a program is the command `axp98`, see [settings.md](../../docs/settings.md). `desktop-run.sh` is for people who test this build: it needs no installed axp98, and it closes the program in more tightly.

`desktop-run.sh PROGRAM.EXE` shows what it would do; with `--yes` it opens the program on your screen.

The program is closed in and has no network. Of your files it sees only the folder that it lies in, with everything in it, and it can change nothing there. It can also read the installed system in `/usr` and this Wine. It writes in a Windows folder of its own, `run/desktop-prefix`, which all programs started in this way share, one at a time.

- Give each program a folder of its own. A program that lies directly in your home folder is refused, and so is a link to a program.
- `--write` lets the program change its folder, for example to save its settings there. Use it only with a copy. If you set `AXP98_PROGRAMS`, `--write` is refused in that folder.
- `--sound` lets it use your sound server.
- `--gpu` lets it use your graphics card. **This option has never been tried.**

Everything else was tried only on private screens and never on a real desktop.

## What these tests do not show

- **The graphics card is not used.** These sessions prove that the drivers work, not that anything is accelerated.
- The Wayland desktop here is Wayfire. KWin takes part only without pictures: the version tried here (6.8.3) did not draw in the box, where it finds no graphics device.
- Printers and game controllers do not exist in the box.
- A result that Alpha and i386 share in `wine-tests.sh` can still be wrong in both. The comparison only finds faults of the Alpha part.
- A `DIFF` is not always a fault. Some tests print numbers that change with every run, `winmm:mci` for example. Run such a test twice and compare each processor with itself.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
