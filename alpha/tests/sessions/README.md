# Test sessions for the desktop build

These scripts run the desktop build of axp98's Wine in private desktop sessions that nobody sees, inside a closed box. They never touch your screen, your settings, your Wine or your home folder. Everything is drawn by the processor, never by the graphics card.

| File | What it does |
|---|---|
| `box.sh` | the closed box: no network, no home folder, no graphics card, no sound device, neutral user and computer name |
| `session.sh` | starts a private session in the box: `wayland`, `xwayland`, `x11` or `kwin`, on request with a silent sound server |
| `desk.py` | asks the desktop for its windows, takes pictures, sends mouse and keyboard input |
| `deskinput.c` | simulated input for KWin; `desk.py` builds it when needed |
| `prefix.sh` | makes a fresh Windows folder for the tests |
| `show.sh` | the original `winver` and `winmine`: display driver, window, picture, mouse, keyboard, exit code |
| `sound.sh` | plays a tone in a program and checks what arrives at the sound server |
| `wine-tests.sh` | runs Wine's own tests as Alpha and as i386 programs and compares the results |
| `parts.py` | checks the finished build: is each driver there for Alpha programs and for Linux? |
| `desktop-run.sh` | opens a program on your real desktop. Without `--yes` it only shows what it would do |

## How to use them

You need a Wine source tree with the axp98 changes, the Alpha compiler, `bwrap`, Wayfire, Xvfb, KWin for X11, `grim`, ImageMagick, `xdotool`, `xprop`, PipeWire and Python 3 with Pillow. KWin sessions also need the Python modules `dbus` and `gi`.

```bash
export AXP98_DESKTOP=/path/to/work        # holds src/ (Wine), build/ and run/
export AXP98_TOOLS=/path/to/toolchain     # holds bin/clang for Alpha
export AXP98_PROGRAMS=/path/to/programs   # your own Alpha programs, read-only
box=alpha/tests/sessions/box.sh s=/axp98/alpha/tests/sessions

$box /axp98/alpha/wine/configure-desktop.sh src build
$box make -C build -j2
alpha/tests/sessions/parts.py $AXP98_DESKTOP/build
$box $s/session.sh none $s/prefix.sh
$box $s/session.sh wayland $s/show.sh run/show
$box $s/session.sh x11 $s/show.sh run/show
$box env SOUND=1 $s/session.sh wayland $s/sound.sh /orig/sndrec32.exe /play /close @WAV
$box $s/session.sh x11 $s/wine-tests.sh run/tests gdi32:dib opengl32:opengl
```

`show.sh` needs `winver.exe` and `winmine.exe` from your own Windows NT 4 disc for Alpha. Without them it ends with code 77, which means skipped.

## On your own desktop

`desktop-run.sh PROGRAM.EXE` shows what it would do; with `--yes` it opens the program on your screen. The program is closed in: it has no network and sees none of your folders except the one it lies in, and there it can write, so use a copy. `--sound` lets it use your sound server. `--gpu` lets it use your graphics card; **this option has never been tried**. Everything else was tried only in the private sessions described here.

## What these tests do not show

- **The graphics card is not used.** These sessions prove that the drivers work, not that anything is accelerated.
- The Wayland desktop here is Wayfire. KWin takes part only without pictures: the version tried here (6.8.3) did not draw in the box, where it finds no graphics device.
- Printers and game controllers do not exist in the box.
- A result that Alpha and i386 share in `wine-tests.sh` can still be wrong in both. The comparison only finds faults of the Alpha part.
