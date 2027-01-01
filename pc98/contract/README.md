# The contract of the PC-98 half

<!-- axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later. -->

The PC-98 half of axp98 has several parts: a launcher in Python (`pc98run`), a window program in Rust (`pc98play`), an
engine that imitates the computer, and tests. This folder says what they give to each other. Every part can be built
and tested alone as long as it keeps to what is written here.

| No. | What | Who gives it to whom | Form | Where |
|---|---|---|---|---|
| **I1** | The machine | engine to window, saves, tests | Rust trait `Engine` | `src/engine.rs` |
| **I2** | The job: what to start, and how | `pc98run` to `pc98play` | JSON | `job.schema.json`, `src/job.rs` |
| **I3** | Commands, events, questions | tests and panel to `pc98play`, and back | JSON lines | `control.schema.json`, `src/control.rs` |
| **I4** | The disks of a title | `pc98run` to itself, for years | JSON | `manifest.schema.json` |
| **I5** | Font, drums, ROM pieces | build scripts to the engine | raw files, JSON | [`assets.md`](assets.md), `piece.schema.json`, `src/roms.rs` |

The schemas explain every value and its default. `examples` has at least one good file for each form. This page has
the rules that a schema cannot hold.

The crate uses no other crate. So it builds without a network, and there is no licence to check but our own.

## Try it

`pc98/tools/private-rust.sh install` puts the right Rust into a folder of its own. Then, in `pc98`:

    tools/check.sh                                             all tests of this folder
    tools/private-rust.sh run cargo doc --no-deps --open       the Rust side as a manual
    tools/private-rust.sh run cargo run --bin pc98-check -- job contract/examples/job-cd.json
    tools/private-rust.sh run cargo run --example pattern -- /tmp/out - f6

`pc98-check` reads a file with the code that `pc98play` uses and says in one line what is wrong with it. The last line
writes the test picture and the tone of the test-pattern engine into files.

## Rules for all JSON files

- UTF-8, with `"format": 1`. A program that finds another number says so and stops.
- **A key that nobody knows is an error**, and so is a key that occurs twice. A typing mistake shows at once and is
  not silently ignored. The manifest (I4) is the exception: there, unknown keys are kept.
- A value that is not there is left out. `null` is not used.
- Every path is a full path.
- **Names of files are bytes.** Linux allows names that are not UTF-8, and old Japanese files often have them. Such a
  byte is written as `\udc80` to `\udcff`. Python does exactly this with `json.dumps(os.fsdecode(name))`, so
  `pc98run` needs no extra code. Most JSON libraries for Rust refuse it; that is why this crate has a small reader
  of its own.
- Checksums are SHA-256 in small hexadecimal digits. Other hexadecimal numbers are texts with `0x`, capital letters
  and a fixed number of digits. An address in an event has 8 digits, because the 386 and 486 models have 32 address
  lines; the address of a ROM piece has 5.
- **A writer never writes what a reader would refuse.** In Rust, `to_json` and `to_line` read their own result again and
  return an error with the place, such as `sound.volume: must be a whole number from 0 to 100`. `Job::check` asks the
  same of a job without writing it.

## I1: the engine

An engine exports one function of the type `Build`. It gets a `MachineJob` and a `RomSet` and returns a machine that
is switched on. `src/engine.rs` describes every call. The rules behind them:

- **Time stands still outside `run`.** The caller decides how fast the machine runs: it asks for the cycles of one
  picture, `cpu_hz / picture_hz`, subtracts what was used too much from the next turn, and then takes picture, sound
  and events.
- With a date in the job, equal calls at equal cycles give equal pictures, samples and disks. It does not matter how
  the cycles are cut into turns.
- **The number of a picture tells whether it is new.** The same number always means the same picture, so a window sends
  a picture to the graphics card only when the number has changed. Keys, mouse and disks change nothing on it before the
  next `run`. `graphics` is the same picture without the text, with the same size and number. `text` is the text memory
  at this moment and can be a little ahead of the picture.
- The machine belongs to one thread, the one that built it.
- **The engine writes to no file.** Disks are given as bytes, and what the program wrote is read back with
  `image_bytes`. An image to which nothing was written comes back unchanged, byte for byte.
- **`eject` throws the disk away.** So the order for a disk change is: `image_bytes`, save, only then `eject`, then
  `insert`. If saving fails, the disk stays in the drive.
- `drive_activity` tells for each drive whether something was written since the last call. After `restore` every disk
  counts as written.
- Errors that a person sees have a reason in plain English without a path.
- What a machine does not have is ignored: a mouse movement for a machine without a mouse is not an error.

### The test-pattern engine

`pattern::build` makes a machine without a computer in it: a moving picture, a tone of 440 Hz, a text screen that shows
the last key, mouse, joysticks and drives, and function keys that make it read, write, reset or stop. The table at the
top of `src/pattern.rs` lists them. It keeps all the rules above, and `tests/pattern.rs` checks that.

## I2: the job

`pc98run` writes the job into a file that only the user can read and starts `pc98play --job FILE`. All decisions are
made by then: `pc98play` searches nothing and asks nothing. In particular, **the start device is always named**.

`pc98play` checks more than the schema can: a floppy number occurs once, a drive holds one disk, the start drive is not
empty, a program is started only by the built-in DOS and lies in a place that exists. Any mistake ends it with exit
code 2 and one line such as `machine.boot: names a drive that is empty at the start`.

A CD needs one of the models `pc9821as` and `pc9821ap`; the others have no CD drive. A job that asks for both a CD and
another model is a mistake, and the schema refuses it too. When a user has chosen such a model for a title with a CD,
the launcher decides what to leave out, and says so. A hard disk with 512-byte sectors needs the same models, but this
can be seen only in the image. There the engine refuses with `wrong-model`, and `pc98play` ends with exit code 4.

The launcher holds the lock of the title until `pc98play` has ended.

**The end of a program.** With `"at_end": "wait"` the window stays when a DOS program has ended and has left something on
the screen, so that its last text can be read. Everything is saved at that moment. The next key closes the window.
Without that key, and always with `"pace": "steps"`, the window closes at once.

**Settings that the user changes in the window** hold until it is closed. With `settings_file` in the job, `pc98play`
notes them there: `{"format": 1, "settings": {"window.scale": 2}}`, with the names and values of the command `set`. The
file is written anew at each change, and only when there was one. What is in it is for the launcher to remember.

The player in this repository reads `at_end` and `settings_file` and does nothing with them yet: its window always closes
at the end of a program, and changed settings are not noted.

Exit codes of `pc98play`: 0 good, 1 failed, 2 wrong command line or job, 3 a question was closed without an answer, 4
this title or this computer cannot do it.

## I3: the control socket

Without `control` in the job there is no socket. With it:

- It is a Unix stream socket. `pc98play` makes it, for this user only, before the window opens, and removes it at the
  end. If something already lies at that place, `pc98play` touches nothing and ends with exit code 1.
- One connection at a time. A second one is closed at once. When the connection ends, the title goes on, and keys,
  buttons and joystick parts that the connection held down are let go.
- Both sides send one JSON object on each line, at most 1 MiB long with the line end. A longer line ends the
  connection.
- The first line from `pc98play` is `hello`.
- Commands are carried out one after the other, in their order.
- **A command with an `id` gets exactly one answer with the same `id`.** That is `done`, or `refused` with a reason.
  `screenshot` and `text` are answered by `picture` and `text` in place of `done`. A command without `id` gets no
  answer; if it is refused, `refused` comes without `id`.
- A line that is not a command is answered with `refused`, and the connection stays open.
- After `refused`, nothing has changed.
- `time` in an event is the time inside the machine. It stands still while the panel is open.
- Events are for a program to read. The words in `reason` are for people and may change. A `reason` is one line; the
  Rust function `control::reason` makes one out of any text, so that no answer is missing because of its reason.

`"pace": "steps"` is for tests that must give the same result every time. The machine then runs only inside `run-until`.
Commands in between happen at exactly that moment.

The panel gives the same commands inside `pc98play`. So a test that sends `insert` goes the way of a user who clicks.

A **question file** is the form for `pc98play --ask FILE` and `--message FILE`. `--ask` prints the number of the answer,
beginning with 1, and a line end.

## I4: the manifest

`manifest.json` lies in the folder of a title, beside `media`, `drive_c` and `history`. It connects original disks with
their private copies, so that a save is found again. Only `pc98run` reads and writes it, so there is no Rust code for
it here. It must stay readable for years. Therefore unknown keys are kept, and a later version may add keys without a
new number.

A title that is a folder with a program has `folder.json` there instead: the files of the original with size, time and
check sum, the places where the folder was opened, and the same list `own` as in the manifest, here with at most one
entry, the folder. It is a matter of `pc98run` alone and no part of this contract.

## Changing the contract

The parts of axp98 are always built from one state of the repository, but tests, profiles and saves live longer.

- A change of this folder is a commit of its own, with the schema, the Rust code, an example and a test.
- `format` gets a new number when an old file would be misunderstood. A new key with a default does not need one.
- The trait may get a new call when it has a body that does nothing, so that every engine still builds.

## Credits

- **Neetan**, Copyright (c) Nils Hasenbanck, BSD-3-Clause, <https://github.com/neetandev/neetan>: the shape of the
  trait `Engine` follows its trait `Machine`; the clocks of the models and the scan codes were compared with it. No
  code was copied.
- **PC98_Open_BIOS** by Elrinth, 0BSD, <https://github.com/Elrinth/PC98_Open_BIOS>: the order of
  the font file and the fixed addresses of the ROM pieces.
- **ymfm** by Aaron Giles, BSD-3-Clause, <https://github.com/aaronsgiles/ymfm>: the addresses and the speed of the drum
  sounds, read in the version that Neetan contains.
- NEC's PC-9800 Technical Data Book: scan codes and the layout of the text screen, as facts.
- FIPS 180-4 (SHA-256), RFC 8259 (JSON) and PEP 383 (bytes in Python's file names).
