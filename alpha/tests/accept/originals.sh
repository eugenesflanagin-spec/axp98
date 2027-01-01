#!/bin/bash
# originals.sh DISC OUT: takes the programs that M7 and M8 need from your own Windows NT 4.0 disc (an image file that has
# the folders ALPHA and I386), for both processors, into the folder OUT. They stay on your PC.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
set -u
[ $# = 2 ] && [ -f "$1" ] || { echo "usage: $0 DISC_IMAGE OUT" >&2; exit 2; }
command -v 7z >/dev/null || { echo "originals.sh: 7z is not installed" >&2; exit 2; }
disc=$(realpath "$1"); mkdir -p "$2"; out=$(realpath "$2")
programs="WINVER WINMINE SOL FREECELL CALC NOTEPAD CLOCK CHARMAP CARDS CMD"
core="MSVCRT CRTDLL KERNEL32 USER32 GDI32 NTDLL ADVAPI32"      # kept apart: beside a program they are a test of their own
for a in ALPHA I386; do
  raw=$(mktemp -d "$out/raw.XXXXXX")
  list=(); for n in $programs $core; do list+=("$a/$n.*"); done
  7z e -y -o"$raw" "$disc" "${list[@]}" >/dev/null || echo "originals.sh: some files of $a are missing" >&2
  to=$out/${a,,}; mkdir -p "$to" "$to-core" "$raw/x"
  for f in "$raw"/*.*; do
    [ -f "$f" ] || continue
    n=$(basename "$f"); rm -f "$raw"/x/*
    if [[ $f == *_ ]]; then 7z e -y -o"$raw/x" "$f" >/dev/null || { echo "originals.sh: $a/$n was not expanded" >&2; continue; }
    else cp "$f" "$raw/x/"; fi
    n=${n%.*}; d=$to; [[ " $core " == *" ${n^^} "* ]] && d=$to-core
    for x in "$raw"/x/*; do b=$(basename "$x"); cp "$x" "$d/${b,,}"; done
  done
  rm -rf "$raw"
done
(cd "$out" && find . -type f ! -name SHA256SUMS | LC_ALL=C sort | xargs sha256sum) >| "$out/SHA256SUMS"
echo "$(wc -l < "$out/SHA256SUMS") files in $out"
