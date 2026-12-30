# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""One small adapter per emulator.

An adapter only describes what to do: the command, the configuration files and
the links it needs. Nothing is written until `Plan.write()`. Every file goes
into the title's own folder, so the emulators' normal settings are neither
read nor changed.
"""

import os
import re
import shutil
from dataclasses import dataclass, field

from . import detect

CLOCK = {"slow": 4, "normal": 8, "fast": 20}           # x 2.4576 MHz
CYCLES = {"slow": 5000, "normal": 15000, "fast": 40000}
FREE_FONTS = ("/usr/share/dosbox-x/FREECG98.BMP",
              "/usr/local/share/dosbox-x/FREECG98.BMP",
              "/usr/share/dosbox-x/freecg98.bmp")
OUTLINE_FONTS = ("/usr/share/fonts/OTF/ipagp.ttf",
                 "/usr/share/fonts/OTF/ipag.ttf",
                 "/usr/share/fonts/TTF/ipag.ttf",
                 "/usr/share/fonts/ipa-gothic/ipag.ttf",
                 "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf",
                 "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf",
                 "/usr/share/fonts/TTF/IBMPlexSansJP-Text.ttf",
                 "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
                 "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")

FLOPPY, HARD_DISK, FOLDER = "floppy", "hard-disk", "folder"


class EngineError(Exception):
    """An engine cannot do what is asked of it."""


@dataclass
class Job:
    """What to run, after all copies and questions are settled."""
    name: str
    folder: str                               # private folder for the engine
    starts: str = detect.LOADER               # how the disks start
    platform: str = detect.PC98
    floppies: list = field(default_factory=list)
    hard_disks: list = field(default_factory=list)
    formats: set = field(default_factory=set)
    drives: list = field(default_factory=list)    # disks inserted at start
    root: str = ""                            # host folder that becomes C:
    overlay: str = ""                         # where writes to C: go instead
    program: str = ""                         # start this, relative to C:
    arguments: str = ""
    speed: str = "normal"
    sound: str = "86"
    extras: dict = field(default_factory=dict)


@dataclass
class Plan:
    engine: str
    command: list
    folder: str
    files: dict = field(default_factory=dict)     # name -> text
    links: dict = field(default_factory=dict)     # name -> target
    fonts: dict = field(default_factory=dict)     # name -> bitmap font file
    folders: list = field(default_factory=list)
    environment: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)

    def write(self):
        for name in [self.folder] + self.folders:
            os.makedirs(os.path.join(self.folder, name), exist_ok=True)
        for name, target in self.links.items():
            path = os.path.join(self.folder, name)
            if os.path.lexists(path):
                os.remove(path)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            os.symlink(target, path)
        for name, source in self.fonts.items():
            path = os.path.join(self.folder, name)
            if not os.path.exists(path):
                with open(source, "rb") as src:
                    data = complete_bitmap(src.read())
                with open(path, "wb") as out:
                    out.write(data)
        for name, text in self.files.items():
            path = os.path.join(self.folder, name)
            with open(path, "w", encoding="utf-8",
                      errors="surrogateescape") as out:
                out.write(text)

    def full_environment(self):
        env = dict(os.environ)
        env.update(self.environment)
        return env


def complete_bitmap(data):
    """Fill in the picture size in a BMP header. DOSBox-X's free font leaves
    it at 0, which is allowed, but Neko Project II then ignores the file."""
    if data[:2] == b"BM" and data[34:38] == bytes(4):
        start = int.from_bytes(data[10:14], "little")
        data = data[:34] + (len(data) - start).to_bytes(4, "little") + \
            data[38:]
    return data


def _first_file(paths):
    return next((path for path in paths if os.path.isfile(path)), "")


def _number(value, table, low, high):
    if value in table:
        return table[value]
    if not re.fullmatch(r"\d{1,7}", value):
        raise EngineError("speed must be %s or a number, not '%s'"
                          % (", ".join(table), value))
    return max(low, min(high, int(value)))


def _checked(path):
    """Paths go into line-based files, so refuse what would break a line."""
    if re.search(r"[\x00-\x1f\"]", path):
        raise EngineError("unusual characters in the path %r" % path)
    return path


class Engine:
    name = ""
    label = ""
    programs = ()
    formats = frozenset()
    tested = True

    def command(self):
        return next((path for path in map(shutil.which, self.programs)
                     if path), "")

    def refuses(self, job):
        """Why this engine cannot run the job, or ''."""
        raise NotImplementedError

    def plan(self, job):
        raise NotImplementedError

    def disk_help(self, job):
        """How to change floppies while the title runs."""
        return ""

    def _formats(self, job):
        wrong = sorted(job.formats - self.formats)
        return "%s cannot open %s images" % (self.label, ", ".join(wrong)) \
            if wrong else ""


# --------------------------------------------------------- Neko Project II

class NekoProject(Engine):
    """xnp21kai and xnp2 read one settings file, given with --config, and
    keep fonts and saved states in the folder of that file."""

    SOUND = {"26k": "02", "86": "04", "86+26k": "06", "none": "00"}
    section = ""
    outline_font = False

    def refuses(self, job):
        if job.root:
            return "%s starts disk images, not programs in a folder" \
                % self.label
        if job.starts == detect.NEEDS_DOS:
            return "%s has no DOS of its own, and these disks need one" \
                % self.label
        return self._formats(job)

    def plan(self, job):
        settings = {
            "pc_model": "VX", "clk_base": "2457600",
            "clk_mult": str(_number(job.speed, CLOCK, 1, 255)),
            "ExMemory": "13", "SNDboard": self.SOUND[job.sound],
            "Seek_Snd": "false", "s_NOWAIT": "false", "e_resume": "false"}
        for number, path in enumerate(job.hard_disks[:2], 1):
            settings["HDD%dFILE" % number] = _checked(path)
        inserted = job.drives or job.floppies[:2]
        waiting = [d for d in job.floppies if d not in inserted]
        if waiting:
            # The file window opens at this place.
            settings["FDfolder"] = _checked(waiting[0])
        settings.update(job.extras)
        text = "[%s]\n%s" % (self.section, "".join(
            "%s=%s\n" % pair for pair in settings.items()))
        links, fonts, notes = {}, {}, []
        bitmap = _first_file(FREE_FONTS)
        outline = _first_file(OUTLINE_FONTS) if self.outline_font else ""
        if bitmap:
            fonts["font.bmp"] = bitmap
        elif outline:
            links["default.ttf"] = outline
        else:
            notes.append("no Japanese font was found; text may be missing")
        return Plan(self.name, [self.command() or self.programs[0],
                                "--config",
                                os.path.join(job.folder, "np2rc")] + inserted,
                    job.folder, {"np2rc": text}, links, fonts, notes=notes)

    def disk_help(self, job):
        if len(job.floppies) < 2:
            return ""
        return ("To change a disk: menu FDD, then the drive, then Open. The "
                "window shows this title's disks by number.")


class Xnp21kai(NekoProject):
    name, label = "xnp21kai", "Neko Project 21/W kai (xnp21kai)"
    programs = ("xnp21kai",)
    section = "NekoProjectIIkai_IA32"
    outline_font = True
    formats = frozenset({"D88", "FDI", "HDM", "NFD", "VFDD", "DCP", "FIM",
                         "HDB", "HDI", "NHD", "THD"})


class Xnp2(NekoProject):
    name, label = "xnp2", "Neko Project II (xnp2)"
    programs = ("xnp2",)
    section = "NekoProjectII"
    formats = frozenset({"D88", "FDI", "HDM", "HDI", "NHD", "THD"})


# ---------------------------------------------------------------- DOSBox-X

class DosboxX(Engine):
    name, label = "dosbox-x", "DOSBox-X"
    programs = ("dosbox-x",)
    formats = frozenset({"D88", "FDI", "HDM", "NFD", "HDI", "NHD"})
    BOARD = {"26k": "board26k", "86": "board86", "86+26k": "board86",
             "none": "off"}

    def refuses(self, job):
        if not job.root and job.platform != detect.PC98:
            return "disk images are only started as PC-98 disks"
        return self._formats(job)

    def plan(self, job):
        pc98 = job.platform == detect.PC98
        swaps = len(job.floppies) > 1
        settings = {
            "sdl": {"showmenu": "true" if swaps else "false"},
            "dosbox": {"machine": "pc98" if pc98 else "svga_s3",
                       "fastbioslogo": "true", "startbanner": "false",
                       "quit warning": "false", "memsize": "14",
                       "working directory option": "noprompt"},
            "cpu": {"cycles": "fixed %d" % _number(job.speed, CYCLES, 100,
                                                   1000000)}}
        if pc98:
            settings["pc98"] = {
                "pc-98 fm board": self.BOARD[job.sound],
                "pc-98 try font rom": "false"}
            font = _first_file(FREE_FONTS)
            if font:
                settings["pc98"]["pc-98 anex86 font"] = font
        for key, value in job.extras.items():
            section, _, option = key.partition(".")
            if not option:
                raise EngineError("write DOSBox-X settings as "
                                  "section.option = value, not '%s'" % key)
            settings.setdefault(section, {})[option] = value
        text = "".join("[%s]\n%s\n" % (section, "".join(
            "%s = %s\n" % pair for pair in options.items()))
            for section, options in settings.items())
        plan = Plan(self.name, [self.command() or self.programs[0],
                                "-conf",
                                os.path.join(job.folder, "dosbox-x.conf"),
                                "-nopromptfolder", "-fastlaunch"],
                    job.folder,
                    environment={"XDG_CONFIG_HOME":
                                 os.path.join(job.folder, "settings")},
                    folders=["settings"])
        lines = self._disks(job) if not job.root else self._folder(job, plan)
        text += "[autoexec]\n@echo off\n" + "\n".join(lines) + "\n"
        plan.files["dosbox-x.conf"] = text
        return plan

    def _folder(self, job, plan):
        # A link keeps odd characters in the real path out of the batch lines.
        plan.links["drive_c"] = job.root
        lines = ['mount c "%s"' % _checked(os.path.join(job.folder,
                                                        "drive_c"))]
        if job.overlay:
            plan.links["changes"] = job.overlay
            lines.append('mount c "%s" -t overlay' % _checked(
                os.path.join(job.folder, "changes")))
        return lines + ["c:"] + _start_lines(job.program, job.arguments)

    def _disks(self, job):
        lines = []
        if job.floppies:
            order = job.drives[:1] or job.floppies[:1]
            order += [d for d in job.floppies if d not in order]
            lines.append("imgmount a %s -t floppy" % " ".join(
                '"%s"' % _checked(path) for path in order))
        for letter, path in zip("cd", job.hard_disks):
            lines.append('imgmount %s "%s"' % (letter, _checked(path)))
        drive = "a" if job.floppies else "c"
        if job.starts != detect.NEEDS_DOS:
            return lines + ["boot %s:" % drive]
        if not job.program:
            raise EngineError("no program to start was found on these disks")
        return lines + [drive + ":"] + _start_lines(job.program,
                                                    job.arguments)

    def disk_help(self, job):
        if len(job.floppies) < 2:
            return ""
        return ("All disks are loaded in drive A:. To change to the next one: "
                "menu Drive, A, Swap floppy, or the host key (F11) with O. "
                "Drive B: stays empty.")


def _start_lines(program, arguments):
    folder, _, name = program.replace("\\", "/").rpartition("/")
    for part in (folder, name, arguments):
        if re.search(r"[\x00-\x1f<>|%\"]", part):
            raise EngineError("cannot start a program with the name %r"
                              % program)
    lines = ["cd \\" + folder.replace("/", "\\")] if folder else []
    call = "call " if name.lower().endswith(".bat") else ""
    return lines + [(call + name + " " + arguments).rstrip(), "exit"]


# ------------------------------------------------------------------ Neetan

class Neetan(Engine):
    """Written from Neetan's documentation; it has never been run with it."""

    name, label = "neetan", "Neetan"
    programs = ("neetan",)
    formats = frozenset({"D88", "FDI", "HDM", "NFD", "HDI", "NHD", "THD"})
    tested = False
    MACHINE = {"slow": "PC9801VX", "normal": "PC9801RA", "fast": "PC9821AS"}

    def refuses(self, job):
        if job.root:
            return "Neetan cannot open a folder as a drive"
        if job.starts == detect.NEEDS_DOS:
            return "starting a program on a disk without DOS is not set up " \
                   "for Neetan"
        return self._formats(job)

    def plan(self, job):
        options = {"machine": self.MACHINE.get(job.speed, "PC9801RA"),
                   "soundboard": job.sound}
        options.update(job.extras)
        inserted = job.drives or job.floppies[:2]
        first = inserted[:1] + [d for d in job.floppies if d not in inserted]
        command = [self.command() or "neetan", "--settings",
                   os.path.join(job.folder, "neetan.conf")]
        for key, value in options.items():
            command += ["--" + key, value]
        for path in first:
            command += ["--fdd1", path]
        for path in inserted[1:2] + inserted[:1] * (len(inserted) > 1) + \
                first[1:] * (len(inserted) > 1):
            command += ["--fdd2", path]
        for number, path in enumerate(job.hard_disks[:2], 1):
            command += ["--hdd%d" % number, path]
        return Plan(self.name, command, job.folder,
                    {"neetan.conf": "# written by pc98run\n"},
                    notes=["the Neetan adapter is untested"])

    def disk_help(self, job):
        if len(job.floppies) < 2:
            return ""
        return "To change a disk: Right Ctrl+1 for drive 1, Right Ctrl+2 " \
               "for drive 2."


ENGINES = [Xnp21kai(), Xnp2(), Neetan(), DosboxX()]
BY_NAME = {engine.name: engine for engine in ENGINES}


def pick(job, wanted=""):
    """The engine for a job. `wanted` is the user's own choice."""
    if wanted:
        engine = BY_NAME.get(wanted)
        if not engine:
            raise EngineError("unknown engine '%s'; known: %s"
                              % (wanted, ", ".join(BY_NAME)))
        reason = engine.refuses(job)
        if reason:
            raise EngineError(reason)
        if not engine.command():
            raise EngineError("%s is not installed" % engine.label)
        return engine
    reasons = []
    for engine in ENGINES:
        reason = engine.refuses(job)
        if not reason and engine.command():
            return engine
        reasons.append(reason or "%s could do it but is not installed"
                       % engine.label)
    raise EngineError("no engine can run this:\n  " + "\n  ".join(reasons))
