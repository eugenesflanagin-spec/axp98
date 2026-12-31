#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""clean.py finds one planted fault for each rule, in every form that has
occurred, and says nothing about files that are in order.

The faults are made of random bytes with a list of their own. With
NEETAN_SOURCE=/path/of/neetan (commit fe9cca4) one more test looks for the
real ones in Neetan's own tree.
"""

import base64
import contextlib
import hashlib
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "ci"))

import blake3_plain                                         # noqa: E402
import clean                                                # noqa: E402

CHANCE = random.Random(98)
ROM = CHANCE.randbytes(0x4000)
TABLE = bytes([0xB1]) + CHANCE.randbytes(15)
SHORT = bytes([0xE4]) + CHANCE.randbytes(6)
FONT = CHANCE.randbytes(64)
DRUM_FILE = CHANCE.randbytes(300)
NEC = "Copyright (C) 1983 by NE" + "C Corporation"
GPL = "GPL-2.0" + "-or-later"
SOURCE = os.environ.get("NEETAN_SOURCE", "")


def piece(data, first):
    return {"first": data[:first].hex(), "length": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


KNOWN = {
    "format": 1,
    "original_roms": [{"name": "TEST", "size": len(ROM),
                       "blake3": blake3_plain.hexdigest(ROM)}],
    "files": {hashlib.sha256(DRUM_FILE).hexdigest(): "neetan-drums"},
    "windows": {"f-bios-bytes": [piece(TABLE, 1), piece(SHORT, 1)],
                "neetan-font": [piece(FONT, 2)]}}


def numbers(data, form="0x%02X, ", row=8, front=""):
    return "\n".join(front + "".join(form % n for n in data[at:at + row])
                     for at in range(0, len(data), row))


class Blake3(unittest.TestCase):
    def test_vectors_of_the_authors(self):
        """Input and results of test_vectors.json in the BLAKE3 repository."""
        data = bytes(n % 251 for n in range(102400))
        for length, digest in (
                (0, "af1349b9f5f9a1a6a0404dea36dcc949"
                    "9bcb25c9adc112b7cc9a93cae41f3262"),
                (1, "2d3adedff11b61f14c886e35afa03673"
                    "6dcd87a74d27b5c1510225d0f592e213"),
                (1024, "42214739f095a406f3fc83deb889744a"
                       "c00df831c10daa55189b5d121c855af7"),
                (1025, "d00278ae47eb27b34faecf67b4fe263f"
                       "82d5412916c1ffd97c8cb7fb814b8444"),
                (102400, "bc3e3d41a1146b069abffad3c0d44860"
                         "cf664390afce4d9661f7902e7943e085")):
            self.assertEqual(blake3_plain.hexdigest(data[:length]), digest)


class Rules(unittest.TestCase):
    def setUp(self):
        self.known = clean.Known(KNOWN)

    def rules(self, data, name="pc98/x/file.txt"):
        if isinstance(data, str):
            data = data.encode()
        return [found.rule for found in clean.check(name, data, self.known)]

    def test_original_rom_whole_and_as_a_part_of_an_image(self):
        self.assertIn("original-rom", self.rules(ROM, "pc98/a"))
        self.assertIn("original-rom",
                      self.rules(bytes(0x4000) + ROM + bytes(0x4000), "b"))
        self.assertNotIn("original-rom", self.rules(ROM[::-1], "c"))

    def test_checksum_of_an_original_rom(self):
        digest = KNOWN["original_roms"][0]["blake3"]
        self.assertEqual(self.rules('const A: &str = "%s";' % digest),
                         ["rom-list"])
        self.assertEqual(self.rules(digest.upper()), ["rom-list"])
        self.assertIn("rom-list", self.rules(b"\0ab" + bytes.fromhex(digest)))

    def test_byte_table_in_every_form(self):
        for name, text in {
                "Rust": numbers(TABLE), "one line": numbers(TABLE, row=99),
                "Rust with types": numbers(TABLE, "0x%02xu8, "),
                "assembler": numbers(TABLE, "0%02Xh, ", front="    db "),
                "dollar": numbers(TABLE, "$%02X,"),
                "decimal": numbers(TABLE, "%d, "),
                "decimal with types": numbers(TABLE, "%d_u8, "),
                "octal": '"' + numbers(TABLE, "\\%03o", 99) + '"',
                "short octal": '"' + numbers(TABLE, "\\%o", 99) + '"',
                "base64": '"%s"' % base64.b64encode(TABLE).decode(),
                "base64 in lines": base64.encodebytes(
                    bytes(range(65, 91)) * 4 + TABLE).decode(),
                "string": 'b"' + numbers(TABLE, "\\x%02x", 99) + '"',
                "digits": TABLE.hex(), "pairs": TABLE.hex(" "),
                "comments": numbers(TABLE, front="").replace(
                    "\n", " // eight\n"),
                "a patch that deletes it": numbers(TABLE, front="-        "),
                "a patch that adds it": numbers(TABLE, front="+\t"),
                "with other bytes around": numbers(b"12345" + TABLE + b"6789"),
        }.items():
            with self.subTest(name):
                self.assertEqual(self.rules(text), ["f-bios-bytes"])
        self.assertEqual(self.rules(numbers(SHORT)), ["f-bios-bytes"])
        self.assertIn("f-bios-bytes",
                      self.rules(b"\0" * 1000 + TABLE + b"\0" * 9))
        self.assertEqual(self.rules(numbers(TABLE[::-1])), [])

    def test_name_of_the_table(self):
        self.assertEqual(self.rules("const F_BIOS_" + "BYTES_1AB4: u8;"),
                         ["f-bios-bytes"])

    def test_font_and_drums(self):
        self.assertIn("neetan-font",
                      self.rules(b"\0\1" * 500 + FONT + b"\0" * 40, "program"))
        self.assertIn("neetan-drums", self.rules(DRUM_FILE, "d.bin"))

    def test_a_piece_at_the_very_end(self):
        self.assertIn("neetan-font", self.rules(b"\0" + FONT, "program"))

    def test_font_as_dots(self):
        self.assertEqual(self.rules("FONT -Neetan" + "-PC98Font-Medium-R\n"),
                         ["neetan-font"])

    def test_nec_text(self):
        self.assertEqual(self.rules('"%s"' % NEC), ["nec-text"])
        self.assertEqual(self.rules("NE" + "C  CORPORATION"), ["nec-text"])
        self.assertIn("nec-text", self.rules(b"\0\1" + NEC.encode() + b"\0"))
        self.assertIn("nec-text",
                      self.rules(b"\0\1" + NEC.encode("utf-16-le") + b"\0\0"))
        self.assertIn("nec-text", self.rules(numbers(NEC.encode())))
        self.assertEqual(self.rules("made by NEC, corporate design"), [])

    def test_licences(self):
        self.assertEqual(self.rules("// SPDX-License-" + "Identifier: " + GPL),
                         ["licence"])
        self.assertEqual(self.rules("# SPDX-License-Identifier: 0BSD"), [])
        self.assertEqual(self.rules(
            "/* This is free software; you can redistribute it under the "
            "terms of\n * the GNU General Pub" + "lic License */"),
            ["licence"])
        self.assertEqual(self.rules(
            "// under the terms of the GNU Lesser\n// General Public License"),
            [])
        self.assertEqual(self.rules(
            "# Licensed under the Apache Lic" + "ense, Version 2.0"),
            ["licence"])
        self.assertEqual(self.rules(
            "   GNU GENERAL PUB" + "LIC LICENSE\n  Version 2", "x/COPYING"),
            ["licence"])
        self.assertEqual(self.rules("The emulator is under GPL-2.0."), [])

    def test_a_licence_in_free_words(self):
        for words in ("licensed under the GP" + "L, version 2 or later",
                      "Licensed under GP" + "Lv3", "License: GP" + "L-3.0",
                      "released under the terms\n// of the GNU AGP" + "L"):
            self.assertEqual(self.rules("// This is " + words, "x/a.rs"),
                             ["licence"], words)
            # A document may speak about other programs.
            self.assertEqual(self.rules("That one is " + words, "x/a.md"), [])
        for words in ("licensed under the LGPL, version 2.1 or later",
                      "// test program under GPL-3.0, left out",
                      "// Params: HD/US, C, H, R, N, EOT, GPL, DTL"):
            self.assertEqual(self.rules(words, "x/a.rs"), [], words)
        self.assertEqual(self.rules("# spdx-license-" + "identifier: " + GPL,
                                    "x/a.py"), ["licence"])

    def test_licence_of_a_crate(self):
        def crate(line):
            return self.rules('[package]\nname = "a"\n%s\n\n[lib]\n' % line,
                              "pc98/a/Cargo.toml")
        self.assertEqual(crate('license = "Apache' + '-2.0"'), ["licence"])
        self.assertEqual(crate('license = "%s"' % GPL), ["licence"])
        self.assertEqual(crate(""), ["licence"])
        for good in ('license = "MIT OR Apache-2.0"', 'license = "0BSD"',
                     "license.workspace = true", 'license-file = "LICENSE"',
                     'license = "MIT/Apache-2.0"',
                     'license = "(MIT OR Apache-2.0) AND Unicode-3.0"'):
            self.assertEqual(crate(good), [], good)
        for bad in ("LICENSE-GPL", "../COPYING.AGPL3", "LICENSE-APACHE"):
            self.assertEqual(crate('license-file = "%s"' % bad), ["licence"])
        self.assertEqual(crate('license-file = "LICENSE.LGPL"'), [])
        self.assertEqual(self.rules('[workspace]\nmembers = ["a"]\n',
                                    "pc98/Cargo.toml"), [])

    def test_fmgen(self):
        self.assertEqual(self.rules('#include "fm' + 'gen.h"', "x/opna.cpp"),
                         ["fmgen"])
        self.assertEqual(self.rules("// Copyright (C) cis" + "c 1998, 2003.",
                                    "x/opna.cpp"), ["fmgen"])
        self.assertEqual(self.rules("We do not use fm" + "gen.", "a.md"), [])

    def test_binary_file(self):
        self.assertEqual(self.rules(b"\xeb\xfe\0\0", "pc98/a/stub.bin"),
                         ["binary"])
        self.assertEqual(self.rules(b"\xeb\xfe\0\0", "docs/a.pdf"), [])
        self.assertEqual(self.rules(b"\xeb\xfe\0\0", "stub.rom"), ["binary"])

    def test_binary_file_without_a_zero_byte(self):
        code = b"\xb8\x01\x02\xcd\x18\xeb\xfe"
        self.assertEqual(self.rules(code, "stub.ROM"), ["binary"])
        self.assertEqual(self.rules(b"abc", "a/stub.rom"), ["binary"])
        self.assertEqual(self.rules(code, "pc98/a/stub"), ["binary"])
        self.assertEqual(self.rules(code, "docs/a"), [])
        self.assertEqual(clean.check("pc98/a", b"\n\n" + code, self.known),
                         [("binary", 0)])
        # The known pieces are looked for in it, too.
        font = FONT.replace(b"\0", b"\1")
        known = clean.Known(dict(KNOWN, windows={
            "neetan-font": [piece(font, 2)]}))
        self.assertIn("neetan-font", [found.rule for found in clean.check(
            "a", b"\x01" + font, known)])
        # Japanese in older codes, form feeds and coloured text are texts.
        for text in ("日本語".encode("shift_jis"), "日本語".encode("euc_jp"),
                     "日本語".encode("iso2022_jp"), b"a\x0c\nb\x1a"):
            self.assertEqual(self.rules(text, "pc98/a/note"), [], text)

    def test_place(self):
        found = clean.check("a", b"one\ntwo\n" + numbers(TABLE).encode(),
                            self.known)
        self.assertEqual([f.line for f in found], [3])


class Whole(unittest.TestCase):
    """The program on a small repository."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = os.path.join(folder.name, "tree")
        self.git("init", "-q", self.root, folder=folder.name)
        self.write("../known.json", json.dumps(KNOWN))
        self.write("good.txt", "nothing")

    def git(self, *words, folder=None):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t",
                        *words], cwd=folder or self.root, check=True,
                       stdout=subprocess.DEVNULL)

    def write(self, name, data):
        path = os.path.join(self.root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as out:
            out.write(data if isinstance(data, bytes) else data.encode())
        return path

    def run_it(self, *words):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = clean.main(["--root", self.root, "--known",
                               self.root + "/../known.json", *words])
        return code, out.getvalue()

    def allow(self, entries):
        return "--allowed", self.write("../allowed.json", json.dumps(
            {"format": 1, "allowed": entries}))

    def test_clean_tree(self):
        self.assertEqual(self.run_it()[0], 0)

    def test_new_file_that_git_does_not_know_yet(self):
        self.write("a/b.txt", NEC)
        code, text = self.run_it()
        self.assertEqual(code, 1)
        self.assertIn("nec-text", text)
        self.assertIn("a/b.txt:1", text)

    def test_the_report_does_not_repeat_what_it_found(self):
        self.write("a/b.txt", NEC)
        self.assertNotIn("1983", self.run_it()[1])

    def test_allowed_with_a_reason(self):
        self.write("a/register.md", NEC)
        good = {"rule": "nec-text", "path": "a/register.md", "why": "test"}
        self.assertEqual(self.run_it(*self.allow([good]))[0], 0)
        for change in ({"why": ""}, {"rule": "other"}, {"extra": 1}):
            self.assertEqual(self.run_it(*self.allow([{**good, **change}]))[0],
                             2, change)
        self.assertEqual(self.run_it(*self.allow(
            [{**good, "path": "b/register.md"}]))[0], 1)

    def test_what_can_never_be_allowed(self):
        self.write("rom", ROM)
        self.assertEqual(self.run_it(*self.allow([{
            "rule": "original-rom", "path": "*", "why": "test"}]))[0], 2)

    def test_file_that_was_removed_in_a_later_commit(self):
        self.git("add", "good.txt")
        self.git("commit", "-qm", "1")
        path = self.write("bad.txt", NEC)
        self.git("add", "bad.txt")
        self.git("commit", "-qm", "2")
        os.unlink(path)
        self.git("commit", "-qam", "3")
        self.assertEqual(self.run_it()[0], 0)
        code, text = self.run_it("--commits", "HEAD~2..HEAD")
        self.assertEqual(code, 1)
        self.assertIn("bad.txt", text)
        self.assertEqual(self.run_it("--commits", "HEAD~1..HEAD")[0], 0)
        self.assertEqual(self.run_it("--commits", "nothing")[0], 2)

    def test_program(self):
        path = self.write("p/pc98play", b"\x7fELF\0" * 100 + FONT + bytes(9))
        code, text = self.run_it("--program", path)
        self.assertEqual(code, 1)
        self.assertIn("neetan-font", text)
        good = self.write("p/good", b"\x7fELF\0" * 100)
        self.assertEqual(self.run_it("--program", good)[0], 0)
        self.assertEqual(self.run_it("--program", good + "x")[0], 2)

    def test_json_report(self):
        self.write("a.txt", NEC)
        path = self.root + "/../report.json"
        self.run_it("--json", path)
        with open(path, encoding="utf-8") as source:
            self.assertEqual(json.load(source)["findings"], [
                {"rule": "nec-text", "path": "a.txt", "line": 1}])


@unittest.skipUnless(SOURCE, "NEETAN_SOURCE does not name Neetan's source")
class RealOnes(unittest.TestCase):
    def test_every_item_of_the_design_is_found_in_neetan(self):
        known = clean.Known.load()
        found = {}
        for name in ("crates/machine_98/src/rom.rs",
                     "crates/machine_98/src/memory.rs",
                     "crates/blake3/Cargo.toml", "utils/bios/fonts/font.rom",
                     "utils/bios/fonts/pc98_16_kanji1.bit",
                     "utils/rhythm/rhythm.bin", "utils/bios/bios.rom"):
            with open(os.path.join(SOURCE, name), "rb") as source:
                data = source.read()
            found[name] = {f.rule for f in clean.check(
                "pc98/engine/" + name, data, known)}
            if name.endswith("memory.rs"):          # without the names
                data = data.replace(b"F_BIOS_" + b"BYTES", b"X")
                self.assertIn("f-bios-bytes", {
                    f.rule for f in clean.check(name, data, known)})
            elif name.endswith(("font.rom", "rhythm.bin")):
                inside = b"\x7fELF" + bytes(4321) + data + bytes(99)
                self.assertLessEqual(found[name] - {"binary"}, {
                    f.rule for f in clean.check("program", inside, known)})
        self.assertEqual(found, {
            "crates/machine_98/src/rom.rs": {"rom-list"},
            "crates/machine_98/src/memory.rs": {"f-bios-bytes", "nec-text"},
            "crates/blake3/Cargo.toml": {"licence"},
            "utils/bios/fonts/font.rom": {"neetan-font", "binary"},
            "utils/bios/fonts/pc98_16_kanji1.bit": {"neetan-font"},
            "utils/rhythm/rhythm.bin": {"neetan-drums", "binary"},
            "utils/bios/bios.rom": {"binary"}})


if __name__ == "__main__":
    unittest.main()
