#!/bin/bash
# Build probe.exe (console), probew.exe (window) and setup.exe (for the menu entries) for Alpha with the compiler and the
# Wine build of this project.
# usage: build.sh WINE_SOURCE WINE_BUILD OUTPUT_DIR
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
set -e
[ $# = 3 ] || { echo "usage: $0 WINE_SOURCE WINE_BUILD OUTPUT_DIR" >&2; exit 2; }
src=$(realpath "$1") build=$(realpath "$2"); mkdir -p "$3"; out=$(realpath "$3")
here=$(cd "$(dirname "$0")" && pwd)
flags=(-target alpha-windows --no-default-config -O2 -fno-strict-aliasing -w -D_MSVCR_VER=60 -D__WINE_PE_BUILD
       -I"$build/include" -I"$src/include" -I"$src/include/msvcrt")
lib() { echo "dlls/$1/alpha-windows/lib$1.a"; }
one() {
    clang "${flags[@]}" "${@:4}" -c "$here/$3" -o "$out/$1.o"
    (cd "$build" && tools/winegcc/winegcc -o "$out/$1.exe" --wine-objdir . --cc-cmd=clang -b alpha-windows "$2" "$out/$1.o" \
        "${more[@]}" "$(lib user32)" libs/winecrt0/alpha-windows/libwinecrt0.a libs/compiler-rt/alpha-windows/libcompiler-rt.a \
        "$(lib msvcrt)" "$(lib kernel32)" "$(lib ntdll)" --no-default-config)
}
more=()
one probe -mconsole probe.c
one probew -mwindows probe.c -DWINDOW
# an icon with 32 and 16 points, as old programs have it
python3 -B -c 'import sys; sys.path[0] = sys.argv[1]; import builders as b
open(sys.argv[2], "wb").write(b.ico([b.picture(16, 4, b.BLUE), b.picture(32, 4)]))' "$here/../../../../menu/tests" "$out/setup.ico"
cp "$here/setup.rc" "$out"
(cd "$out" && "$build/tools/wrc/wrc" -I"$build/include" -I"$src/include" -o setup.res setup.rc)
more=("$out/setup.res" "$(lib shell32)" "$(lib ole32)" "$(lib advapi32)" libs/uuid/alpha-windows/libuuid.a)
one setup -mwindows setup.c
ls "$out"/probe*.exe "$out/setup.exe"
