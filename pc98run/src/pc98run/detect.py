# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Decide what a file is. This module only reads; it can be used on its own.

    from pc98run import detect
    detect.image("disk.hdm")          # format and whether it starts by itself
    detect.program("GAME.EXE")        # PC-98, IBM PC or unknown, with reasons

"Unknown" is a real answer here. Callers must ask a person, not guess.
"""

import os
import re
from dataclasses import dataclass, field

from . import images
from .images import ImageError  # noqa: F401  (callers catch it)

# How a disk starts
DOS = "dos"              # DOS is on the disk
LOADER = "loader"        # the disk has its own start-up code or a DOS clone
NEEDS_DOS = "needs-dos"  # files only: DOS must come from somewhere else
DATA = "data"            # nothing on it that could start

# What a program was written for
PC98 = "pc98"
IBMPC = "ibmpc"
UNKNOWN = "unknown"
WINDOWS = "windows"
NOT_A_PROGRAM = "not-a-program"


# -------------------------------------------------------------------- disks

_SYSTEM_PAIRS = ({"IO.SYS", "MSDOS.SYS"}, {"IBMBIO.COM", "IBMDOS.COM"})
_CLONES = {"IO98.SYS", "MEGDOS.SYS", "DOS.SYS", "DO.SYS", "ADDOS.SYS",
           "FGDOS.SYS", "CDOS98.COM", "EXELOAD.SYS"}
# Start-up sectors written by FORMAT for a disk without DOS print one of these.
_NO_SYSTEM = re.compile(
    rb"no.?system|insert.system|non.?system|not (?:a )?(?:system|bootable)|data disk"
    rb"|\x83\x56\x83\x58\x83\x65\x83\x80",         # "system" in katakana
    re.IGNORECASE)
_INSTALLER = re.compile(r"(?:^|/)\w*(?:INST|SETUP|TOHD)\w*\.(?:BAT|EXE|COM)$",
                        re.IGNORECASE)
_RUNS_INSTALLER = re.compile(r"^\W*(?:CALL\s+)?(?:\w:)?[\\\w]*"
                             r"(?:INST\w*|SETUP)\b", re.IGNORECASE)
_SAYS_INSTALL = re.compile(r"req\w*\.? ?install", re.IGNORECASE)


@dataclass
class DiskReport:
    """What one floppy or one hard disk image holds."""
    start: str
    reason: str
    names: list = field(default_factory=list)      # files, folders with /
    basic: bool = False                            # N88-BASIC disk format
    command: str = ""                              # what the disk runs
    installs: bool = False                         # that is an installer
    installer: str = ""                            # an installer is present
    label: str = ""
    foreign: bool = False                          # made for another computer


@dataclass
class ImageReport:
    path: str
    format: str
    certain: bool
    disks: list                                    # one DiskReport per disk
    hard_disk: bool = False

    @property
    def starts(self):
        """The best answer of all the disks in the file."""
        for kind in (DOS, LOADER, NEEDS_DOS):
            if any(d.start == kind for d in self.disks):
                return kind
        return DATA


def _has_dos(names):
    upper = {name.upper() for name in names}
    return any(pair <= upper for pair in _SYSTEM_PAIRS)


def _code_bytes(block):
    """Bytes that are not filler. Tells a program from an empty sector."""
    return sum(1 for value in block if value not in (0, 0x20, 0xE5, 0xF6,
                                                     0xFF))


def _system_files(boot):
    """Names such as `IO      SYS` that a start-up sector looks for."""
    found = set()
    for match in re.finditer(rb"([A-Z0-9_$\-]{2,8}) {0,6}(SYS|COM|BIN|EXE)",
                             boot):
        if len(match.group(0)) == 11:
            found.add("%s.%s" % tuple(part.decode("ascii")
                                      for part in match.groups()))
    return found


_OPENINGS = {0xEB, 0xE9, 0xEA, 0xFA, 0xFC, 0x8C, 0xBE, 0xB8, 0x33, 0x31, 0xB4,
             0xB0, 0xBB, 0xBC, 0x0E, 0x2B, 0x1E, 0x06, 0x90, 0xCD, 0xE8, 0xBA,
             0xB9, 0xBF, 0x9C, 0x60, 0x68, 0xA0, 0xA1, 0xFD, 0x50}


def _is_basic(disk, fat):
    """The sector layout of N88-BASIC, or its name in the first tracks."""
    if fat or disk.sector_size != 256:
        return False
    return disk.first_sector == 128 or b"BASIC" in disk.data[:1 << 16] or \
        _basic_directory(disk.data)


def _basic_directory(data):
    """N88-BASIC directory entries: 9 name bytes, type, cluster, then FFh."""
    for at in range(0, len(data) - 255, 256):
        good = 0
        for place in range(at, at + 256, 16):
            entry = data[place:place + 16]
            if entry[11:] != b"\xff" * 5 or entry[0] in (0, 0xFF, 0x40) or \
                    min(entry[:9]) < 0x20 or entry[10] >= 164:
                break
            good += 1
        if good >= 2:
            return True
    return False


# Drivers and tools that come with a title but are not the title.
HELPERS = re.compile(
    r"^(?:PMD|FMP|MDRV|MMD|MUAP|PPZ|PDZF|P86DRV|OPN|SOUND|MUSIC|MOUSE|NECMOUSE"
    r"|LHA|LHARC|PKUNZIP|UNZIP|COMMAND|EMM|HIMEM|ADDDRV|DELDRV|CWSDPMI|DOS4GW"
    r"|GO32|ZUN|KKCFUNC|FORMAT|SYS|COPY|XCOPY|README|HELP|FILMTN|CUSTOM|SPEED"
    r"|KEY|DISKCOPY|SWITCH|BUFFER|CHKDSK|TYPE)", re.IGNORECASE)


def start_command(config, autoexec):
    """The program that a DOS start-up runs: SHELL= in CONFIG.SYS when that
    is not COMMAND.COM, or else the last line of AUTOEXEC.BAT that starts
    something other than a driver or a tool."""
    for line in config.splitlines():
        match = re.match(r"\s*SHELL\s*=?\s*(\S.*)", line, re.IGNORECASE)
        if match and not re.search(r"\bCOMMAND(\.COM)?\b", match.group(1),
                                   re.IGNORECASE):
            return match.group(1).strip()
    skip = re.compile(r"\s*(@?(ECHO|REM|SET|PATH|PROMPT|CLS|PAUSE|CD|CHDIR|"
                      r"BREAK|VERIFY|IF|GOTO|VER|DATE|TIME)\b|@?\w:\s*$|:|$)",
                      re.IGNORECASE)
    for line in reversed(autoexec.splitlines()):
        if skip.match(line):
            continue
        words = re.sub(r"^\s*@?\s*(?:CALL\s+)?", "", line,
                       flags=re.IGNORECASE).strip()
        name = re.split(r"[\\:]", words.split()[0])[-1] if words else ""
        if name and not HELPERS.match(name):
            return words
    return ""


def _text(fat, name):
    data = fat.read_file(name, 65536)
    return (data or b"").split(b"\x1a")[0].decode("cp932", "replace")


def _add_files(report, fat):
    """Fill in what the files on a FAT disk tell."""
    autoexec = _text(fat, "AUTOEXEC.BAT")
    report.command = start_command(_text(fat, "CONFIG.SYS"), autoexec)
    report.installer = next(
        (name for name in report.names if _INSTALLER.search(name)), "")
    lines = autoexec.splitlines() + [report.command]
    report.installs = any(_RUNS_INSTALLER.match(line) for line in lines)
    return report


def floppy(disk):
    boot = disk.boot
    fat = images.find_fat(disk)
    names = fat.names(1) if fat else []
    basic = _is_basic(disk, fat)
    if b"X68" in boot or b"Hudson soft" in boot or "HUMAN.SYS" in names:
        return DiskReport(DATA, "a disk for the Sharp X68000, not the PC-98",
                          names, label=disk.label, foreign=True)

    if boot[510:512] == b"\x55\xaa" and b"\xcd\x13" in boot[:512] and \
            b"\xcd\x1b" not in boot[:512]:
        return DiskReport(DATA, "a start-up disk for the IBM PC, not the "
                          "PC-98", names, label=disk.label, foreign=True)

    def report(start, reason):
        found = DiskReport(start, reason, names, basic, label=disk.label)
        return _add_files(found, fat) if fat else found

    # A parameter table after a jump is data, so do not count it as code.
    jump = fat and boot[:1] in (b"\xeb", b"\xe9")
    code = _code_bytes(boot[62:1024] if jump else boot)
    code_ok = code >= 24 and boot[0] in _OPENINGS
    if fat:
        if _has_dos(names) and code_ok:
            return report(DOS, "DOS is on the disk")
        clones = sorted({name.upper() for name in names} & _CLONES)
        if clones and code_ok:
            return report(LOADER, "a DOS clone is on the disk (%s)"
                          % ", ".join(clones))
        wanted = _system_files(boot)
        present = sorted(wanted & {name.upper() for name in names})
        if present and code_ok:
            return report(LOADER, "the disk starts %s" % ", ".join(present))
        if not code_ok or wanted or _NO_SYSTEM.search(boot):
            return report(NEEDS_DOS if names else DATA,
                          "files only, without DOS" if names
                          else "an empty disk")
        return report(LOADER, "the disk has its own start-up code")
    if not code_ok:
        return report(DATA, "no start-up code")
    if _NO_SYSTEM.search(boot):
        return report(DATA, "its start-up sector says it is a data disk")
    return report(LOADER, "a disk in N88-BASIC format" if basic else
                  "the disk has its own start-up code and no DOS files")


def hard_disk(disk):
    first = None
    parts = list(images.partitions(disk))
    for _, _, place in parts or [("", True, 0)]:
        fat = images.find_fat(disk, place)
        if not fat:
            continue
        names = fat.names(1)
        if _has_dos(names):
            return _add_files(DiskReport(
                DOS, "DOS is installed on the hard disk", names), fat)
        if first is None:
            first = _add_files(DiskReport(
                NEEDS_DOS, "files only, DOS is not installed", names), fat)
    if first:
        return first
    if parts and _code_bytes(disk.boot[:512]) >= 32:
        return DiskReport(LOADER, "start-up code without a DOS file system")
    return DiskReport(DATA, "no file system or start-up code found")


def image(path):
    """Recognise a disk image. Raises ImageError when it is not one."""
    found = images.open_image(path)
    if found.hard_disk:
        return ImageReport(found.path, found.format, found.certain,
                           [hard_disk(found.hard_disk)], hard_disk=True)
    return ImageReport(found.path, found.format, found.certain,
                       [floppy(disk) for disk in found.disks])


def install_note(reports):
    """Plain words when the disks look like an installation set, or ''."""
    if any(r.hard_disk and r.starts in (DOS, LOADER) for r in reports):
        return ""                      # it is installed already
    disks = [disk for report in reports for disk in report.disks]
    says = any(_SAYS_INSTALL.search(os.path.basename(r.path)) for r in reports)
    runs = any(disk.installs for disk in disks)
    starts = any(disk.start in (DOS, LOADER) for disk in disks)
    present = next((d.installer for d in disks if d.installer), "")
    if says or runs or (present and not starts):
        return ("These disks look like an installation set: the title has to "
                "be installed on a hard disk before it can be played%s. "
                "pc98run cannot do that for you yet."
                % (" (installer: %s)" % present if present else ""))
    return ""


# ------------------------------------------------------------------ programs

@dataclass
class ProgramReport:
    path: str
    platform: str
    pc98: float = 0.0
    ibmpc: float = 0.0
    packed: str = ""
    reasons: list = field(default_factory=list)


_PACKERS = ((b"LZ09", "LZEXE"), (b"LZ91", "LZEXE"), (b"PKLITE", "PKLITE"),
            (b"PKlite", "PKLITE"), (b"diet", "DIET"), (b"dlz", "DIET"),
            (b"WWP", "WWPACK"), (b"Packed file is corrupt", "EXEPACK"))

# INT number -> (platform, meaning, AH values the call really has)
_CALLS = {
    0x18: (PC98, "INT 18h (PC-98 keyboard and screen)",
           set(range(0x00, 0x06)) | set(range(0x0A, 0x1C)) |
           set(range(0x40, 0x4B)) | {0x4D}),
    0x1B: (PC98, "INT 1Bh (PC-98 disk)", None),
    0xDC: (PC98, "INT DCh (NEC DOS extension)", None),
    0x10: (IBMPC, "INT 10h (PC screen)",
           set(range(0x00, 0x14)) | {0x1A, 0x1B, 0x4F}),
    0x16: (IBMPC, "INT 16h (PC keyboard)", {0, 1, 2, 5, 0x10, 0x11, 0x12}),
    0x13: (IBMPC, "INT 13h (PC disk)", set(range(0x00, 0x19))),
}

# MOV DX,port
_PORTS = {
    PC98: {0x4A0, 0x4A2, 0x4A4, 0x4A6, 0x4A8, 0x4AA, 0x4AC, 0x4AE,
           0x188, 0x18A, 0x18C, 0x18E, 0x288, 0x28A, 0xA460, 0xA466, 0xA468,
           0x7FD9, 0x7FDB, 0x7FDD, 0x7FDF, 0xBFDB, 0x9A0, 0x9A8, 0xE0D0},
    IBMPC: {0x3C0, 0x3C2, 0x3C4, 0x3C5, 0x3C7, 0x3C8, 0x3C9, 0x3CE, 0x3CF,
            0x3D4, 0x3D5, 0x3D8, 0x3D9, 0x3DA, 0x3B4, 0x3BA, 0x388, 0x389,
            0x220, 0x226, 0x22A, 0x22C, 0x22E, 0x201, 0x3F8, 0x2F8},
}
# MOV AX,segment. A000h means "text" on one and "VGA" on the other: no use.
_SEGMENTS = {PC98: {0xA200, 0xA800, 0xE000}, IBMPC: {0xB800}}
# OUT port,AL: two bytes only, so it has to turn up more often than by chance.
_SHORT_OUT = {PC98: {0x7C, 0x7E, 0xA0, 0xA2, 0xA4, 0xA6, 0xA8, 0xAA, 0xAC,
                     0xAE, 0x68, 0x6A, 0x5F}, IBMPC: {0x61, 0x42, 0x43}}
_TEXTS = ((PC98, rb"PC-?98(?:01|21)|PC-98\b|9801-?(?:26|86)"),
          (IBMPC, rb"IBM PC|\bVGA\b|\bMCGA\b|\bEGA\b|\bCGA\b|"
                  rb"Sound ?Blaster|\bAdLib\b|Gravis"))

_NEARBY = ((r"^PMD.*\.(COM|EXE)$", "PMD music driver"),
           (r"^FMP.*\.(COM|EXE)$", "FMP music driver"),
           (r"^MDRV98?.*\.(COM|EXE|SYS)$", "MDRV98 music driver"),
           (r"^ZUN\.COM$", "ZUN.COM"),
           (r"^(PPZ8|PDZF|P86DRV|PPSDRV|MMD|MUAP98).*\.COM$",
            "PC-98 sound driver"),
           (r"^(MOUSE98|NECMOUSE).*\.(SYS|COM)$", "PC-98 mouse driver"),
           (r"^(OPN|OPNA)DRV.*$", "PC-98 FM driver"),
           (r"^NECCD.*\.SYS$", "NEC CD-ROM driver"))
_NEARBY_PC = ((r"^(SBLASTER|ADLIB|SBDRV|SBPRO|SB16).*\.(COM|EXE|DRV|ADV)$",
               "PC sound driver"),
              (r"^(EGA|VGA|CGA|MCGA|TANDY).*\.(DRV|BGI|OVL|EXE|COM)$",
               "PC graphics driver"))

NEEDED = 3.0        # points one side must have
MARGIN = 2.0        # and how many times the other side


def _score_calls(data, add):
    """Count BIOS calls. A bare `CD nn` also turns up by chance, so a call
    counts fully only when AH is set to a sensible value just before it."""
    chance = len(data) / 65536.0
    for number, (side, meaning, functions) in _CALLS.items():
        pair, at, total, good = bytes([0xCD, number]), -1, 0, 0
        while True:
            at = data.find(pair, at + 1)
            if at < 0:
                break
            total += 1
            before = data[max(0, at - 8):at]
            for back in range(len(before) - 1, 0, -1):
                value = None
                if before[back - 1] == 0xB4:
                    value = before[back]
                elif before[back - 1] == 0xB8 and back + 1 < len(before):
                    value = before[back + 1]
                if value is not None:
                    good += functions is None or value in functions
                    break
        surplus = max(0.0, total - good - 2 * chance - 1)
        points = min(4.0, 1.5 * good) + min(1.5, 0.5 * surplus)
        if points:
            add(side, points, "%s x%d" % (meaning, total))


def _score_ports(data, add):
    seen = {PC98: set(), IBMPC: set()}
    segments = {PC98: set(), IBMPC: set()}
    for match in re.finditer(rb"[\xba\xb8](?=(..))", data, re.DOTALL):
        value = int.from_bytes(match.group(1), "little")
        after = data[match.start() + 3:match.start() + 9]
        if match.group(0) == b"\xba":
            # MOV DX,port with an IN or OUT soon after it
            if re.search(rb"[\xec-\xef]", after):
                for side in seen:
                    if value in _PORTS[side]:
                        seen[side].add(value)
        elif after[:1] in (b"\x8e", b"\x50", b"\x8b"):
            for side in segments:
                if value in _SEGMENTS[side]:
                    segments[side].add(value)
    for side, found in seen.items():
        if found:
            add(side, min(4.0, 1.5 * len(found)), "ports " + ", ".join(
                "%Xh" % port for port in sorted(found)[:6]))
    for side, found in segments.items():
        if found:
            add(side, min(3.0, 1.5 * len(found)), "screen memory " + ", ".join(
                "%Xh" % place for place in sorted(found)))
    chance = len(data) / 65536.0
    for side, ports in _SHORT_OUT.items():
        strong = [port for port in sorted(ports)
                  if data.count(bytes([0xE6, port])) > 3 * chance + 1]
        if strong:
            add(side, min(3.0, 1.0 * len(strong)), "short port writes " +
                ", ".join("%Xh" % port for port in strong))


def score(data, nearby=()):
    """Score program bytes. `nearby` holds names of files in the same folder.

    Returns (PC-98 points, IBM PC points, reasons)."""
    points, reasons = {PC98: 0.0, IBMPC: 0.0}, []

    def add(side, value, why):
        points[side] += value
        reasons.append("%s +%.1f: %s" % (side, value, why))

    _score_calls(data, add)
    _score_ports(data, add)
    for side, pattern in _TEXTS:
        found = {m.group(0) for m in re.finditer(pattern, data)}
        if found:
            texts = sorted(t.decode("ascii", "replace") for t in found)
            add(side, 1.5, "text " + ", ".join(texts[:4]))
    for side, table in ((PC98, _NEARBY), (IBMPC, _NEARBY_PC)):
        kinds = {what for name in nearby for pattern, what in table
                 if re.match(pattern, name, re.IGNORECASE)}
        if kinds:
            add(side, min(4.0, 3.0 + 0.5 * (len(kinds) - 1)),
                "nearby " + ", ".join(sorted(kinds)))
    return points[PC98], points[IBMPC], reasons


def verdict(pc98, ibmpc):
    if pc98 >= NEEDED and pc98 >= MARGIN * ibmpc:
        return PC98
    if ibmpc >= NEEDED and ibmpc >= MARGIN * pc98:
        return IBMPC
    return UNKNOWN


def _is_windows(data):
    if len(data) < 0x40 or data[:2] != b"MZ":
        return False
    place = images.u32(data, 0x3C)
    if place < 0x40 or place + 0x38 > len(data):
        return False
    return data[place:place + 4] == b"PE\0\0" or \
        (data[place:place + 2] == b"NE" and data[place + 0x36] in (2, 4))


def _near(path):
    try:
        return os.listdir(os.path.dirname(os.path.abspath(path)))
    except OSError:
        return []


def program(path, nearby=None):
    """Report on an .EXE, .COM or .BAT file."""
    path = os.fspath(path)
    if os.path.exists(path) and not os.path.isfile(path):
        return ProgramReport(path, NOT_A_PROGRAM,
                             reasons=["not a normal file"])
    nearby = _near(path) if nearby is None else nearby
    ending = os.path.splitext(path)[1].lower()
    with open(path, "rb") as handle:
        data = handle.read(4 << 20)
    if ending == ".bat":
        return _batch(path, data, nearby)
    if data[:2] in (b"MZ", b"ZM"):
        if _is_windows(data):
            return ProgramReport(path, WINDOWS, reasons=["Windows program"])
    elif ending != ".com" or not data or len(data) > 65280:
        return ProgramReport(path, NOT_A_PROGRAM,
                             reasons=["not a DOS program"])
    packed = next((name for mark, name in _PACKERS if mark in data[:2048]), "")
    pc98, ibmpc, reasons = score(data, nearby)
    if packed:
        reasons.append("packed with %s: most of the program is hidden" % packed)
    return ProgramReport(path, verdict(pc98, ibmpc), pc98, ibmpc, packed,
                         reasons)


def _batch(path, data, nearby):
    """A batch file is what the programs it names are."""
    folder = os.path.dirname(os.path.abspath(path))
    here = {name.upper(): name for name in nearby}
    words = {w.upper() for w in re.findall(r"[\w$#&@!%()\-{}~^]+",
                                           data.decode("cp932", "replace"))}
    pc98 = ibmpc = 0.0
    reasons, packed = [], ""
    for word in sorted(words):
        for ending in (".COM", ".EXE"):
            name = here.get(word + ending)
            if not name or not os.path.isfile(os.path.join(folder, name)):
                continue                  # also a link that leads nowhere
            report = program(os.path.join(folder, name), nearby)
            if report.platform == WINDOWS:
                continue
            pc98, ibmpc = max(pc98, report.pc98), max(ibmpc, report.ibmpc)
            packed = packed or report.packed
            reasons += ["%s: %s" % (name, why) for why in report.reasons]
    return ProgramReport(path, verdict(pc98, ibmpc), pc98, ibmpc, packed,
                         reasons)


def is_installer(name):
    return bool(_INSTALLER.search(name))
