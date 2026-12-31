# The PC-98 yardstick

These tools run the same PC-98 titles twice and take pictures at fixed times:
once in `pc98run` (version 1, with the emulators that you have installed) and
once in the test runner of [Neetan](https://github.com/neetandev/neetan). The
pictures show whether a new engine reaches at least what version 1 reaches.

No game, disk image, ROM, font or picture of one is in this repository. You use
your own disks. Your plan, scripts, results and pictures name your titles, so
keep them out of the repository.

## What is here

| File | Purpose |
|---|---|
| `yardstick.py` | Copies the disks, runs the titles, writes the result lines, makes picture sheets |
| `headless.py` | Runs one program on a private screen: no window on your desktop, no sound, own settings folder |
| `yard.scm` | Helper for the title scripts of Neetan's runner |
| `plan.example.json` | Pattern for your plan |
| `scan/usage.py` | Counts which BIOS calls and ports the programs of a collection use |
| `scan/images.py` | Reads files out of disk images; used by `usage.py` |
| `tests/` | Tests of all of this |

## What you need

Python 3.9 or newer with Pillow. For version 1 also `Xvfb`, `xdotool`,
ImageMagick, a small window manager (`metacity`) and an emulator that
`pc98run` knows. For the other side the program `neetan-auto`:

```
git clone https://github.com/neetandev/neetan && cd neetan
git checkout fe9cca4736f3090c93dc55ef7bda036915142ae6
cargo build --release --locked --no-default-features --features auto,pc98
```

This version needs Rust 1.101 or newer. Upstream is used unchanged.

## One round

```
export NEETAN_AUTO=/path/to/neetan/target/release/neetan-auto
python3 yardstick.py prepare my/plan.json my/work     # checksums, fresh copies
python3 yardstick.py v1      my/plan.json my/work     # all titles in pc98run
python3 yardstick.py neetan  my/plan.json my/work     # all titles in Neetan
python3 yardstick.py check   my/plan.json my/work     # are the originals unchanged?
python3 yardstick.py sheet   my/t01.png my/work/shots/neetan/t01/normal/*.png
```

Add title ids to run only those. `--speed slow`, `normal` or `fast` picks one
of three fixed machines; they are the only settings a title may be tried with.

| Speed | Floppy or disk with 256-byte sectors | Hard disk with 512-byte sectors |
|---|---|---|
| `slow` | PC-9801VX | PC-9821As |
| `normal` | PC-9801RA | PC-9821As |
| `fast` | PC-9821As | PC-9821Ap |

The work folder must lie outside the collection. The emulators get copies only,
because some of them write into a disk image. A plan that hands them another
file is refused.

`prepare` takes a checksum of every original once. `check` compares them and
also names every original that has none, for example a disk that you added to
the plan later. It ends with exit code 1 in both cases; run `prepare` after
every change of the plan.

`pc98run` finds the other disks of a set by their file names, so version 1 gets
the copies under the original names. If two disks of a title have the same file
name, give one of them another one with `"name": "disk 2.d88"`.

## A title script

The script of title `t01` is `scripts/t01.scm` beside your plan:

```scheme
(yard 'floppy
  '((boot-device . fdd1) (media . ((floppy 0 "media/t01/1.d88") (floppy 1 "media/t01/2.d88"))))
  '((10 shot) (20 shot) (22 key return) (40 shot)))
```

The numbers are seconds of the emulated machine, so a run gives the same
pictures on every PC. All actions are listed at the top of `yard.scm`. The name
of a picture is its second, `0040.png`; another one within the same second is
`0040_2.png`.

## The result lines

Every run adds one line of JSON to `results.jsonl` in the work folder.

| Field | Meaning |
|---|---|
| `side`, `title` | `v1` or `neetan`, and the title id |
| `engine`, `version` | The emulator. Neetan names its version itself; for the others give it with `--engine-version` |
| `program` | SHA-256 of the emulator's program file, so that the build is certain even without a version |
| `launcher` | Only for `v1`: the version of `pc98run` |
| `settings` | The options of `pc98run`, or the speed and the machine of Neetan |
| `disks` | Name and SHA-256 of each disk in the machine, in order, taken before the run. Compare the two sides here: they must have run the same disks |
| `emulated_seconds` | Only Neetan can tell |
| `seconds`, `ended`, `cause` | Real time, exit code, and why a run ended early. `ended` is `null` when the program ran until the last event |
| `pictures`, `last`, `checksum` | All pictures; colours and drawn share of the last one; SHA-256 of its points |
| `level`, `state` | `null` and `"not judged"`: see below |

## Judging

The tools do not decide whether a picture is a title screen. A result line says
`"state": "not judged"` and gives the number of colours and the share of the
screen that is drawn; a black screen or a DOS message shows up at once in these
figures. Look at the pictures. A program or an AI agent may propose a level; a
person approves it.

## The scan

```
python3 scan/usage.py /path/to/collection usage.jsonl --processes 2
python3 scan/usage.py --count usage.jsonl
```

It only reads. It uses two processes at most and goes on where it stopped. Its
figures are lower limits: packed programs are named but not unpacked. What it
leaves out is listed at the top of the file.

## Tests

```
cd tests && python3 -m unittest
```

They need no disk image and no emulator; small scripts take their place. Tests
that need Pillow, Xvfb or ImageMagick are skipped without them. With
`NEETAN_AUTO` set, one more test starts `neetan-auto` on all three machines with
a boot disk that the test makes.
