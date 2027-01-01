#!/bin/bash
# inside wbox.sh: build the own Alpha test programs with Wine's headers and import libraries. A program that has "i386 too"
# in its source text is also built for i386, in the folder i386.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
cd "$(dirname "$0")"; O=/work/run/bin; mkdir -p $O/i386; B=/work/build-wine
A="-target alpha-windows --no-default-config"
F="-O2 -fno-strict-aliasing -w -D_MSVCR_VER=60 -D__WINE_PE_BUILD -I$B/include -I/work/src/include -I/work/src/include/msvcrt"
libs() { # PROCESSOR LIBRARY...: the import libraries in the build folder
  local a=$1-windows l; shift
  for l in user32 gdi32 advapi32 "$@"; do echo dlls/$l/$a/lib$l.a; done
  echo libs/winecrt0/$a/libwinecrt0.a libs/compiler-rt/$a/libcompiler-rt.a
  for l in msvcrt kernel32 ntdll; do echo dlls/$l/$a/lib$l.a; done
}
for p in ${*:-nt1 hello thr msgbox crtcmp cxxeh fault rules sysinfo stack libs overflow suspend pages oldnt svcwho}; do
  case $p in
  nt*) clang $A $F -c $p.c -o $O/$p.o && lld-link /machine:alpha /subsystem:console /entry:start /nodefaultlib /out:$O/$p.exe $O/$p.o $B/dlls/ntdll/alpha-windows/libntdll.a ;;
  *) S=-mconsole; L=$(sed -n "s|^// libraries: ||p" $p.c); grep -q WinMain $p.c && S=-mwindows
     if grep -q "i386 too" $p.c; then
       i686-w64-mingw32-gcc $F -c $p.c -o $O/i386/$p.o &&
       (cd $B && tools/winegcc/winegcc -o $O/i386/$p.exe --wine-objdir . -b i686-w64-mingw32 $S $O/i386/$p.o $(libs i386 $L)) || { echo "i386/$p.exe FAILED"; bad=1; }
     fi
     clang $A $F -c $p.c -o $O/$p.o &&
     (cd $B && tools/winegcc/winegcc -o $O/$p.exe --wine-objdir . --cc-cmd=clang -b alpha-windows $S $O/$p.o $(libs alpha $L) --no-default-config) ;;
  esac && llvm-readobj --file-headers $O/$p.exe | grep -q 'Machine: IMAGE_FILE_MACHINE_ALPHA' && echo "$p.exe built" || { echo "$p.exe FAILED"; bad=1; }
done
exit ${bad:-0}
