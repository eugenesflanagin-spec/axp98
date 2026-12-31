#!/bin/bash
# inside wbox.sh and wsession.sh (NOX=1): robocopy of the Resource Kit (needs mfc40u.dll and mfc42.dll) copies a folder
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
R=$1; T=$(mktemp -d); mkdir -p $T/from/sub/deep; cd $T
head -c 300000 /dev/urandom >from/big.bin; echo text >from/a.txt; echo deep >from/sub/deep/b.txt; touch -d '1998-07-01 12:00:00' from/a.txt
timeout 100 $WINE "$R" "Z:${T//\//\\}\\from" "Z:${T//\//\\}\\to" /E /R:0 >out 2>err; rc=$?
[ -n "$SHOW" ] && cat out; diff -r from to && [ "$(stat -c %Y from/a.txt)" = "$(stat -c %Y to/a.txt)" ] && echo "robocopy: exit code $rc, passed" || { tail -20 out err; echo "robocopy: exit code $rc, FAILED"; exit 1; }
