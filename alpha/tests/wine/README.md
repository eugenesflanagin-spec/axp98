# Tests of Alpha programs under Wine

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.

These scripts build a Wine that knows Alpha, build our own small Alpha programs, and run them together with original
programs of Windows NT 4 for Alpha. Everything runs in a closed box (bubblewrap): no network, no home folder, no graphics
card, a private screen (Xvfb), and only one folder that can be written, the working folder. The box can read this
repository, but it can't change it. Your own Wine and its prefixes are not touched.

At present this is also the only way in this repository to build and start this Wine. There is no package, and no script
yet that opens a program on your own desktop.

## What you need

- Linux on x86-64 with bubblewrap, Xvfb, xdotool, xprop, xwininfo, xclip, ImageMagick 7, metacity, gcc and mingw-w64. All
  of this was built and tested on one PC only, with a relative of Arch Linux. On Ubuntu 24.04 and Fedora 44 we only tried
  whether the box opens and simple commands run in it
- the tools and development files that Wine itself needs, see <https://gitlab.winehq.org/wine/wine/-/wikis/Building-Wine>
- the Alpha compiler: clang and lld with the target `alpha-windows` from
  [nt31toolchain](https://github.com/nt31toolchain), see [below](#the-alpha-compiler). To build it you need CMake, Ninja,
  Python 3, and an ordinary clang and lld
- Wine 12.0-rc3 with the patches in [`alpha/wine`](../../wine/README.md)
- about 4 GB of free space, and about 6 GB more to build the compiler
- for the tests with original programs: your own disc of Windows NT 4 for Alpha, and bsdtar (libarchive) and cabextract
  to unpack it, see [below](#programs-from-your-own-disc). This repository contains no such files.

## The Alpha compiler

There was no package with this compiler when this was written, so it has to be built. Ours was made from one exact version
of the [LLVM source code of nt31toolchain](https://github.com/nt31toolchain/llvm-project). It is not in a branch there, so
a normal `git clone` gives another version, which we have not tried. These commands get the right one. The long number
must be complete:

    git init SOURCE
    git -C SOURCE remote add origin https://github.com/nt31toolchain/llvm-project
    git -C SOURCE fetch --depth 1 origin 9a94f1a782d59982fab86b4c98779e6b08731f82
    git -C SOURCE checkout FETCH_HEAD

Then build it. We used these options and a few more that only leave out optional parts. `SOURCE`, `BUILD` and `INST` are
folders of your choice, with their full paths; `INST` is the one that is needed later.

    cmake -G Ninja -S SOURCE/llvm -B BUILD -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=INST \
        -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ -DLLVM_USE_LINKER=lld \
        "-DLLVM_ENABLE_PROJECTS=clang;lld" -DLLVM_TARGETS_TO_BUILD=X86 -DLLVM_EXPERIMENTAL_TARGETS_TO_BUILD=Alpha \
        -DLLVM_DEFAULT_TARGET_TRIPLE=alpha-windows-msvc -DLLVM_INCLUDE_TESTS=OFF -DCLANG_INCLUDE_TESTS=OFF \
        -DLLVM_INCLUDE_BENCHMARKS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF -DLLVM_INSTALL_TOOLCHAIN_ONLY=ON \
        "-DLLVM_TOOLCHAIN_TOOLS=llvm-ar;llvm-ranlib;llvm-lib;llvm-dlltool;llvm-nm;llvm-objdump;llvm-objcopy;llvm-strip;llvm-readobj;llvm-rc;llvm-mc;llvm-windres"
    ninja -C BUILD
    ninja -C BUILD install

## Folders

One working folder holds everything. Its name is given in a variable, no path is written into the scripts. Take a folder
outside this repository.

    WORK/src          Wine source with the patches
    WORK/build-wine   its build (about 2 GB)
    WORK/run          prefix, test programs, pictures

    export AXP98_WORK=/path/to/WORK
    export AXP98_TOOLCHAIN=/path/to/alpha/compiler     # the folder that has bin/clang
    export AXP98_ORIG=/path/to/your/alpha/programs     # optional
    export AXP98_CAP="nice -n 15"                      # optional, put in front of every command

In the box the folders are called `/work`, `/inst` and `/orig`; the repository is `/axp98`.

## Build

Have you changed the patches? Then run `alpha/tests/wine/patches.sh` first. In a second and without the source of Wine, it
finds two mistakes: a patch that is missing in the list `series`, and a new file that no `Makefile.in` names.

    alpha/tests/wine/wbox.sh configure-wine.sh
    alpha/tests/wine/wbox.sh make -C /work/build-wine -k -j2
    alpha/tests/wine/wbox.sh /axp98/alpha/wow64axp/build.sh /work/src /work/build-wine \
        /work/build-wine/dlls/wow64axp/x86_64-windows

`-k` is needed, because a few modules aren't ported to Alpha: winedbg, icu, vcomp*, hal, ntoskrnl and winsqlite3. `make`
therefore ends with an error although everything else was built.

## Prefix

    alpha/tests/wine/wbox.sh env NOX=1 wsession.sh mkprefix.sh

The Alpha libraries are in `C:\windows\sysalpha`. Wine that is started from its build folder loads its own libraries from
there and not from the prefix, so nothing has to be copied after a change.

Some programs need libraries that Wine doesn't have, for example `mfc42u.dll`. `alpha/tools/axpdlls` takes them from your
own disc and puts them into the prefix. The tests `ulib`, `robocopy` and `mfc` below need these four. `nt4server.iso`
stands for an image of your disc:

    alpha/tools/axpdlls --prefix WORK/run/prefix nt4server.iso ulib.dll mfc42.dll mfc42u.dll mfc40u.dll

## Programs from your own disc

The disc of Windows NT 4 has its programs in compressed form: `NOTEPAD.EX_` is `notepad.exe`. `axpdlls` takes only
libraries, so the programs are unpacked with two other tools: `bsdtar` reads the image, `cabextract` unpacks the files.
`ORIG` is a new folder of your choice. `ORIG/disc` can be deleted afterwards. The names are those of our disc of Windows
NT 4 Server:

    mkdir -p ORIG/nt4 ORIG/msvcrt ORIG/disc
    bsdtar -xf nt4server.iso -C ORIG/disc ALPHA
    for f in NOTEPAD.EX_ CALC.EX_ WINMINE.EX_ WORDPAD.EX_ MSPAINT.EX_ FIND.EX_ FC.EX_ COMP.EX_ ATTRIB.EX_ TREE.CO_; do
      cabextract -q -L -d ORIG/nt4 ORIG/disc/ALPHA/$f
    done
    cabextract -q -L -d ORIG/msvcrt ORIG/disc/ALPHA/MSVCRT.DL_

`-L` gives the files names in small letters, which the scripts expect. `msvcrt.dll` got a folder of its own in our tests.

On our disc of the Resource Kit (September 1998) the programs are not compressed:

    bsdtar -xf reskit.iso -C ORIG ALPHA/FILEBAT

## Tests

    alpha/tests/wine/all.sh

builds the test programs, runs all tests and ends with 0 when all have passed. That took 9 minutes on
our PC, and half an hour when the PC was busy with other work. The tests with original programs are left out unless their
folders are named. With the folders from above, all tests run:

    export AXP98_ORIG=ORIG      # with its full path
    export T_PROGRAMS=/orig/nt4 T_ULIB=/orig/nt4 T_MSVCRT=/orig/msvcrt T_FILEBAT=/orig/ALPHA/FILEBAT
    alpha/tests/wine/all.sh

The variables are explained at the top of `all.sh`.

The first window of Wine can take long. On our PC with about 7,000 fonts it was 12 to 25 seconds, because every program
reads the list of all fonts. The tests wait up to 180 seconds for a window. `export WAIT=600` gives a slow PC more time.

| Test | What it checks |
| --- | --- |
| `console.sh` | own and original console programs: output, input, exit codes |
| `thr.c` | threads that run at the same time, callbacks, messages |
| `rules.c` | unwinding, C exception blocks, setjmp, registers that must survive a call |
| `fault.c` | memory faults: code, address and continuing |
| `cxxeh.c` | C++ exceptions |
| `crtcmp.c` | C library against known results and, with `T_MSVCRT`, against an original |
| `libs.c` | one use of olepro32, DirectPlay, DirectMusic, msxml3, and a Cinepak video (made with ffmpeg if it is there) |
| `stack.c` | stack walk of dbghelp and imagehlp |
| `overflow.c` | the last pages of the stack: overflow with frames of different sizes |
| `suspend.c` | another thread stops a thread, reads and changes its registers; number of rounds as argument |
| `pages.c` | page size of 8 KB: commit, protection, guard pages, fibers, numbers of pages |
| `system.sh` | processor type, `AXP98_CPUS`, `AXP98_OWN_DLLS`, exit codes, missing libraries |
| `msgbox.sh` | first window |
| `input.sh` | typing, menus, saving, moving and closing windows, clipboard |
| `mfc.sh` | wordpad and mspaint: formatted text and a drawing, saved and checked |
| `ulib.sh`, `robocopy.sh` | console programs of Windows NT that need libraries from a disc |

A single test, here with a window manager:

    alpha/tests/wine/wbox.sh env WM=1 wsession.sh input.sh /orig/nt4 /work/run/shots

`look.sh` starts any programs one after the other, lists their windows and takes a picture of each. Here it waits 30
seconds before the picture, which is then in `WORK/run/shots`. A black picture means that the window needed longer. Don't
publish such pictures of Microsoft's programs.

    alpha/tests/wine/wbox.sh env WM=1 wsession.sh look.sh /work/run/shots 30 /orig/nt4/notepad.exe

## Two variables for running programs

- `AXP98_CPUS=N`: the program sees N processors. Only values from 1 up to one less than the real number count. All programs
  of the prefix must have ended before.
- `AXP98_OWN_DLLS=FOLDER`: libraries in this folder are used before those of Wine. A Unix or a Windows path is possible.
  Programs that are started by the program use the folder too. If it doesn't exist, it is ignored.
