#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Look for things that must never be in the PC-98 half of axp98.

    clean.py                         every file of this repository
    clean.py --commits main..BRANCH  every version of every file in these
                                     commits, also of files deleted later
    clean.py --program FILE ...      finished programs, fonts and other files

Rules:
    original-rom  a known ROM of NEC, whole or as a part of an image
    rom-list      the checksum of such a ROM; only known.json may have them
    f-bios-bytes  the four byte tables from the PC-9801F, as bytes or numbers
    neetan-font   Neetan's font, a re-creation of the font of the PC-98
    neetan-drums  Neetan's drum sounds, made after the original ones
    nec-text      a text that names NEC as the maker
    licence       GPL, Apache-2.0 or an unknown licence, or none in a crate
    fmgen         fmgen, whose terms do not fit
    binary        a ready-made binary file; its source belongs here instead

allowed.json beside this file names exceptions, each with a reason. A ROM, the
byte tables, the font and the drums can never be allowed. The report says where
something is and by which rule, not what it is.

What it cannot find: a ROM in a file of more than 1 MiB, or at a place there that
is no multiple of 16 KiB (only checksums of the ROMs are known, and each place
would need its own); byte tables that were packed or changed; a licence that is
told in other words than the usual ones.

This is not the privacy check. That one belongs to both halves of axp98:
alpha/tests/accept/privacy_scan.py.

Exit codes: 0 nothing found, 1 something found, 2 a mistake in the call or in
a file.
"""

import argparse
import base64
import binascii
import collections
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import blake3_plain                                         # noqa: E402

RULES = ("original-rom", "rom-list", "f-bios-bytes", "neetan-font",
         "neetan-drums", "nec-text", "licence", "fmgen", "binary")
NEVER_ALLOWED = ("original-rom", "f-bios-bytes", "neetan-font", "neetan-drums")
STEP = 0x4000                       # ROM images are made of parts of 16 KiB
LARGEST_ROM = 0x100000
# In these folders a file with bytes that are no text needs an exception.
OURS = ("pc98/", "pc98run/", "tests/pc98/", "packaging/pc98/")
# Licences that may be combined with LGPL-2.1-or-later in one program.
GOOD = {"0BSD", "BSD-2-CLAUSE", "BSD-3-CLAUSE", "MIT", "MIT-0", "ISC", "ZLIB",
        "CC0-1.0", "UNLICENSE", "BSL-1.0", "UNICODE-3.0", "UNICODE-DFS-2016",
        "LGPL-2.1-OR-LATER", "LGPL-2.0-OR-LATER"}

Finding = collections.namedtuple("Finding", "rule line")


class Mistake(Exception):
    """A file of this check or an argument cannot be used."""


# ------------------------------------------------------- numbers in a text

NUMBER = re.compile(
    r"0x([0-9a-f]{1,2})(?:_?u8)?(?![\w.])|\$([0-9a-f]{2})(?!\w)|"
    r"&h([0-9a-f]{1,2})(?!\w)|(?<![\w.$])0?([0-9a-f]{2})h(?!\w)", re.I)
# What may stand between two numbers of one table: signs, comments, the sign
# of a patch at the start of a line, and the word for data of an assembler.
BETWEEN = re.compile(
    r"(?:[\s,;|{}()\[\]&]|(?://|;|#)[^\n]*(?=\n)|/\*.*?\*/|"
    r"\n[ \t]*[-+]|\b(?:db|dc\.b|\.?byte|defb)\b)*", re.I | re.S)
RUNS = (
    (re.compile(r"(?:\\x[0-9a-fA-F]{2}){7,}"),
     lambda text: bytes.fromhex(text.replace("\\x", ""))),
    (re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{2}(?:[ :]?[0-9a-fA-F]{2}){6,}"
                r"(?![0-9a-fA-F])"),
     lambda text: bytes.fromhex(text.replace(":", " "))),
    (re.compile(r"(?:\\[0-7]{1,3}){7,}"),
     lambda text: bytes(int(n, 8) & 255 for n in text.split("\\")[1:])),
    (re.compile(r"(?<![\w.])\d{1,3}(?:_?u8)?(?:\s*,(?:\s*[-+])?\s*\d{1,3}"
                r"(?:_?u8)?){6,}(?![\w.])"),
     lambda text: bytes(n for n in map(int, re.findall(r"\b\d{1,3}", text))
                        if n < 256)),
    (re.compile(r"[A-Za-z0-9+/]{10,}(?:\n[A-Za-z0-9+/]{4,})*"),
     lambda text: from_base64(text.replace("\n", ""))))


def from_base64(text):
    try:
        return base64.b64decode(text + "=" * (-len(text) % 4))
    except binascii.Error:          # one letter too many
        return base64.b64decode(text[:-1])


def byte_runs(text):
    """[(place, bytes)]: tables of bytes that are written as numbers."""
    runs, place, run, end = [], 0, bytearray(), None
    for found in NUMBER.finditer(text):
        value = int(next(filter(None, found.groups())), 16)
        if end is None or not BETWEEN.fullmatch(text, end, found.start()):
            runs.append((place, bytes(run)))
            place, run = found.start(), bytearray()
        run.append(value)
        end = found.end()
    runs.append((place, bytes(run)))
    for pattern, make in RUNS:
        runs += [(m.start(), make(m.group())) for m in pattern.finditer(text)]
    return [(place, run) for place, run in runs if len(run) >= 7]


# ----------------------------------------------------------------- licences

def good_licence(expression):
    """Can the SPDX expression be met with licences from GOOD alone?"""
    words = re.findall(r"[()]|[^\s()/]+|/", expression)
    place = 0

    def term():
        nonlocal place
        word = words[place] if place < len(words) else ""
        place += 1
        if word == "(":
            value = either()
            place += 1
        else:
            value = word.upper() in GOOD
            if words[place:place + 1] == ["WITH"]:
                place += 2
        return value

    def both():
        nonlocal place
        value = term()
        while words[place:place + 1] == ["AND"]:
            place += 1
            value = term() and value
        return value

    def either():
        nonlocal place
        value = both()
        while words[place:place + 1] in (["OR"], ["/"]):
            place += 1
            value = both() or value
        return value

    return bool(words) and either()


SPDX = re.compile(r"^\W*SPDX-License-" r"Identifier:[ \t]*(.*?)[ \t]*"
                  r"(?:\*/|-->|\*\))?[ \t]*$", re.M | re.I)
SIGNS = r"[\s/*#;%!|-]+"            # line ends and the signs of comments
HEADERS = [re.compile(SIGNS.join(words.split()), re.I) for words in (
    "under the terms of the GNU General Pub" "lic License",
    "under the terms of the GNU Affero General Pub" "lic License",
    "Licensed under the Apache Lic" "ense")]
# The same in free words, such as "licensed under the" and the short name. Only
# in programs: a document may speak about the licence of another program.
SHORT_NAME = re.compile(
    r"\b(?:licen[cs]e\s*:|(?:licen[cs]ed|released|distributed|covered)" +
    SIGNS + r"(?:under|by)" + SIGNS + r")\s*(?:(?:the|terms|of|gnu)" +
    SIGNS + r")*A?GP" r"L", re.I)
FILE_NAME = re.compile(r"(?<![a-z])A?GP" r"L|APACHE", re.I)
TITLES = re.compile(r"\s*(?:GNU (?:AFFERO )?GENERAL PUB" r"LIC LICENSE|"
                    r"Apache Lic" r"ense\s+Version 2)", re.I)


def licences(name, text):
    for found in SPDX.finditer(text):
        if not good_licence(found.group(1)):
            yield found.start()
    for pattern in HEADERS:
        for found in pattern.finditer(text):
            yield found.start()
    if TITLES.match(text):
        yield 0
    if not name.lower().endswith((".md", ".txt")):
        for found in SHORT_NAME.finditer(text):
            yield found.start()
    if os.path.basename(name) == "Cargo.toml":
        package = re.search(r"^\[package\]\s*$(.*?)(?=^\[|\Z)", text,
                            re.M | re.S)
        if package:
            named = re.search(r'^license\s*=\s*"([^"]*)"', package.group(1),
                              re.M)
            if named and not good_licence(named.group(1)):
                yield package.start(1) + named.start()
            elif not named and not re.search(
                    r"^license(?:\.workspace|-file)\b|^license\s*=\s*\{",
                    package.group(1), re.M):
                yield package.start()
            # The file itself is read like every other one.
            file = re.search(r'^license-file\s*=\s*"([^"]*)"',
                             package.group(1), re.M)
            if file and FILE_NAME.search(file.group(1)):
                yield package.start(1) + file.start()


# -------------------------------------------------------------------- rules

NEC = re.compile("NEC\\s+Corp" "(?:oration|\\b)", re.I)
NEC_WIDE = re.compile(b"N\0E\0C\0 \0C\0o\0r\0p" b"\0", re.I)
TABLE_NAME = re.compile("F_BIOS_" "BYTES")
FONT_NAME = re.compile("FONT -Neetan" "-|reproduce the original NEC PC-98 "
                       "hardware typeface")
FMGEN = re.compile(r"\bfm" r"gen(?:\.(?:h|cpp|cc|rs)\b|_\w)|"
                   r"copyright[^\n]{0,30}\bcis" r"c\b", re.I)


class Known:
    """What must not be found, from known.json."""

    def __init__(self, data):
        if data.get("format") != 1:
            raise Mistake("known.json has no \"format\": 1")
        self.roms = collections.defaultdict(set)
        for rom in data["original_roms"]:
            self.roms[rom["size"]].add(rom["blake3"])
        digests = sorted(set().union(*self.roms.values()))
        self.digest_text = re.compile("|".join(digests), re.I)
        self.digest_bytes = re.compile(b"|".join(
            re.escape(bytes.fromhex(digest)) for digest in digests), re.S)
        self.files = data["files"]
        groups = collections.defaultdict(dict)
        for rule, pieces in data["windows"].items():
            for piece in pieces:
                groups[bytes.fromhex(piece["first"]), piece["length"]][
                    piece["sha256"]] = rule
        self.windows = [(re.compile(b"(?=" + re.escape(first) + b")", re.S),
                         length, digests) for (first, length), digests
                        in groups.items()]

    @classmethod
    def load(cls, path=os.path.join(HERE, "known.json")):
        try:
            with open(path, encoding="utf-8") as source:
                return cls(json.load(source))
        except (ValueError, KeyError, TypeError) as error:
            raise Mistake("%s: %r" % (path, error)) from None

    def pieces(self, data):
        """(rule, place) for every known piece in these bytes."""
        for start, length, digests in self.windows:
            for found in start.finditer(data):
                part = data[found.start():found.start() + length]
                rule = digests.get(hashlib.sha256(part).hexdigest())
                if rule:
                    yield rule, found.start()

    def rom_places(self, data):
        """Places of original ROMs: the file, or a part at a step of 16 KiB."""
        if len(data) % STEP and len(data) not in self.roms or \
                not data or len(data) > LARGEST_ROM:
            return
        for size, digests in self.roms.items():
            for at in range(0, len(data) - size + 1, STEP):
                if blake3_plain.hexdigest(data[at:at + size]) in digests:
                    yield at


# Texts have none of these, whatever their code for Japanese is.
CONTROL = re.compile(rb"[\x00-\x08\x0e-\x19\x1c-\x1f]")


def _all(name, data, known):
    """(rule, place) for everything found. The place is one in the text, or
    None."""
    is_text = b"\0" not in data
    is_raw = bool(CONTROL.search(data))
    text = data.decode("utf-8", "replace") if is_text else \
        data.decode("latin-1")
    for place in known.rom_places(data):
        yield "original-rom", place
    for found in known.digest_text.finditer(text):
        yield "rom-list", found.start()
    for found in NEC.finditer(text):
        yield "nec-text", found.start()
    for found in TABLE_NAME.finditer(text):
        yield "f-bios-bytes", found.start()
    for found in FONT_NAME.finditer(text):
        yield "neetan-font", found.start()
    rule = known.files.get(hashlib.sha256(data).hexdigest())
    if rule:
        yield rule, 0
    if is_text:
        for place, run in byte_runs(text):
            for rule, _ in known.pieces(run):
                yield rule, place
            if NEC.search(run.decode("latin-1")):
                yield "nec-text", place
        for place in licences(name, text):
            yield "licence", place
        if not name.lower().endswith((".md", ".txt")):
            for found in FMGEN.finditer(text):
                yield "fmgen", found.start()
    if is_raw:
        for rule, _ in known.pieces(data):
            yield rule, None
        if known.digest_bytes.search(data):
            yield "rom-list", None
        if NEC_WIDE.search(data):
            yield "nec-text", None
    if is_raw and name.startswith(OURS) or name.lower().endswith(".rom"):
        yield "binary", None


def check(name, data, known):
    """[Finding] for one file; each rule once for each line. In a file that is
    no text the line is 0."""
    is_text, found = b"\0" not in data, []
    text = data.decode("utf-8", "replace") if is_text else ""
    for rule, place in _all(name, data, known):
        finding = Finding(rule, text.count("\n", 0, place) + 1
                          if is_text and place is not None else 0)
        if finding not in found:
            found.append(finding)
    return found


# -------------------------------------------------------------- the sources

def _git(root, *words, data=None):
    done = subprocess.run(["git", "-C", root, *words], input=data,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          check=False)
    if done.returncode:
        raise Mistake(done.stderr.decode("utf-8", "replace").strip())
    return done.stdout


def tree(root):
    """(name, bytes) of all files that git knows or would take."""
    listed = _git(root, "ls-files", "-z", "-co", "--exclude-standard")
    for name in sorted(set(filter(None, os.fsdecode(listed).split("\0")))):
        path = os.path.join(root, name)
        if os.path.islink(path) or not os.path.isfile(path):
            continue                                # deleted, or a submodule
        with open(path, "rb") as source:
            yield name, source.read()


def commits(root, span):
    """(name, bytes) of every file version that these commits brought."""
    listed = _git(root, "rev-list", "--objects", "--end-of-options", span, "--")
    for line in listed.splitlines():
        number, _, name = os.fsdecode(line).partition(" ")
        if name and _git(root, "cat-file", "-t", number) == b"blob\n":
            yield name, _git(root, "cat-file", "blob", number)


def programs(paths):
    for path in paths:
        with open(path, "rb") as source:
            yield path, source.read()


# ----------------------------------------------------------------- the call

def load_allowed(path):
    try:
        with open(path, encoding="utf-8") as source:
            entries = json.load(source)["allowed"]
        for entry in entries:
            if set(entry) != {"rule", "path", "why"} or \
                    not str(entry["why"]).strip():
                raise Mistake("%s: an entry needs rule, path and why, and "
                              "nothing else: %s" % (path, entry))
            if entry["rule"] not in RULES or entry["rule"] in NEVER_ALLOWED:
                raise Mistake("%s: the rule %s cannot be allowed"
                              % (path, entry["rule"]))
    except (ValueError, KeyError, TypeError) as error:
        raise Mistake("%s: %r" % (path, error)) from None
    return entries


def main(arguments=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--root", default=os.path.normpath(os.path.join(
        HERE, "..", "..", "..")), help="the repository; default: this one")
    parser.add_argument("--commits", metavar="RANGE")
    parser.add_argument("--program", metavar="FILE", nargs="+")
    parser.add_argument("--known", default=os.path.join(HERE, "known.json"),
                        help=argparse.SUPPRESS)
    parser.add_argument("--allowed", default=os.path.join(HERE, "allowed.json"),
                        help=argparse.SUPPRESS)
    parser.add_argument("--json", metavar="FILE", help="write the findings")
    args = parser.parse_args(arguments)
    count, findings = 0, []
    try:
        known, allowed = Known.load(args.known), load_allowed(args.allowed)
        source = programs(args.program) if args.program else \
            commits(args.root, args.commits) if args.commits else \
            tree(args.root)
        for name, data in source:
            count += 1
            for finding in check(name, data, known):
                if any(entry["rule"] == finding.rule and
                       fnmatch.fnmatchcase(name, entry["path"])
                       for entry in allowed):
                    continue
                findings.append((name, finding))
                print("%-13s %s%s" % (finding.rule, name, ":%d" % finding.line
                                      if finding.line else ""))
        if args.json:
            with open(args.json, "w", encoding="utf-8") as out:
                json.dump({"format": 1, "files": count, "findings": [
                    {"rule": finding.rule, "path": name, "line": finding.line}
                    for name, finding in findings]}, out, indent=1)
                out.write("\n")
    except (Mistake, OSError) as error:
        print("clean.py:", error, file=sys.stderr)
        return 2
    print("%d files, %d findings" % (count, len(findings)))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
