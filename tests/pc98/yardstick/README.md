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
because some of them write into a disk image.

## A title script

The script of title `t01` is `scripts/t01.scm` beside your plan:

```scheme
(yard 'floppy
  '((boot-device . fdd1) (media . ((floppy 0 "media/t01/1.d88") (floppy 1 "media/t01/2.d88"))))
  '((10 shot) (20 shot) (22 key return) (40 shot)))
```

The numbers are seconds of the emulated machine, so a run gives the same
pictures on every PC. All actions are listed at the top of `yard.scm`.

## Judging

The tools do not decide whether a picture is a title screen. A result line says
`"level": "not judged"` and gives the number of colours and the share of the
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

They need no disk image and no emulator. With `NEETAN_AUTO` set, one more test
starts `neetan-auto` on all three machines with a boot disk that the test makes.
