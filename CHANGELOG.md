# Changelog

## Unreleased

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
