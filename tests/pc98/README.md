# Tests of the PC-98 half

One command checks a milestone and prints **passed**, **failed** or **not
judged** for every line:

```
tests/pc98/run M0
tests/pc98/run M0 --line 4
tests/pc98/run --list
```

"Not judged" means: nobody can say it yet. A program is missing, a test was
left out, or a person has not approved a picture. It is never counted as
passed. The exit code is 0 when all lines passed, 1 when one failed, and 77
when none failed but some are not judged.

## What is here

| Place | Purpose |
|---|---|
| `run`, `milestones.json` | The command and its table: which checks belong to which line |
| `ci/clean.py` | Looks for parts that may never be here: original ROMs, font shapes and texts of NEC, foreign licences |
| `disks/` | Free test disks, built from source |
| `judge/` | Compares pictures with the ones that a person approved |
| `result.schema.json` | The form of one result line |
| `yardstick/` | Runs the same titles in version 1 and in Neetan; it has its own README |
| `tests/` | Tests of all of this |

You need Python 3.9 or newer, for the disks `nasm`, for the judge numpy and
Pillow. Some tests need more, and say so when they are left out: `mtools`,
`jsonschema`, `node`, and `neetan-auto`, which the yardstick's README tells how
to build.

```
cd tests/pc98/tests
NEETAN_AUTO=/path/of/neetan-auto python3 -m unittest
```

With `AXP98_EMULATOR=xnp21kai` as well, the free disks are also started in that
installed emulator, on a private screen, and compared with Neetan's pictures.

Set `AXP98_CAPPED` to a program that limits memory and time, and `run` puts it
in front of every part.

## The free test disks

```
python3 tests/pc98/disks/build.py /tmp/disks          # all
python3 tests/pc98/disks/build.py /tmp/disks text     # one
python3 tests/pc98/disks/build.py --list
```

They start on a PC-9801VX, a PC-9801RA and a PC-9821As, without DOS and without
any file of NEC. The images are not in the repository.

| Disk | What it shows |
|---|---|
| `text` | Text in all colours, Japanese characters; every key adds a line |
| `colour` | 16 colours, GRCG, 8 colours in 640 x 200, EGC; a key leads to the next picture |
| `input` | Typed characters, also Japanese; held keys, two joysticks, mouse |
| `sound` | 440 Hz from the FM part, the square wave part and the beeper; a count of the pictures |
| `drives-a`, `-b`, `-c` | What is in both drives, every change with its time, and a number that is written to the disk |
| `hard-310`, `-320`, `-4-17`, `-8-17` | Hard disks of four sizes. The disk says whether the machine counts heads and sectors as the image does |
| `blank` | An empty disk |
| `fault-...` | Disks that fail on purpose. The judge must not take one of them for a title |

## The judge

A program can compare pictures. It cannot know which picture is right. So a
person approves each picture once, and until then the result is "not judged".

**1. Propose.** Write a list of pictures, `proposals.json`:

```json
{"format": 1, "kind": "approve", "name": "Title screens", "items": [
  {"id": "1", "title": "t01", "screen": "title", "picture": "t01/0030.png",
   "leave_out": [[0, 380, 640, 400]], "proposal": "looks like the title"}]}
```

`screen` is `title`, `second` (a later screen), `after-change` (after a disk
change) or `after-load` (after loading a saved state). Optional: `crop`, the
place of the machine's picture inside a picture of a whole screen; `area`, the
only part to compare; `leave_out`, parts that move; `window`, the first and the
last second at which the picture may appear. A box is left, top, right, bottom.

**2. Ask.** `judge.py page proposals.json page.html` makes one page with all
pictures. Open it in a browser, answer, press the button, keep `answers.json`.

**3. Take over.** `judge.py approve proposals.json answers.json` asks once more
in the terminal. It refuses answers for a page whose pictures were changed.

**4. Judge.** `judge.py lines my/work/results.jsonl --goal L3 --out judged.jsonl`
fills in the lines of the yardstick. For emulators with a window add
`--area v1=319,96,959,496` (or the name of one engine); `judge.py area SCREEN REFERENCE` finds these
numbers. `judge.py against judged.jsonl neetan v1` compares two sides by what
both can show: a picture, the title screen, the second screen.

### Levels

| Level | Passed when | Our engine | Other emulators |
|---|---|---|---|
| L0 | no crash, no stopped processor, no reset loop | yes | the process lives |
| L1 | at least 3 colours, 2 % of the points drawn, for two seconds | yes | yes |
| L2 | no failure text (`judge/phrases.txt`), no DOS prompt | yes | not judged |
| L3 | an approved title screen appears | yes | yes |
| L4 | a twin run without the key gives another picture | yes | a second approved picture |
| L5 | a note, and something to hear, within 30 seconds | yes | not judged |
| L6 | the approved picture after a disk change | yes | yes |
| L7 | the approved picture after save, stop, start, load; originals unchanged | yes | yes |

`level` in a result line is the highest passed level without a failed one below
it. Nothing above L3 counts before the title screen itself has passed. `state`
compares with the `goal`.

### Two limits

Two pictures are the same screen when both limits hold:

- the mean colour difference, point by point, is at most 0.05 of the full range;
- the difference is at most a quarter of what the approved picture itself
  differs from an empty screen. This one is taken from the mean colours of
  cells of 8 x 16 points, the size of a character.

The first limit alone would be wrong for this kind of program. Many title
screens are nearly black, and a black screen is then only 0.01 away. The cells
are needed because every emulator has its own font: the same text then fills the
same cells, but hardly one point is the same.

The quarter comes from measured pictures. The same screen in two emulators had
at most 0.21, a title whose menu had opened 0.25, a wrong or half faded screen
at least 0.35, another title at least 0.55. These pictures and the first 60
pairs of the test below overlap, so that test is no independent proof. Two things are not seen: a few
characters that differ, and a title of which one line is still missing. Where
that matters, choose an `area` around it. In our own engine the text is also
read as characters.

### The judge is judged first

Before any count is used, a person labels 60 pairs of pictures: 20 failures, 20
good screens, 20 pictures of test programs. The list has `"kind": "sixty"`, and
every item has a `group` (`failure`, `good`, `program`), a `picture` and a
`reference`. The question is the same for all: do both show the same screen? No
failure may pass, and at least 57 of the 60 answers must be the same as the
judge's. `judge.py sixty` tells the result, and it is line 4 of M0.

## Your private folder

Pictures, results and checksums name the programs that you own. They stay in
`$AXP98_TEST_DATA`, or in `axp98-test` in your data folder
(`$XDG_DATA_HOME`, usually `.local/share`). The judge refuses to write them into
a project that is kept in git. For the lines with real titles, `run` reads `private.json` there:

```json
{"format": 1,
 "gate": ["t01", "t02"],
 "results": ["work/results.jsonl"],
 "sample": ["sample/results.jsonl"],
 "areas": {"v1": [319, 96, 959, 496]},
 "commands": {"M0.3": ["python3", "my-dry-run.py"]}}
```

`gate` holds the ids of the 14 gate titles. A command is a check of your own for
one part; `milestones.json` has the names. It ends with 0 for passed, 77 for not
judged, anything else for failed, and its last line is shown.

## Add a check

Add a part to a line in `milestones.json`:

| Key | Meaning |
|---|---|
| `tests`, `names` | Python tests: the folder, and modules, classes or single tests |
| `cargo`, `packages` | Rust tests with the private Rust: the folder, and crates (none: all) |
| `command` | Any program, from the top of the repository |
| `private` | A command in `private.json` |
| `own` | A function in `run` |
| `later` | Not possible yet, and why |

`needs` names a file. Without it the part is not judged.

## The clean check

```
python3 tests/pc98/ci/clean.py                        # this tree
python3 tests/pc98/ci/clean.py --commits main..HEAD   # every version of every file
python3 tests/pc98/ci/clean.py --program pc98play     # a finished program
```

`ci/known.json` holds only checksums and hashed pieces, so nothing can be made
from it. `ci/make_known.py` writes it anew from a checkout of Neetan. A finding
that a person has looked at goes into `ci/allowed.json` with a reason; original
ROMs, font shapes and drums can never be allowed.

The check for private things (names, folders, addresses) is the one of the Alpha
half, `alpha/tests/accept/privacy_scan.py`. If it lies elsewhere, name it in
`AXP98_PRIVACY_SCAN`. Further options for it go into `AXP98_PRIVACY_OPTIONS`.

## The result line

`result.schema.json` describes it (interface I6, format 1). It is one line of
JSON for one run. Unlike in the files of `pc98/contract`, a value that nobody
could find out is `null` here, for example the exact version of an installed
emulator: every line then has the same basic fields. `proposed` is what a
program thinks; it is never a result.
