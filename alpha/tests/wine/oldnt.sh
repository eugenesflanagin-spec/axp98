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
echo "oldnt: $((n-bad)) of $n passed"; [ $bad = 0 ]
