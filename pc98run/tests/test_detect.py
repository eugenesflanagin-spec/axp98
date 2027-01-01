# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
import os
import random
import struct
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, os.pardir, "src")]

import builders as b  # noqa: E402
from pc98run import detect, images, workdir  # noqa: E402

DOS_FILES = {"IO.SYS": b"io", "MSDOS.SYS": b"dos", "COMMAND.COM": b"c",
             "AUTOEXEC.BAT": b"@ECHO OFF\r\nPMD.COM\r\nGAME.EXE\r\nPMD /R\r\n"}


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def file(self, name, data):
        path = os.path.join(self.folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as out:
            out.write(data)
        return path

    def image(self, name, data):
        return detect.image(self.file(name, data))


class Formats(Files):
    def test_every_floppy_format_gives_the_same_disk(self):
        plain = b.fat_floppy(DOS_FILES, b.LOADER)
        for name, data, kind in (
                ("a.hdm", plain, "HDM"), ("a.fdi", b.fdi(plain), "FDI"),
                ("a.d88", b.d88(plain), "D88"), ("a.nfd", b.nfd0(plain), "NFD"),
                ("b.nfd", b.nfd1(plain), "NFD"),
                ("a.fdd", b.vfdd(plain), "VFDD"),
                ("a.dcp", b.dcp(plain), "DCP"),
                ("a.fim", bytes(256) + plain, "FIM")):
            with self.subTest(name):
                path = self.file(name, data)
                found = images.open_image(path)
                self.assertEqual(found.format, kind)
                self.assertEqual(found.disks[0].data[:len(plain)], plain)
                self.assertEqual(detect.image(path).starts, detect.DOS)

    def test_content_wins_over_the_name(self):
        plain = b.fat_floppy(DOS_FILES, b.LOADER)
        self.assertEqual(self.image("x.fdi", b.nfd0(plain)).format, "NFD")
        self.assertEqual(self.image("y.fdi", plain).format, "HDM")
        self.assertEqual(self.image("z.hdm", b.d88(plain)).format, "D88")
        self.assertEqual(self.image("no-ending", b.fdi(plain)).format, "FDI")

    def test_hard_disks(self):
        body = b.hard_disk_body(DOS_FILES)
        for name, data, kind in (("a.hdi", b.hdi(body), "HDI"),
                                 ("a.nhd", b.nhd(body), "NHD")):
            report = self.image(name, data)
            self.assertEqual((report.format, report.starts),
                             (kind, detect.DOS))
            self.assertTrue(report.hard_disk)

    def test_several_disks_in_one_d88(self):
        data = b.d88(b.plain_floppy(), label=b"ONE") + \
            b.d88(b.plain_floppy(b""), label=b"TWO")
        report = self.image("set.d88", data)
        self.assertEqual([disk.label for disk in report.disks],
                         ["ONE", "TWO"])
        self.assertEqual([disk.start for disk in report.disks],
                         [detect.LOADER, detect.DATA])

    def test_other_files_are_refused_with_a_reason(self):
        with self.assertRaisesRegex(images.ImageError, "CD image"):
            self.image("a.iso", bytes(4096))
        with self.assertRaisesRegex(images.ImageError, "not a PC-98"):
            self.image("a.txt", b"hello")
        with self.assertRaises(images.ImageError):
            self.image("empty.d88", b"")

    def test_dcp_and_fim_become_plain_sectors(self):
        plain = b.fat_floppy(DOS_FILES, b.LOADER)
        short = images.open_image(self.file("a.dcp", b.dcp(plain, keep=20)))
        raw = workdir.raw_sectors(short.disks[0])
        self.assertEqual(len(raw), len(plain))
        self.assertEqual(raw[:20 * 8192], plain[:20 * 8192])


class Starting(Files):
    def start(self, files, boot):
        return self.image("a.hdm", b.fat_floppy(files, boot)).disks[0]

    def test_loader_clone_and_needs_dos(self):
        self.assertEqual(self.image("raw.hdm", b.plain_floppy()).starts,
                         detect.LOADER)
        clone = self.start({"IO98.SYS": b"x", "MEGDOS.SYS": b"y"}, b.LOADER)
        self.assertEqual(clone.start, detect.LOADER)
        self.assertIn("MEGDOS.SYS", clone.reason)
        needs = self.start({"GAME.EXE": b"x"}, b.NO_SYSTEM)
        self.assertEqual(needs.start, detect.NEEDS_DOS)
        self.assertEqual(self.start({}, b.NO_SYSTEM).start, detect.DATA)

    def test_sector_that_looks_for_a_missing_system(self):
        boot = b.LOADER + b"IO      SYS"
        self.assertEqual(self.start({"A.DAT": b"x"}, boot).start,
                         detect.NEEDS_DOS)

    def test_other_computers(self):
        disk = self.start({"HUMAN.SYS": b"x"}, b.LOADER)
        self.assertTrue(disk.foreign)

    def test_basic_disk(self):
        data = b.d88(b.LOADER.ljust(26 * 128 + 153 * 26 * 256, b"\0"),
                     sector=256, sectors=26, first=128)
        self.assertTrue(self.image("a.d88", data).disks[0].basic)

    def test_start_command(self):
        disk = self.start(DOS_FILES, b.LOADER)
        self.assertEqual(disk.command, "GAME.EXE")
        self.assertEqual(detect.start_command(
            "FILES=20\nSHELL=OP.COM /X\n", "OTHER\n"), "OP.COM /X")
        self.assertEqual(detect.start_command(
            "SHELL=\\COMMAND.COM /P\n", "GAME\n"), "GAME")

    def test_install_note(self):
        needs = self.image("a.hdm", b.fat_floppy(
            {"HDINST.EXE": b"x", "A.DAT": b"x"}, b.NO_SYSTEM))
        self.assertIn("HDINST.EXE", detect.install_note([needs]))
        runs = self.image("b.hdm", b.fat_floppy(DOS_FILES, b.LOADER))
        self.assertEqual(detect.install_note([runs]), "")


class Damaged(Files):
    """A damaged image must end in an error or a report, and soon."""

    def check(self, name, data):
        started = time.monotonic()
        try:
            detect.image(self.file(name, data))
        except images.ImageError:
            pass
        self.assertLess(time.monotonic() - started, 5, name)

    def test_file_chain_in_a_circle(self):
        plain = bytearray(b.fat_floppy({"AUTOEXEC.BAT": b"x" * 5000},
                                       b.LOADER))
        plain[1024 + 3:1024 + 6] = b"\x03\x20\x00"      # 2 -> 3 -> 2
        self.check("a.hdm", bytes(plain))

    def test_folders_that_contain_each_other(self):
        folder = b"".join(
            b"D%-7d   " % n + b"\x10" + bytes(14) + b"\x02\0" + bytes(4)
            for n in range(32))
        plain = bytearray(b.fat_floppy({"A.B": folder}, b.LOADER))
        root = 1024 * 5
        plain[root:root + len(folder)] = folder
        self.check("a.hdm", bytes(plain))

    def test_d88_with_enormous_tracks(self):
        data = bytearray(b.d88(b.plain_floppy()))
        for number in range(160):                 # all on the same place
            struct.pack_into("<I", data, 0x20 + 4 * number, 0x2B0)
        for index in range(8):
            at = 0x2B0 + index * (1024 + 16)
            struct.pack_into("<H", data, at + 4, 0xFFFF)
            struct.pack_into("<H", data, at + 14, 0xFFFF)
        self.check("a.d88", bytes(data))
        disk = images.open_image(os.path.join(self.folder, "a.d88")).disks[0]
        self.assertLess(len(disk.data), 8 << 20)

    def test_nfd_with_enormous_tables(self):
        data = bytearray(b.nfd1(b.plain_floppy()))
        where = struct.unpack_from("<I", data, 0x120)[0]
        struct.pack_into("<HH", data, where, 0xFFFF, 0xFFFF)
        self.check("a.nfd", bytes(data))

    def test_random_damage(self):
        plain = b.fat_floppy(DOS_FILES, b.LOADER)
        body = b.hard_disk_body(DOS_FILES)
        noise = random.Random(98)
        for name, data in (("a.hdm", plain), ("a.fdi", b.fdi(plain)),
                           ("a.d88", b.d88(plain)), ("a.nfd", b.nfd0(plain)),
                           ("b.nfd", b.nfd1(plain)), ("a.fdd", b.vfdd(plain)),
                           ("a.dcp", b.dcp(plain)), ("a.hdi", b.hdi(body)),
                           ("a.nhd", b.nhd(body))):
            for _ in range(12):
                broken = bytearray(data)
                for _ in range(noise.choice((1, 20, 400))):
                    broken[noise.randrange(min(len(broken), 80000))] = \
                        noise.randrange(256)
                self.check(name, bytes(broken[:noise.choice(
                    (len(broken), len(broken) // 3, 700))]))


class Programs(Files):
    def platform(self, name, data):
        return detect.program(self.file(name, data)).platform

    def test_clear_cases(self):
        self.assertEqual(self.platform("a.exe", b.exe(b.PC98_CODE)),
                         detect.PC98)
        self.assertEqual(self.platform("a.com", b.PC98_CODE), detect.PC98)
        self.assertEqual(self.platform("b.exe", b.exe(b.IBMPC_CODE)),
                         detect.IBMPC)

    def test_unknown_is_not_guessed(self):
        text_only = b"\xb4\x09\xba\x10\x01\xcd\x21\xc3"
        self.assertEqual(self.platform("t.com", text_only), detect.UNKNOWN)
        both = b.exe(b.PC98_CODE + b.IBMPC_CODE)
        self.assertEqual(self.platform("both.exe", both), detect.UNKNOWN)

    def test_noise_is_not_evidence(self):
        noise = random.Random(1)
        for number in range(5):
            data = b.exe(bytes(noise.randrange(256) for _ in range(150000)))
            self.assertEqual(self.platform("n%d.exe" % number, data),
                             detect.UNKNOWN)

    def test_driver_beside_a_packed_program(self):
        packed = b.exe(b"LZ91" + bytes(range(200)))
        path = self.file("game/g.exe", packed)
        self.assertEqual(detect.program(path).platform, detect.UNKNOWN)
        self.assertEqual(detect.program(path).packed, "LZEXE")
        self.file("game/PMD86.COM", b"x")
        self.assertEqual(detect.program(path).platform, detect.PC98)

    def test_batch_file(self):
        self.file("g/MAIN.EXE", b.exe(b.PC98_CODE))
        path = self.file("g/go.bat", b"@echo off\r\nmain /x\r\n")
        self.assertEqual(detect.program(path).platform, detect.PC98)

    def test_windows_and_text(self):
        data = bytearray(256)
        data[:2] = b"MZ"
        struct.pack_into("<I", data, 0x3C, 0x80)
        data[0x80:0x84] = b"PE\0\0"
        self.assertEqual(self.platform("w.exe", bytes(data)), detect.WINDOWS)
        # A program for Windows 3.x. Its header says for which system it is.
        for system, windows in ((1, False), (2, True), (3, False), (4, True)):
            data[0x80:0x84], data[0x80 + 0x36] = b"NE\5\0", system
            self.assertEqual(self.platform("w.exe", bytes(data)) ==
                             detect.WINDOWS, windows)
        self.assertEqual(self.platform("t.exe", b"text"),
                         detect.NOT_A_PROGRAM)


if __name__ == "__main__":
    unittest.main()
