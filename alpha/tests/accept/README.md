# Milestone tests for the Alpha half

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

**Only a result file counts.** What a builder reports is repeated here by somebody else, from the commits, in a build and a Windows folder of its own. A part that cannot be tested is written down as skipped, never as passed. A result is only stored when these scripts themselves are committed, because nobody could repeat it otherwise.

## Running it

```
cd alpha/tests/accept
export AXP98_JUDGE=/a/folder/with/10/GB       # sources, builds, results, pictures
export AXP98_WINE_GIT=/path/to/wine           # a git clone of Wine that has the version wine-12.0-rc3
export AXP98_TOOLCHAIN=/path/to/alpha/compiler
export AXP98_PROGRAMS=/path/to/unpacked/discs # your own Alpha programs, only read
./prepare.sh                                  # exports the commits, applies the patches and builds, 15 to 60 minutes
./originals.sh DISC_IMAGE $AXP98_JUDGE/originals   # M7 and M8: programs from your own NT 4.0 disc, both processors
./m03.sh                                      # first; then any other. The result is $AXP98_JUDGE/results/m03.json
```

`AXP98_WINE_GIT` is the clone from step 3 of [the build](../../wine/README.md#3-get-wine-and-apply-the-patches), or a fresh one. It makes no difference whether the patches are applied in its files: `prepare.sh` takes the unchanged version out of its history and applies the patches of the axp98 commit that is judged. The compiler is that of step 2. `AXP98_REF` names another axp98 commit than the newest one. If you develop the patches in a git tree of Wine, `AXP98_WINE_REF` names the commit there that is judged instead.

`DISC_IMAGE` is an image file of a Windows NT 4.0 disc with the folders `ALPHA` and `I386`.

**Your own programs.** `AXP98_PROGRAMS` is a folder with the unpacked files of your discs for Alpha. The folders in it may have any name; the scripts find the programs themselves. Files that the disc has in compressed form (`.EX_`) must be expanded. What is not there is reported as skipped:

| Used by | Program | How it is found |
| --- | --- | --- |
| `m00.sh`, `m04.sh` | `CAT.EXE`, `WC.EXE`, `SLEEP.EXE`, `WAIT.EXE` of the Windows NT 4.0 Resource Kit | Alpha programs in folders called `FILEBAT` and `COMPDIAG` |
| `m04.sh` | every Alpha program without relocations | from the header of each file |
| `m07.sh` | `winver.exe` of Windows 2000 | Alpha program with version 5.0; the newest one |

`AXP98_CAPPED` can name a program that limits memory and time. `AXP98_LOCK` can name a lock file: `prepare.sh` and the milestone scripts then wait until no other command holds it. Do not start them with `flock` and the same file as well, because they would wait for themselves. `JOBS` is the number of compile jobs.

Needed: bubblewrap, Python 3 with Pillow, Xvfb, metacity, xdotool, xprop, xclip, fontconfig, ImageMagick, 7z, what Wine needs to compile, and for M0 qemu-alpha.

## Exit code and result

| Code | Word | Meaning |
| --- | --- | --- |
| 0 | `passed` | every part of the milestone was tested and is right |
| 1 | `failed` | at least one check failed, or the script did not come to its end |
| 77 | `skipped` | nothing failed, but at least one part was not tested. **The milestone is not reached.** |
| 2 | no result | wrong use, for example a setting of 0 minutes, or scripts with changes that are not committed |

`mNN.json` has:

| Field | Content |
| --- | --- |
| `result`, `exit`, `counts` | as above, and the number of checks of each kind |
| `versions` | commits of Wine, axp98 and of these scripts, Wine version, kernel, processors |
| `inputs` | each program that was started: name, SHA-256, size, machine (0x184 = Alpha, 0x14c = i386) |
| `checks` | `id`, `text`, `result`, `detail`, `ms` |
| `values` | measured numbers that are not judged |
| `pictures` | SHA-256 of each picture in `$AXP98_JUDGE/out/mNN`, so that you can see whether it belongs to this result |
| `place` | where the windows were |

The files have no path, user name or computer name in them. Pictures and logs stay in `$AXP98_JUDGE/out`; they show programs of other makers and are not published.

`mNN.sh --out FOLDER` is a trial: its result goes to `FOLDER`, and its pictures and logs to `$AXP98_JUDGE/out/trial/mNN`. The stored results and their pictures stay as they are. `selftest.py` works this way.

## The scripts

| Script | Judges | Comparison |
| --- | --- | --- |
| `m00.sh` | engine without Wine | qemu-alpha, tools of the PC |
| `m03.sh` | fresh Windows folder, a program with only `ntdll`, a moved DLL | i386 build of the same source |
| `m04.sh` | the builder's scripts `console.sh`, `system.sh`, `libs.sh` and `rules.sh`; original `cat`, `wc`, `sleep`, `wait`; your own `msvcrt.dll`; every program without relocations at its own address | our test tool `axprun`, byte for byte |
| `m05.sh` | message box of our own program | i386 build |
| `m07.sh` | original `winver` and `winmine` | the original i386 program in the same Wine, pixel by pixel |
| `m08.sh` | original `calc`, `notepad`, `freecell`, `sol`, `clock`, `charmap`, and `cmd` with a script | the same |
| `m09.sh` | the builder's tests for threads, faults, unwinding, C++ exceptions and the C library | i386 build of the same source (threads) |

For `sol` and `clock` both programs get the same date and time, so that they deal the same cards and show the same time. M3 makes the Windows folder (prefix); every other script works on its own copy of it, so run `m03.sh` first.

**Results of 31 December 2026,** on one PC, with a fresh build from the public patches. No check failed. **No milestone is reached completely,** because each has parts for which there is no test yet or which this build does not have:

| Milestone | Passed | Failed | Skipped | What was not tested |
| --- | --- | --- | --- | --- |
| M0 | 6 | 0 | 1 | the header `axp_abi.h`, which does not exist yet |
| M3 | 4 | 0 | 1 | registers and stack limits at the start of a program |
| M4 | 17 | 0 | 2 | the video part of `libs.sh`; Wine's own tests of `msvcrt` |
| M5 | 9 | 0 | 5 | windows of our own with menus, keys and timers, foreign keyboards, Wayland, Wine's own tests |
| M7 | 35 | 0 | 4 | 30 minutes of clicking, the i386 `winver` of Windows 2000, Wayland, an X11 desktop |
| M8 | 69 | 0 | 4 | double-click, printing, scaling, a second monitor, sound, Japanese input, two programs at once, the separation in a real session |
| M9 | 8 | 0 | 2 | one thread for each core, original C++ programs |

What to know when you read the results:

- `winmine` for Alpha draws the frames of its smiley and its clock differently from the i386 program: the upper and lower lines are too long, and the right edge is missing. The cause is in the original program: it takes the edge of a frame from the frame before. The script draws the same lines into the i386 picture and then allows no other pixel to differ.
- Each comparison also checks that the program beside the Alpha program is really the i386 one.
- `charmap` goes through all fonts of the PC when it starts. With thousands of fonts the Alpha program needs minutes until its window appears. The time is in `values`. M8 needs up to 10 minutes then; give `AXP98_CAPPED` enough time (`CAP_TIME=1200`).
- `AXP98_CLICK_MINUTES=30 ./m07.sh` is the long run of M7. Without it one minute is played, and the long run is reported as skipped.

## Tests of the tests

```
python3 selftest.py              # planted faults: each must be reported as failed; missing programs: skipped
python3 test_accept.py           # settings, search for programs, places of the results; needs no Wine
python3 test_privacy_scan.py
python3 test_separation.py
```

## Privacy scan

`privacy_scan.py` belongs to both halves of axp98, Alpha and PC-98. **Nothing is pushed before it has run.**

```
python3 privacy_scan.py --words PRIVATE_WORDS BRANCH                  # new commits of a branch, not yet public
python3 privacy_scan.py --all main                                    # everything
python3 privacy_scan.py --repo WINE --base 'wine-12.0-rc3^{}' BRANCH  # our commits on a foreign project
python3 privacy_scan.py --folder UNPACKED_PACKAGE
python3 privacy_scan.py --titles TITLES --titles-allowed pc98run/README.md BRANCH     # PC-98 half
```

- It reads every version of every file, commit messages, names, tags and who made them, archives, PDF files, and the text in pictures.
- It looks for home folders, names and serial numbers of this PC, private words, mail and network addresses, secrets, programs, fonts, disk images, long tables of bytes, copyright lines of Microsoft and NEC, and titles of a private collection.
- A home folder is found with `/` and with `\`, as Wine shows it, without the first slash, as `~name`, and as a folder in a package or archive.
- The private words and titles are in files outside the repository. The report says where something is, not what it is. `--show` shows it. Keep the JSON result private while it has findings: the key of a short word can be guessed.
- A computer name can look like a piece of a hexadecimal number, for example `x7e`. Numbers such as `0x...` and character codes such as `\x..` are left out, but only where no path can be meant: `C:\` or `\\` before the name makes it a finding.

Two rules mean that a person has to look, because the program cannot decide:

| Rule | Meaning | When it is harmless |
| --- | --- | --- |
| `word-part` | a private word inside a longer word, or where it can also be a character code | a line in a private `--allow` file |
| `title-word` | a title that is one short word, or a short title written together | write the ordinary word into a private text, and name that text with `--titles-allowed` |

How titles are found: capital letters, spaces, `_`, `-`, and wide or narrow letters make no difference. A title is found when it is written together, in a file name, and inside a Japanese sentence. Not found: a title of one or two letters (the report says how many there are), one that is glued to other small letters (`mymoongarden`), one with a spelling mistake, and titles in the data of programs and saved states.

- Pictures, programs and byte tables are always reported. A person looks at them and writes a line with the reason into `privacy-allow.txt`. Private words, titles, home folders and secrets cannot be allowed there.
- Our own tests lay files straight into a made-up home folder, where a name would stand. The exact names of these files are in the list `MADE_UP` of the script, so they are no finding. A name that only begins like one of them is.
- Without `--all` only commits are read that are not public yet. If there are none, no file was read. The scan says so and ends with 77, not with "clean".
- Exit code 77: nothing was found, but a file could not be read, or there was nothing to read. That is not a pass. Exit code 2: the scan did not run or broke off. There is no result then.

## Separation check

`separation.py run -- COMMAND` lists the user's own Wine, Proton, Steam, Lutris, Bottles, Heroic, CrossOver and file type settings before and after a command, and compares. `--read-only` gives the command these folders without the right to write. The list with names stays private; the JSON result has only numbers.

Steam, CrossOver, Heroic, Lutris and Bottles can have their Windows folders on any disk. The check reads their settings and watches those folders, too. A Windows folder that you made yourself at another place is not known to it: name it with `--watch`.

It ends with 77 when nothing changed but the command itself ended with 77, as every milestone script does that skipped a part: what was skipped was not watched either.
