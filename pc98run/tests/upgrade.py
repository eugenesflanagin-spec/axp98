#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Does somebody with an older pc98run keep settings, profiles and saves?

    upgrade.py OLD [--back]

OLD is bin/pc98run of an older version, for example from

    git archive COMMIT pc98run | tar x -C /some/folder

It writes the folders of some titles, this version opens them, and with
--back the older one opens them once more. Everything happens in temporary
folders with stand-ins for the emulators, which note what they were started
with. No window opens. Exit code 0: nothing was lost."""

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import builders as b  # noqa: E402

NEW = os.path.join(HERE, os.pardir, "bin", "pc98run")
DOS = {"IO.SYS": b"io", "MSDOS.SYS": b"dos", "COMMAND.COM": b"c",
       "AUTOEXEC.BAT": b"GAME\r\n", "GAME.EXE": b"x"}
PROGRAM = b.exe(b"\xCD\x18\xCD\x18\xB4\x00\xCD\x18" * 8)
SAVE = b"a save of the older version"
STAND_IN = """#!%s
import json, os, sys
words = sys.argv[1:]
config = next(one for one in words if one.endswith(("np2rc", ".conf")))
folder = os.path.dirname(config)
place = os.path.realpath(folder + "/changes") \\
    if os.path.lexists(folder + "/changes") else \\
    os.path.realpath(folder + "/drive_c")
with open(%r, "w") as out:
    json.dump({"program": os.path.basename(sys.argv[0]), "place": place,
               "disks": [one for one in words if os.path.isfile(one) and
                         one != config],
               "config": open(config).read()}, out)
"""


class World:
    def __init__(self, base):
        self.base, self.wrong, self.right = base, [], 0
        self.note, self.home = base + "/started.json", base + "/home"
        for folder in ("bin", "games", "home"):
            os.makedirs(base + "/" + folder)
        for name in ("xnp21kai", "xnp2", "dosbox-x"):
            path = base + "/bin/" + name
            with open(path, "w", encoding="utf-8") as out:
                out.write(STAND_IN % (sys.executable, self.note))
            os.chmod(path, 0o755)

    def file(self, name, data):
        path = self.base + "/games/" + name
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as out:
            out.write(data)
        return path

    def start(self, launcher, *words):
        """What the emulator was started with."""
        if os.path.exists(self.note):
            os.remove(self.note)
        done = subprocess.run(
            [sys.executable, "-B", launcher, "--no-ask", *words], check=False,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, env={
                "HOME": self.home, "PATH": self.base + "/bin",
                "XDG_RUNTIME_DIR": self.home, "LC_ALL": "C.UTF-8",
                "DISPLAY": ":pc98run-test"})
        self.check(not done.returncode, "%s %s: %s" % (
            launcher, words, done.stderr))
        with open(self.note, encoding="utf-8") as handle:
            return {**json.load(handle), "said": done.stderr}

    def check(self, good, text):
        if good:
            self.right += 1
        else:
            self.wrong.append(text)
            print("WRONG: " + text)

    def profiles(self):
        """The user's settings in every profile. Version 0.1.0 wrote no
        format, and its number for the speed is moved to another section."""
        out = {}
        for path in glob.glob(self.home + "/.config/pc98run/**/*.ini",
                              recursive=True):
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            parts = [part for part in text.split("\n\n") if part.startswith(
                ("[run]", "[programs]", "[xnp", "[dosb"))]
            if "\nformat = " not in text:
                parts = [part for part in parts if not re.search(
                    r"^speed = \d", part, re.M)]
            out[os.path.basename(path)] = parts
        return out

    def saves(self):
        """Check sums of all files that hold a save, by their path."""
        out = {}
        for path in glob.glob(self.home + "/.local/share/pc98run/**/*",
                              recursive=True) + glob.glob(
                                  self.base + "/games/**/*", recursive=True):
            if os.path.isfile(path) and "/engine-" not in path:
                with open(path, "rb") as handle:
                    data = handle.read()
                if SAVE in data:
                    out[path] = hashlib.sha256(data).hexdigest()
        return out


def titles(world):
    """{name: (words for the command line, where the save goes)}"""
    for number in (2, 3):
        world.file("Saga/saga_%d.hdm" % number, b.fat_floppy(
            {"DATA%d" % number: b"d"}))
    world.file("Quest/A.DAT", b"a")
    world.file("Large/B.DAT", b"b")
    floppy = b.fat_floppy({**DOS, "TWO": b"2"}, b.LOADER)
    return {
        "three disks": (world.file("Saga/saga_1.hdm", b.fat_floppy(
            DOS, b.LOADER)), "--speed", "fast", "--sound", "26k", "--engine",
            "xnp21kai", "--drives", "1,3", "--remember"),
        "a hard disk": (world.file("Hard/moon.hdi", b.hdi(b.hard_disk_body(
            DOS))), "--speed", "12", "--remember"),
        "two disks in a file": (world.file("Two/two.d88", b.d88(
            floppy) + b.d88(floppy[::-1])), "--engine", "xnp2", "--remember"),
        "in the original": (world.file("Own/own.hdm", b.fat_floppy(
            {**DOS, "OWN": b"1"}, b.LOADER)), "--saves", "original",
            "--remember"),
        "a folder of its own": (world.file("Mine/MINE.EXE", PROGRAM + b"\x91"),
                                "--saves", "original", "--platform", "pc98",
                                "--remember"),
        "a folder": (world.file("Quest/QUEST.EXE", PROGRAM), "--start",
                     "QUEST.EXE", "--platform", "pc98", "--remember"),
        "an overlay": (world.file("Large/LARGE.EXE", PROGRAM + b"\x90"),
                       "--saves", "overlay", "--platform", "pc98",
                       "--remember")}


def save(started):
    """The title writes its save: into the last disk, or as a file."""
    if started["program"] == "dosbox-x":
        path = started["place"] + "/SAVE.DAT"
        with open(path, "wb") as out:
            out.write(SAVE)
        return
    path = started["disks"][-1] if started["disks"] else next(
        line.split("=", 1)[1] for line in started["config"].splitlines()
        if line.startswith("HDD1FILE"))
    with open(path, "r+b") as out:
        out.seek(-5000, os.SEEK_END)
        out.write(SAVE)


def facts(world, started):
    """What has to be the same after the change of the version."""
    settings = sorted(
        line for line in started["config"].splitlines()
        if line.split("=")[0].strip() in (
            "clk_mult", "SNDboard", "HDD1FILE", "cycles", "pc_model"))
    return started["program"], started["place"] if \
        started["program"] == "dosbox-x" else "", started["disks"], settings


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("old")
    parser.add_argument("--back", action="store_true")
    options = parser.parse_args()
    old = os.path.abspath(options.old)
    with tempfile.TemporaryDirectory() as base:
        world = World(base)
        world_titles = titles(world)
        os.makedirs(world.home + "/.config/pc98run")
        with open(world.home + "/.config/pc98run/settings.ini", "w",
                  encoding="utf-8") as out:
            out.write("# my own\n[run]\nsound = 86+26k\nmachine = VX\n"
                      "keys = mine\n")
        before = {}
        for name, words in world_titles.items():
            save(world.start(old, *words))
            before[name] = facts(world, world.start(old, words[0]))
        profiles, saves = world.profiles(), world.saves()
        world.check(len(saves) == len(world_titles), "%d saves" % len(saves))
        rounds = [(NEW, "this version"), (NEW, "a second time")]
        if options.back:
            rounds += [(old, "the older one again"), (NEW, "and this one")]
        for launcher, when in rounds:
            for name, words in world_titles.items():
                now = world.start(launcher, words[0])
                world.check(facts(world, now) == before[name], "%s, %s: %s, "
                            "before %s" % (name, when, facts(world, now),
                                           before[name]))
                print("%-20s %-20s %s" % (name, when, " ".join(
                    now["said"].split())[:150]))
            world.check(world.saves() == saves, "the saves, " + when)
            for file, parts in profiles.items():
                now = world.profiles().get(file, [])
                world.check(all(part in now for part in parts),
                            "%s, %s: %s, before %s" % (file, when, now, parts))
        # Each title has an entry, and it starts the same.
        entries = glob.glob(world.home +
                            "/.local/share/applications/*.desktop")
        world.check(len(entries) == len(world_titles),
                    "%d entries" % len(entries))
        for path in entries:
            now = facts(world, world.start(NEW, "--entry", os.path.basename(
                path)[:-8]))
            world.check(now in before.values(), "%s: %s" % (path, now))
        world.check(world.saves() == saves, "the saves after the entries")
        # A backup of files that a title saves into is not written.
        for name in "in the original", "a folder of its own":
            path = world_titles[name][0]
            backup = shutil.copytree(os.path.dirname(path), "%s/games/Backup/%s"
                                     % (world.base, name))
            now = world.start(NEW, os.path.join(
                backup, os.path.basename(path)))
            world.check(world.home in (now["disks"] + [now["place"]])[0],
                        "%s, a backup: %s" % (name, now))
        print("%d checks are right, %d are wrong" % (world.right,
                                                     len(world.wrong)))
    return bool(world.wrong)


if __name__ == "__main__":
    sys.exit(main())
