# Wine for Alpha programs

axp98 is Copyright (C) 2026 by Eugene Flanagin. The patches are licensed like Wine, under the GNU LGPL, version 2.1 or later.

These patches change **Wine 12.0-rc3** so that it runs 32-bit Windows programs for DEC Alpha on an x86-64 Linux PC. Wine's own libraries are built for Alpha, and the CPU module in [`alpha/wow64axp`](../wow64axp) carries out the Alpha instructions.

There is no package. You build this Wine yourself. It is a first version: see [What does not work](#what-does-not-work).

## From the source code to the first program

These six steps are the whole way. At the end the command `axp98 PROGRAM.EXE` opens a program for Alpha in its own window. Steps 3 to 6 were run as they stand here on 31 December 2026, on one PC with a relative of Arch Linux, in a [closed test box](../tests/box/README.md) without a network. So the downloads were not repeated. The compiler of step 2 had been built before, with the same options and a few more that only leave out optional parts. Building Wine took about 20 minutes with four jobs on a PC that was busy with other work too.

If you want to test or change this Wine, there are two more builds, which run only in a closed box: a small one for [the tests of the engine and of Wine](../tests/wine/README.md), and one for [test sessions of the desktop parts](../tests/sessions/README.md). You do not need them to use a program.

### 1. What you need, and four folders

- Linux on an x86-64 PC, and about 12 GB of free space. The finished axp98 and its Windows folder need about 1.7 GB of that; the rest can be deleted at the end;
- Git, Python 3, GCC, `make`, `patch`, `perl`, autoconf (we used 2.73; another version was not tried), flex, bison, gettext and MinGW-w64, the last one for x86-64 and for i386;
- to build the compiler: CMake, Ninja, and an ordinary clang and lld;
- the development files of the desktop parts: X11 with its extensions, Wayland, xkbcommon, OpenGL (libglvnd), Vulkan, FreeType, Fontconfig, PulseAudio, ALSA, CUPS, SDL 2, udev, D-Bus and GnuTLS. If one is missing, step 4 stops and names it.

On Arch Linux and its relatives this line installs them. The names were looked up on our PC, where the files were installed already:

    sudo pacman -S --needed base-devel git python autoconf mingw-w64-gcc cmake ninja clang lld \
        libx11 libxcomposite libxcursor libxfixes libxinerama libxi libxrandr libxrender libxext libxxf86vm \
        wayland libxkbcommon libglvnd vulkan-headers vulkan-icd-loader freetype2 fontconfig libpulse alsa-lib libcups \
        sdl2-compat systemd-libs dbus gnutls gettext

For other systems, Wine has [lists of packages](https://gitlab.winehq.org/wine/wine/-/wikis/Building-Wine).

Four folders are used below. Type these lines first, in every new terminal. Only the first folder exists already; you can choose other names, with full paths:

    export AXP98=~/axp98                  # this repository
    export WORK=~/alpha-wine              # source code and build of Wine
    export COMPILER=~/alpha-compiler      # the finished compiler for Alpha
    export FOLDER=~/.local/lib/axp98      # the finished axp98

### 2. Build the compiler for Alpha

There was no package with this compiler when this was written. Ours was made from one exact version of the [LLVM source code of nt31toolchain](https://github.com/nt31toolchain/llvm-project). It is not in a branch there, so a normal `git clone` gives another version, which we have not tried. The long number must be complete:

    git init $WORK/llvm
    git -C $WORK/llvm remote add origin https://github.com/nt31toolchain/llvm-project
    git -C $WORK/llvm fetch --depth 1 origin 9a94f1a782d59982fab86b4c98779e6b08731f82
    git -C $WORK/llvm checkout FETCH_HEAD
    cmake -G Ninja -S $WORK/llvm/llvm -B $WORK/llvm-build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=$COMPILER \
        -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ -DLLVM_USE_LINKER=lld \
        "-DLLVM_ENABLE_PROJECTS=clang;lld" -DLLVM_TARGETS_TO_BUILD=X86 -DLLVM_EXPERIMENTAL_TARGETS_TO_BUILD=Alpha \
        -DLLVM_DEFAULT_TARGET_TRIPLE=alpha-windows-msvc -DLLVM_INCLUDE_TESTS=OFF -DCLANG_INCLUDE_TESTS=OFF \
        -DLLVM_INCLUDE_BENCHMARKS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF -DLLVM_INSTALL_TOOLCHAIN_ONLY=ON \
        "-DLLVM_TOOLCHAIN_TOOLS=llvm-ar;llvm-ranlib;llvm-lib;llvm-dlltool;llvm-nm;llvm-objdump;llvm-objcopy;llvm-strip;llvm-readobj;llvm-rc;llvm-mc;llvm-windres"
    ninja -C $WORK/llvm-build
    ninja -C $WORK/llvm-build install

Afterwards `$COMPILER/bin/clang` is there, and `$WORK/llvm` and `$WORK/llvm-build` can be deleted.

### 3. Get Wine and apply the patches

It must be exactly this version of Wine:

    git clone --depth 1 --branch wine-12.0-rc3 https://gitlab.winehq.org/wine/wine.git $WORK/src
    $AXP98/alpha/wine/apply.sh $WORK/src

`apply.sh` applies the patches in the order of the file `series` and stops at the first error. It also makes three files that the patches do not contain: `configure` and two files of Wine's server. The last line must be `All patches are applied.`

### 4. Build Wine

    export PATH=$COMPILER/bin:$PATH
    $AXP98/alpha/wine/configure-desktop.sh $WORK/src $WORK/build --disable-tests
    make -C $WORK/build -k -j4

- `configure-desktop.sh` switches on every part that a desktop needs, and stops when one of them is missing. `--disable-tests` leaves out Wine's own test programs.
- `-j4` means four jobs at once. Take a smaller number if your PC has little memory.
- **`make` ends with an error, and that is expected.** A few parts of Wine cannot be built for Alpha: `hal`, `ntoskrnl`, `icu`, `winsqlite3`, `winedbg`, and `vcomp` with its four versions. `-k` tells `make` to go on with everything else. The next step checks whether the rest is complete.

### 5. Put everything into one folder

    $AXP98/alpha/wine/install.py $WORK/build $FOLDER

This builds the part that carries out Alpha instructions (`wow64axp.dll`) and the small helper of the launcher (`axpcon`), and puts them into `$FOLDER` together with Wine, the launcher and the tool `axpdlls`. It needs no administrator rights. A folder with other files in it is refused. `make install` of Wine cannot be used, because of the parts that are missing.

`$WORK` is no longer needed now. Keep it if you want to update axp98 later without building everything again.

### 6. Start a program

    $FOLDER/launcher/bin/axp98 PROGRAM.EXE

If you want to type only `axp98`, make a link. On most systems `~/.local/bin` is searched for commands:

    mkdir -p ~/.local/bin
    ln -s $FOLDER/launcher/bin/axp98 ~/.local/bin/axp98
    ln -s $FOLDER/menu/bin/axp98-menu ~/.local/bin/axp98-menu

Programs that you install with `axp98` appear in the menu of your desktop. `axp98-menu` lists them.

The first start makes the Windows folder of axp98. That took about half a minute here. [settings.md](../docs/settings.md) explains the options, the settings, and what a program can see of your files. A program that needs a library from a Windows disc: see [Missing libraries](../docs/settings.md#missing-libraries).

### Updates, and removing it

After `git pull`, run step 5 again; it takes a minute or two. If the files in `alpha/wine/patches` have changed, delete `$WORK/src` and `$WORK/build` and begin with step 3. Close all Alpha programs first. Your Windows folder and settings stay. At the next start axp98 brings the Windows folder up to date.

To remove axp98, first type `axp98-menu off`, which takes its entries out of your menu. Then delete `$FOLDER`, `$WORK`, `$COMPILER` and the links `~/.local/bin/axp98` and `~/.local/bin/axp98-menu`. Your settings are in `~/.config/axp98`. The Windows folder, with everything that Alpha programs have saved on their drive C:, is in `~/.local/share/axp98`.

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
| L3-axp98-app-id | 2 | `AXP98_APP_ID`: the name by which the desktop knows the windows of a program |
| N01-old-exports | 4 | functions that programs for Windows NT 3.x take from `ntdll` and `kernel32` |
| N02-service-machine | 5 | a service of an Alpha program starts from the system folder for Alpha |
| N03-font-in-program | 1 | fonts inside programs for Alpha |
| N04-strupr | 1 | `_strupr` makes capital letters |
| N05-old-process-list | 3 | the list of processes and the record of the file cache as programs up to NT 4 know them |
| N06-job-list | 1 | an error instead of an exception when the service for planned jobs does not run |
| N07-beep | 1 | `Beep` returns when the tone is over |
| N08-toolbar-records | 1 | tool bars of programs for NT 3.1 |
| N09-imagehlp-version | 1 | `imagehlp.dll` has a version |
| N10-samss-start | 1 | the service `SamSs` starts by itself |
| N11-net-errors | 2 | `NetpNtStatusToApiStatus`, which was only a stub |
| N12-window-placement | 1 | `SetWindowPlacement` for programs of NT 3.x |
| N13-service-list | 1 | the list of services in parts |
| N14-user-list | 1 | the list of users in parts |
| N15-uptime | 1 | the time since the start of the system as a floating point number |
| N16-audit-table | 1 | the table of the audit policy, which was missing |
| N17-registry-keys | 2 | two registry keys that old programs open |
| N18-dependencies | 2 | what a service depends on |
| N19-ime-functions | 1 | five functions of `imm32` that were only stubs |
| N20-idle-process | 1 | the idle process in the list of processes that old programs get |
| W1-pc98-switch | 2 | `AXP98_PC98=1`: turns W2 to W6 on, see below |
| W2-winnls | 2 | programs for Windows 3.1 that ask for a Japanese input method |
| W3-disk-label | 1 | looking for the name of a disk |
| W4-drawdib-colours | 3 | pictures that change their colours |
| W5-program-end | 3 | a small program that starts another one and ends |
| W6-wow64-selectors | 1 | programs for Windows 3.1 that crashed at random |

A file can be in more than one patch.

**N01 to N20** were made after a test with 430 old programs and libraries for Alpha, from Windows NT 3.1 to 4.0. Only N01, N02, N03 and a part of N05 are about Alpha. The others correct faults that i386 programs have in Wine 12.0-rc3, too. Each of them has a check in [`oldnt.sh`](../tests/wine/oldnt.sh) that failed before.

**W1 to W6 are for Windows programs of the PC-98, not for Alpha.** Without `AXP98_PC98=1` they change nothing. The page [Windows programs for the PC-98](../../pc98/wine/README.md) describes them.

**R1 is special.** Most of the rules that it follows are in no public document. They were first found by reading the machine code of Windows and of old programs, and the code was then written again. [How the Alpha rules were found](../../docs/how-the-alpha-rules-were-found.md) tells the whole story and says what is not proven.

## What does not work

- These parts of Wine do not build for Alpha: `winedbg`, `icu`, `vcomp` and its versions, `hal`, `ntoskrnl` and `winsqlite3`. Wine's own test programs are left out too (`--disable-tests`).
- `__rsqrtf`, a function of the C library, is missing. Two of the program files that we looked at ask for it.
- On a real desktop only Minesweeper was seen, once, with an earlier build.
- Not tested: a real sound device, printing, 3D graphics, drawing with a real graphics card, game controllers, installers, programs that use the network. In a closed box, the sound recorder of Windows NT 4 played a tone that arrived at a silent sound server.
- Two kinds of calls between programs are probably wrong and were not tested with old programs: asynchronous remote procedure calls (`NdrAsyncClientCall`), and calls of COM objects in another program with numbers of the type `float` as arguments.
- A program that calls the memory functions of the Alpha compiler with a negative length can overwrite its own memory. Correct programs do not do that.
- Old programs for administrators can do less than on Windows NT. Wine has no functions, or only empty ones, for user groups, for shares and open files of a server, for performance counters of other programs, and for SNMP. Services run with the rights of the user and not with those of the system.
- A service of an Alpha program that was made with an older version of this Wine is still looked for in the folder for i386 programs. Remove it and make it again.
- In old programs, the list of processes and the record of the file cache have the right form, but not all numbers in them are real. The numbers of the file cache are always 0. The idle process has one thread, also on a PC with many processors. Its time is all the time that no program of this Windows has used, so it also holds what your Linux programs use.
- No test has run on a real Alpha computer.

## Licence, and a request

The licence is that of Wine, LGPL-2.1-or-later. Changed files keep their copyright lines. [CREDITS.md](../../CREDITS.md) names the people whose code the new files are based on.

Some start files of Wine have an extra permission: you may link them with any program without conditions. The new file `libs/winecrt0/alpha.c` does **not** have it. It becomes a part of every program and library that you build for Alpha with this Wine, and for this part the normal rules of the LGPL count.

**Please do not send these patches to the Wine project.** They were written by AI agents, and a Wine developer [has said](https://list.winehq.org/hyperkitty/list/wine-gitlab@list.winehq.org/message/TOHK6X7DFYNLD6BBD5WI3Z2OSRDSZMLN/) that Wine's rules do not allow such code. Please do not report faults of this version to them either, but [to us](https://github.com/eugenesflanagin-spec/axp98/issues).
