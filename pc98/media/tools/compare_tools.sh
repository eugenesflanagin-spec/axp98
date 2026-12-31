#!/bin/bash
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
#
# compare_tools.sh PROGRAM    compares the built pc98-media with programs that know nothing about it:
#
#   mtools, 7-Zip, fsck.fat    read the hard disk that was made from a folder
#   mtools                     changes files on that disk, as a program would; pc98-media brings them back
#   Flips                      makes and applies IPS and BPS patches
#
# Everything happens in a new folder that is removed at the end. A tool that is missing is named, and its part is left
# out.
set -euo pipefail
program=$(realpath "$1")
work=$(mktemp -d "${TMPDIR:-/tmp}/pc98-media-tools-XXXXXX")
trap 'rm -rf "$work"' EXIT
cd "$work"
export LC_ALL=C.UTF-8 MTOOLSRC=$work/mtoolsrc HOME=$work
# Flips has a window too. Without a display it cannot even look for one.
unset DISPLAY WAYLAND_DISPLAY GTK_MODULES
export XDG_RUNTIME_DIR=$work GDK_BACKEND=x11

fail() { echo "FAILED: $*" >&2; exit 1; }
have() { command -v "$1" >/dev/null || { echo "$1 is not there; left out: $2"; return 1; }; }
# numbered BYTES SEED: bytes that look random and are the same every time
numbered() { python3 -B -c 'import random,sys; random.seed(sys.argv[2]); sys.stdout.buffer.write(random.randbytes(int(sys.argv[1])))' "$1" "$2"; }

folder() {
    rm -rf drive history && mkdir -p drive/DATA/DEEP drive/ゲーム drive/EMPTY history
    numbered 70000 1 >drive/GAME.EXE
    numbered "$1" 2 >drive/BIG.DAT
    numbered 2048 3 >drive/DATA/ONE.DAT
    numbered 2049 4 >drive/DATA/DEEP/TWO.DAT
    : >drive/DATA/NOTHING.DAT
    echo ソース >drive/ゲーム/ソ.TXT
    echo one >"drive/ゲーム/セーブデータ1.dat"
    echo two >"drive/ゲーム/セーブデータ2.dat"
    echo small >drive/readme.txt
}

# The sum and the path of every file. sha256sum puts a backslash in front of a line with an unusual name.
sums() { (cd "$1" && find . -type f -print0 | sort -z | xargs -0 sha256sum | sed 's|^\\||; s|  \./|  |'); }

partition() {
    # The place of the DOS part: header 4096, then the table of parts in the second sector.
    python3 -B - "$1" <<'PY'
import struct, sys
data = open(sys.argv[1], "rb").read()
_, _, header, _, sector, sectors, heads, _ = struct.unpack_from("<8I", data)
entry = data[header + sector:][:32]
second, head, cylinder = entry[8], entry[9], struct.unpack_from("<H", entry, 10)[0]
print(header + ((cylinder * heads + head) * sectors + second) * sector)
PY
}

for size in 1000 30000000 120000000; do
    folder "$size"
    rm -f disk.hdi names.json
    "$program" pack --names names.json drive disk.hdi
    offset=$(partition disk.hdi)
    "$program" list --sums disk.hdi | awk '$2 ~ /^[0-9a-f]{64}$/ {print $2 "  " $3}' | sort -k2 >ours.txt
    [ "$(wc -l <ours.txt)" = 9 ] || fail "nine files are expected on the disk"
    # What went in is what is there, apart from the names.
    cmp <(sums drive | cut -c1-64 | sort) <(cut -c1-64 ours.txt | sort) || fail "the contents are different"
    tail -c +$((offset + 1)) disk.hdi >part.img

    if have mcopy "reading and changing a disk with mtools"; then
        printf 'mtools_skip_check=1\ndefault_codepage=932\ndrive x:\n  file="%s/disk.hdi" offset=%s\n' "$work" "$offset" >mtoolsrc
        rm -rf out && mkdir out
        mcopy -s -n -Q x:/ out/ || fail "mtools cannot copy the files"
        cmp <(sums out | sort -k2) ours.txt || fail "mtools finds other files ($size)"
        echo "mtools: the same files on a disk with $size bytes in its largest file"

        # A program plays.
        cp disk.hdi before.hdi
        numbered 5000 5 >new.dat
        numbered 90000 6 >exe
        mcopy -D o new.dat x:/DATA/NEW.DAT
        mcopy -D o exe x:/GAME.EXE
        # mtools reads names in Shift-JIS but damages them when it writes, so new names here are in ASCII.
        echo saved >save && mcopy save x:/ゲーム/SAVE.DAT && mdel "x:/ゲーム/セーブ~2.DAT"
        mmd x:/SAVES && mcopy new.dat x:/SAVES/A.DAT
        mdel x:/DATA/ONE.DAT
        mdeltree x:/DATA/DEEP
        mren x:/README.TXT x:/OTHER.TXT
        "$program" take-back --names names.json before.hdi disk.hdi drive history >log.txt || fail "taking back: $(cat log.txt)"
        cp -r drive result
        folder "$size"
        cp new.dat drive/DATA/NEW.DAT && cp exe drive/GAME.EXE && cp save drive/ゲーム/SAVE.DAT
        rm "drive/ゲーム/セーブデータ2.dat"
        mkdir drive/SAVES && cp new.dat drive/SAVES/A.DAT
        rm drive/DATA/ONE.DAT && rm -r drive/DATA/DEEP && mv drive/readme.txt drive/OTHER.TXT
        diff -r drive result || fail "the folder is not as the program left it"
        rm -r result
        [ "$(grep -c '^moved' log.txt)" = 4 ] || fail "four files should be in the history: $(cat log.txt)"
        echo "mtools: what it changed came back into the folder"
        cp before.hdi disk.hdi
    fi
    if have 7z "reading a disk with 7-Zip"; then
        # 7-Zip does not know Shift-JIS, so only names in ASCII are compared, and everything else by its sum.
        rm -rf out && 7z x -tfat -oout part.img >7z.txt 2>&1 || fail "7-Zip: $(tail -n 3 7z.txt)"
        cmp <(sums out | cut -c1-64 | sort) <(cut -c1-64 ours.txt | sort) || fail "7-Zip finds other files"
        echo "7-Zip: the same files"
    fi
    if have fsck.fat "checking a disk with fsck.fat"; then
        # It takes a character whose second byte is a backslash for a mistake, so that file stays out.
        rm -rf plain plain.hdi && cp -r drive plain && rm -f plain/ゲーム/ソ.TXT
        "$program" pack plain plain.hdi
        tail -c +$((offset + 1)) plain.hdi >part.img
        fsck.fat -n -v part.img >fsck.txt 2>&1 || { cat fsck.txt; fail "fsck.fat finds a fault"; }
        echo "fsck.fat: no fault, $(grep -o '[0-9]* bit entries' fsck.txt)"
    fi
done

if have flips "patches with Flips"; then
    numbered 1261568 7 >old.bin
    python3 -B - <<'PY'
import random
random.seed(8)
data = bytearray(open("old.bin", "rb").read())
for _ in range(300):
    at = random.randrange(len(data) - 400)
    length = random.randrange(1, 400)
    data[at:at + length] = random.choice([random.randbytes(length), bytes(length), data[:length]])
open("new.bin", "wb").write(data)
open("longer.bin", "wb").write(data + random.randbytes(50000) + bytes(9000))
open("shorter.bin", "wb").write(data[:700000])
PY
    for new in new longer shorter; do
        for form in ips bps; do
            [ "$form" = bps ] && flags=(--create --bps-delta) || flags=(--create --ips)
            rm -f patch theirs mine
            flips "${flags[@]}" old.bin $new.bin patch.$form >/dev/null
            flips --apply patch.$form old.bin theirs >/dev/null
            "$program" patch old.bin patch.$form mine >/dev/null
            cmp mine $new.bin && cmp mine theirs || fail "$form patch to $new.bin"
        done
        rm -f mine
        ! "$program" patch $new.bin patch.bps mine 2>/dev/null || fail "a BPS patch was taken twice"
    done
    echo "Flips: six patches with the same result, three refused on the wrong file"
fi
echo "compare_tools.sh: every part that ran has passed"
