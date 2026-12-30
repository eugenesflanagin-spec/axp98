#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Which BIOS calls, ports and system-area bytes do PC-98 programs use?

    usage.py COLLECTION OUT.jsonl [--depth N] [--processes 1|2]
    usage.py --count OUT.jsonl

COLLECTION is a folder with one title in each folder or archive below it.
--depth 2 means that the titles lie one level deeper. The scan opens files for
reading only. OUT.jsonl gets one line for each title and must lie outside the
collection. A second run goes on where the first one stopped.

The figures are lower limits and give an order of work, no more:
  - packed programs (LZEXE, PKLITE, DIET, EXEPACK) are named, not unpacked;
  - a function number counts only if nothing but simple register loads stands
    between it and the INT instruction. A looser rule once found a BIOS call
    that no program makes;
  - calls through a C library stay invisible;
  - files of DOS itself are left out by their names;
  - CD images and archives other than ZIP are counted as "skipped".

OUT.jsonl names your titles. Keep it private.
"""

import argparse
import collections
import io
import json
import multiprocessing
import os
import re
import signal
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import images                                               # noqa: E402

PROGRAMS = {"exe", "com", "sys", "bin", "drv", "ovl", "ovr"}
SKIPPED = {"iso", "bin", "img", "cue", "ccd", "mdf", "chd", "lzh", "rar", "7z",
           "thd", "hdd", "fdd", "vfd"}
LARGEST_PROGRAM = 3000000
LARGEST_IMAGE = 256 << 20
MOST_PROGRAMS = 400

VECTORS = (0x18, 0x19, 0x1a, 0x1b, 0x1c, 0x1f, 0x21, 0x25, 0x26, 0x29, 0x2f,
           0x33, 0x60, 0x67, *range(0xa0, 0xb0), 0xd2, 0xdc, 0xf2)
PORTS = (0x5f, 0x188, 0x18a, 0x18c, 0x439, 0x43b, 0x43d, 0x4a0, 0x4a4, 0x4a8,
         0x4ae, 0x9a0, 0x9a8, 0x7fd9, 0x7fdd, 0x7fdf, 0xa460, 0xa466, 0xa468,
         0xa46c, 0xbfdb, 0xe0d0, 0xe0d2)


def _any(values, size=1):
    return b"|".join(re.escape(v.to_bytes(size, "little")) for v in values)


# mov ah,N or mov ax,NN; up to three simple register loads; int V.
CALL = re.compile(
    b"(?:\xb4(.)|\xb8.(.))"
    b"(?:[\xb0-\xb3\xb5-\xb7].|[\xb9-\xbb\xbd-\xbf]..|[\x32\x33][\xc0-\xff]"
    b"|[\x2a]\xc0|[\x1e\x06\x55-\x57]){0,3}\xcd(" + _any(VECTORS) + b")", re.S)
# mov dx,PORT and an IN or OUT within the next bytes.
PORT = re.compile(b"\xba(" + _any(PORTS, 2) + b").{0,7}?[\xec-\xef]", re.S)
# ES: accesses with a fixed address from 0400h to 05FFh.
AREA = re.compile(
    b"\x26(?:[\xa0-\xa3](.)([\x04\x05])"
    b"|[\x00-\x03\x08-\x0b\x20-\x23\x30-\x33\x38-\x3b\x80-\x8b\xc4\xc6\xc7"
    b"\xf6\xf7\xfe\xff][\x06\x0e\x16\x1e\x26\x2e\x36\x3e](.)([\x04\x05]))",
    re.S)
# The graphics BIOS (LIO) takes no function number: many different calls of
# INT A0h to AFh, or a load of its segment F990h into a segment register.
LIO_CALL = re.compile(b"\xcd([\xa0-\xaf])")
LIO_SEGMENT = re.compile(
    b"\xb8\x90\xf9(?:.{0,4}\x8e[\xc0\xd8]|\x50)|\x68\x90\xf9[\x07\x1f]"
    b"|\xbb\x90\xf9\x8e[\xc3\xdb]", re.S)
PACKERS = {"LZEXE": re.compile(b"LZ9[01]"), "PKLITE": re.compile(b"PKLITE|PKlite"),
           "DIET": re.compile(b"diet|\x9d\x89dlz"),
           "EXEPACK": re.compile(b"Packed file is corrupt")}
OF_DOS = re.compile(
    r"(^|/)(COMMAND|IO|MSDOS|FORMAT|CHKDSK|SYS|EMM|EMM386|HIMEM|DEBUG|SYMDEB|"
    r"FDISK|DISKCOPY|DISKCOMP|BACKUP|RESTORE|PRINT|SPEED|SWITCH|DUMP|EDLIN|KEY|"
    r"USKCGM|MENU|DICM|HDFORMAT|RSDRV|ASSIGN|SMARTDRV|RAMDISK|EXTDSWAP|DOSSHELL|"
    r"RECOVER|FILECONV|COPY2|MODE|XCOPY|MEM|VMM386|NECA[A-Z0-9]*|MOUSE)[.]"
    r"|(^|/)(DOS|WINDOWS)/", re.I)
KINDS = ("calls", "ports", "area", "packed")


def analyse(code):
    """What one program uses, as four sets of short words."""
    calls = {"%02X:%02X" % (m[3][0], (m[1] or m[2])[0])
             for m in CALL.finditer(code)}
    if len(set(LIO_CALL.findall(code))) >= 8:
        calls.add("LIO:8+")
    if LIO_SEGMENT.search(code):
        calls.add("LIO:F990")
    return {
        "calls": calls,
        "ports": {"%X" % int.from_bytes(m[1], "little")
                  for m in PORT.finditer(code)},
        "area": {"%02X%02X" % ((m[2] or m[4])[0], (m[1] or m[3])[0])
                 for m in AREA.finditer(code)},
        "packed": {name for name, sign in PACKERS.items()
                   if sign.search(code)}}


class Title:
    """Collects the findings of all files of one title."""

    def __init__(self, name):
        self.line = {"format": 1, "title": name, "images": 0, "programs": 0,
                     "skipped": 0, "errors": 0}
        self.found = {kind: set() for kind in KINDS}

    def program(self, code):
        for kind, words in analyse(code).items():
            self.found[kind] |= words

    def image(self, name, source):
        self.line["images"] += 1
        disks = images.file_systems(name, source)
        for disk in disks:
            for path, size, cluster in disk.walk():
                if images.extension(path) in PROGRAMS and \
                        64 <= size < LARGEST_PROGRAM and \
                        not OF_DOS.search(path) and \
                        self.line["programs"] < MOST_PROGRAMS:
                    self.line["programs"] += 1
                    self.program(disk.read(cluster, size))
        if not disks and images.extension(name) in images.FLOPPY_NAMES:
            # A disk of its own kind: look at all of it.
            source.seek(0)
            data = source.read(images.LARGEST_FLOPPY)
            for flat in images.floppies(name, data):
                self.program(flat)

    def file(self, name, size, start):
        """`start` opens the file; it is called only when the file is read."""
        kind = images.extension(name)
        try:
            if kind in images.IMAGE_NAMES and size <= LARGEST_IMAGE:
                with start() as source:
                    self.image(name, source)
            elif kind == "zip" and size <= LARGEST_IMAGE:
                with start() as source, zipfile.ZipFile(source) as packed:
                    for item in packed.infolist():
                        if images.extension(item.filename) != "zip" and \
                                item.file_size <= LARGEST_IMAGE:
                            self.file(item.filename, item.file_size,
                                      lambda i=item: io.BytesIO(packed.read(i)))
            elif kind in PROGRAMS and 64 <= size < LARGEST_PROGRAM:
                if not OF_DOS.search(name):
                    with start() as source:
                        self.line["programs"] += 1
                        self.program(source.read())
            elif kind in SKIPPED or kind in images.IMAGE_NAMES:
                self.line["skipped"] += 1
        except TimeoutError:
            raise
        except Exception:               # one bad file must not end the scan
            self.line["errors"] += 1

    def result(self):
        return dict(self.line, **{kind: sorted(words)
                                  for kind, words in self.found.items()})


def titles(root, depth):
    """{title: [paths]}, both relative to the collection."""
    groups = collections.defaultdict(list)
    for folder, below, files in os.walk(root):
        below.sort()
        for name in sorted(files):
            path = os.path.relpath(os.path.join(folder, name), root)
            groups["/".join(path.split(os.sep)[:depth])].append(path)
    return dict(sorted(groups.items()))


def _too_long(_number, _frame):
    raise TimeoutError


def scan_title(job):
    root, name, paths, seconds = job
    title = Title(name)
    signal.signal(signal.SIGALRM, _too_long)
    signal.alarm(seconds)
    try:
        for path in paths:
            full = os.path.join(root, path)
            title.file(path, os.path.getsize(full),
                       lambda f=full: open(f, "rb"))
    except TimeoutError:
        title.line["timeout"] = True
    finally:
        signal.alarm(0)
    return title.result()


def finished(path):
    """Titles with a complete line. A half line at the end is removed."""
    if not os.path.exists(path):
        return set()
    with open(path, "rb+") as out:
        data = out.read()
        whole = data[:data.rfind(b"\n") + 1]
        out.truncate(len(whole))
    return {json.loads(line)["title"] for line in whole.splitlines()}


def scan(root, out, depth, processes, seconds):
    done = finished(out)
    jobs = [(root, name, paths, seconds)
            for name, paths in titles(root, depth).items() if name not in done]
    print(len(jobs), "titles to scan,", len(done), "already done", flush=True)
    with multiprocessing.Pool(processes, os.nice, (15,)) as pool, \
            open(out, "a", encoding="utf-8") as lines:
        for result in pool.imap_unordered(scan_title, jobs):
            lines.write(json.dumps(result, sort_keys=True) + "\n")
            lines.flush()


def count(path):
    """How many titles use each thing."""
    total, sums = 0, {kind: collections.Counter() for kind in KINDS}
    with open(path, encoding="utf-8") as lines:
        for line in map(json.loads, lines):
            total += 1
            for kind in KINDS:
                sums[kind].update(line[kind])
    print(total, "titles")
    for kind in KINDS:
        for word, number in sorted(sums[kind].items(),
                                   key=lambda item: (-item[1], item[0])):
            print("%-7s %-6s %5d" % (kind, word, number))


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("collection", metavar="COLLECTION")
    parser.add_argument("out", nargs="?", metavar="OUT.jsonl")
    parser.add_argument("--count", action="store_true",
                        help="add up the lines of a finished scan")
    parser.add_argument("--depth", type=int, default=1)
    parser.add_argument("--processes", type=int, default=1, choices=(1, 2),
                        help="two at most, to spare the memory")
    parser.add_argument("--seconds", type=int, default=120,
                        help="longest time for one title")
    args = parser.parse_args(arguments)
    if args.count:
        count(args.collection)
        return 0
    if not args.out:
        parser.error("OUT.jsonl is missing")
    root, out = os.path.realpath(args.collection), os.path.realpath(args.out)
    if not os.path.isdir(root):
        parser.error("no such folder: %s" % args.collection)
    if os.path.commonpath([root, out]) == root:
        parser.error("OUT.jsonl must lie outside the collection")
    scan(root, out, args.depth, args.processes, args.seconds)
    return 0


if __name__ == "__main__":
    sys.exit(main())
