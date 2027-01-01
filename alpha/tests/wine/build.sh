#!/bin/bash
# inside wbox.sh: build the own Alpha test programs with Wine's headers and import libraries
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
cd "$(dirname "$0")"; O=/work/run/bin; mkdir -p $O; B=/work/build-wine
F="-target alpha-windows --no-default-config -O2 -fno-strict-aliasing -w -D_MSVCR_VER=60 -D__WINE_PE_BUILD -I$B/include -I/work/src/include -I/work/src/include/msvcrt"
for p in ${*:-nt1 hello thr msgbox crtcmp cxxeh fault rules sysinfo stack libs overflow suspend pages oldnt}; do
  case $p in
  nt*) clang $F -c $p.c -o $O/$p.o && lld-link /machine:alpha /subsystem:console /entry:start /nodefaultlib /out:$O/$p.exe $O/$p.o $B/dlls/ntdll/alpha-windows/libntdll.a ;;
  *) S=-mconsole; L=$(sed -n "s|^// libraries: ||p" $p.c); grep -q WinMain $p.c && S=-mwindows
     clang $F -c $p.c -o $O/$p.o &&
     (cd $B && tools/winegcc/winegcc -o $O/$p.exe --wine-objdir . --cc-cmd=clang -b alpha-windows $S $O/$p.o \
       $(for l in user32 gdi32 advapi32 $L; do echo dlls/$l/alpha-windows/lib$l.a; done) libs/winecrt0/alpha-windows/libwinecrt0.a \
       libs/compiler-rt/alpha-windows/libcompiler-rt.a $(for l in msvcrt kernel32 ntdll; do echo dlls/$l/alpha-windows/lib$l.a; done) --no-default-config) ;;
  esac && llvm-readobj --file-headers $O/$p.exe | grep -q 'Machine: IMAGE_FILE_MACHINE_ALPHA' && echo "$p.exe built" || { echo "$p.exe FAILED"; bad=1; }
done
exit ${bad:-0}
