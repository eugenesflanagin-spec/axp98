#!/bin/bash
# inside wbox.sh and wsession.sh: oldnt.sh [CHECK...]: what programs of Windows NT 3.1 to 4.0 expect of the system, see oldnt.c
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
cd /work/run/bin; wanted=" $* " n=0 bad=0
result() { # EXIT_CODE NAME: one line; what a failed check has said is shown
  n=$((n+1)); if [ $1 = 0 ]; then echo "ok   $2"; else bad=$((bad+1)); echo "FAIL $2, exit code $1"; grep -av '^ok' /tmp/out | head -12; tail -3 /tmp/err; fi
}
wants() { [ "$wanted" = "  " ] || [[ $wanted == *" $1 "* ]]; }
t() { # PROGRAM CHECK [ARGUMENT]
  wants $2 || return; timeout ${T:-120} $WINE "$@" 2>/tmp/err | tr -d '\r' >/tmp/out; result ${PIPESTATUS[0]} "$*"
}
made_for() { # SUBSYSTEM SYSTEM IMAGE FILE: a copy of the program that says in its header for which Windows it was made
  python3 - "$@" <<'EOF'
import struct, sys
program = bytearray(open("oldnt.exe", "rb").read())
optional = struct.unpack_from("<I", program, 60)[0] + 24
for place, version in zip((48, 40, 44), sys.argv[1:4]):
    struct.pack_into("<HH", program, optional + place, *map(int, version.split(".")))
open(sys.argv[4], "wb").write(program)
EOF
}
made_for 3.10 1.0 0.0 oldnt31.exe     # a program of Windows NT 3.1
made_for 4.0 4.0 4.0 oldnt40.exe      # a part of Windows NT 4 or of one of its kits
made_for 4.0 4.0 0.0 oldntapp.exe     # a program of somebody else for NT 4
made_for 4.0 5.0 5.0 oldnt50.exe      # a part of a test version of Windows 2000 for Alpha
t oldnt.exe exports
t oldnt.exe threads
if wants service; then
  windows=$WINEPREFIX/drive_c/windows; cp svcwho.exe $windows/sysalpha/; rm -f $windows/syswow64/svcwho.exe
  who() { # PROGRAM TEXT EXPECTED: the program makes a service, and the service says what it is
    rm -f $WINEPREFIX/drive_c/svcwho.txt
    { $WINE $1 make axp98who && $WINE $1 start axp98who; $WINE $1 remove axp98who; } >/tmp/out 2>/tmp/err
    cat $WINEPREFIX/drive_c/svcwho.txt 2>/dev/null | tr -d '\r' >>/tmp/out; grep -qixF "$3" /tmp/out; result $? "service, $2"
  }
  who svcwho.exe "made by an Alpha program, only the Alpha file is there" 'alpha C:\windows\sysalpha\svcwho.exe'
  cp i386/svcwho.exe $windows/syswow64/
  who svcwho.exe "made by an Alpha program, both files are there" 'alpha C:\windows\sysalpha\svcwho.exe'
  who i386/svcwho.exe "made by an i386 program, both files are there" 'i386 C:\windows\syswow64\svcwho.exe'
  rm -f $windows/sysalpha/svcwho.exe $windows/syswow64/svcwho.exe
fi
t oldnt.exe font
t oldnt.exe strupr
t oldnt31.exe processes old
t oldnt40.exe processes old
t oldntapp.exe processes new
t oldnt50.exe processes new
t oldnt.exe processes new
t oldnt31.exe idle old
t oldnt40.exe idle old
t oldnt.exe idle new
t oldnt.exe cache
t oldnt.exe jobs
t oldnt.exe beep
t oldnt.exe toolbar
t oldnt.exe version
t oldnt.exe samss
t oldnt.exe netstatus
t oldnt31.exe placement old
t oldnt.exe placement new
t oldnt.exe services
t oldnt.exe users
t oldnt.exe uptime
t oldnt.exe audit
t oldnt.exe keys
t oldnt.exe dependencies
t oldnt.exe imm
echo "oldnt: $((n-bad)) of $n passed"; [ $bad = 0 ]
