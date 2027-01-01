# Disk images, patches, and a disk made from a folder

<!-- axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later. -->

Programs for the PC-98 come as floppy and hard-disk images in about a dozen forms, or as a plain folder. The engine
reads six of these forms. This crate turns everything else into one of the six, makes a hard disk from a folder, brings
changed files back, and applies patches.

**No file that it opens is ever changed.** Every file is treated as if somebody had made it to do harm: the answer is a
value or one plain sentence, never a crash, an endless loop or a gigantic use of memory.

| What | Where |
|---|---|
| Open an image, sum its sectors, hand it to an engine | `Image` in `src/open.rs`; the forms in `src/forms.rs`, `src/hard_disk.rs` |
| Sectors, marks and tracks of a floppy | `src/floppy.rs` |
| Read files from a DOS disk | `src/fat.rs` |
| A hard disk from a folder, and back | `src/volume.rs`, names in `src/names.rs` |
| IPS and BPS patches | `src/patch.rs` |
| The one table between Unicode and Shift-JIS | `src/sjis.rs`, `src/rows.txt` |

It uses only `pc98-contract`. **No crate from outside is needed**, so there is no other licence to check.

## Try it

In the folder `pc98`:

    media/tools/check.sh                       every test
    tools/private-rust.sh run cargo doc --no-deps --open -p pc98-media
    tools/private-rust.sh run cargo run -p pc98-media -- help

The program `pc98-media` shows what an image is, lists its files, converts it, applies a patch, and makes a disk from a
folder. It never replaces a file that is already there.

## Forms of an image

| Form | Endings | Goes to the engine as |
|---|---|---|
| D88, also up to 64 disks in one file | `.d88` `.88d` `.d98` `.98d` `.d77` `.d68` | D88; from a file with several disks, the one that is asked for |
| Plain sectors | `.hdm` `.xdf` `.tfd` `.dup` `.2hd` `.img` `.ima` `.bin` `.flp` `.dsk`, sometimes `.fdi` `.fdd` `.dcp` `.dcu` | HDM for 1.2 MB, otherwise D88 |
| Anex86 floppy | `.fdi` | FDI, without extra bytes at the end |
| T98-Next floppy, revisions 0 and 1 | `.nfd` | NFD |
| Virtual98 floppy | `.fdd` | HDM or D88 |
| DCP and DCU | `.dcp` `.dcu` | HDM or D88 |
| FIM and DIP | `.fim` `.dip` | HDM or D88 |
| N88-BASIC floppy | `.hdb` | D88 |
| Index with a second file | `.2hd` and `.dat` | HDM or D88 |
| Anex86 hard disk | `.hdi` | HDI |
| T98-Next hard disk | `.nhd` | NHD |
| T98 hard disk | `.thd` | HDI |

A disk becomes HDM only when nothing gets lost: every track has the eight usual sectors, all good, all in place. Tracks
behind the 77th cylinder may be there when they are only formatted; they are left out. Otherwise the disk becomes D88,
which keeps unusual numbers, sizes and marks. What NFD knows beyond that (several readings of one sector) stays in the
NFD, which the engine reads itself. A D88 has room for 82 cylinders. An FDI can have up to 86: the engine gets it as it
is, but `pc98-media convert` refuses to make a D88 from it when there are sectors behind the 82nd.

Packed floppies (FIX, VFL, SLF), CD images, SCSI disks and archives are named in the message and refused. So is a file
that is cut short, and one with more than 64 disks. A D88 track may claim more sectors than any disk can hold; those
are left out, as in `pc98run`.

### The sum of the sectors

`Image::sector_sum` is the `sectors_sha256` of a manifest. The same disk has the same sum in every form. The rule is
the one of `pc98run` (`manifest.sector_sum`), and `tools/compare_sums.py` compares the two for a folder of images. They
differ in three places, and there this crate is right:

- **DCP and DCU:** many of these files hold every track, although their list marks only some. The length of the file
  tells. `pc98run` 0.2.0 still takes the wrong tracks from the middle of the disk on, also when it converts it.
- **FIM with an N88-BASIC disk:** the first track is only half as long as its place. When the rest is filled with
  something else than zeros, `pc98run` counts it as data.
- **2HD with a `.dat`:** `pc98run` does not read it.

`pc98run` also reads an FDI that is cut short. The engine refuses it, and so does this crate.

## A disk from a folder

`volume::build` makes an HDI in memory. The folder is only read.

- **Size.** Up to 40 MB with free space (4 MB if nothing else is asked for) it is the smallest of the seven disks that
  every model knows, with sectors of 256 bytes. Above that it has sectors of 512 bytes, 8 heads and 17 sectors, for the
  PC-9821. The limit is 512 MB.
- **Layout.** As NEC's FORMAT writes it: one DOS part from cylinder 1, the last cylinder unused, FAT12 on the small
  disks and FAT16 on the large ones, and NEC's steps for clusters and for the first folder. The first sector is empty,
  so the disk cannot be started; the built-in DOS runs instead.
- **Names** become capital letters, eight characters and an ending of three, in Shift-JIS. A character that DOS does
  not allow or Shift-JIS does not have becomes `_`. A name that is too long is cut. When several become the same, they
  get `~1`, `~2`. A file whose name fits as it is keeps it, because programs look for it. Only when the table says that
  a program knows the file by another name, it gets that one.
- **Left out** and named in the answer: links, devices, files that cannot be read.
- **Files of our own**, for example the start file, are only on the disk and never come back into the folder.

**The way back.** `State::changes` compares the disk with what went in and gives a list: what is gone, new folders,
written files. It changes nothing, so another part can carry the list out and call `State::done` for each. `Folder::take`
does it alone:

- A file is written under another name, flushed to the disk, and renamed.
- **Nothing is deleted.** What a program deletes moves to the history. So does a file that somebody else changed in the
  meantime, and one that suddenly is empty.
- When the file system contradicts itself, a program is in the middle of writing. Then nothing happens and the caller
  asks again later.
- What does not work is reported and tried again the next time.

**The table of names** is a JSON file with every name that cannot be told from the other one: long names, small letters,
and names that a program made although DOS does not allow them, for example `MY SAVE.DAT` with a space, or one with
characters that the user drew. So a program finds each file again under the name that it used.

Keep the table. `State::of_image` and `pc98-media take-back` need the one that belongs to the disk, and the program
refuses to work without it. With a wrong one, `readme.txt` in the folder would not be found for README.TXT on the disk:
a second file would come beside it, and a deleted file would stay. A caller that keeps `Built::state` in memory needs no
table until the next start. For a disk that was packed without `--names`, pack the same folder once more with it, before
anything in the folder changes: the names are the same, and now there is a table.

    {"format": 1, "names": [{"file": "saves/my long name.dat", "dos": "MY_LONG_.DAT"}]}

`file` is the path in the folder. `dos` is the last name in DOS; a character that would not come back the same is
written as its bytes, for example `<EB9F>`. The table is written under another name first; when a crash leaves such a
file (`.axp98-NUMBER.part`), it is in nobody's way and can be deleted.

## Patches

`patch::apply` gives a new file. A BPS patch knows its original: a wrong file, and one that is already patched, are
refused with a sentence that says which of the two it is. An IPS patch cannot know that; `Patched::checked` is false
then, and the user should read it. `Patched::changed` says whether anything is different at all.

## Shift-JIS

`src/rows.txt` has the characters, one row on each line. `tools/make_rows.py` makes it from Python's codec for code page
932 and can compare it with the C library. The extension kanji are written with the codes that a PC-98 has (ED40h to
EEFCh), not with those that Windows prefers. Both ways of writing the wave dash and similar signs are understood.

## Tests

| What | How |
|---|---|
| The same disk in every form, unusual disks, borders | `tests/forms.rs`, with images that the test makes itself |
| A folder in and out; changes, deletions, links, other programs; names from any bytes | `tests/volume.rs` |
| Damaged files: 150 rounds for each form in every run, with limits for memory and time | `tests/damage.rs`; it says how to run more |
| The program | `tests/program.rs` |
| mtools, 7-Zip and fsck.fat read the disk; mtools changes it; Flips makes and applies patches | `tools/compare_tools.sh` |
| The sums against `pc98run`, for your own images | `tools/compare_sums.py` |

The disk and file system code of Neetan has read the images that this crate makes, and changed files on them, in a check
by hand that is not part of the repository.

Not tested: a program that runs from such a disk, a real NEC DOS that reads it, and a real PC-98.

## Where the knowledge comes from

All code here is our own. None of these forms has an official description. The layouts were learned from
[Neko Project II kai](https://github.com/AZO234/NP2kai) (AZO and contributors, MIT licence) through `pc98run`, from
[Neetan](https://github.com/neetandev/neetan) (Nils Hasenbanck, BSD-3-Clause), which also measured what NEC's FORMAT
writes, and by looking at images. The order of the half-width characters in rows 9 to 11 was read in
[PC98_Open_BIOS](https://github.com/Elrinth/PC98_Open_BIOS) (Elrinth, 0BSD). The table of characters comes from
[Python](https://www.python.org/) (PSF licence). BPS is a public format by Near (byuu).
