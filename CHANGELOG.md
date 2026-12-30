# Changelog

## Unreleased

- **pc98run 0.1.1**, which cures two faults with saves:
  - a save made with one disk open is found when the full set is opened, and the other way round. Before, the private copy got another name;
  - a title is known by all its disks, not by the first one. The order and the place of the files no longer matter. An original and a translated set that share disks stay two titles;
  - when two versions of one disk lie in one folder, such as `game_1.hdm` and `game_1_en.hdm`, only one of them is taken into the set. Before, both were, and the two versions shared their saves;
  - saves of version 0.1.0 are found again. Nothing is deleted or mixed together. When it is not clear which save is right, pc98run asks;
  - `--choose-saves` asks again which saves belong to the disks, and offers those that were not chosen before;
  - a number in `speed` now means MHz for every emulator. Numbers in the profiles of titles are moved, so these titles keep their speed. **A number in `settings.ini` is not changed and has a new meaning;**
  - errors and crashes of an emulator are reported at any time, not only in the first seconds;
  - Neetan, still untested: gets a computer model that fits the hard disk image, and gets a hard disk image only when it is named. A private copy that another emulator has used is copied once more before that;
  - long answers in the question window are no longer cut off.
- **pc98run 0.1.0**, the first version of the PC-98 starter:
  - opens FDI, D88, HDM, NFD, VFDD, DCP, FIM, HDB, HDI, NHD and THD disk images, DOS programs and folders;
  - finds the other disks of a title and puts them in order;
  - tells PC-98 programs from IBM PC programs, and asks once when it is not clear;
  - starts Neko Project II kai, Neko Project II or DOSBox-X with its own settings for each title; Neetan is prepared but untested;
  - keeps saves in a private copy, so the original files stay as they are;
  - works in X11 sessions and, through Xwayland, in Wayland sessions; uses OpenGL in DOSBox-X when a graphics driver works;
  - shows everything it would do with `--dry-run`;
  - has limits against damaged disk images, with tests;
  - comes with a menu entry, an icon and file types, which are not installed automatically.
- Credits page lists every project that was used or learned from.
- Project started: goals, licence and credits page.
- Alpha: processor engine with integer and IEEE floating point instructions, disassembler, and loader for 32-bit Alpha Windows programs and DLLs, all with tests.
- Alpha: `axprun`, a test tool that runs simple text programs with a small built-in set of Windows functions.
- Alpha: test tools: an assembler, small Windows test programs, random comparison with QEMU, tests with several threads, and a C program built for both Alpha and the host.
- Guide: first edition, `docs/GUIDE.md` and `docs/axp98-Guide.pdf`, with scripts that build and check it.
