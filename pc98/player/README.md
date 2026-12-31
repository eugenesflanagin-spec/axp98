# pc98play: a PC-98 title in a window of its own

<!-- axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later. -->

`pc98play` shows one PC-98 title in a normal window of your desktop. You do not start it yourself: `pc98run` writes a
job file with everything that the title needs, and starts `pc98play --job FILE`. The [contract](../contract/README.md)
describes the job file and the control socket.

**What is not there yet.** The part that imitates the computer (the engine) is written at the same time. Until it is
ready, a test pattern runs in its place: a moving picture, a tone, and drives that can be read and written. So the
window can be used and tested, but no title runs yet. The panel, the saves and the reading of disk images have small
stand-ins too; see [below](#stand-ins-for-parts-that-come-later).

**What was never tried yet.** The window was tested on private X11 and Wayland screens, and all drawing there was done by
the processor: Vulkan and OpenGL ran with the drivers llvmpipe and lavapipe. They were never tested on a real graphics card
yet. A real sound device, real controllers and the desktops KDE Plasma and GNOME were not tried either.

    pc98play --job FILE      run the title of a job file
    pc98play --ask FILE      show a question and print the number of the answer
    pc98play --message FILE  show a message
    pc98play --version, --help

| Exit code | Meaning |
|---|---|
| 0 | good |
| 1 | failed: a disk cannot be read or saved, or there is no window |
| 2 | wrong command line, or a wrong job file; also when a job gives one file to two disks |
| 3 | a question was closed without an answer |
| 4 | this title or this computer cannot do it |

What went wrong also stands in the window. Only when there is no window does it stand in the terminal alone.

## Keys and mouse

| Do this | It does |
|---|---|
| Tap **Right Ctrl**, or hold the mouse at the upper edge of the window | opens the panel: disks, settings, earlier saves. The title waits. Another key can be chosen |
| Right Ctrl + a digit, + Shift + a digit | puts that disk into drive 1, into drive 2 |
| Right Ctrl + **S** | changes between square points and the 4:3 shape of old monitors |
| Right Ctrl + **C**, + **V** | copies the text on the screen; types the text of the clipboard |
| **Alt + Enter** | full screen. The mode of the monitor is never changed |
| Click into the picture | catches the mouse for the title. Right Ctrl, Ctrl + Alt + Enter or the middle button free it, and so does another window that comes to the front. The title bar tells the key |
| Drop a disk image on the window | puts it into the drive that the title used last. The title writes to a private copy, not to your file |

The keys of the PC-98 that a normal keyboard does not have:

| PC-98 | Here | PC-98 | Here |
|---|---|---|---|
| STOP | Pause | XFER | Right Alt, or Henkan |
| COPY | Print Screen | NFER | Menu, or Muhenkan |
| KANA | Scroll Lock | HELP | End |
| GRPH | Left Alt | ROLL UP, ROLL DOWN | Page Up, Page Down |
| vf1 to vf5 | F11, F12, F13 to F15 | | |

Games get the keys by their place. With `keys: character` a program gets the letters that your keyboard shows, and the
input method of your desktop works.

## How it works

**The window belongs to your desktop.** `pc98play` uses SDL 3, which talks to Wayland or X11, to the graphics driver and
to PipeWire, PulseAudio or ALSA. Nothing in it asks for one desktop, one maker of graphics cards or one distribution.
The picture is drawn in the first way that works:

1. Vulkan, if there is a driver for a graphics card
2. OpenGL, if there is a driver for a graphics card
3. the processor, for a PC without a working driver; a note in the window says so

The first two were tested only with drivers that draw with the processor, not yet on a real card.

The points stay sharp in every size. With a whole multiple of the size, all three ways show exactly the same points.

**The work is spread.** Each of these is a thread, so the system can give it a processor of its own, and none makes
another one wait:

| Thread | Work |
|---|---|
| main | window, keyboard, mouse, controllers, panel, drawing |
| machine | runs the engine at the right speed |
| saves | writes disks to their files |
| sound | SDL's own thread for the sound device |
| control | the control socket, if the job names one; three small threads |
| helpers | read disk images at the start, several at a time; write screenshots |
| desktop | waits for the moment when the desktop goes away |
| bell | wakes the main thread for the others |

The machine gives a finished picture away and goes on. The window shows the newest one. When the window is slow or
hidden, pictures are left out, but the title and its sound go on at their speed.

**Saves.** A disk is saved one second after the last write, at least every ten seconds while a program goes on writing,
and at every pause, change of disks and end. If a save fails, the window says so, tries again, and does not close until
you decide. A signal that asks the program to end, as at a logout, is no decision: it only makes the program try again.
Only when the machine has not answered for a minute does a further signal end the program without saving. Images above 64 MB are saved only at a pause, because reading them out would interrupt the sound.
An image that had to be converted, or a file with several floppies in it, is never written over: each floppy gets a
private copy of its own.

**When the desktop goes away.** It can crash, or end before its programs when you log out. The window is lost then, but
what the title has written is saved first, and `pc98play` ends with code 0. If that save fails, nobody can be asked any
more: the reason goes to the terminal, and the code is 1. The file on the drive then still has the state before.

## Stand-ins for parts that come later

`src/stand_in` has small replacements with the same names and functions as the real crates. To change over:

1. Add `pc98-media.workspace = true` to `Cargo.toml`, and the same for `pc98-panel` and `pc98-store`.
2. In `src/main.rs`, replace `mod stand_in;` and `use stand_in::{media, panel, store};` by `use pc98_media as media;`,
   `use pc98_panel as panel;` and `use pc98_store as store;`.
3. Remove the folder `src/stand_in`.
4. In `src/engines.rs`, name the real engine.

Steps 1 to 3 were tried on 30 December 2026 with the three crates as they were that day. Nothing else had to be
changed, and the tests of the control socket, the sound and the desktop passed.

## Tests

From the folder `pc98`:

    cargo test -p pc98play                          without a window, in about half a minute
    player/tests/room.sh x11 control desktop        with real windows on X11, in a closed room
    player/tests/room.sh wayland control desktop    the same on Wayland
    ROOM_SCALE=1.5 player/tests/room.sh wayland desktop    with a desktop scaling of 150 %

The closed room has its own screen and nothing of your desktop, no graphics card, no sound device and no network. The
head of `room.sh` lists the programs that it needs. The tests use neither the graphics card nor the speakers.

One test does use the graphics card, because it proves that the card draws the picture. It opens six windows on your
desktop for a few seconds each and reads the time counters of the driver:

    cargo test -p pc98play --test card -- --ignored --nocapture

It says "not judged" where the driver has no counter. That is not the same as "passed".

## Where the knowledge comes from

- The places of the PC-98 keys on a normal keyboard are those of [Neetan](https://github.com/neetandev/neetan), so that
  nobody has to learn two sets. The layer to SDL and the drawing come from Neetan too; see
  [`present/README.md`](../present/README.md).
- The numbers of the keys are those of the USB standard "HID Usage Tables", which SDL uses.
- SDL 3 is by Sam Lantinga and others, under the zlib licence, <https://libsdl.org>.
