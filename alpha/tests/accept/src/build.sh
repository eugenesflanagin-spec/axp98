#!/bin/bash
# build.sh SOURCE OUT: runs in the box; builds the judge's own programs for Alpha, and the comparison programs for i386
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
# Needs /work/build-wine (built), /work/src (its source) and /work/axp98 (with the builder's test programs)
set -eu
s=$1 o=$2 b=/work/build-wine w=/work/src t=/work/axp98/alpha/tests/wine
mkdir -p "$o/alpha" "$o/i386"
inc="-I$b/include -I$w/include -I$w/include/msvcrt"
cc() { # ARCH FILE.c OUT.o [FLAG...]
  local a=$1 f=$2 x=$3; shift 3
  if [ $a = alpha ]; then clang -target alpha-windows --no-default-config -O2 -fno-strict-aliasing -w -D_MSVCR_VER=60 -D__WINE_PE_BUILD $inc "$@" -c "$f" -o "$x"
  else i686-w64-mingw32-gcc -O2 -fno-strict-aliasing -w -D_MSVCR_VER=60 -D__WINE_PE_BUILD $inc "$@" -c "$f" -o "$x"; fi
}
link() { # ARCH OUT MODE OBJECT...
  local a=$1 x=$2 m=$3 target tail=; shift 3
  if [ $a = alpha ]; then target="--cc-cmd=clang -b alpha-windows"; tail=--no-default-config; else target="-b i686-w64-mingw32"; fi
  local libs=; for l in user32 gdi32 advapi32; do libs+=" dlls/$l/$a-windows/lib$l.a"; done
  libs+=" libs/winecrt0/$a-windows/libwinecrt0.a libs/compiler-rt/$a-windows/libcompiler-rt.a"
  for l in msvcrt kernel32 ntdll; do libs+=" dlls/$l/$a-windows/lib$l.a"; done
  (cd $b && tools/winegcc/winegcc -o "$x" --wine-objdir . $target $m "$@" $libs $tail)
}
for a in alpha i386; do
  for p in base; do cc $a $s/$p.c $o/$a/$p.o; link $a $o/$a/$p.exe -mconsole $o/$a/$p.o; done
  for n in 1 2; do
    cc $a $s/moved.c $o/$a/moved$n.o -DNUMBER=$n
    link $a $o/$a/moved$n.dll "-shared -Wl,--image-base,0x21000000 $s/moved.spec" $o/$a/moved$n.o
  done
done
for p in speed fixed; do cc alpha $s/$p.c $o/alpha/$p.o; link alpha $o/alpha/$p.exe -mconsole $o/alpha/$p.o; done
# the builder's programs for i386: the same source is the comparison
for p in hello thr; do cc i386 $t/$p.c $o/i386/$p.o; link i386 $o/i386/$p.exe -mconsole $o/i386/$p.o; done
cc i386 $t/msgbox.c $o/i386/msgbox.o; link i386 $o/i386/msgbox.exe -mwindows $o/i386/msgbox.o
gcc -O2 -shared -fPIC -o $o/fixedtime.so $s/fixedtime.c
# a planted fault for selftest.py: one of 32 threads forgets one step
sed 's/ plain++;/ plain += i != 5;/' $t/thr.c >| $o/thr-planted.c
cc alpha $o/thr-planted.c $o/alpha/thr-planted.o; link alpha $o/alpha/thr-planted.exe -mconsole $o/alpha/thr-planted.o
rm -f $o/*/*.o $o/thr-planted.c
