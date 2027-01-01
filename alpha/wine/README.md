# Wine for Alpha programs

axp98 is Copyright (C) 2026 by Eugene Flanagin. The patches are licensed like Wine, under the GNU LGPL, version 2.1 or later.

These patches change **Wine 12.0-rc3** so that it runs 32-bit Windows programs for DEC Alpha on an x86-64 Linux PC. Wine's own libraries are built for Alpha, and the CPU module in [`alpha/wow64axp`](../wow64axp) carries out the Alpha instructions.

There is no package. You build this Wine yourself. It is a first version: see [What does not work](#what-does-not-work).

## Apply the patches

Get the source code of exactly this version of Wine. `WORK` stands for a folder of your choice:

    git clone --depth 1 --branch wine-12.0-rc3 https://gitlab.winehq.org/wine/wine.git WORK/src

`AXP98` is the folder of this repository, with its full path. Apply the patches in the order of the file `series`:

    export AXP98=/path/to/axp98
    cd WORK/src
    P=$AXP98/alpha/wine
    while read -r p; do
      case $p in
        *.sh) sh "$P/patches/$p" || break ;;
        *)    patch -p1 < "$P/patches/$p" || break ;;
      esac
    done < "$P/series"
    autoconf
    perl tools/make_requests

The last two commands make three files that the patches do not contain: `configure` and two files of Wine's server. You need `patch`, `perl` and autoconf 2.73. Another version of autoconf may work too, but it was not tried.

How to build this Wine, make a prefix and run the tests is in [`alpha/tests/wine/README.md`](../tests/wine/README.md). You also need a compiler for Alpha, see there.

## What the patches do

| Patch | Files | What it does |
|---|---:|---|
| P01-machine-type | 7 | the machine type of Alpha, its registers, headers |
| P02-build-tools | 7 | building files for Alpha |
| P03-server | 5 | Wine's server accepts Alpha programs |
| P04-ntdll-unix | 4 | the Linux side of `ntdll` |
| P05-wow64 | 6 | starting Alpha programs in a 64-bit Wine |
| P06-ntdll-guest | 12 | the Alpha side of `ntdll`: exceptions, callbacks, loading of libraries |
| P07a-other-dlls | 39 | changes in other libraries |
| P07b-mpr | 2 | old network functions, not only for Alpha |
| P07c-rpc | 7 | calls between programs (RPC) |
| P08a-c-runtime | 32 | the C library and C++ exceptions |
| P08b-cxx-names | 16 | names of functions in the C++ libraries; a script instead of a patch |
| P09-prefix | 3 | setting up a prefix |
| R1-compiler-rules | 25 | functions that programs from Microsoft's Alpha compiler call |
| L1-axp98-cpus | 1 | `AXP98_CPUS`: how many processors a program sees |
| L2-axp98-own-dlls | 2 | `AXP98_OWN_DLLS`: a folder with libraries for one program |
| W1-pc98-switch | 2 | `AXP98_PC98=1`: turns W2 to W6 on, see below |
| W2-winnls | 2 | programs for Windows 3.1 that ask for a Japanese input method |
| W3-disk-label | 1 | looking for the name of a disk |
| W4-drawdib-colours | 3 | pictures that change their colours |
| W5-program-end | 3 | a small program that starts another one and ends |
| W6-wow64-selectors | 1 | programs for Windows 3.1 that crashed at random |

A file can be in more than one patch.

**W1 to W6 are for Windows programs of the PC-98, not for Alpha.** Without `AXP98_PC98=1` they change nothing. The page [Windows programs for the PC-98](../../pc98/wine/README.md) describes them.

**R1 is special.** Most of the rules that it follows are in no public document. They were first found by reading the machine code of Windows and of old programs, and the code was then written again. [How the Alpha rules were found](../../docs/how-the-alpha-rules-were-found.md) tells the whole story and says what is not proven.

## What does not work

- These parts of Wine do not build for Alpha: `winedbg`, `icu`, `vcomp` and its versions, `hal`, `ntoskrnl` and `winsqlite3`. Wine's own test programs were not built for Alpha in the version tested here.
- `__rsqrtf`, a function of the C library, is missing. Two of the program files that we looked at ask for it.
- Not tested: sound, printing, 3D graphics, drawing with a real graphics card, game controllers, installers, programs that use the network.
- Two kinds of calls between programs are probably wrong and were not tested with old programs: asynchronous remote procedure calls (`NdrAsyncClientCall`), and calls of COM objects in another program with numbers of the type `float` as arguments.
- A program that calls the memory functions of the Alpha compiler with a negative length can overwrite its own memory. Correct programs do not do that.
- No test has run on a real Alpha computer.

## Licence, and a request

The licence is that of Wine, LGPL-2.1-or-later. Changed files keep their copyright lines. [CREDITS.md](../../CREDITS.md) names the people whose code the new files are based on.

Some start files of Wine have an extra permission: you may link them with any program without conditions. The new file `libs/winecrt0/alpha.c` does **not** have it. It becomes a part of every program and library that you build for Alpha with this Wine, and for this part the normal rules of the LGPL count.

**Please do not send these patches to the Wine project.** They were written by AI agents, and a Wine developer [has said](https://list.winehq.org/hyperkitty/list/wine-gitlab@list.winehq.org/message/TOHK6X7DFYNLD6BBD5WI3Z2OSRDSZMLN/) that Wine's rules do not allow such code. Please do not report faults of this version to them either, but [to us](https://github.com/eugenesflanagin-spec/axp98/issues).
