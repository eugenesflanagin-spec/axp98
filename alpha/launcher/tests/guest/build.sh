#!/bin/bash
# Build probe.exe (console) and probew.exe (window) for Alpha with the compiler and the Wine build of this project.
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
    clang "${flags[@]}" "${@:3}" -c "$here/probe.c" -o "$out/$1.o"
    (cd "$build" && tools/winegcc/winegcc -o "$out/$1.exe" --wine-objdir . --cc-cmd=clang -b alpha-windows "$2" "$out/$1.o" \
        "$(lib user32)" libs/winecrt0/alpha-windows/libwinecrt0.a libs/compiler-rt/alpha-windows/libcompiler-rt.a \
        "$(lib msvcrt)" "$(lib kernel32)" "$(lib ntdll)" --no-default-config)
}
one probe -mconsole
one probew -mwindows -DWINDOW
ls "$out"/probe*.exe
