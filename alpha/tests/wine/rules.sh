#!/bin/bash
# inside wbox.sh and wsession.sh (NOX=1): run the console tests; every program ends with 0 when all of its checks passed
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
cd /work/run/bin; bad=0
for t in ${*:-thr rules fault cxxeh crtcmp stack overflow suspend pages}; do
  timeout ${T:-120} $WINE $t.exe > $t.out 2>$t.err; rc=$?
  [ $rc = 0 ] || { bad=1; head -${N:-25} $t.out; tail -5 $t.err; }
  echo "$t: exit code $rc, $(tail -1 $t.out | tr -d '\r')"
done
exit $bad
