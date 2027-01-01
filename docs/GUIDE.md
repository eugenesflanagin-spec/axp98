# axp98 guide

First edition, 30 December 2026, last changed on 1 January 2027. The project began on 30 December 2026.

Project page: <https://github.com/eugenesflanagin-spec/axp98>

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU Lesser General Public License, version 2.1 or later.

> **Read this first:** axp98 is at its very beginning. There is no package to install yet, and you type commands to use it. The PC-98 half can already start games and programs for the PC-98, if you have a PC-98 emulator on your PC: 14 were tried and 13 started. A title that you have opened once is then in the menu of your desktop. On the Alpha side, a first version runs some programs with windows, such as Notepad and Solitaire of Windows NT 4.0. The command `axp98` starts them. **But this needs a special version of Wine that you must build yourself.** [Section 7.2](#72-build-wine-for-alpha-programs) shows the way. So far it was tested almost only in a closed test box and not on a real desktop. [Chapter 2](#2-what-works-today) says exactly what works. Everything else is marked **Not available yet** in this guide.

<!-- contents: start (build_guide.py makes its own list, with page numbers, for the PDF) -->
## Contents

- [How to read this guide](#how-to-read-this-guide)
1. [In plain words: what this is and what it is not](#1-in-plain-words-what-this-is-and-what-it-is-not)
2. [What works today](#2-what-works-today)
3. [The two old computers](#3-the-two-old-computers)
4. [How axp98 is meant to run the old programs](#4-how-axp98-is-meant-to-run-the-old-programs)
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
| a word in bold letters, such as **BIOS** | The word is explained in the glossary, [chapter 13](#13-glossary-a-to-z). In the PDF you can click it to go there. Bold words that end with a colon, a question mark or a full stop are small headings or important remarks. |
| `letters like these` on a grey background | Something you type, a file name, or text that a program prints. |
| a block with a blue bar at the side | Lines for the **terminal**, the window in which you type commands. If one line begins with `$` and a space, that line is what you type, without the `$` and the space. The lines below it are the answer. If no line begins with `$`, the text above the block says whether you type the lines or see them. |
| `...` in such a block | Lines that were left out here. |
| blue words | A link. Click it. |
| a yellow box | A warning, or something that is not available yet. |
| **Not available yet** | Do not rely on it. Either it does not exist and the text only says what is planned, or it is written but no test shows that it works. |
| green and yellow cells in chapter 2 | Green: it works, at least as a part. Yellow: it does not work, or nobody knows. |
| `MYPC`, `~/Games` | Made-up examples of a computer name and a folder. `~` stands for your own home folder. |

This guide only says that something works if it was tested. Chapter 2 names the test.

## 1. In plain words: what this is and what it is not

**In plain words:** some old programs were made for computers that hardly anyone has today. axp98 is a project whose aim is to open such programs on an ordinary **Linux** PC, each in its own window, like any other program. You should not have to set up an imitation of the whole old computer first. That is the goal. For PC-98 programs a first part of it works. For Alpha programs the first windows open too, but you have to build a part of it yourself first.

axp98 has two halves:

1. **Alpha** programs. These are Windows programs made for computers with the Alpha **processor** from **DEC** (Digital Equipment Corporation). The processor, also called **CPU**, is the chip that carries out a program's **instructions**, one small step after the other. The programs need **Windows NT**, the version of Windows for offices that came out in 1993, or its successor Windows 2000.
2. **PC-98** programs and games. The PC-98 was a family of personal computers made by **NEC** (Nippon Electric Company) and sold mainly in Japan.

Both are meant to run on a PC with an **x86-64** processor. That is the kind of processor from Intel or AMD that is in almost every desktop PC today.

The name joins **AXP**, an old short name for the Alpha processor, and PC-98.

### 1.1 What axp98 is not

- **Not finished:** see [chapter 2](#2-what-works-today).
- **Not a whole Alpha computer:** you will not be able to install Windows NT or another system in it. It is meant to run individual programs, without an installed Windows around them.
- **Not a PC-98 emulator:** an **emulator** is a program that imitates another computer. axp98 starts PC-98 emulators that other people made, and you install one of them yourself.
- **Not a collection of programs:** it contains no games, no parts of Windows and nothing else that belongs to someone else. You must use your own copies.
- **Not for every Alpha program:** it is meant for Windows programs only, not for programs made for other systems that ran on Alpha computers, such as OpenVMS, Tru64 UNIX or Linux.
- **Not an official product:** axp98 is an independent project. It is not connected with or endorsed by NEC, Microsoft, HP (Hewlett-Packard, the later owner of DEC) or **Wine**, the free project that lets Windows programs run on Linux.

### 1.2 Who this guide is for

It is for people who enjoy old computers and want to know what axp98 can do. You do not need to be a programmer. Some chapters show commands to type, mainly [chapter 6](#6-using-it-pc-98-programs), [chapter 7](#7-using-it-alpha-programs) and [chapter 11](#11-building-it-from-source-and-running-the-tests). Every one is explained.

## 2. What works today

**In plain words:** on the PC-98 side, the command `pc98run` tells you what a file is, finds the other disks of the same game and starts it with an emulator that you have installed. 13 of 14 titles started in the first tests. After that a title has an entry in the menu of your desktop. Sound was not tested. On the Alpha side, the part that carries out Alpha instructions is called the **engine**. It exists and passes all its tests. Together with a version of Wine that you must build yourself, it runs the first programs with windows. Seven of them from Windows NT 4.0 were tried, and all seven started. The command `axp98` starts such a program and explains errors. It was tested on private test screens, but not yet on a real desktop. Without Wine it runs three tiny test programs and some small tools that only print text.

The words in the column "State" have a fixed meaning:

- **Works:** it did what it should in every test named in the table.
- **Works in some cases:** some attempts succeeded and others did not, or only a few programs were tried. The table says how many.
- **Works as a part:** the part does its own job correctly in tests. It is not enough to run a program of yours.
- **Not available yet:** do not rely on it. "Planned" means that nothing is finished and work may not have begun. "Written, not tested" means that the code is there, but no test shows that it works. "Nothing decided" means that there is no plan either way.

Everything that works is in the main version on the project page, so you can try it. The last column says where this guide shows how. The lines with Wine need the most work: you have to build a compiler and Wine first.

**How to read the numbers:** a check compares one result with the right answer. One test can contain many checks. A random case is a calculation with numbers chosen by chance. "0 wrong" means that every answer was right.

### 2.1 Alpha: what works

The tests in this table were run on 30 and 31 December 2026. See also the remarks below the table. Lines that begin with "With Wine" need the version of Wine from [7.2](#72-build-wine-for-alpha-programs).

| Feature | State | How it was tested | Try it |
|---------------|------------|-----------------------|-------|
| With Wine: the command `axp98`, which starts an Alpha program | Works in some cases | 76 checks each on private screens with X11, Wayland and Xwayland: the first start, **exit codes** (the number with which a program says how it ended), messages, settings, what a program can see, and Minesweeper, Notepad and Calculator of Windows NT 4.0 opened, used with the keyboard and closed. 0 wrong. 151 more tests with a stand-in for Wine, 0 wrong. | [7.3](#73-start-a-program) |
| With Wine: installed Alpha programs in the menu of the desktop | Works in some cases | 53 checks each on private screens with X11 and with two Wayland desktops, 0 wrong. A setup program made for the purpose was installed in six ways. Each entry was started as a desktop does it, and removed again. 134 more tests with stand-ins, 0 wrong. An original setup program of 1995 was tried with a slightly older version: its three programs got entries, and the entries went away when it was uninstalled. | [7.9](#79-your-programs-in-the-menu) |
| With Wine: programs with windows and menus | Works in some cases | 7 programs of Windows NT 4.0 for Alpha were started on a private test screen: Minesweeper, Solitaire, Calculator, Notepad, Pinball, Paint and WordPad. All 7 started and looked right in pictures of that screen. 7 checks of typing, menus, saving, moving windows and copying text, and 6 checks with WordPad and Paint: 0 wrong. Minesweeper also ran once on a real desktop, see the remarks below the table. | [7.3](#73-start-a-program) |
| With Wine: the same picture as on a normal PC | Works in some cases | 8 programs of Windows NT 4.0 for Alpha were compared, point by point, with the same programs for normal PCs in the same Wine: About Windows, Minesweeper, Calculator, Notepad, FreeCell, Solitaire, Clock and Character Map. The pictures were equal, except two lines in Minesweeper, see below. The two tests that do this, M7 and M8, made 104 checks in all, 0 wrong. They also have planned checks for which there is no test yet. | [11.8](#118-tests-with-wine) |
| With Wine: programs that only print text | Works in some cases | 9 programs of Windows NT 4.0 and its Resource Kit gave the right results: `cat`, `wc`, `sleep`, `robocopy`, `find`, `fc`, `comp`, `attrib` and `tree`. | [7.3](#73-start-a-program) |
| With Wine: programs that use several threads | Works as a part | Test programs made for the purpose: 15 checks with up to 32 threads at once, and 460,037 checks with a thread that another thread stops. 0 wrong. | [7.2](#72-build-wine-for-alpha-programs) |
| The project's own three test programs, in a terminal | Works | Each program was placed at two different places in memory and had to print exactly the right text. 6 runs, 0 wrong. | [11.6](#116-run-the-three-test-programs) |
| Small text-only tools that were made for Windows NT on Alpha in the 1990s | Works in some cases | 13 tools were started once each, together with the file `msvcrt.dll` from Windows for Alpha. 5 gave the right result: one showed a text file, one counted its words, two waited for the right time, and one showed the date and time. 5 more ran to their end, but their result was not checked. 3 stopped with a message. Without `msvcrt.dll`, 6 of the 13 stopped. | [11.4](#114-try-small-text-tools) |
| Individual functions from Windows **DLLs**, files with functions that several programs share | Works as a part | 12,668 checks, 0 wrong: 6,334 with the files of Windows NT 4.0 and 6,334 with those of Windows 2000. The files were `msvcrt.dll` and `crtdll.dll` for Alpha. | [11.3](#113-build-and-test-the-alpha-engine) |
| Reading a Windows NT program file and placing it in memory | Works as a part | 20,193 checks with good, damaged and cut-off files, 0 wrong. Files of the wrong kind are refused with a message ([10.1](#101-troubleshooting-tables)). | [11.3](#113-build-and-test-the-alpha-engine) |
| Instructions for whole numbers, for memory and for jumps (going on at another place in the program) | Works as a part | 289 tests with results worked out from the Alpha manual, 164,670 further checks, and 201,986 random cases compared with **QEMU**, another program that knows the Alpha processor. 0 wrong. | [11.3](#113-build-and-test-the-alpha-engine), [11.5](#115-the-larger-alpha-test) |
| Calculations with fractions (**floating point**) | Works as a part | 184 cases worked out by hand and 1,000,000 random ones, compared with an exact calculation. 0 wrong. | [11.3](#113-build-and-test-the-alpha-engine) |
| Two **threads** (lines of work inside one program) at once, calls from Alpha code to a function on your PC and back, stopping cleanly at an error | Works as a part | 3,509 checks, 0 wrong. | [11.5](#115-the-larger-alpha-test) |
| Code made by a **compiler**, a tool that turns a programmer's text into a program | Works as a part | One test program was built in 4 ways, for Alpha and for the PC. Both had to print the same. 4 runs, 0 wrong. | [11.5](#115-the-larger-alpha-test) |
| Showing instructions as readable text, for developers | Works as a part | 663 ways to write an instruction and 8,832 instruction numbers, 0 wrong. | [11.5](#115-the-larger-alpha-test) |
| With Wine: sound | Works as a part | The sound recorder of Windows NT 4.0 for Alpha played a tone of 3 seconds, once with Wayland and once with X11. The tone arrived at a sound server, the program that passes sound on, which had no loudspeaker. 2 runs, 0 wrong. No other program with sound was tried. | - |
| Alpha programs on a real desktop with `axp98` | Not available yet (written, not tested) | Nobody has run the command on a real desktop. An earlier version of the same work showed Minesweeper there once, see below. | [7.3](#73-start-a-program) |
| Alpha programs with a real graphics card or a real sound device, printing, 3D graphics | Not available yet (written, not tested) | The complete Wine has the parts for all of this. No program was tried with them. | - |
| A package to install, and opening an Alpha program with a double-click | Not available yet (planned) | No test | - |
| Faster running with a **JIT**, a translator that works while the program runs ([4.1](#41-the-alpha-half)) | Not available yet (planned) | No test | - |
| Programs for the **64-bit** test version of Windows ([3.1](#31-dec-alpha-computers)) | Not available yet (nothing decided) | A file marked as this kind is refused with a message. | - |

**About the programs with Wine:**

- **On a real desktop:** Minesweeper ran in a window of its own on one KDE desktop with Wayland. It was drawn by the processor and had no sound. That was an earlier version of the same work, built with other options, and it was started without `axp98`. No other Alpha program was tried on a real desktop.
- **Nobody has worked with these programs for long.** They were started, looked at and closed again, and a few actions were tried.
- **Minesweeper draws two lines a little too long.** This comes from the program itself, not from axp98.
- **Run again on 31 December 2026:** a few parts of this version of Wine had been changed after the first tests. So it was built again from the final patches, and the tests with Wine were repeated. All 7 programs with windows started again, and all checks gave the right result. At first the checks of typing failed, because their script did not wait long enough for the first window. The script was corrected.
- **Two builds of Wine:** the tests of `axp98` used the complete Wine that [7.2](#72-build-wine-for-alpha-programs) describes, built on 31 December 2026 from the public patches. The other tests used a smaller build without Wayland, sound and 3D graphics.

### 2.2 PC-98: what works

The tests in this table were run from 30 December 2026 to 1 January 2027. The 14 titles were tried with version 0.1.0 of `pc98run`, and the Windows programs without it, in our Wine. Everything else was tested with version 0.2.0. "The free test disks" are disks that this project made itself.

| Feature | State | How it was tested | Try it |
|---------------|------------|-----------------------|-------|
| Telling what a **disk image** (a file that holds a whole disk) or a program is | Works | 23 tests with small disk images and programs made for the purpose, some of them damaged on purpose. 0 wrong. | [6.2](#62-what-is-this-file) |
| Showing what would be done, without doing it | Works | Tried by hand with small examples made for this guide. The plan was shown, nothing was started and no file was written. | [6.3](#63-what-would-happen) |
| Starting games and programs in a window of their own | Works in some cases | 14 titles were tried with real emulators and 13 started. In 5 of them the game itself was seen running. The others got as far as a title picture, an introduction, a menu or a question. See the remarks below the table. | [6.7](#67-starting-a-title) |
| Changing disks while a game runs | Works in some cases | One title went on correctly after a disk change in Neko Project II kai. The free test disks were changed in Neko Project II kai, Neko Project II and DOSBox-X, on two kinds of private screens. 0 wrong. | [6.8](#68-changing-disks-while-a-game-runs) |
| Finding all disks of a game, making private copies, keeping the originals unchanged, choosing the way to the screen | Works as a part | 69 tests. Small stand-in programs took the place of the emulators. 0 wrong. | [11.7](#117-test-pc98run) |
| Finding your saves again, whichever disks of a title you open | Works | 161 tests with stand-ins, 0 wrong: 106 with disks and 55 with folders. A free test disk also saved inside each of the three emulators, found its save again, and went on with it in the next emulator. Saving inside a real game was not checked. | [9.2](#92-what-pc98run-writes-when-it-starts-a-title) |
| Keeping settings and saves of the versions 0.1.0 and 0.1.1 | Works | Both versions wrote the folders of seven made-up titles, and version 0.2.0 opened them, with stand-ins for the emulators, and the other way round. 127 checks for each of the two versions, 0 wrong. | [9.2](#92-what-pc98run-writes-when-it-starts-a-title) |
| Sound, game controllers, Japanese typing, copying text between windows | Not available yet (written, not tested) | No test. These things are the work of the emulators. | - |
| Drawing with the graphics chip of your PC | Not available yet (written, not tested) | Tried only with a replacement that lets the processor draw, not with a real graphics card. | - |
| The emulator Neetan | Not available yet (written, not tested) | `pc98run` was never tried with it. | - |
| CD images, and games that must first be installed on a hard disk | Not available yet | `pc98run` recognises both and says that it cannot use them. | - |
| Windows programs made for the PC-98, with our Wine | Works in some cases | 13 titles were tried on a private test screen. Four were stopped by faults in Wine. With our patches, two of these games install and reach the playing screen, one shows its pictures, and one installer opens. The other nine run as far as in Wine without the patches. Playing and sound were not tested. `pc98run` recognises a Windows program but does not start it. | [6.9](#69-windows-programs-for-the-pc-98) |
| Entries in the menu of the desktop | Works in some cases | The free test disks, hard disk images and a small program in a folder were opened in real emulators, on private screens with X11 and with Wayland and Xwayland. Each got its entry, was started from it without its original files, and was uninstalled. A script did this. It read the entries as a desktop does, but no menu was on the screen. 50 more tests with stand-ins. 0 wrong. It was not tried with a real game or on a real desktop. | [7.9](#79-your-programs-in-the-menu) |
| Questions and error messages in a window, when there is no terminal | Works in some cases | Two messages and three questions (which program to start, whether to uninstall a title, and whether its disks were moved), each with PySide6, kdialog and zenity, on the same private screens. 0 wrong. | [6.7](#67-starting-a-title) |
| Opening a file with a double-click | Not available yet (written, not tested) | The files for it exist. Nothing installs them, and a double-click was not tried. | - |

**About the 14 titles:** they were tried by the project on 30 December 2026 and not again for this guide. Each was started from a private copy, on a test screen without sound, and judged by pictures of that screen. 12 of the 13 ran in Neko Project II kai. One of these 12 also ran in Neko Project II and in DOSBox-X. The last one, a folder with a DOS program, ran in DOSBox-X. Nobody has played a title from start to end, and saving inside a game was not checked. The title that did not start stopped at a line of text in both Neko Project programs.

### 2.3 Where these results come from

All tests except those with the 14 titles were run for this guide on one x86-64 Linux PC. Those without Wine used the main version of the project with the short code `70594b3`, except for the first test in [11.3](#113-build-and-test-the-alpha-engine), which was run again later and has more checks now. By such a code, **Git** names one exact version of all files. Git is the program that keeps the project's files and their history. The tests of `pc98run` in [11.7](#117-test-pc98run) were run again with version 0.2.0 on the same PC. The 14 titles were tried with version 0.1.0.

The tools were the compiler **GCC** 16.2.1, **Python** 3.14.10 and QEMU 11.2.0. Python is a programming language. `pc98run` and the test scripts are written in it. The test with code from a compiler needs a special compiler for Alpha, which hardly anyone has. Without it that one test is left out. The tests with Wine used Wine 12.0-rc3 with the patches of this project. They ran on the same PC, in a closed box without network, sound card and graphics card.

### 2.4 What these tests do not show

- **Few real programs were used for long:** on the Alpha side 13 small tools without Wine and 23 programs with it, on the PC-98 side 14 titles. [2.5](#25-older-alpha-programs-windows-nt-31-to-40) tells about a short test with many more Alpha files. Other programs do more surprising things.
- **Recognition can be wrong.** How often `pc98run` is right about real old disks has not been counted.
- **Without Wine, only two threads were tested at a time.**
- **The Alpha engine was not compared with a real Alpha computer.** No test ran on a real Windows NT either.
- **Only two original setup programs for Alpha were tried.** What they had installed was hardly used. All other tests with installing used a setup program of our own. Game controllers and programs that use a network were not tried either.
- **Speed was not measured.** The only exceptions: the first start of `axp98` took about 30 seconds, and the windows of three small programs then came after about 4 seconds. A program that looks at every font of the PC, such as the character map of Windows NT 4.0, needed more than two minutes on a PC with thousands of fonts.
- **Only one PC was used.** Other Linux systems and other processors have not been tried.

### 2.5 Older Alpha programs: Windows NT 3.1 to 4.0

On 31 December 2026, 430 files for Alpha from four old disc sets were tried in the closed box with Wine. Most of them are small tools for administrators and programmers. This was the result before the repairs:

| Files | Result |
|------|----------------------------------|
| 139 | Did what was checked. That was one action or one look at the window for each program, not everything that it can do. |
| 36 | Started, and were only looked at. |
| 37 | Libraries. They were loaded and not used. |
| 86 | Need something that was not there, for example a network, another program, a library that is not on the disc, or a function that Wine does not have. |
| 60 | Did something wrong. |
| 72 | Cannot run here: parts of Windows itself that control devices, and programs for **POSIX**, a set of rules for Unix programs. |

Then 21 faults were repaired. Most of them were faults of Wine that programs for normal PCs had too. Programs for Windows NT 3.1 and 3.5 now find the system functions of that time. The tool bars of programs for Windows NT 3.1 are right, and so are button pictures that a program keeps in a font of its own. Old process lists and monitors show the idle process, as on Windows NT. Its time also holds what your Linux programs use. Many of the programs with these faults were run again, but not all 430 files.

Some old tools for administrators still do not work:

| What the tool does | What happens |
|----------------------|--------------------|
| Changes user accounts and groups | The tool stops or shows an error. |
| Shows performance counters, for example the load of each program | The list is empty, or the tool does not end. |
| Shows shared folders and who uses them | The tool shows an error. |
| Asks other devices over SNMP, a language for network devices | The tool stops. |

**Services:** a service is a program that runs in the background. Services for Alpha start now. If you made one with an older version of axp98, remove it and make it again.

## 3. The two old computers

**In plain words:** an Alpha computer ran Windows, but its processor spoke a different language from the one in a PC. A PC-98 was the opposite case: its processor was a close relative of the ones in today's PCs, but nearly everything around it was different.

### 3.1 DEC Alpha computers

DEC brought out the Alpha processor in 1992. It handled numbers of 64 **bits**. Most PCs of those years handled 16 or 32 bits. A bit is the smallest unit of information, a 0 or a 1. The Alpha was one of the fastest processors of its day. It was used in workstations and servers.

Microsoft made Windows NT for several kinds of processor, and Alpha was one of them. Software makers had to prepare a separate Alpha version of each program. The last version of Windows sold for Alpha was Windows NT 4.0. Work on Windows 2000 for Alpha was stopped in 1999, before it was finished, so only test versions of it exist.

Microsoft also used Alpha computers while it developed the first 64-bit Windows. That Windows for Alpha was never sold. This guide calls it the 64-bit test version. All other Windows programs for Alpha are 32-bit programs.

**Why the programs do not run by themselves:** a program file is a long list of instructions, and each instruction is stored as a number. Each kind of processor has its own numbers. The number that means "add" on an Alpha means something else, or nothing at all, on an x86-64 processor. So another program has to carry out the Alpha instructions. That is the job of axp98.

### 3.2 NEC PC-98 computers

The first model, the PC-9801, came out in 1982. Later came the **PC-9821** models. For more than ten years the PC-98 was the most common personal computer in Japan. Then the kind of PC used in the rest of the world, together with Windows, took its place.

In this guide, a "normal PC" is a PC of that other kind. It descends from the **IBM PC** of 1981, and old texts call it "IBM-compatible".

Most PC-98 programs were made for **DOS** (Disk Operating System), the simple system without windows that came before Windows. **MS-DOS** is Microsoft's version of it. Many games did not even use DOS: their floppy disks started by themselves. Such a disk is called a **boot disk**. Later there were also special versions of Windows for the PC-98.

The processors in PC-98 computers belong to the **x86** family, the same family as today's PC processors. But a PC-98 is not a normal PC:

- It has its own **BIOS** (Basic Input/Output System). This is the small built-in program that starts a computer and offers simple services, such as "read a key" or "show a letter".
- It has its own graphics chips. The usual picture has 640 by 400 dots, and many models show 16 colours chosen from 4,096.
- It keeps its Japanese characters, called **kanji**, in a chip inside the computer.
- Many games use a sound chip that makes **FM sound**, the bright, artificial music that is typical of the time.
- Programs reach the keyboard, the disk drives and other parts under fixed numbers, like house numbers. The PC-98 uses other numbers than a normal PC.

**Why the programs do not run by themselves:** the processor would understand most of the instructions. But as soon as the program asks the PC-98 BIOS for a letter, or writes to a graphics chip, there is nothing there to answer.

### 3.3 Side by side

| Question | Alpha program | PC-98 program |
|--------------|--------------|--------------|
| Does a modern PC processor understand its instructions? | No | Mostly yes |
| Can Linux start the file by itself? | No, it is a Windows file | No, it is a DOS file or a boot disk |
| What is missing? | An Alpha processor, and the functions of Windows | NEC's BIOS, graphics, sound, keyboard and disk parts |

## 4. How axp98 is meant to run the old programs

**In plain words:** for Alpha programs, axp98 reads each instruction and does on your PC what the Alpha processor would have done. For PC-98 programs, axp98 recognises the file and hands it to a helper that imitates the missing parts of the PC-98.

> **Not available yet:** the step with a broken arrow in the second drawing, and everything marked so in the text. They are plans and can change.

### 4.1 The Alpha half

![Drawing of the Alpha half: your Alpha program goes to the Alpha engine, which is part of axp98. The engine asks Wine, with the patches of axp98, for Windows functions, and Wine shows the program on your Linux desktop in its own window. All steps work in part.](images/alpha-half.svg)

*Drawing 1: the way of an Alpha program.*

1. The program file is opened and placed in memory. *This works as a part.*
2. The Alpha engine takes one Alpha instruction at a time, works out what it means and does it. A program that works like this is called an **interpreter**. *This works as a part.*
3. Sooner or later the program asks Windows for something, such as "open a window" or "save this file". Windows has thousands of such **functions**, small jobs that a program can ask for by name. The engine passes them to **Wine**, a separate free project that provides the functions of Windows on Linux. Wine does not know Alpha programs by itself. axp98 has **patches**, files with changes to its source code, that teach it to. *This works in some cases, with a version of Wine that you build yourself.*
4. The window appears. *This works in some cases on a private test screen. On a real desktop it was seen once.*

The command `axp98` does the work around these steps. A program like that is called a **launcher**. It looks at the file, prepares the Windows folder, starts Wine with the right settings, and explains errors ([chapter 7](#7-using-it-alpha-programs)).

Most of Wine's own code for Alpha programs is Alpha code too. It was made with a compiler for Alpha, and the engine carries it out just like the program. Only the lowest part of Wine, which talks to Linux, runs directly on your processor.

There is also the test tool `axprun`, which works without Wine. It answers a small number of Windows functions itself, enough for simple text programs ([11.4](#114-try-small-text-tools)).

An interpreter is simple and exact, but not fast. Later it could be joined by a **JIT** ("just in time" translator). A JIT translates a piece of the program the first time it is needed and then runs the translation, which is faster. *Not available yet.*

### 4.2 The PC-98 half

![Drawing of the PC-98 half: your program, folder or disk image goes to pc98run, which is part of axp98. It recognises the file and picks a helper. For DOS programs and disks that start by themselves the helper is a PC-98 emulator, which shows the program in its own window. This works in some cases. For Windows programs the helper is meant to be Wine. This is not available yet.](images/pc98-half.svg)

*Drawing 2: the way of a PC-98 program.*

1. You give `pc98run` a program, a folder or a **disk image**. A disk image is one file that holds everything that was on a floppy disk or hard disk.
2. `pc98run` finds out what it is and looks for the other disks of the same game. *This works.*
3. It picks a helper. For DOS programs and boot disks the helper is an **emulator**. Good free PC-98 emulators already exist, so `pc98run` uses them. It knows four: Neko Project II kai, Neko Project II, DOSBox-X and Neetan. They are separate projects and not part of axp98. *This works in some cases with the first three. With Neetan it was never tried.*
4. For Windows programs made for the PC-98 the helper is meant to be Wine. *`pc98run` does not do this yet. You can start them by hand, see [6.9](#69-windows-programs-for-the-pc-98).*
5. The program opens in its own window. *This works in some cases for DOS programs and boot disks.*

### 4.3 Real windows and your own graphics card

> **Not available yet:** this section describes the goal. The text says which parts of it exist.

The goal is that an old program opens in a real window of your desktop, with a title bar and an entry in the task bar. The drawing is meant to go through the graphics **driver** of your own PC, the program that controls your graphics card.

- **Alpha programs:** they ask Windows to draw their windows and menus. Wine answers these requests with real windows. There is no picture of an old screen inside a window. Until now the processor did all the drawing. A real graphics card was not tested.
- **PC-98 programs for DOS:** they write straight to the graphics chips of the PC-98. Those chips must be imitated. There is no way around it. The goal is that the finished picture appears in a normal window and that your graphics card enlarges it. [Section 8.4](#84-pc-98-the-window-and-the-drawing) says how far this is today.

### 4.4 Is axp98 an emulator?

Partly. The Alpha engine imitates the Alpha processor. It does not imitate the rest of an Alpha computer: no disks, no network card, no start-up screen, no installed copy of Windows. That is the difference from emulators that imitate a complete Alpha computer. For PC-98 programs, axp98 leaves the imitating to emulators made by others.

## 5. What you need, and what you do not need

**In plain words:** to try PC-98 programs you need Linux, Python and one of the free PC-98 emulators, and your own copy of the old program. To try the Alpha engine you need a few free tools for building programs. To run Alpha programs with windows you build a special version of Wine once. For that you need more tools, some patience, and about 12 GB of free space. The aim is that you never need the old computer, its BIOS or its font.

### 5.1 Today

**What you need for each goal:**

| What you want to do | What you need |
|---------------|--------------------|
| Look at PC-98 files with `pc98run` ([6.2](#62-what-is-this-file)) | Git and Python 3 |
| Start PC-98 programs, or only show the plan for it ([6.3](#63-what-would-happen), [6.7](#67-starting-a-title)) | Git, Python 3 and at least one PC-98 emulator ([6.4](#64-the-emulators)) |
| Build the Alpha engine and try small text tools ([11.3](#113-build-and-test-the-alpha-engine), [11.4](#114-try-small-text-tools)) | Git, GCC and `make` |
| Run the larger Alpha test ([11.5](#115-the-larger-alpha-test)) | Git, GCC, `make` and Python 3. QEMU if you want the comparison. |
| Run Alpha programs with windows ([7.2](#72-build-wine-for-alpha-programs)) | Git, Python 3, everything that Wine needs to be built, and a compiler for Alpha that you build too. The list is in [alpha/wine/README.md](../alpha/wine/README.md). |

**What these things are:**

| Thing | What it is for |
|-----------|------------------|
| A PC with an x86-64 processor and Linux | axp98 is made for it. Other kinds of processor have not been tried. |
| Git | Fetches the project's files. |
| Python 3 | Runs `pc98run`, `axp98` and the test scripts. |
| GCC and **make** | GCC is a compiler: it turns the **source code**, the text that programmers write, into a program. `make` tells it what to build. |
| **MPFR** | A free **library** that calculates with extra digits. A library is a collection of functions for other programs. The floating point test uses it as a second opinion. You can leave it out: the test notices that and checks without it. |
| QEMU, the command `qemu-alpha` | A free emulator that also knows the Alpha processor. The larger Alpha test compares axp98 with it. You can leave it out: the comparison is then skipped. |

[Section 11.1](#111-get-the-tools) shows how to install them.

### 5.2 Other things you may wonder about

| Thing | Do you need it? |
|----------|--------------------|
| Your own copy of the old program or game | Yes. This project contains no old programs, disk images, BIOS files, Windows files or fonts from the old computers. This guide does not say where to download them. |
| An Alpha computer or a PC-98 | No |
| The original PC-98 BIOS | No. The emulators bring their own replacement, and `pc98run` gives them no original BIOS file. The exception is below the table. |
| NEC's original font (the shapes of the letters and kanji) | No. `pc98run` uses the free font that comes with DOSBox-X, or a Japanese font that is installed on your PC. |
| MS-DOS | No, as far as is known today. A boot disk brings what it needs. For other disks and for programs in a folder, `pc98run` uses DOSBox-X, which has its own replacement for DOS. |
| Wine | For Alpha programs with windows, yes: version 12.0-rc3 with the patches of this project, built by you ([7.2](#72-build-wine-for-alpha-programs)). The Wine of your Linux system does not work for this. For PC-98 programs, not today. |
| An installed copy of Windows NT | No. Some programs need a few files from a Windows disc, such as `mfc42u.dll`. You have to use your own disc ([7.7](#77-missing-libraries)). |

**The exception:** some PC-98 disks hold programs written in **N88-BASIC**, NEC's version of the BASIC programming language. Part of N88-BASIC was stored in a **ROM** (read-only memory), a chip in the computer whose contents cannot be changed. Such disks probably need the contents of that chip. They may not work without it.

## 6. Using it: PC-98 programs

**In plain words:** the command `pc98run` looks at a PC-98 disk image, program or folder and tells you what it is. It can show what it would do, and it can start the title with a PC-98 emulator that you have installed. It works on a private copy, so your original files stay as they are. This is a first version: most titles that were tried started, but not all, and sound was not tested.

A **title** is one program or game with all its disks.

### 6.1 Get it and call it

`pc98run` is in the main version of the project. [Section 11.2](#112-get-the-project) shows how to fetch it. Nothing has to be built or installed.

1. Open the program called Terminal or Konsole from the menu of your desktop.
2. Type the two lines below. Press Enter after each one. `cd` means "change directory": it takes you into the project's folder.

```sh
cd ~/axp98
pc98run/bin/pc98run --version
```

The answer is `pc98run 0.2.0`. If you see an error instead, look at [10.1](#101-troubleshooting-tables).

A **command** is a line that you type to start a program. A word in it that begins with `--` is an **option**. It changes what the command does. After the options come the files: one program, one folder, one disk image, or several disk images of the same title.

If a name contains spaces, put it in quotation marks:

```sh
pc98run/bin/pc98run --info "$HOME/Games/Hello (Disk 1 of 2).fdi"
```

`$HOME` is another way to write your home folder. Here you do type the `$`. It is needed because `~` does not work inside quotation marks.

The other examples in this chapter show only the name of the file, to keep the lines short. You have to type the folder too, as in the line above. In most terminals you can also drag a file from the file manager into the window, and its full name appears. The files in the examples were made for this guide.

### 6.2 What is this file?

The option `--info` shows what a file is. It only reads.

**A boot disk:**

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

More can appear:

| You see | Meaning |
|--------------|--------------------|
| `(recognised by size and name)` | The file has no mark of its own that says what it is. The kind is a good guess. |
| `starts:` and a name | The program that the disk starts |
| `installer:` and a name | A program that installs the game on a hard disk |
| `These disks look like an installation set` | The game must first be installed on a hard disk. `pc98run` cannot do that yet. |
| `N88-BASIC format` | The disk may need the chip described in [5.2](#52-other-things-you-may-wonder-about). |

**A folder:** the answer is only `folder` and the number of DOS programs in it. For more, use `--info` with one of the programs.

**A program:**

```text
$ pc98run/bin/pc98run --info HELLO.COM
HELLO.COM: pc98 (PC-98 5.5, IBM PC 0.0 points)
  pc98 +4.0: INT 18h (PC-98 keyboard and screen) x3
  pc98 +1.5: text PC-98
```

A DOS program for the PC-98 and one for a normal PC look the same from outside. No mark in the file says which it is. So `pc98run` looks for clues and gives points for them.

- `+4.0` is the number of points for this clue. `x3` means that it was found three times.
- `INT 18h` is the code with which a program calls the BIOS of the PC-98. The `h` only says that the number is written in the **hexadecimal** system, which counts in sixteens.
- One side needs at least 3 points and at least twice as many as the other. Otherwise the answer is `unknown`.

| Word | Meaning |
|--------|--------------------|
| `pc98` | A DOS program for the PC-98 |
| `ibmpc` | A DOS program for normal PCs. `pc98run` would start it in DOSBox-X as a normal PC. |
| `unknown` | Too few clues, or clues for both. Go by where the program came from. |
| `windows` | A Windows program. `pc98run` does not start it. Try Wine. |
| `not-a-program` | The file is something else. |

`unknown` is common with programs that were packed to save space, because packing hides the clues.

### 6.3 What would happen?

The option `--dry-run` shows every step that `pc98run` would take, and takes none of them. Nothing starts and no file is written. It needs at least one installed emulator that can open this kind of title. This is a shortened example:

```text
$ pc98run/bin/pc98run --dry-run "Hello (Disk 1 of 2).fdi"
title:   Hello
...
engine:  DOSBox-X
disk 1:  Disk 01 - Hello (Disk 1 of 2).fdi
disk 2:  Disk 02 - Hello (Disk 2 of 2).fdi
step:    copy
...
note:    found 1 more disk of this title
note:    starting HELLO.COM, because it is the only program
...
```

Here `pc98run` was given the first disk and found the second one by its name.

**Careful with one word:** `pc98run` calls the emulator an `engine`. This has nothing to do with the Alpha engine of chapter 2.

The full answer also contains folder names from your home folder and the name of your graphics card. Read [12.1](#121-what-to-put-in-a-report) before you send it to anyone.

### 6.4 The emulators

`pc98run` needs at least one of these. It tries them in the order of this table and takes the first one that is installed and can open the title. There is one exception: Neetan can change the inner order of a hard disk image, and another emulator may then not start it. So `pc98run` gives a hard disk image to Neetan only if you ask for it with `--engine neetan`, and first keeps another copy of a private copy that a different emulator has used.

| Emulator | Name for `--engine` | What it can open for `pc98run` | Tried with real titles? |
|---------------|-----------|--------------------|---------------|
| 1. [Neko Project II kai](https://github.com/AZO234/NP2kai) | `xnp21kai` | All kinds of disk images in [6.6](#66-kinds-of-disk-images), if one of the disks starts by itself. No folders. | Yes: 12 started, 1 did not |
| 2. [Neko Project II](http://nonakap.org/np2) | `xnp2` | D88, FDI, HDM, HDI, NHD and THD, if one of the disks starts by itself. No folders. | Yes: 1 started, 1 did not |
| 3. [Neetan](https://github.com/neetandev/neetan) | `neetan` | D88, FDI, HDM, NFD, HDI, NHD and THD, if one of the disks starts by itself. No folders. | Never |
| 4. [DOSBox-X](https://github.com/joncampbell123/dosbox-x) | `dosbox-x` | D88, FDI, HDM, NFD, HDI and NHD. Also disks without DOS, single programs and folders. | Yes: 2 started |

**Which one should you install?** Neko Project II kai for games on disk images, and DOSBox-X for programs in a folder and for disks without DOS. With both of them, `pc98run` can open every kind in 6.6 and folders too. DOSBox-X also brings the free font that `pc98run` gives to the other emulators. The project pages of the emulators say how to install them.

The option `--list-engines` shows which emulators `pc98run` finds on your PC:

```text
$ pc98run/bin/pc98run --list-engines
xnp21kai  Neko Project 21/W kai (xnp21kai)     /usr/bin/xnp21kai
xnp2      Neko Project II (xnp2)               not installed
neetan    Neetan                               not installed  (untested)
dosbox-x  DOSBox-X                             /usr/bin/dosbox-x
```

The first word is the name for `--engine`. The last column says where the emulator is, or `not installed`. `(untested)` means that `pc98run` was never tried with it. The name `Neko Project 21/W kai` in this list is Neko Project II kai.

### 6.5 Options that only show something

These options start nothing and change nothing.

| Option | What it does |
|-------------|--------------------------|
| `--info` and files | Shows what the files are, then stops. |
| `--info` without files | Shows how each emulator would reach your screen, then stops. See [8.4](#84-pc-98-the-window-and-the-drawing). |
| `--dry-run` | Shows what would be done. You can add any option from [6.7](#67-starting-a-title) to see its effect. |
| `--list-engines` | Shows the emulators that `pc98run` knows, then stops. |
| `--version` | Shows the version, then stops. |
| `--help`, or short `-h` | Shows all options, then stops. |

### 6.6 Kinds of disk images

**CD images**, such as `.iso` and `.cue`, cannot be used yet. Archives, such as `.zip` and `.lzh`, must be unpacked first.

The names in the first column are only names of file kinds. You do not need to know what the letters stand for. "Needs its ending" tells you what happens if a file has the wrong ending: with "No", `pc98run` looks at the contents and recognises it all the same.

| Kind | Usual&nbsp;ending | Holds | Needs its ending? | Recognition tested? | Real title started? |
|-------|--------------|-------------------|--------------|----------------|----------|
| D88 | `.d88`, `.d98` | one or more floppy disks | No | Yes | Yes |
| FDI | `.fdi` | one floppy disk | No | Yes | Yes |
| HDM | `.hdm`, `.xdf` | one floppy disk, without any extra description of the disk | Only if no DOS files are on it | Yes, with `.hdm` | Yes |
| NFD | `.nfd` | one floppy disk | No | Yes | Yes |
| VFDD | `.fdd` | one floppy disk | No | Yes | No |
| DCP | `.dcp`, `.dcu` | one floppy disk | Yes | Yes, with `.dcp` | No |
| FIM | `.fim`, `.dip` | one floppy disk | Yes | Yes, with `.fim` | No |
| HDB | `.hdb` | one floppy disk in the format of N88-BASIC | No | Only by hand, with one example | No |
| HDI | `.hdi` | a hard disk | No | Yes | Yes |
| NHD | `.nhd` | a hard disk | No | Yes | No |
| THD | `.thd` | a hard disk | Yes | Only by hand, with one empty example | No |

HDM files can have other endings too, such as `.2hd`, `.tfd`, `.dup`, `.bin` and `.img`.

### 6.7 Starting a title

**State:** works in some cases. 13 of 14 titles started ([2.2](#22-pc-98-what-works)). Keep a **backup**, a copy in another place, of old disks that you cannot replace.

1. Install at least one emulator from [6.4](#64-the-emulators).
2. Give `pc98run` the first disk of the title, without `--info` and `--dry-run`:

```sh
pc98run/bin/pc98run "$HOME/Games/Hello (Disk 1 of 2).fdi"
```

3. `pc98run` looks for the other disks in the same folder and puts them in order. It makes a private copy of them ([9.2](#92-what-pc98run-writes-when-it-starts-a-title)).
4. If it is not clear which program starts the title, whether a program is for the PC-98 or for a normal PC, or which saves belong to the disks, `pc98run` asks you. It remembers the answer.
5. The emulator opens its window. Remarks from `pc98run` appear in the terminal.
6. When the title has run for ten seconds, it is in the menu of your desktop, under Games. From then on you can start it there ([7.9](#79-your-programs-in-the-menu)).
7. To end the title, close the window of the emulator. Save inside the game first.

If you did not start `pc98run` from a terminal, its questions and error messages come in a window. For this, one of the programs PySide6, kdialog or zenity must be installed. Most desktops bring kdialog or zenity.

**A program on a disk image.** A disk that starts by itself decides what runs. You cannot start another program on it directly. If the disk leads to the prompt of DOS (a line such as `A:\>`), type the name of the program there. A disk that does not start by itself needs DOSBox-X. Or copy its files into a folder and open the program there, which needs DOSBox-X too.

This is how you give it other things than disks:

| You have | What to type after `pc98run/bin/pc98run` |
|-----------------|------------------------|
| a hard disk image | its name, such as `game.hdi` |
| a folder with a DOS program | the name of the folder |
| one program in a folder | its name, such as `GAMES/HELLO.EXE`. Everything in the folder around it belongs to the title and is copied. So keep each program in a folder of its own. |
| disks that `pc98run` does not put together by itself | all their names, in the right order |

**Options that change how a title starts.** An option stands before the files. If it needs a value, the value follows after a space. This example is safe, because `--dry-run` starts nothing:

```sh
pc98run/bin/pc98run --dry-run --speed slow --sound 26k "Hello (Disk 1 of 2).fdi"
```

> **Not available yet:** no test record shows what these options do in a real game, apart from the choice of the emulator. The options are read and passed on as described: that was tested with stand-ins and with `--dry-run`.

| Option | What it is meant to do | When you would use it |
|-------------|----------------|----------------|
| `--engine` followed by one of these: `xnp21kai`, `xnp2`, `neetan`, `dosbox-x` | Uses this emulator. Without it, `pc98run` chooses as described in [6.4](#64-the-emulators). | A title does not start, or has wrong pictures or sound. |
| `--start` followed by the name of a program | Starts this program in the folder or on a disk without DOS. | `pc98run` picks the wrong program, such as the settings program of a game. |
| `--platform` followed by `pc98` or `ibmpc` | Says what the program was made for. | `--info` says `unknown` or is wrong. |
| `--speed` followed by `slow`, `normal`, `fast` or a number of MHz | Sets the speed of the imitated computer, see [8.3](#83-pc-98-speed-and-sound). | A game runs too fast or too slowly. |
| `--sound` followed by one of these: `26k`, `86`, `86+26k`, `none` | Chooses the imitated sound board, see [8.3](#83-pc-98-speed-and-sound). | There is no music, or the game asks for a certain board. |
| `--saves` followed by one of these: `auto`, `copy`, `overlay`, `original` | Chooses where changes go, see [9.2](#92-what-pc98run-writes-when-it-starts-a-title). | You want changes to go somewhere other than the usual copy. |
| `--display` followed by `auto`, `x11` or `wayland` | Chooses the way to your screen, see [8.4](#84-pc-98-the-window-and-the-drawing). | The window does not open or behaves strangely. |
| `--drawing` followed by `auto`, `gpu` or `software` | Chooses who draws the picture, see [8.4](#84-pc-98-the-window-and-the-drawing). | The picture is damaged, or drawing is slow. |
| `--drives` followed by one or two numbers, such as `1,3` | Puts these disks of the title into the drives at the start. Without it, the first two. DOSBox-X uses only the first number. | A game needs other disks than the first two when it starts. |
| `--no-siblings` | Uses only the disks that you named. "Siblings" are the other disks of the same title. | `pc98run` takes a disk that belongs to another game, or leaves out one that you need. |
| `--remember` | Keeps the options of this start for the next time. | You have found the right options for a title. |
| `--reset-saves` | Starts again from your originals. The old copy, with the saves in it, is kept under another name. | You want a fresh start, or the copy is damaged. |
| `--choose-saves` | Asks which saves belong to these disks, also if you answered that before. See [9.2](#92-what-pc98run-writes-when-it-starts-a-title). | You gave the wrong answer, or a title shows the wrong saves. It offers the saves that you did not choose, too. |
| `--add` | Puts the title into the menu of your desktop and does not start it. | You want an entry without playing first. |
| `--entry` followed by the ID of a menu entry | Starts the title of this entry. The command `axp98-menu` shows the ID. The entries use this option themselves. | You want to change something for a title whose original files are not there any more, for example with `--engine` and `--remember`. |
| `--uninstall`, together with `--entry` | Takes the title away after a question. The saves are kept in another folder, see [9.2](#92-what-pc98run-writes-when-it-starts-a-title). | The same as *Uninstall* in the menu. |
| `--no-ask` | Never asks you something. It stops instead. If only the right saves are in question, the title starts with saves of its own. | You start `pc98run` from a **script**, a text file with commands that run one after the other. |

### 6.8 Changing disks while a game runs

**State:** works in some cases. One title went on after a disk change in Neko Project II kai, and the free test disks in both Neko Projects and in DOSBox-X. `pc98run` shows these hints when it starts a title with more than one disk.

| Emulator | How to change a disk |
|---------------|--------------------------|
| Neko Project II kai and Neko Project II | Menu FDD (short for **floppy disk drive**) > the drive > Open. The window shows the disks of this title by number. |
| DOSBox-X | Hold down F12 and press O. Or: menu Drive > A > Swap disk. All disks are in drive A, and each change goes on to the next one. Drive B stays empty. A title that asks for a disk in drive B needs a Neko Project. |
| Neetan (never tried) | Hold down the right Ctrl key and press 1 for drive 1, or 2 for drive 2. |

<!-- To complete later: a first title from start to end with screenshots of free programs, keyboard and mouse,
     full screen, sound. -->

### 6.9 Windows programs for the PC-98

The PC-98 had Windows too. Programs for it are made for the same kind of processor as your PC, so nothing has to be imitated. They only need **Wine**. Old Japanese programs meet some gaps in Wine, and axp98 repairs five of them.

You need the Wine of axp98, the same one that runs Alpha programs. There is no package yet. Build it first ([7.2](#72-build-wine-for-alpha-programs)). Then make a Windows folder with Japanese settings and start the program:

```sh
export LC_ALL=ja_JP.UTF-8 WINEPREFIX=~/pc98-windows AXP98_PC98=1
~/.local/lib/axp98/wine/bin/wineboot -i
cd /folder/of/the/program
~/.local/lib/axp98/wine/bin/wine PROGRAM.EXE
```

`ja_JP.UTF-8` must be installed on your Linux. The command `locale -a` shows the list.

| Part | What it means |
|---------------|------------------------|
| `LC_ALL=ja_JP.UTF-8` | Japanese settings. Without them Japanese text becomes nonsense. |
| `WINEPREFIX=...` | A Windows folder only for these programs. Your other Wine programs are not touched. |
| `AXP98_PC98=1` | Turns the five repairs on. Without it, this Wine does the same as without them. |

The page [Windows programs for the PC-98](../pc98/wine/README.md) lists the repairs, the fonts and the habits that such programs need, and what was not tested.

**For the PC-98 or for a normal PC?** Many packages have both versions and ask you during the setup. We would choose the one for an ordinary PC (`DOS/V` or `PC/AT`), because Wine behaves like an ordinary PC. We have not compared the two choices.

## 7. Using it: Alpha programs

**In plain words:** first find out whether a program is for Alpha. That is easy. To run it with its windows, you build a special version of Wine once. That takes an hour or more, and it is easier if you have built software before. After that, the command `axp98 PROGRAM.EXE` opens the program in its own window.

> **Not available yet:** a package that you can install, and opening an Alpha program with a double-click. The command was tested on private test screens only, not on a real desktop.

If you only want to try a small tool that prints text, you do not need Wine. See [11.4](#114-try-small-text-tools) and [11.6](#116-run-the-three-test-programs).

### 7.1 How to tell whether a Windows program is for Alpha

This works today, and it has nothing to do with axp98. The command `file` is part of nearly every Linux system. Type `file`, a space and the name of the program:

```text
$ file hello.exe
hello.exe: PE32 executable for MS Windows 4.00 (console), Alpha 32-bit, 5 sections
```

You only need the words after the first comma. PE32 is the name of this kind of Windows file, and you can ignore the rest.

| You see | Meaning |
|----------|--------------------|
| `Alpha 32-bit` | A Windows program for Alpha. This is the kind axp98 is made for. |
| `Alpha 64-bit` | A program for the 64-bit test version of Windows ([3.1](#31-dec-alpha-computers)). axp98 cannot run it. |
| `Intel i386` or `x86-64` | A Windows program for normal PCs. You do not need axp98 for it. Try Wine. |
| another name, such as `MIPS R4000` or `PowerPC` | A Windows NT program for yet another kind of processor. axp98 cannot run it. |

The exact words depend on the version of `file`. They were checked with version 5.48. When axp98 is installed, `axp98 --info PROGRAM.EXE` tells you the same and more.

### 7.2 Build Wine for Alpha programs

**State:** works, but it was done on one PC only.

You do this once. You need about 12 GB of free space while you build, and about 2 GB afterwards. The exact commands are in one place only, in [alpha/wine/README.md](../alpha/wine/README.md). These are its steps:

1. **Install the tools.** The page has the line for Arch Linux and its relatives.
2. **Build the compiler for Alpha.** There was no package with it when this guide was written.
3. **Get Wine and apply the patches.** It must be exactly Wine 12.0-rc3. The script `apply.sh` applies the patches.
4. **Build Wine.** This took about 20 minutes on our PC. A few parts of Wine cannot be built for Alpha. So this step ends with an error message, and that is expected.
5. **Put everything into one folder.** The script `install.py` does that, and it checks that nothing important is missing. It needs no administrator rights. The page uses the folder `~/.local/lib/axp98`.
6. **Start a program.** See the next section.

Building and installing does not touch your own Wine, its programs and its settings.

### 7.3 Start a program

**State:** works in some cases, see [2.1](#21-alpha-what-works).

Put your program in a folder of its own, together with the files that belong to it. Then type `axp98` and its name:

```sh
axp98 ~/Games/alpha/winmine/winmine.exe
```

If the answer is `axp98: command not found`, the link from step 6 of the page is missing. This link is a second name for the command, in a folder where the terminal looks for commands. You can type the full name instead: `~/.local/lib/axp98/launcher/bin/axp98`.

- **The first start:** it takes longer, because axp98 makes a Windows folder for all your Alpha programs. That took about half a minute in our tests. In the language of Wine, such a folder is a **prefix**.
- **A program with windows:** it opens like any other program of your desktop.
- **A text program:** it writes into the terminal in which you started it. Without a terminal it gets a window of its own, which stays open until you press a key.
- **A program with a setup:** start its setup program in the same way. When it is installed, the program is in the menu of your desktop, see [7.9](#79-your-programs-in-the-menu).
- **Problems:** they are explained in one or two sentences, in the terminal or in a small window. [Section 10.1](#101-troubleshooting-tables) lists the messages.
- **Compressed programs:** if your disc has only a file such as `NOTEPAD.EX_`, the program must be unpacked first. The commands are in [alpha/tests/wine/README.md](../alpha/tests/wine/README.md#programs-from-your-own-disc).

Do not put programs directly into your home folder. axp98 asks before it starts one there, because the program would see everything in it.

### 7.4 The options of axp98

Options stand before the name of the program. What you type after the name goes to the program.

**Options that only show something, or do some upkeep:**

| Option | What it does | When you would use it |
|-------------|------------------------|-------------------|
| `--info` | Shows what a file is and which settings it has. Without a file it shows which Wine and which folders axp98 uses. | You are not sure about a file, or you write a report. |
| `--dry-run` | Shows what would be done and which folders the program would see. It starts nothing and changes nothing. | You want to look before you start. |
| `--prepare` | Only makes the Windows folder, or brings it up to date. | You want to wait now and not at the first start. |
| `--reset-alpha` | Begins with a new Windows folder. The old one stays on the disk under another name. | Alpha programs behaved well before, and now none starts. |
| `--save-report` | Saves a report about the last error. You can add a file name. It is never sent. | You want to tell us about an error ([12.1](#121-what-to-put-in-a-report)). |
| `--version`, `--help` | Show the version, or a short help. | You forgot an option. |

**Options for one start:**

| Option | What it does | When you would use it |
|-------------|------------------------|-------------------|
| `--cores` and a number | The program sees and uses only so many processor cores. `all` takes a smaller number back. | An old program stops or behaves strangely ([8.2](#82-what-axp98-does-instead)). |
| `--remember` | Keeps the options of this start for this program. | An option helped, and you do not want to type it again. |
| `--windows` and `win2000`, `nt40`, `nt351` or `wine` | Says which version of Windows the program is told. Without it, Windows 2000. | The program says that it needs another version. |
| `--display` and `auto`, `wayland` or `x11` | Chooses the system that draws the windows. Without it, that of your desktop. | A window looks or behaves wrongly. |
| `--share` and a folder | The program also sees this folder. You can use it more than once. | You want to open or save a file that is not in the folder of the program. |
| `--own-library` and a file | The program uses this library from your own disc and not the one of Wine. It is copied and used from now on. | A program works only with the original library. |
| `--console` and `auto`, `terminal` or `window` | Says where a text program writes. | The choice of axp98 does not suit you. |
| `--debug` and a word | Shows messages of Wine. | A programmer asks you for it. |
| `--jit` and `on`, `off`, `verify` or `guard` | Nothing yet. It is meant for the JIT ([4.1](#41-the-alpha-half)). | Not today. |

**Options for the menu of your desktop:** see [7.9](#79-your-programs-in-the-menu), too.

| Option | What it does | When you would use it |
|-------------|------------------------|-------------------|
| `--add` and a file | Puts this program into the menu. It does not start it. | A program has no entry. |
| `--entry` and an ID | Starts the program of this entry. | Never by hand. The entries use it. |
| `--uninstall` | Only together with `--entry`. Starts the uninstaller of the program. | Never by hand. The entries use it. |

An example: `axp98 --cores 1 --remember PROGRAM.EXE` starts the program with one core, now and every time after this.

### 7.5 What a program can see of your files

| Drive | What is in it |
|--------|------------------|
| C: | A folder that belongs to axp98. All Alpha programs share it. |
| D: to Y: | The folder of the program, and each folder that you named with `--share`. The same folder gets the same letter the next time. A program in the menu that was not copied to drive C: gets the folder of its setup program, with the letter that the setup had. |

An Alpha program finds no drive with your whole disk and no link to your documents. So an old program cannot change your other files by accident.

**This is no protection against harmful programs.** A program that knows Wine can still reach every file that you can reach, and it can use the network. Start only programs that you trust.

### 7.6 Settings that stay

`--remember` writes the options of a start into a small text file for this program. You can also write such files yourself. A file for all Alpha programs is `~/.config/axp98/alpha.ini`:

```text
[run]
cores = 1
windows = nt40
```

The file for one program is in the folder `~/.config/axp98/programs`. `axp98 --info PROGRAM.EXE` shows its name. An option that you type counts more than the file of the program, and that file counts more than `alpha.ini`.

| Name | What it does | When you would change it |
|-------------|------------------------|-------------------|
| `cores` | Like `--cores`. | An old program has trouble with many cores. |
| `windows` | Like `--windows`. | A program asks for another version of Windows. |
| `display` | Like `--display`. It counts for all programs that run at the same time. | Windows look wrong on your desktop. |
| `share` | Folders that the program may see, one on each line. | You use the same folder every time. |
| `libraries` | The names of your own libraries for this program. `--own-library` writes them. Remove a name to use the library of Wine again. | A program does not work with your own library after all. |
| `without` | Names of libraries that lie beside the program and are made for another processor. The one of Wine is used instead. | You rarely need it: axp98 tells you about such a library, and can enter the name for you. |
| `agreed` | Folders and missing libraries about which axp98 has asked you, and you said "Start anyway". axp98 writes them. Remove a line, and it asks again. | You want to be asked again. |
| `jit` | Nothing yet. | Not today. |

The page [settings.md](../alpha/docs/settings.md) is the complete list, also with the codes that axp98 gives back to scripts.

### 7.7 Missing libraries

Many Alpha programs need a **library** that Wine does not have. axp98 looks for that before it starts a program and names all that are missing. If a library came with the program, put it into the program's folder. If it is a part of Windows, the tool `axpdlls` takes it from your own disc of Windows NT or Windows 2000 for Alpha. The message shows the whole command, so that you can copy it.

| What you type | What it does | When you would use it |
|-------------|------------------------|-------------------|
| `~/.local/lib/axp98/tools/axpdlls DISC --for PROGRAM.EXE` | Copies what this program needs. | The usual way. |
| `~/.local/lib/axp98/tools/axpdlls --check PROGRAM.EXE` | Shows what is missing. It copies nothing. | You want to know it before you look for the disc. |
| `~/.local/lib/axp98/tools/axpdlls DISC NAME...` | Copies the libraries that you name, and others that they need. | You know the names. |
| `--prefix` and a folder, with each of these `axpdlls` commands | Uses another Windows folder than that of axp98. | For the test box ([7.8](#78-the-test-box)). |

`DISC` is a folder, a disc or an ISO file, which is a disc stored in one file. For an ISO file `axpdlls` needs the program `bsdtar`, and for most compressed files the program `cabextract`. The copies go into the folder `C:\windows\alphadlls`. The libraries of Visual C++, such as `mfc42.dll` and `msvcp60.dll`, go into the system folder for Alpha programs too. Some installation programs look for them there and stop when they do not find them. If you took such a library with an older version of axp98, give the command again with the name of the installation program. A library that Wine has itself is never replaced.

This project does not contain such files, and this guide does not say where to download them.

### 7.8 The test box

This section is for people who test axp98 or do not trust a program. You can skip it.

The tests of this project run in closed boxes. A program in such a box has no network and cannot see your home folder. There are two ways to start a program of your own in one:

| Way | What you see | What it needs |
|-------------|------------------------|-------------------|
| The script `look.sh` in the test box. The commands are in [alpha/tests/wine/README.md](../alpha/tests/wine/README.md). | Nothing on your screen. The program runs on a private screen, and you get a picture of it. You cannot use the mouse. | The smaller build of Wine that this page describes. |
| The script `desktop-run.sh`. See [alpha/tests/sessions/README.md](../alpha/tests/sessions/README.md). | The program opens on your desktop. It can read its own folder and nothing else of yours. Without `--yes`, `desktop-run.sh` only shows what it would do. | A build of Wine for these test sessions, made as that page says. |

`desktop-run.sh` was tested only on private screens. Its option for the graphics card was never tried.

### 7.9 Your programs in the menu

**State:** works in some cases, see [2.1](#21-alpha-what-works) and [2.2](#22-pc-98-what-works). It was tested in closed test boxes, not on a real desktop.

You do not have to do anything. **Install an Alpha program with `axp98`, or open a PC-98 title once with `pc98run`, and it is in the menu of your desktop.** It has a name and an icon there, like any other program, and one click starts it.

**PC-98 titles:**

- **When the entry comes:** when the title has run for ten seconds, or has ended earlier without an error. It is under *Games*.
- **What it starts:** the private copy with your saves. You can move or delete the original disk images. Only if you let a title work with its original files ([9.2](#92-what-pc98run-writes-when-it-starts-a-title), the choices `original` and `overlay`), they must stay where they are.
- **Its name:** it comes from the names of the disks or of their folder. The title bar shows the same name. `axp98-menu rename` changes both.
- **To take a title away:** right-click its entry. *Remove from Menu* removes only the entry. *Uninstall* asks first. Then it removes the entry and moves the private copy with your saves into another folder. The question names this folder. Your original files are not touched.
- **What gets no entry:** installation disks, disks that do not start, programs called SETUP or INSTALL, and a title that fails to start. A disk that only shows an error message does get an entry, because `pc98run` cannot see that.
- **If you move the folder of axp98:** the entries name its place. Open any title once with `pc98run` at the new place, and all entries of PC-98 titles work again. The name of the folder must not hold one of the signs `=`, `%`, `"`, `$`, `` ` `` and `\`. An entry in the menu cannot name such a folder, so there would be no entries. This is true for the Alpha programs, too.

**Alpha programs:**

- **To install a program:** start its setup program, for example with `axp98 ~/Games/alpha/quest/setup.exe`. The **menu entry** comes while the setup is still running, or right after it. If the setup made no shortcut, axp98 looks for the new program itself. When it is not clear which program is the right one, the first click asks you once.
- **To take an entry away:** right-click it. *Remove from Menu* removes only the entry. *Uninstall* removes the program. If axp98 is not sure which uninstaller belongs to it, the list of installed programs opens.
- **A program without a setup:** it gets its entry after its first run. You can move or rename its file: start it once at its new place, and the entry works again. If you delete the file, the entry goes away at the next start of axp98.
- **What gets no entry by itself:** text programs, manuals, uninstallers, and programs without a setup in a temporary folder, in the Trash or on a CD.
- **A program that its setup did not copy to drive C:** it still needs the folder of the setup program. You can move this folder to another disk if you leave a link at its old place. Start the program once from the menu after that.

axp98 never changes entries of other programs or of your own Wine.

The command `axp98-menu` shows and changes the entries. If it is not found, make the second link in step 6 of [alpha/wine/README.md](../alpha/wine/README.md), or type its full name: `~/.local/lib/axp98/menu/bin/axp98-menu`. If you use only `pc98run`, type `menu/bin/axp98-menu` in the project's folder.

| What you type | What it does | When you would use it |
|-------------|------------------------|-------------------|
| `axp98-menu` | Lists all entries, also hidden ones. | You look for a name. |
| `axp98-menu add FILE` | Puts a program, a PC-98 disk image or a folder into the menu. It does not start it. | Something is missing in the menu. |
| `axp98-menu hide NAME` | Takes an entry out of the menu. The program stays. | You do not want to see it. |
| `axp98-menu show NAME` | Puts it back. `all` in place of the name puts all of them back. | You want to see it again. |
| `axp98-menu rename NAME NEW` | Gives it another name. Put a name with spaces in quotation marks. | The name does not suit you. |
| `axp98-menu remove NAME` | Uninstalls the program. A PC-98 title keeps its saves in another folder. | You do not need it any more. |
| `axp98-menu off` | Takes all entries away and makes no new ones. | You do not want entries, or you remove axp98. |
| `axp98-menu on` | Makes entries again. This is the usual state. | After `off` or `ask`. |
| `axp98-menu ask` | axp98 asks before a program without a setup or a PC-98 title gets an entry. | You try many single programs or titles. |

The page [menu/README.md](../menu/README.md) has more about it, also what each message means.

## 8. Settings, including processor cores

**In plain words:** there is no settings window yet. `pc98run` and `axp98` have a few settings for each program, which you type or write into a small text file. Those of `axp98`, for Alpha programs, are in [7.4](#74-the-options-of-axp98) and [7.6](#76-settings-that-stay). This chapter also explains a subject that people ask about: old versions of Windows used only a few processors, and a modern PC has many processor cores.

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
2. **Technology:** for each program, 32-bit Windows keeps a list with 32 yes-or-no boxes, one for each processor. There is no box for a 33rd.
3. **Age:** DOS and Windows 95, 98 and Me were made for computers with one processor and never learned to use a second one.

### 8.2 What axp98 does instead

axp98 runs individual programs, not an old Windows. So the limits of the Windows editions do not have to apply. The aim is that a program may use all cores of your PC.

> **Only with Wine:** Alpha programs can use several cores with the version of Wine from [7.2](#72-build-wine-for-alpha-programs). The small tool `axprun` runs only programs with one thread.

- **No limit of a Windows edition:** a thread is one line of work inside a program. A program can split its work into several threads. The Alpha engine keeps nothing that threads must share, so each Alpha thread can be an ordinary Linux thread. Linux then shares the threads out over the cores of your PC. With Wine this was tested with up to 32 threads at once. A 32-bit program can see at most 32 processors, for reason 2 in [8.1](#81-why-old-windows-had-limits).
- **More cores do not help every program:** a program with one thread uses one core at a time, however many your PC has. Most small programs of the 1990s have one thread.
- **PC-98 programs:** a DOS program uses one processor. More cores do not make it faster.
- **Fewer cores for a difficult program:** some old programs were only ever tried on computers with one processor, and may fail when several of their threads really run at the same moment. For such a program, `axp98 --cores 1 --remember PROGRAM.EXE` shows only one processor, now and in future ([7.4](#74-the-options-of-axp98)).

### 8.3 PC-98: speed and sound

> **Not available yet:** these settings are written and passed on to the emulator, but no test record shows their effect in a real game. Sound was not tested at all.

**Speed.** Many PC-98 games do not limit their own speed. They run as fast as the computer does, so on a fast one they are too fast to play. That is why the imitated computer needs a fixed speed.

| After `--speed` | Neko Project (both) | DOSBox-X | Neetan | When you would choose it |
|-----------|-----------|-----------|-----------|--------------|
| `normal` (used if you choose nothing) | 19.7 MHz | 15,000 cycles | the model PC9801RA, 20 MHz | For most games. |
| `slow` | 9.8 MHz | 5,000 cycles | the older model PC9801VX, 10 MHz | A game from the 1980s runs too fast. |
| `fast` | 49.2 MHz | 40,000 cycles | the newer model PC9821AS, 33 MHz | A game from the 1990s is slow or jerky. |
| a number of MHz, from 1 to 1000, such as `12` | The nearest speed that the emulator has. `12` gives 12.3 MHz. | 750 cycles for each MHz. `12` gives 9,000 cycles. | The model with the nearest speed: 10, 16, 20, 33 or 66 MHz | None of the three words fits. |

**MHz** (megahertz) means million ticks per second, the beat of the processor. In DOSBox-X, the number of **cycles** is roughly the number of instructions carried out in each thousandth of a second. The two scales cannot be compared exactly, so the 750 cycles are an estimate. `pc98run` tells you which speed the emulator really gets.

**If you used version 0.1.0:** there, a number was not in MHz but in the emulator's own scale. `pc98run` changes the profiles of your titles once, so that they keep their speed. A number in your own file `settings.ini` stays as it is and now means MHz. Please check it.

An emulator's own number goes into a section for this emulator in the profile ([8.5](#85-pc-98-settings-that-stay)). For DOSBox-X it looks like this:

```ini
[dosbox-x]
cpu.cycles = fixed 20000
```

**Sound.** Most games expect one of two sound boards made by NEC.

| After `--sound` | Meaning | When you would choose it |
|-----------|-----------------------|------------------|
| `86` (used if you choose nothing) | PC-9801-86, the newer board. It has more voices and can play recorded sounds. | For most games. |
| `26k` | PC-9801-26K, the older board with FM sound | An older game has no music or wrong music with `86`. |
| `86+26k` | Both boards. DOSBox-X uses only the 86 board in this case. | A game asks for both. |
| `none` | No sound board | A game stops while it looks for one. |

### 8.4 PC-98: the window and the drawing

On Linux, one of two systems draws the windows: **X11**, the older one, or **Wayland**, the newer one. Your desktop uses one of them. A helper called **Xwayland** lets programs made for X11 open their windows on a Wayland desktop. Most Wayland desktops have it.

| Question | Neko Project (both) | DOSBox-X |
|-------------|----------------|----------------|
| Does it work on an X11 desktop? | Yes | Yes |
| Does it work on a Wayland desktop? | Through Xwayland. One title was tried in this way. | Through Xwayland. One title was tried in this way. A special version of DOSBox-X could use Wayland directly; this was not tested. |
| Who draws and enlarges the picture? | The processor. These emulators cannot use the graphics card. | The graphics card, through **OpenGL**, if a graphics driver works. If not, the processor. |

OpenGL is a standard way for programs to use a graphics card. `pc98run` checks whether a graphics driver for it works. Drawing with a real graphics card was not tested with a title.

Without a file, `--info` shows what `pc98run` finds on your PC. This is a shortened example. The name of the graphics card was replaced by `MY GRAPHICS CARD`.

```text
$ pc98run/bin/pc98run --info
session:       wayland, x11
...
DOSBox-X
  display: X11, through Xwayland in this Wayland session
  drawing: OpenGL: MY GRAPHICS CARD
```

| Option and value | What it does | When you would choose it |
|-----------------|--------------------|-------------------|
| `--display auto` (used if you choose nothing) | Takes the way that the emulator can use. | For normal use. |
| `--display x11` | Uses X11, or Xwayland on a Wayland desktop. | A window opened through Wayland behaves strangely. |
| `--display wayland` | Uses Wayland directly. Neko Project refuses this, and so does the usual version of DOSBox-X. | You have a version of DOSBox-X that can do it. |
| `--drawing auto` (used if you choose nothing) | Uses the graphics card if the emulator can and a driver works. | For normal use. |
| `--drawing gpu` | Uses OpenGL even if no good driver was found. **GPU** (graphics processing unit) is the chip on a graphics card. | `pc98run` does not see your driver, but you know that it works. |
| `--drawing software` | Lets the processor draw. | The picture is damaged or flickers. |

### 8.5 PC-98: settings that stay

With `--remember`, the options go into a small text file for this title, its **profile**. You can change it with any text editor. Such a file could look like this:

```ini
[title]
format = 1

[run]
speed = slow
sound = 26k
```

`format = 1` is written by `pc98run`. It says that a number in `speed` means MHz. Please leave it there. If there is no line that begins with `engine`, `pc98run` chooses the emulator at each start.

For settings that should count for all titles, make a file `settings.ini` in the folder `~/.config/pc98run/`. It has the same form. It can hold `engine`, `speed`, `sound`, `saves`, `display` and `drawing`. The file does not exist until you make it.

If a setting is in several places, `pc98run` uses the first one that it finds in this order:

1. what you type in the command,
2. the profile of the title,
3. `settings.ini`,
4. the value marked "used if you choose nothing" in this guide.

The emulators' own settings are not read and not changed. Each title gets its own settings for the emulator, in its private folder. The file [pc98run/README.md](../pc98run/README.md) lists everything that a profile can hold.

## 9. Your files and saves

**In plain words:** `pc98run` works on a private copy and leaves your original files alone, unless you ask for something else. Your saved games are in that private copy. The Alpha engine and its tests write only inside the project's own folder, apart from temporary files that are deleted again. Alpha programs write into a Windows folder that belongs to `axp98`, and into their own folder.

### 9.1 What building and looking writes

| Place | What is in it | Can you delete it? |
|-----------|----------------|----------------|
| `build/` in the project's folder | Everything that is built, the three test programs, and the test reports (files ending in `.log`) | Yes, at any time. It is made again by the next build. |
| `~/alpha-wine` and `~/alpha-compiler`, or the names that you chose in [7.2](#72-build-wine-for-alpha-programs) | The source code of Wine, its build, and the compiler for Alpha | Yes, when axp98 is in its own folder. To update it later you would have to build everything again. |
| Folders named `__pycache__` in the project's folder | Python's own notes. Some of the tests make them. | Yes, at any time. |
| `docs/axp98-Guide.pdf` | This guide, if you build it yourself | Better not, because it is one of the project's files. If you did, `git restore docs/axp98-Guide.pdf` brings it back. |

- `axp98` with `--info`, `--dry-run`, `--version` or `--help` writes nothing.
- `pc98run` with `--info`, `--dry-run`, `--list-engines`, `--version` or `--help` writes nothing. It reads the files that you name, and other files in the same folder when it looks for more disks or for clues.
- The compiler and the tests also use the system's folder for temporary files.
- Nothing needs administrator rights, except installing the tools in [11.1](#111-get-the-tools).

### 9.2 What pc98run writes when it starts a title

In the tests with stand-ins, the original files stayed as they were, unless `original` was chosen. With real emulators this was checked only with the free test disks. So keep a backup of old disks and saves.

| Place | What is in it | Can you delete it? |
|--------------|--------------------|---------------|
| `~/.config/pc98run/titles/` | One small text file for each title: its profile ([8.5](#85-pc-98-settings-that-stay)) | Yes. The settings of the title are lost, the saves are not. |
| `~/.config/pc98run/settings.ini` | Your settings for all titles, if you made this file | Yes. Then the usual values count again. |
| `~/.local/share/pc98run/titles/` | One folder for each title, with copies of its disks or files. **Your saved games are in there.** | Only if you no longer need the saves. |
| `~/.local/share/pc98run/titles/.removed-` and a date | A title that you have uninstalled, with its saves and its profile | Yes, when you no longer need the saves. |
| `~/.local/share/applications/`, files whose names begin with `axp98-pc98-`, and their icons in `~/.local/share/icons/hicolor/` | The entries in the menu ([7.9](#79-your-programs-in-the-menu)) | Better with `axp98-menu hide` or `axp98-menu off`. |
| `~/.local/share/axp98/menu/` | What axp98 remembers about the entries | Only after `axp98-menu off`. |

**If you cannot see these folders:** folders whose names begin with a dot are hidden. In most file managers, Ctrl and H together, or a menu item such as Show Hidden Files, makes them visible.

Some people have moved these folders with the settings `XDG_CONFIG_HOME` and `XDG_DATA_HOME`. Then look there. If these names mean nothing to you, ignore this line.

**Which saves belong to which disks?** `pc98run` looks at all disks of a title and at what is on them. You can open the disks in any order, only some of them, or from another folder. An original and a translated version of a game are two titles, each with its own saves, even if some of their disks are the same.

Both versions can lie in one folder, for example `game_1.hdm`, `game_1_en.hdm` and a second disk `game_2.hdm` for both. `pc98run` then takes only the version of disk 1 that you open, and names the file that it left out. It knows the versions by their names. If the names are very different, put each version in a folder of its own.

Sometimes this is not clear, for example when a file was changed or when only a part of the disks was moved. Then `pc98run` asks you once. For each possible title the question shows the name, how many disks hold saves, and the date of the last one. If you are not sure, choose "No": the title then starts from the beginning, and the earlier saves stay as they are. `--choose-saves` lets you choose again. No answer deletes a save.

**Which saves belong to a folder with a program?** `pc98run` knows such a folder by the files in it and by its place. You can rename or move such a folder, and the title keeps its saves. An original and a translation in two folders are two titles. If you change some files in the folder, for example with a patch, the private copy is still the old one. `pc98run` then says so, and `--reset-saves` takes the new files. The versions 0.1.0 and 0.1.1 could take an original and a translation for one title. If `pc98run` says that a folder does not fit its private copy, `--choose-saves` gives it a title of its own.

**All emulators use the same private copy.** So your saves go with the title when you choose another emulator.

**To get the saves of an uninstalled title back:** open the folder `.removed-` with the right date. Move the folder in it back to `~/.local/share/pc98run/titles/`, and the file that ends in `.ini` to `~/.config/pc98run/titles/`.

**If you used version 0.1.0:** it could happen that a save was gone when you opened more or fewer disks than before. The save was not lost, it was only in another file. Version 0.1.1 finds these saves. If there are two copies of a disk, it uses the one with the save and keeps the other one. The name of that one then ends with `.old-` and the date. If both copies hold a save, it asks, and `--choose-saves` can bring the other one back.

**The choices for `--saves`:**

| Value | Where changes go | When you would choose it |
|-------|------------------------|-------------------|
| `auto` (used if you choose nothing) | Into a copy. For a folder with more than 5,000 files or more than 512 **MB** (megabytes, millions of bytes), into an **overlay**. | For normal use. |
| `copy` | Into a copy of the disks or of the whole folder. | You want a full copy of a big folder too. |
| `overlay` | Only the files that change are stored, in a second folder. The program sees both folders as one. Your original folder stays as it is. Not possible for disk images. | You want to save disk space. |
| `original` | Into the disks, or into the folder, that you open with this choice. Another copy of them, such as a backup, is not changed. | Another emulator should use the saves too. Make a backup first. |

**If you chose `original` and have moved your files:** open them once at their new place, all disks together, and answer the question with "Yes". If no question comes, another program has written into them. Then start them once with `--saves original --remember`. They get a new entry in the menu and keep the saves that they hold.

**Saves in two places:** the private copy (for a large folder the overlay) and your own files are separate, and their saves are never joined. This can happen when a title first used its private copy and later `original`, or after the answer "No" to that question. `pc98run` then says that the other place holds saves too, and which option starts the title with them: `--saves copy` for the private copy, `--saves overlay` for the overlay.

### 9.3 What axp98 writes when it starts an Alpha program

| Place | What is in it | Can you delete it? |
|--------------|--------------------|---------------|
| The folder of your program | What the program itself saves there | They are your own files. |
| `~/.local/share/axp98/alpha/prefix/` | The Windows folder. **What your programs save on drive C: is in here.** Look in `drive_c`. | Only if you no longer need these files. The next start makes a new one. |
| `~/.local/share/axp98/alpha/prefix-old-...` | An earlier Windows folder that `--reset-alpha` has put aside | Yes, when you no longer need the files in it. |
| `~/.local/share/axp98/alpha/own/` | Copies of your own libraries | Yes, but the programs that use them need them again. |
| `~/.local/share/axp98/alpha/drives/` | Notes about which folder has which letter | Yes. Folders can get other letters then. |
| `~/.local/share/axp98/alpha/logs/`, `reports/` and `last-error.txt` | The last messages of Wine, at most eight files, and reports about errors | Yes, at any time. |
| `~/.config/axp98/` | Your settings | Yes. Then the usual values count again. |
| `~/.local/share/applications/`, files whose names begin with `axp98-alpha-` | The entries in the menu ([7.9](#79-your-programs-in-the-menu)) | Better with `axp98-menu hide` or `axp98-menu off`. An entry that you delete here stays away, too. |
| `~/.local/share/icons/hicolor/`, files whose names begin with `axp98-alpha-` | The icons of the entries | They go away together with the entries. |
| `~/.local/share/axp98/menu/` | What axp98 remembers about the entries | Only after `axp98-menu off`. |

Close all Alpha programs before you delete something here. In our tests a new Windows folder had a size of about 840 MB, because Wine copies its libraries into it. Apart from the libraries that a program needs, the reports hold no names of files, folders or persons. The files in `logs/` can hold such names, so read them before you give them to somebody.

For Alpha programs, axp98 never uses `~/.wine`, your Proton or their settings. Tests check this, with a stand-in for Wine and with the real one in a closed box. A program for normal PCs that lies on drive C: of axp98 runs there, too. Any other file that is not for Alpha is another matter: axp98 gives it to the program that your desktop has for such files. If that is your own Wine, it works in your own Windows folder, for example `~/.wine`, as it always does.

### 9.4 Removing everything

axp98 has no uninstaller. Type `axp98-menu off` first, or `menu/bin/axp98-menu off` in the project's folder. It takes all entries of axp98 out of the menu of your desktop. These are all the places. Copy your saved games and other files first if you want to keep them.

| What you used | What you delete |
|--------------|--------------------|
| anything | the project's folder, `~/axp98` |
| `pc98run` | `~/.config/pc98run`, `~/.local/share/pc98run`, `~/.config/axp98` and `~/.local/share/axp98/menu`. **Your saved games are in the second one.** |
| Alpha programs with Wine | `~/.local/lib/axp98`, the links `~/.local/bin/axp98` and `~/.local/bin/axp98-menu`, `~/.config/axp98` and `~/.local/share/axp98`. **What your programs saved on drive C: is in the last one.** Also `~/alpha-wine` and `~/alpha-compiler`, if you still have them. |

## 10. Troubleshooting, questions and answers

**In plain words:** find what you see in the first column of the tables. If nothing fits, [chapter 12](#12-reporting-a-problem-or-helping) says how to report it.

### 10.1 Troubleshooting tables

**Getting and building it.** The exact words of some messages depend on your **shell**, the program that reads what you type in the terminal.

| What you see | Why | What to do |
|---------------|---------------|---------------|
| There is no download and no installer. | The project has just begun. | Nothing is wrong. Chapters [6](#6-using-it-pc-98-programs) and [11](#11-building-it-from-source-and-running-the-tests) show what you can use without one. |
| `git: command not found`, or the same with `python3`, `gcc` or `make` | This tool is not installed. | Install it, see [11.1](#111-get-the-tools). |
| `make: cc: No such file or directory` | There is no compiler. | Install GCC, see [11.1](#111-get-the-tools). |
| `pc98run: command not found` | The folder is missing in front of the name. | Go to the project's folder and type `pc98run/bin/pc98run`, see [6.1](#61-get-it-and-call-it). |
| `No such file or directory`, and the missing name belongs to the project, such as `pc98run/bin/pc98run` or `alpha/tests/run-all.sh` | You are not in the project's folder. | Type `cd ~/axp98`, or the place where you put the project. |
| `No such file or directory`, and the missing name begins with `build/` | This part was not built yet. | Do [11.3](#113-build-and-test-the-alpha-engine) for `build/alpha`, or [11.5](#115-the-larger-alpha-test) for `build/tests`. |
| `make: ***` and a line with `Error` | A test failed or something could not be built. The reason is in the lines above. | Copy the last 20 lines into a report ([chapter 12](#12-reporting-a-problem-or-helping)). |
| `qemu-alpha not found: no comparison` | QEMU is not installed. | Nothing is wrong. The other tests still run. Install QEMU if you want the comparison too. |
| `Some tests failed.` | A line above it says `FAILED` and names a report file. | Run the test again with the number that stands after `seed`, for example `bash alpha/tests/run-all.sh quick 477376681`. If it fails again, please report it ([chapter 12](#12-reporting-a-problem-or-helping)). |

**PC-98: messages of `pc98run`:**

| What you see | Why | What to do |
|---------------|---------------|---------------|
| `no emulator can run this:` | No installed emulator can open this title. Each line below the message says why. | Look at the output of `--list-engines` and install an emulator that can, see [6.4](#64-the-emulators). |
| `stopped at once, with an error` or `stopped at once, in a crash` | The emulator failed in the first five seconds. | Try another one with `--engine`. |
| `ended with an error`, `ended in a crash` or `ended because another program stopped it`, and a time | The emulator failed while the title was running. | Start the title again. What it had saved by then is kept. If it happens again, try another emulator with `--engine`. |
| `Is this the title that you have started before?` or `is not the same file as before` | It is not clear which saves belong to these disks. | Choose the title with your saves, or "No" for a new start. Nothing is deleted. See [9.2](#92-what-pc98run-writes-when-it-starts-a-title). |
| `These disks belong to more than one title` | You opened a disk that two titles share, for example the original and a translation, and both have saves. | Choose the title that you want to play. Or open the first disk of that title: then there is no question. |
| `These disks were started as more than one title` or `There are 2 private copies of one disk` | There is more than one copy of the same disks, and each holds saves. Mostly version 0.1.0 made them. | Choose the one with the right date. The others are kept. |
| `This title was started with two versions of one disk` | Version 0.1.0 took an original and a translated disk for one title. Now they are two. | Choose "Yes" if the saves were made with the version that you open now. Otherwise choose "No". |
| `left out:` and the name of a file | It looks like another version of one of the disks, for example a translation. | Nothing, if you want the version that you opened. For the other one, open that file. |
| `nobody could be asked` | There is a question about your saves, but no terminal and no window for it. | Start `pc98run` in a terminal with the same disks. It asks then. Or install PySide6, kdialog or zenity. |
| `needs its original files` | You started a menu entry whose private copy is not complete, or that works with the original files. They are not at their place. | Connect the drive with the files, or open the title once at its new place. |
| `saves into its own disks` or `saves into its own folder` | You started a menu entry of a title that saves into your own files. Something of them is not at its place. | Connect the drive, or do what the message says. |
| `cannot put programs into the menu from the folder in which it lies` | The name of the folder of axp98 holds a sign that an entry in the menu cannot name: `=`, `%`, `"`, `$`, `` ` ``, `\`, a line break, a tab or a letter that is not in UTF-8. | Give that folder another name, and open a title once. Everything except the menu works without this, too. |
| `is no longer installed` | The private copy of this title is gone, but the entry was still there. | Choose *Remove from Menu*. |
| `there is no room left on the drive` | The private copy does not fit on the drive that the message names. Nothing was started and no save was changed. | Make room there and try again. |
| `pc98run may not write in` and a folder | The rights of this folder do not allow it. Nothing was changed. | Look at the rights of the folder in your file manager. |
| `is no name that DOS knows` | The name of a program in a folder, or of a folder around it, is too long or has signs that DOS does not know. | Give the file or the folder a name such as `GAME.EXE`: up to 8 Latin letters or digits, a dot and up to 3 more. |
| `not in the private copy:` and names | The folder holds links to other folders, links that lead nowhere, pipes or devices. They are not copied. | Nothing, if the program does not need them. Otherwise put the real folder in the place of the link, and use `--reset-saves`. |
| `The disks that this title saves into are not at their place` or `The folder that this title saves into is not at its place` | The title saves into your own files. You have moved them, or you opened another copy of them. `pc98run` cannot know which. | Choose "Yes" only if you have moved them. For a backup choose "No": then it is not changed. |
| `is not one of the disks that this title saves into` or `is not the folder that this title saves into` | The title saves into your own files. You opened another copy of them, or a disk that is new beside them, or you have moved only some of the disks. Nothing that you opened is changed. | Open the files that hold your saves, or start the title from the menu. If the opened ones are the right ones, start them once with `--saves original`. |
| `does not know into which disks` or `does not know into which folder` | An older version of `pc98run` did not note this clearly, for example because it opened these files at several places. Or the profile of the title was changed by hand. Nothing is written into your files. | Start the right ones once with `--saves original`. |
| `holds saves. They are separate` or `other changes to this title are separate` | The title has saves in its private copy and in your own files. They are not joined, see [9.2](#92-what-pc98run-writes-when-it-starts-a-title). | Nothing, if you see the saves that you want. For the others, use the choice that the message names, for example `--saves copy`. |
| `now saves into fewer files than before` | You used `--saves original`, or answered "Yes", with only a part of the disks. From now on the title saves only into these. | Nothing, if you want this. Otherwise start all disks together once with `--saves original`. |
| `differ from the private copy` or `differs from the private copy` | Files in the folder were changed after the private copy was made, for example by a patch. | Nothing, if you want to go on with the old files. `--reset-saves` takes the new ones. |
| `the number means MHz` | The number after `--speed` or in `speed` is too small or too large. | Use a number from 1 to 1000, see [8.3](#83-pc-98-speed-and-sound). |
| `no window can be opened` | There is no X11 or Wayland desktop here, or the emulator cannot use it. | Start `pc98run` from a terminal on your desktop. If the message names Xwayland, install Xwayland. |
| `does not exist`, or `No such file or directory:` and the name of your file | The name is wrong, or the file is in another folder. | Put a name with spaces in quotation marks. Pay attention to capital letters: for Linux, `Game.fdi` and `game.fdi` are two different files. |
| `not a PC-98 disk image` | The contents fit none of the kinds in [6.6](#66-kinds-of-disk-images). | Check that you gave the right file, and that the ending of its name is right. A damaged or cut-off file can give this message too. |
| `this is an archive; unpack it first` | The disk image is packed, for example in a `.zip` file. | Unpack it and use the file that was inside. |
| `this is a CD image, which pc98run cannot read` | CD images are not supported yet. | You cannot use this file with `pc98run`. There is no way around it today. |
| `is a Windows program. Open it with Wine` | `pc98run` starts DOS programs only. | Try Wine. |
| `These disks look like an installation set` | The game must first be installed on a hard disk. | `pc98run` cannot do that yet. If you have a hard disk image on which the game is already installed, use that. |
| `unknown` after the name of a program | There are too few clues, often because the program is packed. | Go by where the program came from, see [6.2](#62-what-is-this-file). |
| `needs-dos` or `data`, but it should be a game | You probably gave the second disk, or the game must be installed on a hard disk first. | Try the first disk of the game. |
| `None of these disks starts by itself` | The disk that starts the title is missing, or these disks were made for a PC-98 that starts from another disk. | Give the first disk of the title as well. For a disk without DOS, install DOSBox-X. |
| `this title is already running` | You started the same title twice. | Close the first window. |
| The screen stays empty or asks `How many files` | It is probably a disk in N88-BASIC format that needs the ROM of a real PC-98. | There is no way around it today, see [5.2](#52-other-things-you-may-wonder-about). |

**Alpha: messages of `axp98`.** In a terminal, each begins with `axp98:`.

| What you see | Why | What to do |
|---------------|---------------|---------------|
| `axp98: command not found` | The link to the command is missing. | Type its full name, or make the link: step 6 in [alpha/wine/README.md](../alpha/wine/README.md). |
| `is preparing its Windows folder` | This is the first start. | Wait. It took about half a minute in our tests. |
| `needs libraries that are missing` | Neither the program's folder nor Wine has these files. | See [7.7](#77-missing-libraries). |
| `is not a program for Windows NT on Alpha` | The file is made for another processor, or it is no program. | You do not need axp98 for it. If your desktop has a program for such files, axp98 opens the file with that. If that is your own Wine, it uses your own Windows folder. This message does not come for programs on drive C: of axp98. |
| the same, and `through a shell` | The name of the file or its folder has a blank or a special sign in it. The way in which your desktop starts the program could take such a sign for a command. | Rename the file, or open it in the other program yourself. |
| `is a program for 64-bit Windows on Alpha` | It is for the 64-bit test version of Windows. | It cannot be used today. |
| `is a library` or `is part of Windows NT itself` | You opened a file that belongs to other programs. | Open the program itself. |
| `is damaged or not complete` | The end of the file is missing, or it has errors. | Copy it again from its disc or archive. |
| `lies directly in` and the name of a folder | The program is not in a folder of its own and would see all your files. | Move it into a folder of its own. |
| `cannot see the file` | You named a file in another folder. | Use `--share`, see [7.4](#74-the-options-of-axp98). |
| `stopped with an error (code C0000005)`, or another code | The program did something that is not allowed. The fault can be in the program or in axp98. | Try `--cores 1`, then `--windows nt40`. If it does not help, use `--save-report` and tell us ([chapter 12](#12-reporting-a-problem-or-helping)). |
| `needs the Windows function ... which axp98 does not have yet` | Wine for Alpha does not have it. | This program cannot run yet. Please report it. |
| `axp98 itself has made an error` | The engine or the command has a fault. | Please report it. If the message offers a report, add it, see `--save-report`. |
| `could not be started (Windows error 5)`, or another number | Windows refused to start the program. 2 and 3 mean that a file or folder was not found, 5 that the access was refused, 8 and 1455 that there is not enough memory. | Check the rights of the file, or close other programs. If that does not help, please report it with the number. |
| `Windows keeps the name` | The program or the current folder has a name such as `con` or `aux`. Windows uses these names for devices, for example a printer. The current folder is the one in which your terminal is. | Rename the program, or go to another folder. |
| `is too long` | The name of the current folder has more than 258 letters, or you typed more than about 32,000 letters behind the program. | Go to a folder with a shorter name, or type less. |
| `because its own Wine did not work` | Wine ended before it could start the program, for example because the memory was full. | Close other programs and try again. The message names a folder with the details, which help when you report it. |
| `axp98 is not installed completely` | You started the launcher in the project's folder, or step 5 was left out. | Do step 5 in [alpha/wine/README.md](../alpha/wine/README.md), and start the command from there. |
| `needs a window, but there is no desktop here to show one` | You are in a text console or in a connection to another PC. | Start it in a terminal on your desktop. |
| `Alpha programs are still running` | axp98 cannot change its Windows folder now. | Close them. If you see none, the line below this table ends them all. Work that is not saved is lost. |
| `Too many Alpha programs from different folders are running` | Each folder needs a drive letter, and all of them are in use. | Close one of the programs. |
| `is not known. Possible:` | A settings file has a wrong value. The message names the file. | Correct it, see [7.6](#76-settings-that-stay). |
| `is in your menu now` or `is no longer in your menu` | axp98 has made or removed an entry in the menu of your desktop. | Nothing. See [7.9](#79-your-programs-in-the-menu). |
| `has no entry in your menu yet` | Two programs ran at the same time, and axp98 does not know which one was the setup. | Start the program once more, or type the command that the message names. |
| A program has no entry in the menu, and there is no message | It is a text program, it lies in a temporary folder, in the Trash or on a CD, or it ended with an error within 10 seconds. | Type `axp98-menu add FILE`. |
| `is no longer installed` | You clicked an entry whose program is gone. | Choose "Remove from Menu". |
| `because its shortcut hands over` or `cannot start in the folder` | The setup made a shortcut that asks for more than Windows programs can take. | Start the program file itself with `axp98`. |
| `another program that is running has this letter now` | The setup wrote a drive letter into the shortcut, for example D:. Each folder gets a letter of its own, but there are only 22. | If the program does not find its files, close the other program and start it again. |
| `is not sure which uninstaller belongs to` | More than one uninstaller could be meant, or none was found. | Choose the program in the list that opens. |
| `has no uninstaller` | The program came without one. | Delete the files that the message names. The entry goes away at the next start of axp98. |
| The mouse and the picture work, but everything is slow | The engine is an interpreter ([4.1](#41-the-alpha-half)), and there is no JIT yet. | Nothing can be done today. |

This line ends all Alpha programs at once, also those that no longer answer:

```sh
WINEPREFIX=~/.local/share/axp98/alpha/prefix ~/.local/lib/axp98/wine/bin/wineserver -k
```

**Alpha: building Wine.**

| What you see | Why | What to do |
|---------------|---------------|---------------|
| `is not the source code of wine-12.0-rc3` | You have another version of Wine. | Get exactly this version, see step 3 of the page. |
| `the patches are in ... already` | `apply.sh` ran before on this folder. | Go on with step 4. If it broke off the last time, begin with a fresh copy of Wine. |
| `configure: error:` and the name of a part | The development files of this part are not installed. | Install them, and repeat step 4. |
| `make` ends with an error | A few parts cannot be built for Alpha. | Nothing is wrong. Go on with step 5. |
| `the build in ... is not complete` from `install.py` | Something else could not be built. In one of our tests, a compiler could not be started for a moment. | Type the `make` line again and look at its first error. |
| `Alpha programs are still running` from `install.py` | An Alpha program is still open. | Close it, and try again. |

**Alpha: messages of the test tools.** `axprun` puts its own name and the file name in front of the first three messages, `pe_run` only its own name.

| What you see | Why | What to do |
|---------------|---------------|---------------|
| `not an Alpha image (machine 0x14c)` or `(machine 0x8664)` | The program file is for normal PCs, 32-bit or 64-bit. | You do not need axp98 for it. Try Wine. |
| `64-bit Alpha image (AXP64), only 32-bit ones can run` | The file is for the 64-bit test version of Windows. AXP64 is another name for that version. | It cannot be used today. Nothing has been decided about support. |
| `not an MZ file` | The file is not a Windows or DOS program. MZ are the first two letters in every such file. | Check that you gave the right file name. |
| `axprun: cannot read` | The name or the folder is wrong. | Check both. Pay attention to capital letters. |
| `axprun: unknown import` | The program needs a Windows function that `axprun` does not have. | This program cannot run yet. But if the message names `msvcrt.dll`, the option `--dll-dir` can help, see [11.4](#114-try-small-text-tools). |
| `axprun: memory fault` | The program did something that the engine or the test tool cannot handle yet. | Please report it ([chapter 12](#12-reporting-a-problem-or-helping)). |
| `pe_run:` followed by a name and `was not found` | The program needs a Windows function that this test tool does not have. It knows only four Windows functions. | Try `axprun`, see [11.4](#114-try-small-text-tools). |
| A message from the tool itself, such as "invalid option" | Old Windows tools take a word that begins with `/` as an option. A full Linux file name begins with `/`. | Change into the folder of the file first, and give only the name of the file. |

### 10.2 Questions and answers

**When will it be ready?** There is no date. [Chapter 2](#2-what-works-today) is brought up to date when something new works.

**Can I play PC-98 games today?** Perhaps. 13 of 14 titles started, but nobody has played one to the end, and sound was not tested. Try your own copy as described in [6.7](#67-starting-a-title).

**What does it cost?** Nothing. axp98 is free software.

**Do I need to know Japanese?** Most PC-98 programs are in Japanese, and axp98 does not translate them.

**Where do I get old programs?** Use your own copies. This guide does not say where to download programs.

**How do I turn my floppy disks into disk images?** axp98 cannot read real floppy disks. You need a floppy disk drive that can read PC-98 disks and another program that makes a disk image from the disk. This guide does not cover that.

**Can an old program damage my files?** `pc98run` lets a title work on a private copy, unless you choose `--saves original`. The test tool `axprun` lets an Alpha program read your files, but it refuses to write to a file or to make one. Both refusals were tested for this guide. With Wine, an Alpha program can change the files in its own folder, on the drive C: of axp98, and in folders that you share with it. That keeps old programs away from your other files by accident, but it does not stop a harmful program, see [7.5](#75-what-a-program-can-see-of-your-files). Keep backups all the same.

**Can I use Wine alone for Alpha programs?** No. On a PC, the usual Wine starts programs made for normal PC processors. It refuses a program file for Alpha. The patches of axp98 change that ([7.2](#72-build-wine-for-alpha-programs)). This was found by reading Wine's source code, not by trying it.

**Can I use Wine alone for PC-98 programs?** For DOS programs and boot disks, no: they need the PC-98 parts that Wine does not have. For Windows programs made for the PC-98, often yes. Of those that we tried, several ran in Wine without changes, and others needed the repairs of axp98 ([6.9](#69-windows-programs-for-the-pc-98)).

**Can I install a program for Alpha from its setup disk?** Perhaps. One original setup program of 1995 was tried, and it worked. Start the setup program with `axp98`, see [7.9](#79-your-programs-in-the-menu). Setups in files that end in `.msi` were not tried.

**What can I use for Alpha programs today?** axp98, if you are ready to build Wine yourself ([chapter 7](#7-using-it-alpha-programs)). There are also other projects. They were not tested for this guide, and you have to set them up yourself. [QEMU](https://www.qemu.org/), ES40 and AXPbox imitate whole Alpha computers. This guide did not check whether Windows NT runs in them. The author of [ntrun](https://github.com/tenox7/ntrun) says that it runs Alpha programs without windows on Linux.

**Will it be fast enough?** Unknown. Small programs opened after about 4 seconds in our tests, and one that looks at all fonts needed minutes ([2.4](#24-what-these-tests-do-not-show)). The programs were made for computers that were many times slower than a modern PC, which helps.

**Will it work on a Mac, on Windows or on a Raspberry Pi?** The goal is Linux on an x86-64 PC. Nothing has been decided about other systems.

**Does axp98 send anything over the internet?** No. Its own parts have no network functions, and reports about errors stay on your PC. Git uses the internet when you fetch the project's files. An old program that you start can use the network, as it could under Windows.

**Can I ask for a certain program to be supported?** Yes, open an issue ([chapter 12](#12-reporting-a-problem-or-helping)). Give the name and version. Please do not attach the program.

## 11. Building it from source and running the tests

**In plain words:** `pc98run` works without building. The Alpha engine has to be built. You can do that yourself and watch the tests pass. It takes a few minutes. Wine for Alpha programs is much more work. How to build it is in [7.2](#72-build-wine-for-alpha-programs), and [11.8](#118-tests-with-wine) names its tests. The tests install nothing on your system. You type the commands in a terminal, and you press Enter after every line.

### 11.1 Get the tools

Choose the line for your system. If you do not want to build the Alpha engine, Git and Python are enough.

**Arch Linux and its relatives:**

```sh
sudo pacman -S --needed base-devel git python mpfr qemu-user
```

**Debian, Ubuntu and their relatives:**

```sh
sudo apt install build-essential git python3 libmpfr-dev qemu-user
```

**Fedora:**

```sh
sudo dnf install gcc make git python3 mpfr-devel qemu-user
```

**sudo** runs one command with administrator rights. It asks for your password. Nothing appears on the screen while you type it; that is normal. Then the command lists what will be installed and asks for your agreement.

The names for Arch Linux were checked. Those for the other systems were not tried. The last two packages in each line, MPFR and QEMU, can be left out ([5.1](#51-today)). The PC-98 emulators are not in these lines, see [6.4](#64-the-emulators).

### 11.2 Get the project

The project's files are kept in a **repository**, a folder in which Git remembers every change. These lines copy it to your home folder and go into its folder:

```sh
cd ~
git clone https://github.com/eugenesflanagin-spec/axp98.git
cd axp98
```

Git makes a new folder `axp98` in the folder where your terminal is. After the first line that is your home folder, so the project is now in `~/axp98`. You only do this once. The next time, `cd ~/axp98` is enough.

**To get the newest version later:** type this in the project's folder. If you use the Alpha engine, build it again afterwards ([11.3](#113-build-and-test-the-alpha-engine)). This does not change a Wine that you have built. How to bring that up to date is at the end of [alpha/wine/README.md](../alpha/wine/README.md).

```sh
git pull
```

Now and then, new work is on a **branch**. That is a separate copy of the project's files in which new work is done until it is added to the main version. You do not need one for anything in this guide.

### 11.3 Build and test the Alpha engine

This command builds the engine and runs its tests. It needs no files from Windows:

```sh
make -C alpha test
```

These are the results, without the lines in between:

```text
164670 checks, 0 failures
20193 checks, 0 failures
skipped: AXP_DLL_DIR is not set
fixed: 1057800 checks, 0 failures
fp: 2748329 checks, 0 failures (184 cases by hand, 1000000 random)
```

The first line is about instructions, the second about program files, and the last two are about calculations with fractions. The third test was skipped, because it needs the files `msvcrt.dll` or `crtdll.dll` from a Windows NT or Windows 2000 for Alpha. If you have them, put the name of their folder in the place of `alpha-dll`:

```sh
make -C alpha test AXP_DLL_DIR="$HOME/Games/alpha-dll"
```

With one folder that holds both files, this test makes 6,334 checks.

### 11.4 Try small text tools

`axprun` is a test tool. The command in [11.3](#113-build-and-test-the-alpha-engine) builds it too. It has a small number of Windows functions, enough for some programs that only print text. You need an Alpha program of your own, for example a small tool from the time of Windows NT 4.0. [Section 7.1](#71-how-to-tell-whether-a-windows-program-is-for-alpha) shows how to recognise one. Put your own file name in the place of `tool.exe`:

```sh
build/alpha/axprun ~/Games/tool.exe
```

Some tools run and others stop with a message, see [2.1](#21-alpha-what-works).

- Options go before the name of the program. What you type after the name goes to the program itself.
- Give the program file names without a leading `/`. Many Windows tools take a word that begins with `/` as an option. So change into the folder with your files first. Here `letter.txt` is a text file in `~/Games`:

```sh
cd ~/Games
~/axp98/build/alpha/axprun tool.exe letter.txt
```

- To stop a program that does not end, hold down Ctrl and press C.
- `axprun` runs only programs with one thread. It lets a program read files, but not write them.

| Option | What it does | When you would use it |
|-------------|------------------------|-------------------|
| `--dll-dir` followed by a folder | Also looks for the program's DLLs there. You can use it more than once. | A program needs `msvcrt.dll` and you have a Windows disc for Alpha. |
| `--list-imports` | Lists the Windows functions that a program needs, and does not run it. | To find out how demanding a program is. |
| `--calls` | Shows every call of a Windows function. | To see what a program asks for. |
| `--trace` | Shows every instruction. The list is very long. | To watch the engine work. |
| `--max` followed by a number | Stops after so many instructions. | A program does not end, or you want a short list: `--trace --max 50` shows only the first 50 instructions. |
| `--help` | Shows these options. | You forgot one. |

### 11.5 The larger Alpha test

This test compares the engine with QEMU and also makes the three test programs. Type this in the project's folder:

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
host-tests     ok      host tests: 3509 checks, 0 failed
engine-pe      ok      test programs: 3 built, 6 runs, 0 wrong
compiled-c     ok      compiled: SKIPPED, no clang with an Alpha target found ...
directed       ok      directed tests in axp : 289 run, 0 failed
compare0       ok      compare: no difference [...]
All tests passed.
```

Your numbers can be higher, because tests are added all the time. What counts is `0 wrong`, `0 failed` and `All tests passed.`

**What each line is about:**

| Line | What it checks |
|---------|---------------------------------------------|
| `assembler` | The tool that writes Alpha test programs uses the instruction numbers printed in the Alpha manual. |
| `programs` | The three test programs can be made. QEMU runs them too, as a second opinion. |
| `generator` | The random instructions are ones that a real Alpha processor would accept. |
| `build` | The engine can be built. |
| `disassembler` | The engine turns instructions into the right text. |
| `host-tests` | Two threads at once, calls from Alpha code to a function on your PC and back, and clean stops at errors. |
| `engine-pe` | The three test programs give the right text in the axp98 engine. |
| `compiled-c` | A larger test program gives the same results on the engine and on your PC. It needs a compiler that can make programs for Alpha. Without one, the line says `SKIPPED`, and nothing is wrong. |
| `directed` | Individual instructions give the results worked out from the Alpha manual. |
| `compare0` | Random instructions give the same results in axp98 and in QEMU. |

Without QEMU, the lines `generator`, `directed` and `compare0` are missing.

**Do not be alarmed by the lines before the result.** They list differences between QEMU and axp98 in calculations with fractions. They are not failures. In our test, 1,906 of 69,000 results differed. A third, exact calculation agreed with axp98 in 1,895 of them. In the other 11 it could not decide. The comparison runs for 20 seconds. How many cases fit into that time depends on the speed of your PC, so your numbers will differ a little.

**Choices for `run-all.sh`:**

| What you add | What it does | When you would choose it |
|------------|------------------------|----------------|
| `quick` after the name | The short test. It takes about a minute or less. This is what happens if you add nothing. | For a normal check. |
| `long` after the name | Compares with QEMU for 10 minutes and gives the threads more work. | After a change to the engine. |
| a number after `quick` or `long` | Uses this number as the **seed**, the starting point of the random cases. The same seed gives the same cases in the same order. | To repeat a test that failed. |
| `LONG_SECONDS=1200` before `bash` | Sets the time for `long` in seconds. Without it, 600. | For a more thorough search, or a shorter one. |
| `BUILD=` and a folder before `bash` | Builds in another folder. Without it, `build/tests`. | To keep two builds side by side. |

An example with two of them:

```sh
LONG_SECONDS=1200 bash alpha/tests/run-all.sh long 477376681
```

`long` was not run again for this guide. The project ran it on 30 December 2026 with 300 seconds, and all tests passed.

### 11.6 Run the three test programs

These are real Windows NT program files for Alpha, only very small ones. The project wrote them itself, so they are free to use. The test in [11.5](#115-the-larger-alpha-test) makes them, so run it once first. Then type:

```sh
build/tests/pe_run build/tests/programs/hello.exe
build/tests/pe_run build/tests/programs/reloc.exe
build/tests/pe_run build/tests/programs/callback.exe
```

| Program | It prints | What it shows |
|---------|--------------|----------------------------|
| `hello.exe` | `Hello from Alpha` | The engine runs a program that asks Windows to write a line. |
| `reloc.exe` | `Relocated line 1` and `Relocated line 2` | The program also works when it is placed at another **memory address**. That is the number of a place in the computer's memory. |
| `callback.exe` | `Sorted: 123456789` | A function on your PC can call back into the Alpha program while it sorts the digits. |

`pe_run` is a test tool, not the future way to open programs. It knows only the four Windows functions that these three programs need. Two options exist. They go before the file name:

| Option | What it does | When you would use it |
|-------------|------------------------|-------------------|
| `--relocate` | Places the program at another address than the one it asks for. | To test exactly that. |
| `--cpu` followed by `ev4`, `ev56` or `ev6` | Imitates an older or newer Alpha processor. Without it, `ev56`. | To check that a program works on each of them. |

### 11.7 Test pc98run

Nothing has to be built. The first command tests how `pc98run` recognises disk images and programs. The second tests how it finds disks, makes copies and calls the emulators. The third tests whether it finds saves again. The fourth does this for folders, the fifth tests the entries in the menu, and the last one tests a part for the project's own player, which cannot run a title yet.

```sh
python3 pc98run/tests/test_detect.py
python3 pc98run/tests/test_launcher.py
python3 pc98run/tests/test_saves.py
python3 pc98run/tests/test_folders.py
python3 pc98run/tests/test_menu.py
python3 pc98run/tests/test_player.py
```

The results end with the lines `Ran 23 tests`, `Ran 69 tests`, `Ran 106 tests`, `Ran 55 tests`, `Ran 50 tests` and `Ran 37 tests`, each with a time, and with the word `OK`. The tests make their own small disk images in the system's folder for temporary files and delete them again. They start no real emulator.

If you have emulators, `pc98run/tests/emulators.sh x11` tries them with free test disks in a closed box: 14 tests in about nine minutes. Nothing appears on your desktop, and your own titles and your menu are not touched. With `xwayland` in place of `x11` it uses a Wayland screen. The first lines of the script say what it needs.

### 11.8 Tests with Wine

These tests are for people who change axp98. You do not need them to use it. Each folder has a page that explains it.

| What you type, in the project's folder | What it tests | What it needs |
|-------------|------------------------|-------------------|
| `python3 -B -m unittest discover alpha/launcher/tests` | The command `axp98`, and the scripts that patch and install Wine. They use stand-ins, so no program is started. About two minutes. | Python 3 and the tools of [7.2](#72-build-wine-for-alpha-programs) |
| `alpha/launcher/tests/real.sh` in a test session, see [alpha/launcher/README.md](../alpha/launcher/README.md) | The command `axp98` with the real Wine, on a private screen. About two minutes. | The finished build, and a desktop for the private screen |
| `python3 -B -m unittest discover menu/tests` | The entries in the menu. They use a home folder of their own, so your menu stays as it is. About ten seconds. | Python 3 |
| `alpha/launcher/tests/menu.sh` in a test session, see [alpha/launcher/README.md](../alpha/launcher/README.md) | Installing, starting from the menu and uninstalling, with the real Wine, on a private screen. About three minutes. | The finished build, and a desktop for the private screen |
| `alpha/tests/wine/all.sh`, see [alpha/tests/wine/README.md](../alpha/tests/wine/README.md) | Threads, errors, the C library, typing and menus | A smaller build of Wine |
| `show.sh`, `sound.sh` and others, see [alpha/tests/sessions/README.md](../alpha/tests/sessions/README.md) | Windows on X11 and Wayland, sound, and Wine's own tests | A build for these sessions |
| `m00.sh` to `m09.sh`, see [alpha/tests/accept/README.md](../alpha/tests/accept/README.md) | Each milestone of the Alpha half, from a fresh build. The windows of old programs are compared with those of the same programs for normal PCs, point by point. | A few hours, and your own discs of Windows NT 4.0 |
| `alpha/tests/accept/privacy_scan.py --all main` | Whether private details or files of other people have got into the project. It lists every place that a person should look at, and it finds a few on `main`. We looked at all of them on 31 December 2026: made-up names in tests and examples, and the address of the maker of another project in its own files. | Python 3 and Git |

### 11.9 Build this guide

You need pandoc and WeasyPrint, two free programs that turn text into a PDF (Portable Document Format). For the check you also need `pdftotext` and `pdfinfo`, which are part of Poppler.

```sh
python3 docs/build_guide.py
python3 docs/check_guide.py
```

The first command writes `docs/axp98-Guide.pdf`. The second checks the links, the glossary and the commands for `pc98run` and `axp98` in the guide. It also looks for private details, such as home folders and network addresses. It cannot find everything: it says so when it did not look for the name of your PC or your user name.

### 11.10 For programmers: two choices inside the Alpha engine

These are not settings for users. A programmer who builds the engine into another program passes two values when it starts, `implver` and `features`. They are described in the file `alpha/include/axp.h`. They decide which model of Alpha processor the old program believes it is running on.

| Value | Choices | When you would change it |
|-------|----------------------|---------------------|
| `implver` | 0 = **EV4**, 1 = **EV5**, 2 = **EV6**. These are DEC's names for three generations of the processor. | To see how a program behaves on an older or newer Alpha. |
| `features` | Any of **BWX**, **FIX**, **CIX** and **MVI**. These are groups of extra instructions that later models added. | To switch a group off and check that a program also works without it. |

## 12. Reporting a problem or helping

**In plain words:** write on the project page or send an e-mail. Say what you did, what you expected and what happened. Never attach old programs, disk images or BIOS files.

- **Project page:** <https://github.com/eugenesflanagin-spec/axp98/issues>. An **issue** is a public message on this page. You need a free account at GitHub for it.
- **E-mail:** eflanagin@pm.me (Eugene Flanagin). For this you need no account.

### 12.1 What to put in a report

1. What you wanted to do, and the exact command.
2. What you expected, and what happened instead. Copy the message exactly.
3. The version. In the project's folder, type `git log -1`. Copy the line that begins with `commit`.
4. Your Linux system and its version, and the processor of your PC.
5. For `pc98run`: what `pc98run/bin/pc98run --version` says, the emulator and its version, and what `--info` says about the file.
6. For `axp98`: the file that `axp98 --save-report` writes. It holds no names of files, folders or persons. If nothing starts at all, also what `axp98 --info` says without a file.
7. For a failed test: the line with `FAILED` and the number after `seed`.
8. For an old program or disk: its name, version, maker and language. Do not send the program.

**Before you send it:** remove private details. `axp98 --info` and `axp98 --dry-run` show names of folders. Folder names such as `/home/yourname` contain your user name, and many system reports contain the name of your computer. Replace them, for example with `/home/you` and `MYPC`. The full answers of `--dry-run` and of `--info` without files also contain the name of your graphics card.

### 12.2 How you can help

- Tell us how your own titles run with `pc98run`: which emulator, which options, and how far you got.
- Tell us how your own Alpha programs run with `axp98`, above all on a real desktop. Nobody has tried that yet.
- Tell us when `pc98run --info` is wrong about one of your own disks or programs.
- Tell us about mistakes in this guide, and about sentences that are hard to understand.
- Share what you know about Windows NT on Alpha, about the inner workings of Wine, or about PC-98 hardware.
- Name free programs for Alpha or PC-98 whose authors allow everyone to use them. They make good tests.
- Point to earlier work that the project should know about.

## 13. Glossary, A to Z

**In plain words:** short explanations of the words that are printed in bold in this guide.

| Word | Meaning |
|----------|------------------------------|
| **32-bit, 64-bit** | A 32-bit program works with memory addresses of 32 bits and can use at most 4 gigabytes of memory. A 64-bit program can use far more. The Windows programs for Alpha that were sold are 32-bit, although the processor itself is 64-bit. |
| **Alpha** | A processor made by DEC from 1992. Computers with it could run Windows NT. |
| **AXP** | An old short name for the Alpha processor. DEC used it in names such as "Alpha AXP". It is still found in file and folder names of the time. |
| **Backup** | A copy of your files in another place, for the case that something goes wrong. |
| **BIOS** | Basic Input/Output System. A small program built into a computer. It starts the computer and offers simple services to other programs. The BIOS of a PC-98 is different from that of a normal PC. |
| **Bit** | The smallest unit of information, a 0 or a 1. |
| **Boot disk** | A disk that starts by itself when the computer is switched on. |
| **Branch** | A separate copy of a project's files in which new work is done until it is added to the main version. |
| **BWX, CIX, FIX, MVI** | Four groups of extra Alpha instructions that later models added. BWX (byte/word extension) is for single bytes and pairs of bytes. CIX (count extension) counts bits. FIX moves numbers between the whole-number part and the fraction part of the processor and calculates square roots. MVI (motion video instructions) is for pictures and sound. |
| **CD image** | One file that holds everything that was on a CD. |
| **Command** | A line that you type in a terminal to start a program. |
| **Compiler** | A program that turns source code into a program that a processor can run. |
| **CPU** | Central processing unit. See Processor. |
| **Cycle** | One tick in the work of a processor. In the settings of DOSBox-X it means roughly one instruction. |
| **DEC** | Digital Equipment Corporation, the American company that made the Alpha processor. Compaq bought it in 1998. Compaq became part of HP (Hewlett-Packard) in 2002. |
| **Disk image** | One file that holds everything that was on a floppy disk or hard disk. |
| **DLL** | Dynamic link library. A file with functions that several Windows programs share. |
| **DOS** | Disk Operating System. A simple system without windows, controlled by typed commands. It was used before Windows. |
| **Driver** | A program that controls one part of the computer, such as the graphics card. |
| **Emulator** | A program that imitates another computer or a part of it, so that software for that computer can run. |
| **Engine** | 1. In the text of this guide: the part of axp98 that carries out Alpha instructions. 2. In the options and messages of `pc98run`: the PC-98 emulator that is used. |
| **EV4, EV5, EV6** | DEC's names for three generations of the Alpha processor, from old to new. |
| **Exit code** | A number that a program hands back when it ends. 0 nearly always means that all went well. |
| **Floating point** | The way in which computers store numbers with fractions, such as 3.14, and very large numbers. |
| **Floppy disk drive** | The part of a computer that reads floppy disks. FDD for short. |
| **FM sound** | Frequency modulation sound. A way to make musical tones with a simple chip. It is typical of PC-98 games. |
| **Function** | A small job inside a program or a system that other programs can ask for by name, such as "open a window". |
| **GCC** | GNU Compiler Collection, the usual free compiler on Linux. GNU is a large project for free software. |
| **Git** | A free program that keeps every version of a project's files. |
| **GPU** | Graphics processing unit. The chip on a graphics card, or the graphics part of a processor. |
| **Hexadecimal** | A way to write numbers that counts in sixteens. It uses the digits 0 to 9 and the letters A to F. An `h` at the end or `0x` at the beginning marks such a number. |
| **IBM PC** | The personal computer from IBM of 1981. Today's PCs descend from it. In the messages of `pc98run` it means a normal PC. |
| **Instruction** | One small step for a processor, such as "add these two numbers". A program is a long list of them. |
| **Interpreter** | A program that reads another program's instructions one at a time and does what each one says. |
| **Issue** | A public message about a problem or a wish on a project page. |
| **JIT** | "Just in time" translator. It translates pieces of a program while the program runs, and keeps the translation for the next time. It is faster than an interpreter. |
| **Kanji** | The Chinese characters used in Japanese writing. |
| **Launcher** | A program that prepares and starts another program. `pc98run` and `axp98` are launchers. |
| **LGPL** | GNU Lesser General Public License, the licence of axp98. See [chapter 14](#14-credits-and-licence). |
| **Library** | A collection of functions for other programs. |
| **Linux** | A free operating system, the counterpart of Windows on many PCs. |
| **make** | A program that builds other programs. It knows what has to be built and in which order. |
| **MB** | Megabyte, about a million bytes. One byte is 8 bits. |
| **Memory address** | The number of a place in the computer's memory. |
| **Menu entry** | A small text file that tells the desktop the name, icon and command of a program, so that it appears in the menu. Its name ends in `.desktop`. |
| **MHz** | Megahertz, a million ticks per second. |
| **MPFR** | Multiple Precision Floating-Point Reliable library. A free library for calculations with as many digits as you like. |
| **MS-DOS** | Microsoft's version of DOS. |
| **N88-BASIC** | NEC's version of the BASIC programming language. Part of it was stored in a chip in the PC-98. |
| **NEC** | Nippon Electric Company, the Japanese company that made the PC-98. |
| **OpenGL** | A standard way for programs to use the graphics card. |
| **Option** | A word that you add to a command to change what it does. Most options begin with `--`. |
| **Overlay** | A second folder that holds only the files that were changed. The program sees it and the original folder as one. |
| **Patch** | A file that says what to change in the source code of a program. |
| **PC-98** | NEC's family of personal computers for Japan, sold from 1982. The full name is PC-9800 series. |
| **PC-9821** | The later PC-98 models, from 1992. |
| **POSIX** | A set of rules for Unix programs. Old versions of Windows NT could run some of these programs. Wine cannot. |
| **Prefix** | A folder in which Wine keeps the drive C: and the settings of a Windows. One PC can have several. |
| **Processor** | The chip that carries out a program's instructions. It is also called CPU. |
| **Processor core** | One of several complete processors inside one chip. Each core can work at the same time as the others. |
| **Profile** | In this guide: a small text file in which `pc98run` keeps the settings of one title. |
| **Python** | A programming language. `pc98run` and the test scripts are written in it. |
| **QEMU** | A free emulator for many kinds of computer. axp98 uses it only to compare results. |
| **Repository** | A folder in which Git keeps a project's files and their history. |
| **ROM** | Read-only memory. A chip whose contents stay the same, even without power. |
| **Script** | A text file with commands that run one after the other. |
| **Seed** | The number with which a series of random numbers begins. The same seed gives the same series. |
| **Shell** | The program that reads what you type in a terminal and starts the commands. |
| **Source code** | A program in the form that people write and read. |
| **sudo** | A command that runs another command with administrator rights. |
| **Terminal** | A window in which you type commands instead of clicking. |
| **Thread** | One line of work inside a program. A program with several threads can do several things at the same time. |
| **Title** | In this guide: one program or game with all its disks. |
| **Wayland** | The newer of the two systems that draw windows on Linux. |
| **Windows NT** | Microsoft's Windows for offices and servers, from 1993. Windows 2000 is its successor. NT stands for "New Technology". |
| **Wine** | A free program that provides the functions of Windows on Linux, so that Windows programs can run without Windows. |
| **X11** | The older of the two systems that draw windows on Linux. |
| **x86** | The family of processors that began with Intel's 8086. The PC-98 used members of this family, and so do today's PCs. |
| **x86-64** | The 64-bit form of x86. It is found in almost every desktop PC today. |
| **Xwayland** | A helper that lets programs made for X11 open their windows on a Wayland desktop. |

## 14. Credits and licence

**In plain words:** axp98 is free software. You may use it, pass it on and change it under the rules of its licence. Everyone whose work helped is named in the file `CREDITS.md`, and the most important ones are named here too.

### 14.1 Licence

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU Lesser General Public License (**LGPL**), version 2.1 or later. The full text is in the file `LICENSE`. This guide has the same licence.

There is no warranty. Keep a backup of files that matter to you.

### 14.2 Credits

axp98 contains changes to Wine, and new files that are based on Wine's code. The unfinished PC-98 player in `pc98/` contains code from Neetan and the crate sdl3-sys. One function in `menu/` is written after one of Wine. All other code is the project's own. The file [CREDITS.md](../CREDITS.md) is the complete list. If this chapter and that file differ, the file is right.

**The Alpha engine:** this is the project's own code. It was written from public sources:

- *Alpha Architecture Reference Manual*, 4th edition (Compaq, 2002), and *Alpha Architecture Handbook*, version 4 (Compaq, 1998), for the instructions.
- *Compiler Writer's Guide for the 21264/21364* (Compaq), for floating point.
- *Microsoft Portable Executable and Common Object File Format Specification*, revision 6.0 (Microsoft, 1999), for program files.
- Descriptions of four changes to QEMU by Matt Turner. They contain results measured on a real Alpha computer and were used to understand the manual. No QEMU code was used.

A few facts about Windows NT that no document gives were first found in the original programs, by running them and by reading their machine code. None of those programs is included. Three other free projects help with the tests. They are not included and not required:

- [GNU MPFR](https://www.mpfr.org/) (licence LGPL-3.0-or-later).
- [QEMU](https://www.qemu.org/) by Fabrice Bellard and the QEMU contributors (GPL-2.0).
- [nt31toolchain](https://github.com/nt31toolchain), a version of the [LLVM](https://llvm.org/) compiler that can make Windows programs for Alpha (MIT, and Apache-2.0 with LLVM exceptions).

**Alpha programs with windows:** nearly all of the work is done by [Wine](https://www.winehq.org/), made by the Wine authors (LGPL-2.1-or-later). Wine itself is not included. The patches in `alpha/wine` contain parts of its files. Some new files are based on work by Alexandre Julliard, Vincent Béron, André Hentschel and others. CREDITS.md names them all. The Wine project has not checked our changes and is not responsible for them. Wine's libraries for Alpha are built with the compiler of nt31toolchain. The most important document was the *Windows NT for Alpha Systems Calling Standard* (Microsoft and Digital).

Some rules that Alpha programs follow are in no public document. They were first found by reading machine code, and the code for them was then written again. The page [How the Alpha rules were found](../docs/how-the-alpha-rules-were-found.md) tells the whole story and says what is not proven.

**The command axp98:** this is the project's own code. Its small helper inside Wine follows Wine in two places: a request from a file by Alexandre Julliard, and the way to open a text window, learned from `wineconsole` by Eric Pouech. The command needs Python and Wine. If [kdialog](https://apps.kde.org/kdialog/) or zenity is installed, it shows its messages in a window. Neither is included.

**The entries in the menu:** this is the project's own code. It follows the public rules of [freedesktop.org](https://specifications.freedesktop.org/) for menus and icons, and Microsoft's descriptions of shortcut files and of icons in programs. One small function, which finds the short names of files, follows Wine. The source code of KDE, GNOME, Xfce, Cinnamon, LXQt, MATE and other projects was read to learn how desktops use entries. CREDITS.md names them all.

**The command pc98run:** this is the project's own code too. It was written with the help of the source files or documentation of these projects:

- [Neko Project II kai](https://github.com/AZO234/NP2kai) by AZO and its contributors (MIT; parts have other licences), for the layout of disk images and the names of its settings. It is based on Neko Project II by Yui, with parts by NONAKA Kimihiro and from Neko Project 21/W.
- [DOSBox-X](https://github.com/joncampbell123/dosbox-x) by Jonathan Campbell and the DOSBox-X team (GPL-2.0-or-later), for its PC-98 settings. It is based on DOSBox by the DOSBox team.
- [Neetan](https://github.com/neetandev/neetan) by its developers (BSD-3-Clause), for its options.

`pc98run` starts these emulators and [Neko Project II](http://nonakap.org/np2) for X11 (BSD licence). The imitation of the PC-98 is entirely their work. `pc98run` also uses the free font that comes with DOSBox-X, or another Japanese font on your PC. If [PySide6](https://doc.qt.io/qtforpython-6/) (LGPL-3.0) is installed, it shows questions in a window, otherwise [kdialog](https://apps.kde.org/kdialog/) or zenity does. None of this is included.

**This guide:** it is turned into a PDF with [pandoc](https://pandoc.org/) (GPL-2.0-or-later) and [WeasyPrint](https://weasyprint.org/) (BSD-3-Clause). The shapes of the letters in the PDF are from the [DejaVu fonts](https://dejavu-fonts.github.io/), which are based on Bitstream Vera and Arev. The file CREDITS.md names their makers and licence.

### 14.3 Names

Product names belong to their owners. axp98 is an independent project. It is not connected with or endorsed by NEC, Microsoft, HP or the Wine project.
