#!/bin/bash
# inside wbox.sh and wsession.sh (NOX=1): libs.sh [VIDEO]: run libs.exe; VIDEO = the file that video.sh makes
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
timeout 120 $WINE /work/run/bin/libs.exe ${1:+"Z:${1//\//\\}"} 2>/tmp/err | tr -d '\r'; rc=${PIPESTATUS[0]}; [ $rc = 0 ] || tail -8 /tmp/err; exit $rc
