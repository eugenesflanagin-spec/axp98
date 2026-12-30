# axp98 guide

First edition, 30 December 2026. This is also the day on which the project began.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU Lesser General Public License, version 2.1 or later.

> **Read this first:** axp98 is not ready for everyday use, and there is nothing to install. What exists today are single parts and the tests for them. The Alpha half can run its own three test programs and some small original tools without windows. The PC-98 half can tell you what kind of file a disk image or a program is. No game and no program with windows has been run yet. [Chapter 2](#2-what-works-today) says exactly what works. Everything else is marked **Not available yet** in this guide.

<!-- contents: start (build_guide.py makes its own list, with page numbers, for the PDF) -->
## Contents

- [How to read this guide](#how-to-read-this-guide)
1. [In plain words: what this is and what it is not](#1-in-plain-words-what-this-is-and-what-it-is-not)
2. [What works today](#2-what-works-today)
3. [The two old computers](#3-the-two-old-computers)
4. [How axp98 runs their programs](#4-how-axp98-runs-their-programs)
5. [What you need, and what you do not need](#5-what-you-need-and-what-you-do-not-need)
6. [Using it: PC-98 programs](#6-using-it-pc-98-programs)
7. [Using it: Alpha programs](#7-using-it-alpha-programs)
8. [Settings, including processor cores](#8-settings-including-processor-cores)
9. [Your files and saves](#9-your-files-and-saves)
10. [Troubleshooting, questions and answers](#10-troubleshooting-questions-and-answers)
11. [Building it from source and running the tests](#11-building-it-from-source-and-running-the-tests)
12. [Reporting a problem or helping](#12-reporting-a-problem-or-helping)
13. [Glossary, A to Z](#13-glossary-a-to-z)
14. [Credits and licence](#14-credits-and-licence)
<!-- contents: end -->

## How to read this guide

**In plain words:** every chapter starts with a short paragraph like this one. If that is all you want to know, go on to the next chapter. After it come the details, and then the choices you have, with a note on when you would change them.

| You see | It means |
|-------|--------------------|
| a word in thick letters, such as **BIOS** | The word is explained in the glossary, [chapter 13](#13-glossary-a-to-z). In the PDF you can click it to go there. Thick words that end with a colon, a question mark or a full stop are small headings or important remarks. |
| `grey letters` | Something you type, a file name, or text that a program prints. In examples, `$` stands for the place where you type. Do not type the `$` itself. |
| **Not available yet** | Do not rely on it. Either the feature does not exist and the text only says what is planned, or it is written but there is no test that shows it working. |
| `MYPC`, `~/Games` | Made-up examples of a computer name and a folder. `~` stands for your own home folder. |

This guide only says that something works if it was tested. Chapter 2 names the test and the date.

## 1. In plain words: what this is and what it is not

**In plain words:** some old programs were made for computers that hardly anyone has today. axp98 is a project whose aim is to open such programs on an ordinary **Linux** PC, each in its own window, like any other program. You should not have to set up an imitation of the whole old computer first. That is the goal. It is not reached yet.

axp98 has two halves:

1. **Alpha** programs. These are Windows programs made for computers with the Alpha **processor** from **DEC** (Digital Equipment Corporation). The processor is the chip that carries out a program's **instructions**, one small step after the other. The programs need **Windows NT**, the version of Windows for offices that came out in 1993, or its successor Windows 2000.
2. **PC-98** programs and games. The PC-98 was a family of personal computers made by **NEC** (Nippon Electric Company) and sold mainly in Japan.

Both are meant to run on a PC with an **x86-64** processor. That is the kind of processor from Intel or AMD that is in almost every desktop PC today.

The name joins **AXP**, an old short name for the Alpha processor, and PC-98.

### 1.1 What axp98 is not

- **Not finished:** it cannot open programs with windows or games today. See [chapter 2](#2-what-works-today).
- **Not a whole Alpha computer:** you will not be able to install Windows NT or another system in it. It is meant to run single programs.
- **Not a collection of programs:** it contains no games, no parts of Windows and nothing else that belongs to someone else. You must use your own copies.
- **Not for every Alpha program:** it is meant for Windows programs only, not for programs made for other systems that ran on Alpha computers, such as OpenVMS, Tru64 UNIX or Linux.
- **Not an official product:** axp98 is an independent project. It is not connected with or endorsed by NEC, Microsoft, HP (the later owner of DEC) or **Wine**, the free project that lets Windows programs run on Linux.

### 1.2 Who this guide is for

It is for people who enjoy old computers and want to know what axp98 can do. You do not need to be a programmer. Some chapters show commands to type, mainly [chapter 6](#6-using-it-pc-98-programs) and [chapter 11](#11-building-it-from-source-and-running-the-tests). Every one is explained.

## 2. What works today

**In plain words:** the part that carries out Alpha instructions is called the **engine**. It exists and passes all its tests. It can run three tiny test programs and some small original tools that only print text. Programs with windows do not run yet. On the PC-98 side, `pc98run` can tell you what a file is and show what it would do with it. It has not been tested with a real emulator or a real game yet.

The words in the column "State" have a fixed meaning:

- **Works:** it does what it should, and you can try it as soon as it is published. [Chapter 6](#6-using-it-pc-98-programs) and [chapter 11](#11-building-it-from-source-and-running-the-tests) show how.
- **Works in some cases:** some attempts succeed and others do not. The table says how many.
- **Works as a part:** the part does its own job correctly in tests. It is not enough to run a program of yours.
- **Not available yet:** do not rely on it. "Planned" means that nothing is finished and work may not have begun. "Written, not tested" means that the code is there, but no test shows that it works.
- **Not planned:** nobody intends to make it at present.

### 2.1 The table

| Feature | State | How it was tested | Date |
|---------------|---------|--------------------|------|
| Alpha: the project's own three test programs, in a **terminal** (a window in which you type commands) | Works | Each program was placed at two different memory addresses and had to print exactly the right text. 6 runs, 0 wrong. | 2026-12-30 |
| Alpha: small original command-line tools from the 1990s, in a terminal | Works in some cases | 11 tools were tried once each. 4 gave the right result: they showed a text file, counted its words, waited for two seconds, and showed the date and time. 4 more ran to their end, but their result was not checked. 3 stopped with a message. | 2026-12-30 |
| Alpha: single functions from original Windows library files | Works as a part | 12,668 checks with files named `msvcrt.dll` and `crtdll.dll` for Alpha. 0 wrong. | 2026-12-30 |
| Alpha: reading a Windows NT program file and placing it in memory | Works as a part | 20,193 checks with good, damaged and cut-off files. 0 wrong. Files of the wrong kind are refused with a message ([10.1](#101-troubleshooting-table)). | 2026-12-30 |
| Alpha: instructions for whole numbers, memory and jumps | Works as a part | 287 tests with results worked out from the Alpha manual, 164,196 further checks, and 193,204 random cases compared with **QEMU**, another program that knows the Alpha processor. 0 wrong. | 2026-12-30 |
| Alpha: calculations with fractions (**floating point**) | Works as a part | 184 cases worked out by hand and 1,000,000 random ones, compared with an exact calculation. 0 wrong. | 2026-12-30 |
| Alpha: two **threads** (lines of work) at once, calls to PC code and back, stopping cleanly at an error | Works as a part | 3,507 checks, 0 wrong. | 2026-12-30 |
| Alpha: showing instructions as readable text, for developers | Works as a part | 663 instruction forms and 8,832 code numbers, 0 wrong. | 2026-12-30 |
| Alpha: opening programs with windows and menus | Not available yet (planned) | No test | - |
| Alpha: faster running by translating instructions in advance | Not available yet (planned) | No test | - |
| Alpha: programs for the **64-bit** test version of Windows | Not planned | A file marked as this kind is refused with a message. | 2026-12-30 |
| PC-98: telling what a **disk image** (a file that holds a whole disk) or a program is, with `pc98run --info` | Works | 23 tests with small disk images and programs made for the purpose, some of them damaged on purpose. 0 wrong. | 2026-12-30 |
| PC-98: showing what would be done, without doing it, with `pc98run --dry-run` | Works | Tried by hand with five small examples made for this guide. The plan was shown, nothing was started and no file was written. | 2026-12-30 |
| PC-98: finding all disks of a game, making private copies, keeping the originals unchanged | Works as a part | 25 tests. Small stand-in programs took the place of the emulators. 0 wrong. | 2026-12-30 |
| PC-98: running programs and games, with picture, sound and saves | Not available yet (written, not tested) | No test with a real emulator | - |
| PC-98: Windows programs made for the PC-98 | Not available yet (planned) | No test. `pc98run` recognises a Windows program but does not start it. | - |
| Both: installing, menu entries, opening with a double-click | Not available yet (planned) | No test. The first files for it exist in the PC-98 half, but nothing installs them. | - |

**Where these results come from:** all tests in the table were run for this guide on one x86-64 Linux PC. The **compiler**, the tool that turns the project's text files into programs, was **GCC** 16.2.1. Python was version 3.14.10 and QEMU version 11.2.0. The Alpha engine and the tool for small programs are in the main version of the project (state `07c124d`). The larger Alpha test and `pc98run` were on two **branches**, `alpha-test` (state `a611fb3`) and `pc98run` (state `23e0ab5`). A branch is a separate line of work that has not been added to the main version yet.

**Not published yet:** on 2026-12-30, these two branches were not on the project page. Until they are, you cannot try `pc98run` and the three test programs yourself.

### 2.2 What these tests do not show

- **Real programs were hardly tried.** On the Alpha side, only the 11 small tools in the table were tried for this guide. On the PC-98 side, every program and disk in the tests was made for testing. Real ones are bigger and do more surprising things.
- **`pc98run --info` can be wrong.** How often it is right with real old disks has not been counted.
- **Only two threads were tested at a time.**
- **Speed was not measured.**
- **Only one PC was used.** Other Linux systems and other processors have not been tried.

## 3. The two old computers

**In plain words:** an Alpha computer ran Windows, but its processor spoke a different language from a PC. A PC-98 is the opposite case: its processor is a close relative of today's, but nearly everything around the processor was different.

### 3.1 DEC Alpha computers

DEC brought out the Alpha processor in 1992. It worked with 64 bits at a time when most PCs worked with 16 or 32, and it was one of the fastest processors of its day. It was used in workstations and servers.

Microsoft made Windows NT for several kinds of processor, and Alpha was one of them. Software makers had to prepare a separate Alpha version of each program. The last version of Windows sold for Alpha was Windows NT 4.0. Work on Windows 2000 for Alpha was stopped in 1999, before it was finished, so only test versions of it exist.

**Why the programs do not run by themselves:** a program file is a long list of numbered instructions. Each kind of processor has its own list of numbers. The number that means "add" on an Alpha means something else, or nothing at all, on an x86-64 processor. Someone has to carry out the Alpha instructions for it.

### 3.2 NEC PC-98 computers

The first model, the PC-9801, came out in 1982. Later came the **PC-9821** models. For more than ten years the PC-98 was the most common personal computer in Japan. Then PCs of the kind used in the rest of the world, together with Windows, took its place.

Most PC-98 programs were made for **DOS** (Disk Operating System), the simple system without windows that came before Windows. Many games did not even use that: their floppy disks started by themselves.

The processors in PC-98 computers belong to the **x86** family, the same family as today's PC processors. But a PC-98 is not a normal PC:

- It has its own **BIOS** (Basic Input/Output System). This is the small built-in program that starts a computer and offers simple services, such as "read a key" or "show a letter".
- It has its own graphics chips. The usual picture has 640 by 400 dots, and many models show 16 colours chosen from 4,096.
- It keeps its Japanese characters, called **kanji**, in a chip inside the computer.
- Many games use a sound chip that makes **FM sound**, the bright, artificial music that is typical of the time.
- The keyboard, the disk drives and the numbers used to reach each device are different too.

**Why the programs do not run by themselves:** the processor would understand most of the instructions. But as soon as the program asks the PC-98 BIOS for a letter, or writes to a graphics chip, there is nothing there to answer.

### 3.3 Side by side

| Question | Alpha program | PC-98 program |
|--------------|--------------|--------------|
| Does a modern PC processor understand its instructions? | No | Mostly yes |
| Can Linux start the file by itself? | No, it is a Windows file | No, it is a DOS file or a self-starting disk |
| What is missing? | An Alpha processor, and the functions of Windows | NEC's BIOS, graphics, sound, keyboard and disk parts |

## 4. How axp98 runs their programs

**In plain words:** for Alpha programs, axp98 reads each instruction and does the same thing on your PC. For PC-98 programs, the idea is to recognise the file and hand it to a helper that imitates the missing parts of the PC-98.

> **Not available yet:** only the blue boxes in the two drawings exist today, and only in part. The rest shows the ideas being studied. The design is still under review and can change.

### 4.1 The Alpha half

![Drawing of the Alpha half: your Alpha program goes to the Alpha engine, which exists in part. The engine asks Wine for Windows functions, and the program appears on your Linux desktop in its own window. These last two steps are not available yet.](images/alpha-half.svg)

1. The Alpha **engine** opens the program file and places it in memory. *This exists.*
2. It takes one Alpha instruction at a time, works out what it means and does it. A program that works like this is called an **interpreter**. *This exists.*
3. Sooner or later the program asks Windows for something, such as "open a window" or "save this file". Today a test tool answers a small number of such requests, enough for simple text programs. The idea is to pass them to **Wine**. Wine is a separate free project that provides the functions of Windows on Linux. *Wine exists. The connection to axp98 is not available yet.*
4. The window appears on your desktop, next to your other windows. *Not available yet.*

An interpreter is simple and exact, but not fast. Later it could be joined by a **JIT** ("just in time" translator). A JIT translates a piece of the program once and then runs the translation, which is faster. *Not available yet.*

### 4.2 The PC-98 half

![Drawing of the PC-98 half: your program, folder or disk image goes to pc98run, which recognises the file and picks a helper. This part exists in part. The helper is a PC-98 emulator for DOS programs and self-starting disks, or Wine for Windows programs. The program appears in its own window. These last steps are not available yet.](images/pc98-half.svg)

1. You give `pc98run` a program, a folder or a **disk image**. A disk image is one file that holds everything that was on a floppy disk or hard disk.
2. `pc98run` finds out what it is. *This exists.*
3. It picks a helper. For DOS programs and self-starting disks the helper is an **emulator**. That is a program that imitates another computer. Free PC-98 emulators already exist, and the idea is to use them instead of writing another one. The present version knows four: Neko Project II kai, Neko Project II, DOSBox-X and Neetan. They are separate projects and not part of axp98. *Not available yet: written, not tested.*
4. For Windows programs made for the PC-98 the helper is meant to be Wine. *Not available yet.*
5. The program opens in its own window. *Not available yet.*

### 4.3 Real windows and your own graphics card

> **Not available yet:** this section describes the goal.

An old program should open in a real window of your desktop, with a title bar and an entry in the task bar. Drawing should go through the graphics driver of your own PC.

- **Alpha programs:** they ask Windows to draw their windows and menus. The goal is that Wine answers these requests with real windows. There would be no picture of an old screen inside a window.
- **PC-98 programs for DOS:** they write straight to the graphics chips of the PC-98. Those chips must be imitated. There is no way around it. But the finished picture should appear in a normal window, and your graphics card should enlarge it.

### 4.4 Is axp98 an emulator?

Partly. The Alpha engine imitates the Alpha processor. It does not imitate the rest of an Alpha computer: no disks, no network card, no start-up screen, no installed copy of Windows. That is the difference from emulators that imitate a complete Alpha computer. For PC-98 programs, axp98 leaves the imitating to emulators made by others.

## 5. What you need, and what you do not need

**In plain words:** today you only need a few free tools. Later you will need your own copy of the old program. The plan is that you will not need the old computer, its BIOS or its font.

### 5.1 Today

| You need | What for | Can you leave it out? |
|-----------|------------------|------------|
| A PC with an x86-64 processor and Linux | The Alpha engine is made for it. Other kinds of processor have not been tried. | No |
| **Git** | Fetches the project's files. | No |
| Python 3 | Runs `pc98run` and the test scripts. | No |
| GCC and `make` | GCC is a compiler: it turns the **source code**, the text that programmers write, into a program. `make` tells it what to build. | Yes, if you only want to try `pc98run`. |
| **MPFR** | A free library that calculates with extra digits. The floating point test uses it as a second opinion. | Yes. The test notices that it is missing and checks without it. |
| QEMU, the command `qemu-alpha` | A free emulator that also knows the Alpha processor. The tests compare axp98 with it. | Yes. The comparison is then left out. |

[Section 11.1](#111-get-the-tools) gives the package names.

### 5.2 Later: to run old programs

> **Not available yet:** this table describes the plan.

| Thing | Will you need it? |
|----------|--------------------|
| Your own copy of the old program or game | Yes. This project contains no old programs, disk images, BIOS files, Windows files or fonts from the old computers. This guide does not say where to download them. |
| Wine | Yes for Windows programs, according to the present idea |
| A PC-98 emulator | Yes for PC-98 programs. One of the four in [4.2](#42-the-pc-98-half) is enough for a start, but not every one can open every disk. |
| An Alpha computer or a PC-98 | No |
| The original PC-98 BIOS | No. Free replacements exist. The exception is below the table. |
| NEC's original font (the shapes of the letters and kanji) | No. Free fonts exist, and `pc98run` looks for one on your PC. |
| An installed copy of Windows NT | No. Some programs may still need single files from a Windows disc. You would have to use your own disc. |
| MS-DOS | Probably not. A disk that starts by itself brings what it needs. For other disks and for programs in a folder, `pc98run` is meant to use DOSBox-X, which has its own replacement for DOS. |

**The exception:** some PC-98 disks hold programs written in **N88-BASIC**, NEC's version of the BASIC programming language. Part of N88-BASIC was stored in a **ROM** (read-only memory), a chip in the computer whose contents cannot be changed. Such disks probably need the contents of that chip. They may not work without it.

## 6. Using it: PC-98 programs

**In plain words:** the command `pc98run` can look at a PC-98 disk image or program and tell you what it is. It can also show what it would do to start it. Both are safe: they change nothing. Starting is written too, but not tested with a real emulator, so this guide does not promise that it works.

### 6.1 Get it and call it

`pc98run` was not published on 2026-12-30. [Section 11.2](#112-get-the-project) shows how to fetch it when it is. It needs only Python 3, and nothing has to be built or installed. Open a terminal in the project's folder and type:

```sh
pc98run/bin/pc98run --version
```

The answer is `pc98run 0.1.0`. If you see an error instead, look at [10.1](#101-troubleshooting-table).

A word that begins with `--` is an **option**. It changes what a command does. You can put a file, several disks of one program, or one folder after the options. If a name contains spaces, put it in quotation marks:

```sh
pc98run/bin/pc98run --info "$HOME/Games/Hello (Disk 1 of 2).fdi"
```

To keep the lines short, the other examples show only the name of the file. The files in the examples were made for this guide.

### 6.2 What is this file?

The option `--info` shows what a file is. It only reads.

**A disk that starts by itself:**

```text
$ pc98run/bin/pc98run --info starts.fdi
starts.fdi: FDI floppy
  disk 1: loader: the disk has its own start-up code and no DOS files
```

The first line names the kind of disk image. The second line says how the disk starts. There are four answers:

| Word | Meaning |
|--------|--------------------|
| `dos` | DOS is on the disk. The next line shows the program that DOS starts, if it was found. |
| `loader` | The disk starts by itself, without the usual DOS. |
| `needs-dos` | The disk holds files, but nothing that starts. DOS has to come from somewhere else. |
| `data` | Nothing on this disk can start. It may be the second or third disk of a game. |

Three more lines can appear. `starts:` names a program, `installer:` names a program that installs the game on a hard disk, and `N88-BASIC format` means that the disk may need the chip described in [5.2](#52-later-to-run-old-programs).

**A program:**

```text
$ pc98run/bin/pc98run --info HELLO.COM
HELLO.COM: pc98 (PC-98 5.5, IBM PC 0.0 points)
  pc98 +4.0: INT 18h (PC-98 keyboard and screen) x3
  pc98 +1.5: text PC-98
```

A DOS program for the PC-98 and one for a normal PC look the same from outside. No mark in the file says which it is. So `pc98run` looks for clues and gives points for them. Here it found three calls to the PC-98 BIOS and the text "PC-98". `INT 18h` is the number under which a program calls that BIOS. "IBM PC" means a normal PC.

| Word | Meaning |
|--------|--------------------|
| `pc98` | A DOS program for the PC-98 |
| `ibmpc` | A DOS program for normal PCs. Ordinary DOSBox is made for these. |
| `unknown` | Too few clues, or clues for both. Go by where the program came from. |
| `windows` | A Windows program. `pc98run` does not start it. Try Wine. |
| `not-a-program` | The file is something else. |

`unknown` is common with programs that were packed to save space, because packing hides the clues.

### 6.3 What would happen?

The option `--dry-run` shows every step that `pc98run` would take, and takes none of them. Nothing starts and no file is written. This is a shortened example:

```text
$ pc98run/bin/pc98run --dry-run "Hello (Disk 1 of 2).fdi"
title:   Hello
engine:  DOSBox-X
disk 1:  Disk 01 - Hello (Disk 1 of 2).fdi
disk 2:  Disk 02 - Hello (Disk 2 of 2).fdi
step:    copy
...
note:    found 1 more disk of this title
note:    starting HELLO.COM, because it is the only program
```

A **title** is one program or game with all its disks. `engine` is the emulator that would be used. Here `pc98run` was given the first disk and found the second one by its name.

The option `--list-engines` shows which of the four emulators it finds on your PC:

```sh
pc98run/bin/pc98run --list-engines
```

### 6.4 Kinds of disk images

`pc98run` looks at the contents of a file, not only at its name. A disk image with a wrong ending is usually still recognised.

| Kind | Usual ending | Holds | Tested? |
|---------|--------------|---------------|------------|
| D88 | `.d88`, `.d98` and others | one or more floppy disks | Yes |
| FDI | `.fdi` | one floppy disk | Yes |
| HDM | `.hdm`, `.xdf`, `.2hd` and others | one floppy disk, contents only | Yes, with `.hdm` |
| NFD | `.nfd` | one floppy disk | Yes |
| VFDD | `.fdd` | one floppy disk | Yes |
| DCP | `.dcp`, `.dcu` | one floppy disk | Yes, with `.dcp` |
| FIM | `.fim`, `.dip` | one floppy disk | Yes, with `.fim` |
| HDI | `.hdi` | a hard disk | Yes |
| NHD | `.nhd` | a hard disk | Yes |
| THD | `.thd` | a hard disk | Not tested |

CD images, such as `.iso` and `.cue`, cannot be read. Archives, such as `.zip` and `.lzh`, must be unpacked first.

### 6.5 Starting a title

> **Not available yet:** the options in this section exist in version 0.1.0 of `pc98run`. They were only tested with stand-ins in the place of the emulators. Whether a title really runs is not known. Do not try it with files that you cannot replace.

Without `--info` or `--dry-run`, `pc98run` tries to start the title. It is meant to copy the disks or the folder to a place of its own first ([9.2](#92-what-pc98run-writes-when-it-starts-a-title)), so that your originals stay as they are.

| Option | What it is meant to do | When you would use it |
|-------------|----------------|----------------|
| `--engine` and a name | Uses this emulator: `xnp21kai`, `xnp2`, `dosbox-x` or `neetan`. Without it, `pc98run` takes the first one that is installed and can open the title. | A title does not start, or has wrong pictures or sound. |
| `--start` and a program | Starts this program in the folder or on the disk. | `pc98run` picks the wrong program, such as the settings program of a game. |
| `--platform` and `pc98` or `ibmpc` | Says what the program was made for. | `--info` says `unknown` or is wrong. |
| `--speed` and `slow`, `normal`, `fast` or a number | Sets the speed of the imitated computer, see [8.3](#83-pc-98-speed-and-sound). | A game runs too fast or too slowly. |
| `--sound` and `26k`, `86`, `86+26k` or `none` | Chooses the imitated sound board, see [8.3](#83-pc-98-speed-and-sound). | There is no music, or the game asks for a certain board. |
| `--saves` and `auto`, `copy`, `overlay` or `original` | Chooses where changes go, see [9.2](#92-what-pc98run-writes-when-it-starts-a-title). | You want the game to change your original files. |
| `--drives` and one or two numbers, such as `2,3` | Puts these disks of the title into the drives at the start. | A game wants another disk than the first two. |
| `--no-siblings` | Uses only the disks that you named. "Siblings" are the other disks of the same title. | `pc98run` takes a disk that belongs to another game. |
| `--remember` | Keeps the options of this start for the next time. | You have found the right options for a title. |
| `--reset-saves` | Starts again from your originals. The old copy, with the saves in it, is kept under another name. | You want a fresh start, or the copy is damaged. |
| `--no-ask` | Stops instead of asking you something. | You start `pc98run` from a script of your own. |

The options that work today, in one place:

| Option | What it does |
|-------------|--------------------------|
| `--info` | Shows what the files are, then stops. |
| `--dry-run` | Shows what would be done and changes nothing. You can add any option from the table above to see its effect. |
| `--list-engines` | Shows the emulators that `pc98run` knows, then stops. |
| `--version` | Shows the version, then stops. |
| `--help`, or short `-h` | Shows all options, then stops. |

### 6.6 Changing disks while a game runs

> **Not available yet:** written, not tested. The menus belong to the emulators, and `pc98run` shows these hints when it starts a title with more than one disk.

| Emulator | How to change a disk |
|---------------|--------------------------|
| Neko Project II kai and Neko Project II | Menu FDD, then the drive, then Open |
| DOSBox-X | Menu Drive, then A, then Swap floppy. All disks are in drive A, and each swap goes on to the next one. |
| Neetan | Right Ctrl and 1 for drive 1, right Ctrl and 2 for drive 2 |

<!-- To complete when starting titles is tested: a first title from start to end, keyboard and mouse, full screen,
     a menu entry for a title, screenshots made with free programs. Then move the options out of "Not available yet". -->

## 7. Using it: Alpha programs

**In plain words:** this chapter is short, because there is not much to use yet. It says what is planned, and how you can find out whether a program is for Alpha.

> **Not available yet:** you cannot open an Alpha program with windows. Only the project's three test programs and some small text tools run, in a terminal and with a test tool. Sections [11.4](#114-try-small-original-tools) and [11.6](#116-run-the-three-test-programs) show how.

**What is planned:** you open an Alpha program for Windows NT or Windows 2000, and it appears in its own window. Small programs come first, because they need few Windows functions. Only 32-bit programs are planned. All Alpha programs for the versions of Windows NT that were sold are of this kind.

### 7.1 How to tell whether a Windows program is for Alpha

This works today, and it has nothing to do with axp98. The command `file` is part of nearly every Linux system. Type `file`, a space and the name of the program:

```text
$ file hello.exe
hello.exe: PE32 executable for MS Windows 4.00 (console), Alpha 32-bit, 5 sections
```

| You see | Meaning |
|----------|--------------------|
| `Alpha 32-bit` | A Windows program for Alpha. This is the kind axp98 is made for. |
| `Alpha 64-bit` | A program for the 64-bit test version of Windows. It was never sold. axp98 does not support it. |
| `Intel i386` or `x86-64` | A Windows program for normal PCs. You do not need axp98 for it. Try Wine. |

The exact words depend on the version of `file`. The example was made with version 5.48.

<!-- To complete when the connection to Wine is merged: opening a program, windows and sound, programs made of
     several files, printing, every option with "when you would change it" -->

## 8. Settings, including processor cores

**In plain words:** there is no settings window yet. `pc98run` has a few settings for each title, but they are not tested with a real emulator. The Alpha half has none. This chapter also explains a subject that people ask about: old versions of Windows used only a few processors, and a modern PC has many processor cores.

### 8.1 Why old Windows had limits

A modern processor chip contains several **processor cores**. Each core can do its own work at the same time as the others. In the 1990s a processor had one core. A computer that needed more had several processor chips, and it was expensive. The old versions of Windows count each core or chip as one processor.

| System | Processors it uses at most |
|--------------------|----------------|
| DOS, also on the PC-98 | 1 |
| Windows 95, 98 and Me | 1 |
| Windows NT 4.0 Workstation | 2 |
| Windows NT 4.0 Server | 4 |
| Windows NT 4.0 Server, Enterprise Edition | 8 |
| Windows 2000 Professional | 2 |
| Windows 2000 Server | 4 |
| Windows 2000 Advanced Server | 8 |
| Windows 2000 Datacenter Server | 32 |

These are the usual limits. Some makers of large computers supplied versions of Windows NT with higher ones. There were three reasons for the limits:

1. **Price:** Windows NT and Windows 2000 were sold in editions. The more processors, the more expensive the edition.
2. **Technology:** 32-bit Windows notes which processors a program may use in one number with 32 places, one place for each processor. More than 32 do not fit.
3. **Age:** DOS and Windows 95, 98 and Me were made for computers with one processor and never learned to use a second one.

### 8.2 What axp98 does instead

axp98 runs single programs, not an old Windows. So the limits of the Windows editions do not apply.

- **No limit in the Alpha engine:** a program can split its work into several **threads**. A thread is one line of work inside a program. The engine is built so that each Alpha thread is an ordinary Linux thread. Linux then shares the threads out over all the cores of your PC. This was tested with two threads at a time on 2026-12-30. More than two at a time were not tested.
- **More cores do not help every program:** a program with one thread uses one core at a time, however many your PC has. Most small programs of the 1990s have one thread.
- **PC-98 programs:** a DOS program uses one processor. More cores do not make it faster.

> **Not available yet:** a setting for single programs that lets them see fewer cores is planned. You would change it when a program behaves strangely: some old programs were only ever tried on computers with one processor, and may fail when several of their threads really run at the same moment.

### 8.3 PC-98: speed and sound

> **Not available yet:** written, but not tested with a real emulator.

**Speed.** Many PC-98 games have no brake. They run as fast as the computer does, so on a fast one they are too fast to play. That is why the imitated computer needs a fixed speed.

| Value of `--speed` | Neko Project (both) | DOSBox-X | When you would change it |
|-----------|----------------|-------------|----------------|
| `slow` | 9.8 MHz | 5,000 cycles | A game from the 1980s runs too fast. |
| `normal` | 19.7 MHz | 15,000 cycles | This is used if you choose nothing. |
| `fast` | 49.2 MHz | 40,000 cycles | A game from the 1990s is slow or jerky. |
| a number | times 2.4576 MHz | cycles | None of the three fits. |

MHz (megahertz) means million ticks per second, the beat of the processor. In DOSBox-X, the number of cycles is roughly the number of instructions carried out in each thousandth of a second. The two scales cannot be compared exactly.

**Sound.** Most games expect one of two sound boards made by NEC.

| Value of `--sound` | Meaning | When you would change it |
|-----------|-----------------------|------------------|
| `26k` | PC-9801-26K, the older board with **FM sound** | An older game has no music or wrong music with `86`. |
| `86` | PC-9801-86, the newer board. It has more voices and can play recorded sounds. | This is used if you choose nothing. |
| `86+26k` | Both boards. DOSBox-X uses only the 86 board in this case. | A game asks for both. |
| `none` | No sound board | A game stops while it looks for one. |

**Settings that stay.** With `--remember`, the options go into a small text file for this title, its **profile**. Such a file could look like this:

```ini
[run]
speed = slow
sound = 26k
```

[Section 9.2](#92-what-pc98run-writes-when-it-starts-a-title) says where it is. What you type in the command is used before what is in the profile.

### 8.4 For programmers: two choices inside the Alpha engine

These are not settings for users. A programmer who builds the engine into another program passes two values when it starts, `implver` and `features`. They are described in the file `alpha/include/axp.h`. They decide which model of Alpha processor the old program believes it is running on.

| Value | Choices | When you would change it |
|-------|----------------------|---------------------|
| `implver` | 0 = **EV4**, 1 = **EV5**, 2 = **EV6**. These are DEC's names for three generations of the processor. | To see how a program behaves on an older or newer Alpha. |
| `features` | Any of **BWX**, **FIX**, **CIX** and **MVI**. These are groups of extra instructions that later models added. | To switch a group off and check that a program also works without it. |

The 287 tests in chapter 2 use two combinations: EV4 without extras, and EV6 with all four groups.

## 9. Your files and saves

**In plain words:** what works today writes only inside the project's own folder. It installs nothing. When `pc98run` starts a title, it works on a copy and leaves your originals alone. That was tested with stand-ins, but not with a real emulator yet.

### 9.1 What is written today

| Place | What is in it | Can you delete it? |
|-----------|----------------|----------------|
| `build/` in the project's folder | Everything that is built, the three test programs, and the test reports (files ending in `.log`) | Yes, at any time. It is made again by the next build. |
| Folders named `__pycache__` in the project's folder | Python's own notes, which let it start faster | Yes, at any time. |
| `docs/axp98-Guide.pdf` | This guide, if you build it yourself | Yes, but it is part of the project's files. |

- `pc98run` with `--info`, `--dry-run`, `--list-engines`, `--version` or `--help` writes nothing else. It only reads the files that you name, and other files in the same folder when it looks for more disks.
- The compiler and the tests also use the system's folder for temporary files for a moment.
- Nothing needs administrator rights, except installing the tools in [11.1](#111-get-the-tools).
- To remove what works today, delete the project's folder.

### 9.2 What pc98run writes when it starts a title

> **Not available yet:** tested only with stand-ins in the place of the emulators. In these tests the original files stayed as they were, unless `original` was chosen. Real emulators may bring surprises, so keep a second copy of old disks and saves in another place.

| Place | What is in it | Can you delete it? |
|--------------|--------------------|---------------|
| `~/.config/pc98run/titles/` | One small text file for each title: its profile ([8.3](#83-pc-98-speed-and-sound)) | Yes. The settings of the title are lost, the saves are not. |
| `~/.local/share/pc98run/titles/` | One folder for each title, with copies of its disks or files. **Your saved games are in there.** | Only if you no longer need the saves. |

With the variables `XDG_CONFIG_HOME` or `XDG_DATA_HOME` set, the folders are there instead.

**The choices for `--saves`:**

| Value | Where changes go | When you would change it |
|-------|------------------------|-------------------|
| `auto` | Into a copy. For a folder with more than 5,000 files or more than 512 MB, into an overlay. | This is used if you choose nothing. |
| `copy` | Into a copy of the disks or of the whole folder. | You want a full copy of a big folder too. |
| `overlay` | Into a second folder that is laid over the original one. The original is only read. Not possible for disk images. | You want to save disk space. |
| `original` | Into your original files. | Another emulator should use the saves too. Make a second copy first. |

**Good to know:** if you give `pc98run` a single program, everything in the folder around it belongs to the title and is copied. So keep each program in a folder of its own.

## 10. Troubleshooting, questions and answers

**In plain words:** find what you see in the first column of the table. The messages in it are those of the tools that exist today. If nothing fits, [chapter 12](#12-reporting-a-problem-or-helping) says how to report it.

### 10.1 Troubleshooting table

**Getting and building it:**

| What you see | Why | What to do |
|---------------|---------------|---------------|
| There is no download and no installer. | The project has just begun. | Nothing is wrong. Look at the project page from time to time. |
| `fatal: invalid reference:` and the name of a branch | Git does not know this branch. Either it is not published yet, or its contents are already in the main version. | Look for the folder `pc98run` or the file `alpha/tests/run-all.sh`. If it is there, go on without this command. If not, that part is not published yet. |
| `No such file or directory` after a command from this guide | You are not in the project's folder, or you are on a branch that does not have this part. | Type `cd axp98`, then the `git switch` line for the part you want, see [11.2](#112-get-the-project). |
| `gcc: command not found` or `make: command not found` | The tools for building are not installed. | Install them, see [11.1](#111-get-the-tools). |
| `qemu-alpha not found: no comparison` | QEMU is not installed. | Nothing is wrong. The other tests still run. Install QEMU if you want the comparison too. |
| `Some tests failed.` | A line above it says `FAILED` and names a report file. | Run the test again with the same number after `seed` ([11.5](#115-the-larger-alpha-test)). If it fails again, please report it ([chapter 12](#12-reporting-a-problem-or-helping)). |

**PC-98: messages of `pc98run`:**

| What you see | Why | What to do |
|---------------|---------------|---------------|
| `not a PC-98 disk image` | The contents fit none of the kinds in [6.4](#64-kinds-of-disk-images). | Check that you gave the right file. A damaged or cut-off file can give this message too. |
| `this is an archive; unpack it first` | The disk image is packed, for example in a `.zip` file. | Unpack it and use the file that was inside. |
| `this is a CD image, which pc98run cannot read` | CDs are not supported yet. | Nothing. |
| `unknown` after the name of a program | There are too few clues, often because the program is packed. | Go by where the program came from, see [6.2](#62-what-is-this-file). |
| `needs-dos` or `data`, but it should be a game | You probably gave the second disk, or the game must be installed on a hard disk first. | Try the first disk of the game. |
| `does not exist` | The name is wrong, or the file is in another folder. | Put a name with spaces in quotation marks. Pay attention to capital letters: for Linux, `Game.fdi` and `game.fdi` are two different files. |

**Alpha: messages of the test tools:**

| What you see | Why | What to do |
|---------------|---------------|---------------|
| `pe_run: not an Alpha image (machine 0x14c)` or `(machine 0x8664)` | The program file is for normal PCs, 32-bit or 64-bit. | You do not need axp98 for it. Try Wine. |
| `pe_run: 64-bit Alpha image (AXP64), only 32-bit ones can run` | The file is for the 64-bit test version of Windows. | It cannot be used. Support is not planned. |
| `pe_run: not an MZ file` | The file is not a Windows or DOS program. | Check that you gave the right file name. |
| `pe_run:` followed by a name and `was not found` | The program needs a Windows function that this test tool does not have. It has only four. | Try `axprun`, see [11.4](#114-try-small-original-tools). |
| `axprun: unknown import` | The program needs a Windows function that `axprun` does not have either. | Nothing. This program cannot run yet. If the message names `msvcrt.dll`, the choice `--dll-dir` can help. |
| `axprun: memory fault` | The program did something that the engine or the test tool cannot handle yet. | Please report it ([chapter 12](#12-reporting-a-problem-or-helping)). |

### 10.2 Questions and answers

**When will it be ready?** There is no date. [Chapter 2](#2-what-works-today) is brought up to date when something new works.

**Can I use Wine alone for Alpha programs?** No. On a PC, Wine starts programs made for normal PC processors. It refuses a program file for Alpha. This was found by reading Wine's source code, not by trying it.

**Can I use Wine alone for PC-98 programs?** Perhaps for Windows programs made for the PC-98. The project has not tried that yet. DOS programs and self-starting disks need the PC-98 parts that Wine does not have.

**Is there something I can use today?** Yes, other projects. They were not tested for this guide, and you have to set them up yourself. Their own instructions say how.

- For PC-98: the emulators [DOSBox-X](https://github.com/joncampbell123/dosbox-x), Neko Project II (in several versions) and [Neetan](https://github.com/neetandev/neetan).
- For Alpha: QEMU, ES40 and AXPbox imitate whole Alpha computers. [ntrun](https://github.com/tenox7/ntrun) says that it runs Alpha programs without windows on Linux.

**Will it be fast enough?** Unknown. Nothing has been measured. The programs were made for computers that were many times slower than a modern PC, which helps.

**Can `pc98run --info` damage my disk images?** It is made to open them only for reading. Keep second copies all the same.

**Will it work on a Mac, on Windows or on a Raspberry Pi?** That is not planned at present. The goal is Linux on an x86-64 PC.

**Does axp98 send anything over the internet?** No. The parts that exist have no network functions. Only Git uses the internet, when you fetch the project's files.

**Can I ask for a certain program to be supported?** Yes, open an issue ([chapter 12](#12-reporting-a-problem-or-helping)). Give the name and version. Please do not attach the program.

## 11. Building it from source and running the tests

**In plain words:** you can build the finished parts yourself and watch the tests pass. It takes a few minutes. Nothing of axp98 is installed on your system. You type the commands in a terminal.

### 11.1 Get the tools

| System | Command |
|------|--------------------|
| Arch Linux and its relatives | `sudo pacman -S --needed base-devel git python mpfr qemu-user` |
| Debian, Ubuntu and their relatives | `sudo apt install build-essential git python3 libmpfr-dev qemu-user` |
| Fedora | `sudo dnf install gcc make git python3 mpfr-devel qemu-user` |

The names for Arch Linux were checked. Those for the other systems were not tried. The last two packages in each line, MPFR and QEMU, can be left out ([5.1](#51-today)).

### 11.2 Get the project

The project's files are kept in a **repository**, a folder in which Git remembers every change. These two lines copy it to your PC and go into its folder:

```sh
git clone https://github.com/eugenesflanagin-spec/axp98.git
cd axp98
```

You now have the main version. It contains the Alpha engine. Two parts are on branches of their own, which were not published on 2026-12-30. This is how you change to them when they are. For the larger Alpha test:

```sh
git switch alpha-test
```

For `pc98run`:

```sh
git switch pc98run
```

`git switch main` takes you back to the main version. If a line gives an error, see [10.1](#101-troubleshooting-table).

### 11.3 Build and test the Alpha engine

This command builds the engine and runs its tests. It needs no original files:

```sh
make -C alpha test
```

These are the results, without the lines in between:

```text
164196 checks, 0 failures
20193 checks, 0 failures
skipped: AXP_DLL_DIR is not set
fixed: 1057800 checks, 0 failures
fp: 2748329 checks, 0 failures (184 cases by hand, 1000000 random)
```

The first line is about instructions, the second about program files, and the last two are about calculations with fractions. The third test was skipped, because it needs the original files `msvcrt.dll` or `crtdll.dll` from a Windows NT or Windows 2000 for Alpha. If you have them, put the name of their folder in the place of `alpha-dll`:

```sh
make -C alpha test AXP_DLL_DIR="$HOME/Games/alpha-dll"
```

### 11.4 Try small original tools

`axprun` is a test tool. The command in [11.3](#113-build-and-test-the-alpha-engine) builds it too. It has a small number of Windows functions, enough for some programs that only print text. You need an Alpha program of your own, for example a small tool from the time of Windows NT 4.0. Put your own file name in the place of `tool.exe`:

```sh
build/alpha/axprun ~/Games/tool.exe
```

Some tools run and others stop with a message, see [2.1](#21-the-table). `axprun` can also show what happens inside. This line shows every instruction of the program:

```sh
build/alpha/axprun --trace ~/Games/tool.exe
```

| Option | What it does | When you would use it |
|-------------|------------------------|-------------------|
| `--trace` | Shows every instruction. | To watch the engine work. |
| `--calls` | Shows every call of a Windows function. | To see what a program asks for. |
| `--list-imports` | Lists the Windows functions that a program needs, and does not run it. | To find out how demanding a program is. |
| `--max` and a number | Stops after so many instructions. | A program does not end. |
| `--dll-dir` and a folder | Also looks for the program's **DLLs** there. DLLs are files with functions that several programs share. | A program needs `msvcrt.dll` and you have a Windows NT disc for Alpha. |

### 11.5 The larger Alpha test

This test is on the branch `alpha-test`. It compares the engine with QEMU and also makes the three test programs.

```sh
bash alpha/tests/run-all.sh
```

The result looks like this, a little shortened. The number after `seed`, in the first line, is different each time.

```text
Alpha tests, quick mode, seed 477376681
...
assembler      ok      labels and relocations: ok
programs       ok      test programs: 3 built, 9 runs, 0 wrong
generator      ok      generator: 24415 instructions checked, 0 wrong
build          ok      
disassembler   ok      disassembler: 663 encodings, 8832 function codes, 0 wrong
host-tests     ok      host tests: 3507 checks, 0 failed
engine-pe      ok      test programs: 3 built, 6 runs, 0 wrong
directed       ok      directed tests in axp : 287 run, 0 failed
compare0       ok      compare: no difference [build/tests/compare0.log]
All tests passed.
```

**What each line tests:**

| Line | What it proves |
|---------|---------------------------------------------|
| `assembler` | The tool that writes Alpha test programs uses the instruction numbers printed in the Alpha manual. |
| `programs` | The three test programs can be made. QEMU runs them too, as a second opinion. |
| `generator` | The random instructions for the comparison are well formed. |
| `build` | The engine can be built. |
| `disassembler` | The engine turns instructions into the right text. |
| `host-tests` | Threads, calls out of the program and back, limits and errors behave as they should. |
| `engine-pe` | The three test programs give the right text in the axp98 engine. |
| `directed` | Single instructions give the results worked out from the Alpha manual. |
| `compare0` | Random instructions give the same results in axp98 and in QEMU. |

Without QEMU, the lines `generator`, `directed` and `compare0` are missing.

**Do not be alarmed by the lines before the result.** They list differences between QEMU and axp98 in calculations with fractions. They are for information and do not count as failures. In the test for this guide, there were 66,000 such calculations. The two gave a different result in 1,824 of them. A third, exact calculation agreed with axp98 in 1,813 of these cases and could not decide in the other 11. In further cases the result was the same and only the extra notes that a processor keeps about a calculation were different.

**Choices for `run-all.sh`:**

| What you add | What it does | When you would change it |
|------------|------------------------|----------------|
| `quick` after the name | Takes about a minute. This is what happens if you add nothing. | For a normal check. |
| `long` after the name | Compares with QEMU for 10 minutes and gives the threads more work. | After a change to the engine. |
| a number after `quick` or `long` | Uses this number as the **seed**, the starting point of the random cases. The same seed gives the same cases. | To repeat a test that failed. |
| `LONG_SECONDS=1200` before `bash` | Sets the time for `long` in seconds. Without it, 600. | For a more thorough search, or a shorter one. |
| `BUILD=` and a folder before `bash` | Builds in another folder. Without it, `build/tests`. | To keep two builds side by side. |

An example with two of them:

```sh
LONG_SECONDS=1200 bash alpha/tests/run-all.sh long 477376681
```

`long` was not run for this edition of the guide.

### 11.6 Run the three test programs

These are real Windows NT program files for Alpha, only very small ones. The project wrote them itself, so they are free to use. After the build in [11.5](#115-the-larger-alpha-test) you can run them:

```sh
build/tests/pe_run build/tests/programs/hello.exe
build/tests/pe_run build/tests/programs/reloc.exe
build/tests/pe_run build/tests/programs/callback.exe
```

| Program | It prints | What it shows |
|---------|--------------|----------------------------|
| `hello.exe` | `Hello from Alpha` | The engine runs a program that asks Windows to write a line. |
| `reloc.exe` | `Relocated line 1` and `Relocated line 2` | The program also works when it is placed at another memory address. |
| `callback.exe` | `Sorted: 123456789` | A function on your PC can call back into the Alpha program while it sorts the digits. |

`pe_run` is a test tool, not the future way to open programs. It knows only the four functions that these three programs need. One choice exists: `--relocate` before the file name places the program at another address than the one it asks for. You would use it to test exactly that.

### 11.7 Test pc98run

Change to the branch `pc98run` first ([11.2](#112-get-the-project)). Nothing has to be built. The first command tests how it recognises disk images and programs. The second tests how it finds disks, makes copies and calls the emulators.

```sh
python3 pc98run/tests/test_detect.py
python3 pc98run/tests/test_launcher.py
```

Each result ends with a line such as `Ran 23 tests` and the word `OK`. The tests make their own small disk images in the system's folder for temporary files and delete them again. They start no real emulator.

### 11.8 Build this guide

You need pandoc and WeasyPrint, two free programs that turn text into a PDF. For the check you also need `pdftotext`, which is part of Poppler.

```sh
python3 docs/build_guide.py
python3 docs/check_guide.py
```

The first command writes `docs/axp98-Guide.pdf`. The second checks the links, the glossary and the commands for `pc98run` in the guide, and that no private details are in it.

## 12. Reporting a problem or helping

**In plain words:** write to the project page or send an e-mail. Say what you did, what you expected and what happened. Never attach old programs, disk images or BIOS files.

- **Project page:** <https://github.com/eugenesflanagin-spec/axp98/issues>
- **E-mail:** eflanagin@pm.me (Eugene Flanagin)

### 12.1 What to put in a report

1. What you wanted to do, and the exact command or click.
2. What you expected, and what happened instead. Copy the message exactly.
3. The version. In the project's folder, `git log -1` shows it.
4. Your Linux system and its version, and the processor of your PC.
5. For a failed test: the line with `FAILED` and the number after `seed`.
6. For an old program or disk: its name, version, maker and language, and for PC-98 what `pc98run --info` says about it. Do not send the program.

**Before you send it:** remove private details. Folder names such as `/home/yourname` contain your user name, and many system reports contain the name of your computer. Replace them, for example with `/home/you` and `MYPC`.

### 12.2 How you can help

- Tell us about mistakes in this guide, and about sentences that are hard to understand.
- Share what you know about Windows NT on Alpha, about the inner workings of Wine, or about PC-98 hardware.
- Name free programs for Alpha or PC-98 whose authors allow everyone to use them. They make good tests.
- Point to earlier work that the project should know about.

One thing will be useful as soon as `pc98run` is published: tell us when `pc98run --info` is wrong about one of your own disks or programs.

## 13. Glossary, A to Z

**In plain words:** short explanations of the words that are printed in bold in this guide.

| Word | Meaning |
|----------|------------------------------|
| **32-bit, 64-bit** | How big the numbers are that a processor or program handles in one step. Larger numbers also allow more memory. Windows programs for Alpha are 32-bit, although the processor itself is 64-bit. |
| **Alpha** | A processor made by DEC from 1992. Computers with it could run Windows NT. |
| **AXP** | An old short name for the Alpha processor. It is still found in file and folder names of the time. |
| **BIOS** | Basic Input/Output System. A small program built into a computer. It starts the computer and offers simple services to other programs. The BIOS of a PC-98 is different from that of a normal PC. |
| **Branch** | A separate line of work in a repository. New work is done on a branch and added to the main version when it is ready. |
| **BWX, CIX, FIX, MVI** | Four groups of extra Alpha instructions that later models added: for single bytes and pairs of bytes (BWX), for counting bits (CIX), for moving numbers between the whole-number part and the fraction part of the processor and for square roots (FIX), and for pictures and sound (MVI). |
| **Compiler** | A program that turns source code into a program that a processor can run. |
| **DEC** | Digital Equipment Corporation, the American company that made the Alpha processor. Compaq bought it in 1998. Compaq became part of HP in 2002. |
| **Disk image** | One file that holds everything that was on a floppy disk, hard disk or CD. |
| **DLL** | Dynamic link library. A file with functions that several Windows programs share. |
| **DOS** | Disk Operating System. A simple system without windows, controlled by typed commands. It was used before Windows. MS-DOS is Microsoft's version. |
| **Emulator** | A program that imitates another computer or a part of it, so that software for that computer can run. |
| **Engine** | In this guide: the part of axp98 that carries out Alpha instructions. |
| **EV4, EV5, EV6** | DEC's names for three generations of the Alpha processor, from old to new. |
| **Floating point** | The way in which computers store numbers with fractions, such as 3.14, and very large numbers. |
| **FM sound** | Frequency modulation sound. A way to make musical tones with a simple chip. It is typical of PC-98 games. |
| **GCC** | GNU Compiler Collection, the usual free compiler on Linux. |
| **Git** | A free program that keeps every version of a project's files. |
| **Instruction** | One small step for a processor, such as "add these two numbers". A program is a long list of them. |
| **Interpreter** | A program that reads another program's instructions one at a time and does what each one says. |
| **JIT** | "Just in time" translator. It translates pieces of a program while the program runs, and keeps the translation for the next time. It is faster than an interpreter. |
| **Kanji** | The Chinese characters used in Japanese writing. |
| **LGPL** | GNU Lesser General Public License, the licence of axp98. See [chapter 14](#14-credits-and-licence). |
| **Linux** | A free operating system, the counterpart of Windows on many PCs. |
| **MPFR** | A free library for calculations with as many digits as you like. |
| **N88-BASIC** | NEC's version of the BASIC programming language. Part of it was stored in a chip in the PC-98. |
| **NEC** | Nippon Electric Company, the Japanese company that made the PC-98. |
| **Option** | A word that you add to a command to change what it does. Most options begin with `--`. |
| **PC-98** | NEC's family of personal computers for Japan, sold from 1982. The full name is PC-9800 series. |
| **PC-9821** | The later PC-98 models, from 1992. |
| **Processor** | The chip that carries out a program's instructions. It is also called CPU (central processing unit). |
| **Processor core** | One of several complete processors inside one chip. Each core can work at the same time as the others. |
| **Profile** | In this guide: a small text file in which `pc98run` keeps the settings of one title. |
| **QEMU** | A free emulator for many kinds of computer. axp98 uses it only to compare results. |
| **Repository** | A folder in which Git keeps a project's files and their history. |
| **ROM** | Read-only memory. A chip whose contents stay the same, even without power. |
| **Seed** | The number with which a series of random numbers begins. The same seed gives the same series. |
| **Source code** | A program in the form that people write and read. |
| **Terminal** | A window in which you type commands instead of clicking. |
| **Thread** | One line of work inside a program. A program with several threads can do several things at the same time. |
| **Title** | In this guide: one program or game with all its disks. |
| **Windows NT** | Microsoft's Windows for offices and servers, from 1993. Windows 2000 is its successor. NT stands for "New Technology". |
| **Wine** | A free program that provides the functions of Windows on Linux, so that Windows programs can run without Windows. |
| **x86** | The family of processors that began with Intel's 8086. The PC-98 used members of this family, and so do today's PCs. |
| **x86-64** | The 64-bit form of x86. It is found in almost every desktop PC today. |

## 14. Credits and licence

**In plain words:** axp98 is free software. You may use it, pass it on and change it under the rules of its licence. Everyone whose work is used is named here and in the file `CREDITS.md`.

### 14.1 Licence

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU Lesser General Public License (**LGPL**), version 2.1 or later. The full text is in the file `LICENSE`. This guide has the same licence.

There is no warranty. Keep copies of files that matter to you.

### 14.2 Credits

axp98 contains no code from other projects at present. The file [CREDITS.md](../CREDITS.md) is the complete list. If this chapter and that file differ, the file is right.

**The Alpha engine:** this is the project's own code. It was written from public sources:

- *Alpha Architecture Reference Manual*, 4th edition (Compaq, 2002), and *Alpha Architecture Handbook*, version 4 (Compaq, 1998), for the instructions.
- *Compiler Writer's Guide for the 21264/21364* (Compaq), for floating point.
- *Microsoft Portable Executable and Common Object File Format Specification*, revision 6.0 (Microsoft, 1999), for program files.
- Descriptions of four changes to [QEMU](https://www.qemu.org/) by Matt Turner. They contain results measured on a real Alpha computer and were used to understand the manual. No QEMU code was used.

A few facts about Windows NT that no document gives were observed in the original programs. None of those programs is included. Two other free projects can help with the tests: [GNU MPFR](https://www.mpfr.org/) and QEMU. They are not included and not required.

**The command pc98run:** this is the project's own code too. It learned from the source files or documentation of these projects:

- [Neko Project II kai](https://github.com/AZO234/NP2kai) by AZO and its contributors, for the layout of disk images and the names of its settings. It is based on Neko Project II by Yui, with parts by NONAKA Kimihiro and from Neko Project 21/W.
- [DOSBox-X](https://github.com/joncampbell123/dosbox-x) by Jonathan Campbell and the DOSBox-X team, for its PC-98 settings. It is based on DOSBox by the DOSBox team.
- [Neetan](https://github.com/neetandev/neetan) by its developers, for its options.

`pc98run` is meant to start these emulators and [Neko Project II](http://nonakap.org/np2) for X11. All imitating of the PC-98 is their work. It also uses the free font that comes with DOSBox-X, or another Japanese font on your PC. None of this is included, and each has its own licence.

**This guide:** it is turned into a PDF with [pandoc](https://pandoc.org/) and [WeasyPrint](https://weasyprint.org/). The letters in the PDF are from the DejaVu fonts.

### 14.3 Names

Product names belong to their owners. axp98 is an independent project. It is not connected with or endorsed by NEC, Microsoft, HP or the Wine project.
