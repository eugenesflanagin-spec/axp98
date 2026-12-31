#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""The real program on the real kernel, stopped at every step.

A title with five sessions gets one more save, and in a second run it goes back to its oldest session. strace ends the
program by force before a certain system call: before the first openat, the second, and so on, for every kind of call
that touches files. After each stop every disk must be whole and have its state from before or the new one, and the same
command must work afterwards. If one disk is old and another one new after going back, the program must say so.

Then the same with errors: each of these calls fails once, with "disk full", "input/output error" or "permission denied".

    every_call.py FOLDER-OF-THE-PROGRAMS FOLDER

The kind of file system is that of FOLDER. Everything happens in a new folder inside it.
"""

import os
import shutil
import subprocess
import sys
import tempfile

STOP = ["openat", "write", "fsync", "rename", "renameat", "renameat2", "link", "linkat", "unlink", "unlinkat", "mkdir",
        "mkdirat", "rmdir", "fchmod", "fchown", "flock", "statx", "getdents64", "close", "copy_file_range", "read",
        "readlink", "readlinkat", "utimensat"]
FAIL = [call for call in STOP if call != "close"]
DISKS, SIZE = 2, 200_000
NAME = "Disk %02d - Practice.hdm"


class Broken(Exception):
    pass


class Title:
    def __init__(self, programs, work):
        self.practice = os.path.join(programs, "pc98-practice")
        self.store = os.path.join(programs, "pc98-store")
        self.work = work
        self.prepared, self.folder = os.path.join(work, "prepared"), os.path.join(work, "title")
        os.makedirs(os.path.join(self.prepared, "media"))
        for _ in range(6):
            subprocess.run([self.practice, "run", self.prepared, str(DISKS), str(SIZE), "9"], check=True,
                           stdout=subprocess.DEVNULL)
        self.again()
        self.before, self.history, _ = self.check()
        assert len({session for session, _ in self.history}) == 5
        self.oldest = min(session for session, _ in self.history)
        # Each disk at the start of the oldest session: its copy there, or in the first later session that has one.
        self.wanted = []
        for disk in range(DISKS):
            self.wanted.append(self.history[min(key for key in self.history if key[1] == disk)])
        self.image = os.path.join(work, "image")
        with open(self.image, "wb") as out:
            subprocess.run([self.practice, "image", "0", str(self.before[0] + 1), str(SIZE)], check=True, stdout=out)
        folders = os.listdir(os.path.join(self.prepared, "history"))
        self.session = next(name for name in folders if name.startswith("%04d " % self.oldest))

    def again(self):
        shutil.rmtree(self.folder, ignore_errors=True)
        subprocess.run(["cp", "-a", "--reflink=auto", self.prepared, self.folder], check=True)

    def check(self):
        done = subprocess.run([self.practice, "check", self.folder], stdout=subprocess.PIPE)
        text = done.stdout.decode()
        if done.returncode:
            raise Broken(text)
        lines = [line.split() for line in text.splitlines()]
        versions = [int(line[1]) for line in lines if line[0].isdigit()]
        history = {(int(line[1]), int(line[2])): int(line[3]) for line in lines if line[0] == "history"}
        return versions, history, any(line[0] == "unfinished" for line in lines)

    def save(self, strace=()):
        with open(self.image, "rb") as image:
            return subprocess.run([*strace, self.store, "save", self.folder,
                                   os.path.join(self.folder, "media", NAME % 1)], stdin=image,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60).returncode

    def go_back(self, strace=()):
        return subprocess.run([*strace, self.store, "go-back", self.folder, self.session], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=60).returncode

    def one(self, act, strace, what):
        """Does it once with the accident and once without. Returns the exit code of the first time."""
        self.again()
        new = [self.before[0] + 1, *self.before[1:]] if act == self.save else self.wanted
        code = act(strace)
        after, kept, unfinished = self.check()
        places = [[old, new].index(now) if now in (old, new) else None
                  for old, new, now in zip(self.before, new, after)]
        places = [None if old == new else place for old, new, place in zip(self.before, new, places)]
        if any(now not in pair for now, pair in zip(after, zip(self.before, new))):
            raise Broken("%s: the disks have the versions %s" % (what, after))
        if code == 0 and after != new:
            raise Broken("%s: it was called good, but the disks have the versions %s" % (what, after))
        if {0, 1} <= set(places) and not unfinished:
            raise Broken("%s: disks of two days, and nobody is told: %s" % (what, after))
        lost = {key[0] for key in self.history if key not in kept}
        changed = [key for key, version in self.history.items() if kept.get(key, version) != version]
        # Only the oldest session may be tidied away, and only for a new one.
        if changed or lost - {self.oldest} or act == self.go_back and lost:
            raise Broken("%s: the history is damaged: %s" % (what, kept))
        inside = os.listdir(os.path.join(self.folder, "media"))
        if len(inside) != DISKS:
            raise Broken("%s: left behind: %s" % (what, inside))
        if act():
            raise Broken("%s: it does not work afterwards" % what)
        after, _, unfinished = self.check()
        if after != new or unfinished:
            raise Broken("%s: afterwards the disks have the versions %s" % (what, after))
        return code


def strace(call, action):
    return ["strace", "-qq", "-o", os.devnull, "-e", "trace=" + call, "-e", "inject=%s:%s" % (call, action)]


def main(programs, folder):
    if not shutil.which("strace"):
        print("every_call.py: NOT TESTED, strace is missing")
        return 0
    work = tempfile.mkdtemp(prefix="every-call-", dir=folder)
    title = Title(programs, work)
    for name, act in ("save", title.save), ("going back", title.go_back):
        stops, counts = 0, []
        for call in STOP:
            number = 1
            while title.one(act, strace(call, "signal=KILL:when=%d" % number),
                            "%s, ended by force before %s number %d" % (name, call, number)):
                number += 1
            stops += number - 1
            if number > 1:
                counts.append((call, number - 1))
        print("%s: ended by force before each of %d system calls (%s). Every disk whole."
              % (name, stops, ", ".join("%d %s" % (count, call) for call, count in counts)), flush=True)
        total = failures = 0
        for call, count in counts:
            for error in ("ENOSPC", "EIO", "EACCES") if call in FAIL else ():
                for number in range(1, count + 1):
                    code = title.one(act, strace(call, "error=%s:when=%d" % (error, number)),
                                     "%s, %s number %d fails with %s" % (name, call, number, error))
                    total, failures = total + 1, failures + (code != 0)
        print("%s: %d times one call failed. Every disk whole. %d times the program said that it failed, %d times it "
              "did its work all the same." % (name, total, failures, total - failures), flush=True)
    shutil.rmtree(work)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    try:
        sys.exit(main(os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])))
    except Broken as broken:
        sys.exit("every_call.py: FAILED\n%s" % broken)
