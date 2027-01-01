#!/bin/bash
# Build wow64axp.dll against a configured and built Wine tree.
# usage: build.sh WINE_SOURCE WINE_BUILD OUTPUT_DIR
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
set -e
[ $# = 3 ] || { echo "usage: $0 WINE_SOURCE WINE_BUILD OUTPUT_DIR" >&2; exit 2; }
src=$(realpath "$1") build=$(realpath "$2"); mkdir -p "$3"; out=$(realpath "$3")
here=$(cd "$(dirname "$0")" && pwd)
cc=${CC:-x86_64-w64-mingw32-gcc}
flags=(-O2 -g -Wall -Wextra -Wno-unused-parameter -Wno-sign-compare -Wno-missing-field-initializers -fno-strict-aliasing
       -I"$here/../include" -I"$build/include" -I"$src/include" -I"$src/include/msvcrt"
       -D_MSVCR_VER=0 -D_NO_CRT_STDIO_INLINE -Dsnprintf=_snprintf -D__WINESRC__ -D__WINE_PE_BUILD -DWINBASEAPI=)
objs=()
for f in "$here/wow64axp.c" "$here/trapcodes.c" "$here/../src/interp.c" "$here/../src/fp.c" "$here/../src/disasm.c"; do
    o=$out/$(basename "$f" .c).o
    $cc -c "${flags[@]}" -o "$o" "$f"
    objs+=("$o")
done
"$build/tools/winegcc/winegcc" -o "$out/wow64axp.dll" --wine-objdir "$build" --winebuild "$build/tools/winebuild/winebuild" \
    -b x86_64-w64-mingw32 -Wl,--wine-builtin -shared "$here/wow64axp.spec" "${objs[@]}" \
    -nodefaultlibs "$build/dlls/wow64/x86_64-windows/libwow64.a" "$build/dlls/ntdll/x86_64-windows/libntdll.a" \
    "$build/libs/winecrt0/x86_64-windows/libwinecrt0.a" -lgcc
echo "$out/wow64axp.dll"
