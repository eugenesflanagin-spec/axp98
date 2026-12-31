#!/bin/bash
# Copyright (C) 2026 by Eugene Flanagin. Licensed under BSD-3-Clause; see LICENSE.
#
# Takes crates/sdl3 from Neetan. Nothing is fetched: give a folder with a clone of
# https://github.com/neetandev/neetan.git that has the commit below.
#
# import.sh --check CLONE   makes the crate again in a temporary folder and compares it with the one here
# import.sh --write CLONE   puts it here; for a newer commit, change COMMIT first and repair the patch
# import.sh --diff CLONE    makes the patch again from the files here
set -euo pipefail

COMMIT=fe9cca4736f3090c93dc55ef7bda036915142ae6
# Not needed here.
LEFT_OUT=(src/filesystem.rs src/time.rs)
# Written for axp98; they do not come from Neetan and are not in the patch.
OWN=(src/dialog.rs src/hint.rs src/stream.rs src/text.rs)

here=$(cd "$(dirname "$0")" && pwd)
clone=${2-}
[[ $# == 2 && -d $clone ]] || { sed -n '3,9s/^# \{0,1\}//p' "$0" >&2; exit 2; }
patch=$here/patches/0001-sdl3.patch
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

git -C "$clone" archive "$COMMIT" crates/sdl3 LICENSE | tar -x -C "$work"
for file in "${LEFT_OUT[@]}"; do rm "$work/crates/sdl3/$file"; done
cmp "$work/LICENSE" "$here/LICENSE"

compare() { # FROM TO: an empty output means equal
    local ignore=()
    for file in "${OWN[@]}"; do ignore+=(--exclude="$(basename "$file")"); done
    (cd "$1/.." && LC_ALL=C diff -ruN --label x --label x "${ignore[@]}" "$(basename "$1")" "$2") || [[ $? == 1 ]]
}

case $1 in
    --diff)
        mkdir "$work/a" "$work/b"
        mv "$work/crates/sdl3" "$work/a/sdl3"
        cp -r "$here/crates/sdl3" "$work/b/sdl3"
        for file in "${OWN[@]}"; do rm "$work/b/sdl3/$file"; done
        (cd "$work" && LC_ALL=C git diff --no-index --no-prefix --no-color --no-ext-diff a/sdl3 b/sdl3 || [[ $? == 1 ]]) >"$patch"
        echo "import.sh: $patch is new"
        ;;
    --check | --write)
        (cd "$work" && git init -q . && git apply --directory=crates -p1 "$patch")
        for file in $(sed -n 's|^+++ b/||p' "$patch"); do
            [[ $(head -n 1 "$work/crates/$file") == *"Changes are Copyright (C) 2026 by Eugene Flanagin."* ]] || {
                echo "import.sh: the first line of $file does not say that it was changed" >&2
                exit 1
            }
        done
        if [[ $1 == --write ]]; then
            cp -r "$work/crates/sdl3/." "$here/crates/sdl3/"
            echo "import.sh: crates/sdl3 is that of $COMMIT with our changes"
        elif [[ -n $(compare "$work/crates/sdl3" "$here/crates/sdl3") ]]; then
            compare "$work/crates/sdl3" "$here/crates/sdl3" | head -n 40
            echo "import.sh: crates/sdl3 is not what the patch makes" >&2
            exit 1
        else
            echo "import.sh: crates/sdl3 is that of $COMMIT with our changes"
        fi
        ;;
    *) exit 2 ;;
esac
