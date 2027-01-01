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
echo "oldnt: $((n-bad)) of $n passed"; [ $bad = 0 ]
