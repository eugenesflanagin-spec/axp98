#!/bin/bash
# patches.sh [FOLDER]: looks for mistakes in the patches of alpha/wine that can be seen without the source of Wine.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
#
# Runs outside the box, in a second. FOLDER is another folder with a file "series" and a folder "patches".
# The file "series" and the folder must have the same names. And Wine only knows the source files that are listed in a
# Makefile.in: a new .c file that is missing there is not built, and with a missing header configure ends with an error.
dir=$(realpath "${1:-$(dirname "$0")/../../wine}") && cd "$dir/patches" || exit 2
bad=0; wrong() { echo "$*"; bad=1; }
diff <(sort ../series) <(ls | sort) >/dev/null || wrong "not the same names in series and patches: $(diff <(sort ../series) <(ls | sort) | grep '^[<>]' | tr '\n' ' ')"
new=$(awk 'FNR == 1 { gone = 0 } /^--- \/dev\/null$/ { gone = 1; next } gone && /^\+\+\+ b\// { print substr($2, 3) } { gone = 0 }' ./*.patch)
added=$(awk '/^\+\+\+ b\// { file = substr($2, 3) } file ~ /Makefile\.in$/ && /^\+\t/ { print file, $1 == "+" ? $2 : substr($1, 2) }' ./*.patch)
for f in $new; do
  case $f in include/*) list=include/Makefile.in;; *.c|*.h) list=${f%/*}/Makefile.in;; *) continue;; esac
  grep -qxF "$list ${f#"${list%Makefile.in}"}" <<<"$added" || wrong "$f is new, but $list does not name it"
done
[ $bad = 0 ] && echo "$(wc -l <../series) patches, $(wc -w <<<"$new") new files, all in order"
exit $bad
