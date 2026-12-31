#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Tests of the collection scan. Every disk image here is built by the test."""

import contextlib
import io
import json
import os
import struct
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scan"))

import images                                               # noqa: E402
import usage                                                # noqa: E402

SECTOR = 1024
FLOPPY = 1261568
# mov ah,42h / mov ch,C0h / int 18h, then mov dx,188h / out dx,al
PROGRAM = b"\xb4\x42\xb5\xc0\xcd\x18\xba\x88\x01\xee" + b"\x90" * 70


def entry(name, cluster, size, folder=False):
    stem, _, tail = name.partition(".")
    return struct.pack("<8s3sB14sHI", stem.encode().ljust(8),
                       tail.encode().ljust(3), 0x10 if folder else 0x20,
                       b"", cluster, size)


def fat_floppy(files, boot_code=b""):
    """A 1232 KB floppy: 1 boot sector, 2 FATs of 2 sectors, 192 names."""
    boot = struct.pack("<3s8sHBHBHHBHHH", b"\xeb\x3c\x90", b"AXP98   ", SECTOR,
                       1, 1, 2, 192, 1232, 0xfe, 2, 8, 2)
    boot = (boot.ljust(62, b"\0") + boot_code).ljust(SECTOR, b"\0")
    fat, names, data, cluster = [0xffe, 0xfff], b"", b"", 2
    for name, content in files:
        names += entry(name, cluster, len(content))
        count = max(1, (len(content) + SECTOR - 1) // SECTOR)
        fat += [cluster + i + 1 for i in range(count - 1)] + [0xfff]
        data += content.ljust(count * SECTOR, b"\0")
        cluster += count
    packed = bytearray(2 * SECTOR)
    for number, value in enumerate(fat):
        at = number * 3 // 2
        old = struct.unpack_from("<H", packed, at)[0]
        value = old | (value << 4 if number & 1 else value)
        struct.pack_into("<H", packed, at, value)
    return (boot + bytes(packed) * 2 + names.ljust(6 * SECTOR, b"\0")
            + data).ljust(FLOPPY, b"\0")


def as_d88(flat):
    tracks, table, at = b"", [], 0x2b0
    for track in range(154):
        table.append(at + len(tracks))
        for sector in range(8):
            begin = (track * 8 + sector) * SECTOR
            tracks += struct.pack("<4BH3B5xH", track >> 1, track & 1,
                                  sector + 1, 3, 8, 0, 0, 0, SECTOR)
            tracks += flat[begin:begin + SECTOR]
    table += [0] * (164 - len(table))
    return struct.pack("<17s9xBBI164I", b"", 0, 0x20, at + len(tracks),
                       *table) + tracks


def as_fdi(flat):
    return struct.pack("<8I", 0, 0x90, 4096, len(flat), SECTOR, 8, 2,
                       77).ljust(4096, b"\0") + flat


def as_vfd(flat):
    """Kind VFD1: one table entry for each sector, 26 places for a track."""
    table, body, at = b"", b"", 0xdc + 160 * 26 * 12
    for index in range(160 * 26):
        track, sector = divmod(index, 26)
        begin = (track * 8 + sector) * SECTOR
        if sector >= 8 or begin >= FLOPPY:
            table += b"\xff" * 12
            continue
        table += struct.pack("<5B3xI", track >> 1, track & 1, sector + 1, 3,
                             0, at + len(body))
        body += flat[begin:begin + SECTOR]
    return b"VFD1.00".ljust(0xdc, b"\0") + table + body


def as_hdi(files):
    """A hard disk with one partition that begins at cylinder 1."""
    heads, sectors, size = 8, 33, 256
    inner = fat_floppy(files)
    start = heads * sectors * size
    table = struct.pack("<8B4H16s", 0xa0, 0x91, 0, 0, 0, 0, 0, 0, 0, 1, 0, 40,
                        b"AXP98")
    disk = (b"\0" * size + table).ljust(start, b"\0") + inner
    head = struct.pack("<8I", 0, 0, 4096, len(disk), size, sectors, heads, 41)
    return head.ljust(4096, b"\0") + disk


class Images(unittest.TestCase):
    def names(self, name, data):
        return [[path for path, _, _ in part.walk()]
                for part in images.file_systems(name, io.BytesIO(data))]

    def test_every_container_shows_the_same_files(self):
        flat = fat_floppy([("GAME.COM", PROGRAM), ("README.TXT", b"x" * 3000)])
        for name, data in (("a.hdm", flat), ("a.d88", as_d88(flat)),
                           ("a.fdi", as_fdi(flat)), ("a.fdd", flat),
                           ("b.fdd", as_vfd(flat))):
            with self.subTest(name):
                self.assertEqual(self.names(name, data),
                                 [["GAME.COM", "README.TXT"]])

    def test_a_file_over_several_clusters(self):
        body = bytes(range(256)) * 20
        disk = images.file_systems("a.hdm", io.BytesIO(
            fat_floppy([("A.BIN", b"1"), ("B.BIN", body)])))[0]
        path, size, cluster = list(disk.walk())[1]
        self.assertEqual((path, disk.read(cluster, size)), ("B.BIN", body))

    def test_hard_disk_partition(self):
        self.assertEqual(self.names("a.hdi", as_hdi([("GAME.EXE", PROGRAM)])),
                         [["GAME.EXE"]])

    def test_basic_disk_with_a_short_first_track(self):
        """26 sectors of 128 bytes, then sectors of 256 bytes."""
        disk = b"\1" * 3328 + b"\2" * (1021696 - 3328)
        self.assertEqual([len(flat) for flat in images.floppies("a.hdb", disk)],
                         [1025024])

    def test_a_ring_in_the_table_ends(self):
        flat = bytearray(fat_floppy([("A.BIN", b"1" * 2048)]))
        for copy in (SECTOR, 3 * SECTOR):           # cluster 3 points to 2
            flat[copy + 4] = 0x02 << 4 & 0xf0 | flat[copy + 4] & 15
            flat[copy + 5] = 0
        disk = images.file_systems("a.hdm", io.BytesIO(bytes(flat)))[0]
        self.assertLessEqual(len(disk.read(2, 10 ** 7)), 1232 * SECTOR)

    def test_rubbish_is_no_disk(self):
        for name in ("a.d88", "a.hdi", "a.fdi", "a.nfd", "a.hdm", "a.dcp",
                     "a.fdd", "a.thd"):
            for data in (b"", b"\xff" * 700, b"VFD1" + b"\1" * 900,
                         os.urandom(9000)):
                with self.subTest(name=name, size=len(data)):
                    for part in images.file_systems(name, io.BytesIO(data)):
                        list(part.walk())


class Analysis(unittest.TestCase):
    def test_strict_function_numbers(self):
        found = usage.analyse(PROGRAM)
        self.assertEqual(found["calls"], {"18:42"})
        self.assertEqual(found["ports"], {"188"})

    def test_other_code_between_number_and_call_does_not_count(self):
        """The loose first scan accepted this and found a call nobody makes."""
        self.assertEqual(
            usage.analyse(b"\xb4\x22\xe8\x10\x00\x74\x05\xcd\x18")["calls"],
            set())

    def test_graphics_bios(self):
        code = b"".join(bytes((0xcd, 0xa0 + n, 0x90)) for n in range(8))
        self.assertIn("LIO:8+", usage.analyse(code)["calls"])
        self.assertNotIn("LIO:8+", usage.analyse(code[:-3])["calls"])
        self.assertEqual(usage.analyse(b"\xb8\x90\xf9\x8e\xc0")["calls"],
                         {"LIO:F990"})

    def test_system_area(self):
        self.assertEqual(usage.analyse(b"\x26\xa0\x01\x05")["area"], {"0501"})

    def test_packed(self):
        self.assertEqual(usage.analyse(b"MZ" + b"\0" * 26 + b"LZ91")["packed"],
                         {"LZEXE"})


class Disks(unittest.TestCase):
    def calls(self, data, name="a.hdm"):
        title = usage.Title("x")
        title.file(name, len(data), lambda: io.BytesIO(data))
        self.assertEqual(title.line["errors"], 0)
        return title.found["calls"]

    def test_boot_sector(self):
        self.assertEqual(self.calls(fat_floppy(
            [("GAME.COM", PROGRAM)], b"\xb8\x90\x70\xcd\x1b")),
            {"18:42", "1B:70"})

    def test_a_disk_without_program_files_is_searched_as_a_whole(self):
        self.assertEqual(self.calls(fat_floppy([("GAME.DAT", PROGRAM)])),
                         {"18:42"})

    def test_a_tiny_program_is_a_program(self):
        self.assertEqual(self.calls(fat_floppy([
            ("GO.COM", b"\xcd\x20"), ("GAME.DAT", PROGRAM)])), set())

    def test_a_disk_without_file_system(self):
        self.assertEqual(self.calls((b"\0" * 5000 + PROGRAM).ljust(
            FLOPPY, b"\0")), {"18:42"})


class Collection(unittest.TestCase):
    def setUp(self):
        self.box = tempfile.TemporaryDirectory()
        self.addCleanup(self.box.cleanup)
        self.root = os.path.join(self.box.name, "all")
        self.out = os.path.join(self.box.name, "out.jsonl")
        os.makedirs(os.path.join(self.root, "One", "disks"))
        flat = fat_floppy([("GAME.COM", PROGRAM), ("FORMAT.EXE", PROGRAM)])
        with open(os.path.join(self.root, "One", "disks", "a.hdm"), "wb") as f:
            f.write(flat)
        with zipfile.ZipFile(os.path.join(self.root, "Two.zip"), "w") as z:
            z.writestr("in/a.d88", as_d88(flat))

    def lines(self):
        with open(self.out, encoding="utf-8") as source:
            return {r["title"]: r for r in map(json.loads, source)}

    def scan(self, *more):
        with contextlib.redirect_stdout(io.StringIO()):
            return usage.main([self.root, self.out, *more])

    def assert_refused(self, words, *arguments):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), \
                self.assertRaises(SystemExit) as end:
            usage.main(list(arguments))
        self.assertEqual(end.exception.code, 2)
        self.assertIn(words, errors.getvalue())

    def test_folders_and_archives(self):
        self.assertEqual(self.scan(), 0)
        lines = self.lines()
        self.assertEqual(sorted(lines), ["One", "Two.zip"])
        for line in lines.values():
            self.assertEqual((line["images"], line["programs"]), (1, 1))
            self.assertEqual(line["calls"], ["18:42"])
        self.assertNotIn(self.box.name, json.dumps(lines))

    def test_a_second_run_goes_on(self):
        self.scan()
        with open(self.out, encoding="utf-8") as source:
            first = source.read()
        self.scan()
        with open(self.out, encoding="utf-8") as source:
            self.assertEqual(source.read(), first)

    def test_a_line_cut_off_by_a_crash_is_scanned_again(self):
        self.scan()
        with open(self.out, encoding="utf-8") as source:
            text = source.read()
        with open(self.out, "w", encoding="utf-8") as out:
            out.write(text[:-20])
        self.scan()
        self.assertEqual(sorted(self.lines()), ["One", "Two.zip"])

    def test_never_more_than_two_processes(self):
        self.assert_refused("invalid choice", self.root, self.out,
                            "--processes", "3")

    def test_the_result_stays_out_of_the_collection(self):
        inside = os.path.join(self.root, "x.jsonl")
        self.assert_refused("outside the collection", self.root, inside)
        self.assertFalse(os.path.exists(inside))


if __name__ == "__main__":
    unittest.main()
