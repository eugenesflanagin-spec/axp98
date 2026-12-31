#!/bin/bash
# inside wsession.sh: start programs one after the other, list their windows and take a picture of each
# usage: look.sh SHOT_DIR SECONDS PROGRAM_WITH_PATH...
# With KEYS (words for xdotool key) the keys are sent to the last window before the picture; ARGS = arguments of the programs
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
S=$1 T=$2; shift 2; mkdir -p "$S"
$WINE wineboot >/dev/null 2>&1    # the first start of a session loads all fonts and takes some seconds
for p in "$@"; do
  n=$(basename "${p%.*}"); cd "$(dirname "$p")" || exit 2
  $WINE "$(basename "$p")" $ARGS >"$S/$n.log" 2>&1 & PID=$!
  for ((i = 0; i < T * 4; i++)); do kill -0 $PID 2>/dev/null || break; sleep 0.25; done
  if [ -n "$KEYS" ]; then xdotool key $KEYS; sleep 2; fi
  if kill -0 $PID 2>/dev/null; then state=running; else wait $PID; state="ended $?"; fi
  echo "== $n: $state"
  xdotool search --onlyvisible --name '.' 2>/dev/null | while read -r w; do
    name=$(xdotool getwindowname $w); [ -n "$name" ] && [ "$name" != metacity ] && echo "   window '$name' $(xdotool getwindowgeometry $w | tail -1 | tr -s ' ')"
  done | sort -u
  import -window root "$S/$n.png"
  grep -v 'built without Vulkan' "$S/$n.log" | sort | uniq -c | sort -rn | head -${LINES_SHOWN:-6} | cut -c1-200
  kill $PID 2>/dev/null; for i in $(seq 20); do kill -0 $PID 2>/dev/null || break; sleep 0.1; done; kill -9 $PID 2>/dev/null; wait $PID 2>/dev/null
done
