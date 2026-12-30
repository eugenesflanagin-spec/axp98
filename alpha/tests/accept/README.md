# Milestone tests for the Alpha half

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

**Only a result file counts.** What a builder reports is repeated here by somebody else, from the commits, in a build and a Windows folder of its own. A part that cannot be tested is written down as skipped, never as passed.

## Running it

```
export AXP98_JUDGE=/a/folder/with/10/GB       # sources, builds, results, pictures
export AXP98_WINE_GIT=/path/to/patched/wine   # git tree; AXP98_WINE_REF names the commit
export AXP98_TOOLCHAIN=/path/to/alpha/compiler
export AXP98_PROGRAMS=/path/to/unpacked/discs # your own Alpha programs, only read
./prepare.sh                                  # exports the commits and builds, 15 to 60 minutes
./originals.sh DISC_IMAGE $AXP98_JUDGE/originals   # M7 and M8: programs from your own NT 4.0 disc, both processors
./m03.sh                                      # any milestone; the result is $AXP98_JUDGE/results/m03.json
```

`AXP98_CAPPED` can name a program that limits memory and time, `AXP98_LOCK` a lock file for heavy commands, `JOBS` the compile jobs.

Needed: bubblewrap, Python 3 with Pillow, Xvfb, metacity, xdotool, xprop, xclip, fontconfig, ImageMagick, 7z, what Wine needs to compile, and for M0 qemu-alpha.

## Exit code and result

| Code | Word | Meaning |
| --- | --- | --- |
| 0 | `passed` | every part of the milestone was tested and is right |
| 1 | `failed` | at least one check failed, or the script did not come to its end |
| 77 | `skipped` | nothing failed, but at least one part was not tested. **The milestone is not reached.** |

`mNN.json` has:

| Field | Content |
| --- | --- |
| `result`, `exit`, `counts` | as above, and the number of checks of each kind |
| `versions` | commits of Wine, axp98 and of these scripts, Wine version, kernel, processors |
| `inputs` | each program that was started: name, SHA-256, size, machine (0x184 = Alpha, 0x14c = i386) |
| `checks` | `id`, `text`, `result`, `detail`, `ms` |
| `values` | measured numbers that are not judged |
| `place` | where the windows were |

The files have no path, user name or computer name in them. Pictures and logs stay in `$AXP98_JUDGE/out`; they show programs of other makers and are not published.

## The scripts

| Script | Judges | Comparison |
| --- | --- | --- |
| `m00.sh` | engine without Wine | qemu-alpha, tools of the PC |
| `m03.sh` | fresh Windows folder, a program with only `ntdll`, a moved DLL | i386 build of the same source |
| `m04.sh` | the builder's scripts `console.sh` and `system.sh`; original `cat`, `wc`, `sleep`, `wait`; your own `msvcrt.dll`; every program without relocations at its own address | our test tool `axprun`, byte for byte |
| `m05.sh` | message box of our own program | i386 build |
| `m07.sh` | original `winver` and `winmine` | the original i386 program in the same Wine, pixel by pixel |
| `m08.sh` | original `calc`, `notepad`, `freecell`, `sol`, `clock`, `charmap`, and `cmd` with a script | the same |
| `m09.sh` | the builder's tests for threads, faults, unwinding, C++ exceptions and the C library | i386 build of the same source (threads) |

For `sol` and `clock` both programs get the same date and time, so that they deal the same cards and show the same time. M3 makes the Windows folder (prefix); every other script works on its own copy of it, so run `m03.sh` first.

What to know when you read the results:

- `winmine` for Alpha draws two lines more than the i386 program, beside its smiley. The cause is in the original program: it takes the edge of a frame from the frame before. The script compares that strip separately and allows only these two lines.
- `charmap` goes through all fonts of the PC when it starts. With thousands of fonts the Alpha program needs minutes until its window appears. The time is in `values`. M8 needs up to 10 minutes then; give `AXP98_CAPPED` enough time (`CAP_TIME=1200`).
- `AXP98_CLICK_MINUTES=30 ./m07.sh` is the long run of M7. Without it one minute is played, and the long run is reported as skipped.

## Tests of the tests

```
python3 selftest.py              # planted faults: each must be reported as failed; missing programs: skipped
python3 test_privacy_scan.py
python3 test_separation.py
```

## Privacy scan

`privacy_scan.py` belongs to both halves of axp98, Alpha and PC-98. **Nothing is pushed before it has run.**

```
python3 privacy_scan.py --words PRIVATE_WORDS BRANCH                  # new commits of a branch
python3 privacy_scan.py --all main                                    # everything
python3 privacy_scan.py --repo WINE --base 'wine-12.0-rc3^{}' BRANCH  # our commits on a foreign project
python3 privacy_scan.py --folder UNPACKED_PACKAGE
python3 privacy_scan.py --titles TITLES --titles-allowed pc98run/README.md BRANCH     # PC-98 half
```

- It reads every version of every file, commit messages, names, tags, archives, PDF files, and the text in pictures.
- It looks for home folders, names and serial numbers of this PC, private words, mail and network addresses, secrets, programs, fonts, disk images, long tables of bytes, copyright lines of Microsoft and NEC, and titles of a private collection.
- The private words and titles are in files outside the repository. The report says where something is, not what it is. `--show` shows it.
- A computer name can look like a piece of a hexadecimal number, for example `x7e`. Numbers such as `0x...` and character codes such as `\x..` are left out.
- Pictures, programs and byte tables are always reported. A person looks at them and writes a line with the reason into `privacy-allow.txt`. Private words, titles, home folders and secrets cannot be allowed.
- Exit code 77: nothing was found, but a file could not be read. That is not a pass.

## Separation check

`separation.py run -- COMMAND` lists the user's own Wine, Proton, Steam, Lutris, Bottles, Heroic, CrossOver and file type settings before and after a command, and compares. `--read-only` gives the command these folders without the right to write. The list with names stays private; the JSON result has only numbers.
