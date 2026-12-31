#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""pc98/Cargo.toml finds every crate of ours and stumbles over nothing else.

usage: check_workspace.py [--manifest FILE]

Copies the workspace file into an empty folder, puts small crates and other folders beside it, and asks cargo which
crates it sees. Nothing is compiled. The cargo is the first one in PATH.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

PC98 = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir)
FAULTS = []


def write(*parts, text=""):
    path = os.path.join(*parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as out:
        out.write(text)


def crate(folder, name, needs=(), extra=""):
    """A crate with nothing in it. `needs` are crates of the workspace file."""
    write(folder, "Cargo.toml", text='%s[package]\nname = "%s"\nversion = "0.1.0"\nedition = "2024"\n[dependencies]\n%s'
          % (extra, name, "".join("%s.workspace = true\n" % need for need in needs)))
    write(folder, "src", "lib.rs")


def expect(what, folder, wanted):
    """`wanted` are the names of the crates of the workspace that `folder` belongs to."""
    done = subprocess.run(["cargo", "metadata", "--offline", "--no-deps", "--format-version", "1"], cwd=folder,
                          capture_output=True, text=True, timeout=120, check=False)
    if done.returncode:
        found = done.stderr.strip()
    else:
        found = sorted(package["name"] for package in json.loads(done.stdout)["packages"])
    if found != sorted(wanted):
        FAULTS.append(what)
        print("%s: wanted %s, but cargo says:\n%s" % (what, sorted(wanted), found))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--manifest", default=os.path.join(PC98, "Cargo.toml"), help="another workspace file")
    options = parser.parse_args()
    with open(options.manifest, encoding="utf-8") as handle:
        manifest = handle.read()
    with tempfile.TemporaryDirectory() as top:
        write(top, "Cargo.toml", text=manifest)

        def here(*parts):
            return os.path.join(top, *parts)

        crate(here("contract"), "pc98-contract")
        expect("the contract alone", top, ["pc98-contract"])

        for folder in ("tools", "scripts", "manual", "media", "store", "patches", "assets", "firmware"):
            os.mkdir(here(folder))
        write(top, "messages.md")
        write(top, "tools", "check.sh")
        expect("folders without a crate, some of them empty", top, ["pc98-contract"])

        crate(here("media"), "pc98-media")
        crate(here("store"), "pc98-store")
        crate(here("panel"), "pc98-panel", ["pc98-contract"])
        crate(here("player"), "pc98-player", ["pc98-contract", "pc98-media", "pc98-store", "pc98-panel"])
        ours = ["pc98-contract", "pc98-media", "pc98-store", "pc98-panel", "pc98-player"]
        expect("all crates of ours", top, ours)
        expect("the same from inside a crate", here("player"), ours)

        for folder in ("engine", "present"):
            crate(here(folder), "imported", extra="[workspace]\n")
            expect("the workspace in " + folder, here(folder), ["imported"])
        for folder in ("assets", "firmware", "vendor"):
            crate(here(folder, "tool"), "tool")
            write(top, folder, "src", "font.txt")
            expect("a build tool in " + folder, here(folder, "tool"), ["tool"])
        expect("our crates beside all that", top, ours)
    print("workspace file: %d faults" % len(FAULTS))
    return 1 if FAULTS else 0


if __name__ == "__main__":
    sys.exit(main())
