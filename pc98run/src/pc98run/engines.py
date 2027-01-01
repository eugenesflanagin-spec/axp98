# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""One small adapter per emulator.

An adapter only describes what to do: the command, the configuration files and
the links it needs. Nothing is written until `Plan.write()`. Every file goes
into the title's own folder, so the emulators' normal settings are neither
read nor changed.
"""

import contextlib
import json
import os
import re
import shutil
from dataclasses import dataclass, field

from . import detect, display, player

CLOCK = {"slow": 4, "normal": 8, "fast": 20}           # x 2.4576 MHz
CLOCK_STEP = 2.4576
CYCLES = {"slow": 5000, "normal": 15000, "fast": 40000}
CYCLES_PER_MHZ = 750        # an estimate: "normal" is 20 MHz or 15000 cycles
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

APP_ID = "pc98run"            # also the name of the .desktop file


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
    shapes: list = field(default_factory=list)    # hard disks: sector size,
    #                                               sectors, heads, cylinders
    formats: set = field(default_factory=set)
    drives: list = field(default_factory=list)    # disks inserted at start
    root: str = ""                            # host folder that becomes C:
    source: str = ""                          # what it is a copy of
    overlay: str = ""                         # where writes to C: go instead
    program: str = ""                         # start this, relative to C:
    arguments: str = ""
    speed: str = "normal"                     # a word or a number of MHz
    sound: str = "86"
    extras: dict = field(default_factory=dict)
    display: str = "auto"                     # or "x11", "wayland"
    drawing: str = "auto"                     # or "gpu", "opengl", "software"
    in_place: bool = False                    # saves go into the originals
    several: str = ""                         # a file with more than one disk
    #                                           that is used in place
    title_id: str = ""                        # and its folder:
    title_folder: str = ""
    numbers: dict = field(default_factory=dict)   # disk -> number of the disk
    labels: dict = field(default_factory=dict)    # disk -> its name
    boots: dict = field(default_factory=dict)     # disk -> how it starts
    settings: dict = field(default_factory=dict)  # those of player.SETTINGS
    control: str = ""                         # the socket for tests
    app_id: str = APP_ID                      # what the desktop calls its
    #                                           windows: the menu entry


@dataclass
class View:
    """How the window reaches the screen."""
    route: str = ""                           # "x11", "wayland" or "" (none)
    route_text: str = ""
    gpu: bool = False
    drawing_text: str = ""
    notes: list = field(default_factory=list)


@dataclass
class Plan:
    engine: str
    command: list
    folder: str
    files: dict = field(default_factory=dict)     # name -> text; only the
    #                                               user can read them
    links: dict = field(default_factory=dict)     # name -> target
    fonts: dict = field(default_factory=dict)     # name -> bitmap font file
    folders: list = field(default_factory=list)
    environment: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    view: View = field(default_factory=View)
    explains: bool = False                    # it says itself why it ends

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
            with open(path, "w", encoding="utf-8", errors="surrogateescape",
                      opener=_private) as out:
                out.write(text)

    def full_environment(self):
        env = dict(os.environ)
        env.update(self.environment)
        return env


def _private(path, flags):
    return os.open(path, flags, 0o600)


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


def megahertz(value, engine):
    """A number in `speed`. In version 0.1.0 it was the engine's own."""
    if not re.fullmatch(r"\d{1,7}(?:\.\d{1,4})?", value):
        raise EngineError("speed must be %s or a number of MHz, not '%s'"
                          % (", ".join(CLOCK), value))
    if not 1 <= float(value) <= 1000:
        raise EngineError(
            "speed = %s is not possible: the number means MHz, from 1 to "
            "1000. A value of the emulator's own goes into its section of "
            "the profile, for example \"%s\" below [%s]"
            % (value, engine.own_example, engine.name))
    return float(value)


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
    clock_key = ""            # its own setting for the speed
    own_example = ""          # how the user writes that in the profile

    def command(self):
        return next((path for path in map(shutil.which, self.programs)
                     if path), "")

    def refuses(self, job):
        """Why this engine cannot run the job, or ''."""
        raise NotImplementedError

    def refuses_unasked(self, job):
        """Why it is only used for the job when the user names it, or ''."""
        return ""

    def check_program(self, job):
        """EngineError when it can never find a program with this name."""

    def may_rewrite(self, job):
        """Can it change more on a disk than the title does?"""
        return False

    def own_speed(self, number):
        """A number that version 0.1.0 gave to the engine as it was."""
        return number

    def plan(self, job):
        raise NotImplementedError

    def disk_help(self, job):
        """How to change floppies while the title runs."""
        return ""

    def routes(self):
        """Display systems this engine can use, the preferred one first."""
        return (display.X11,)

    can_use_gpu = False

    def view(self, job):
        """Choose the display route and the way of drawing."""
        view, offered = View(), display.session()
        able = [route for route in self.routes() if route in offered]
        if job.display != "auto":
            if job.display not in self.routes():
                raise EngineError("%s has no %s support; it can use: %s" % (
                    self.label, job.display, ", ".join(self.routes())))
            able = [route for route in able if route == job.display]
        view.route = able[0] if able else ""
        if view.route:
            view.route_text = "X11, through Xwayland in this Wayland session" \
                if view.route == display.X11 and display.WAYLAND in offered \
                else {"x11": "X11", "wayland": "Wayland"}[view.route]
        elif offered:
            view.route_text = "none: %s needs %s, and this session offers " \
                "only %s. Installing Xwayland usually helps" % (
                    self.label, " or ".join(self.routes()),
                    ", ".join(offered))
        else:
            view.route_text = "none: there is no graphical session here"
        if not self.can_use_gpu:
            view.drawing_text = "software: %s draws and scales with the " \
                "processor; it has no GPU output" % self.label
            if job.drawing in ("gpu", "opengl"):
                view.notes.append(view.drawing_text)
            return view
        if job.drawing == "software":
            view.drawing_text = "software, as asked"
            return view
        found = display.driver()
        view.gpu = found.usable or job.drawing in ("gpu", "opengl")
        view.drawing_text = ("OpenGL: %s" if view.gpu else
                             "software; OpenGL driver: %s") % found
        if not found.usable:
            view.notes.append("no working graphics driver was found (%s); "
                              "%s" % (found, "OpenGL is used anyway, as asked"
                                      if view.gpu else
                                      "the picture is drawn by the processor"))
        return view

    def _formats(self, job):
        wrong = sorted(job.formats - self.formats)
        return "%s cannot open %s images" % (self.label, ", ".join(wrong)) \
            if wrong else ""


# ---------------------------------------------------------------- pc98play

class Pc98Play(Engine):
    """The player of this project. It gets everything in one job file and
    looks for nothing itself. See `pc98/contract`."""

    name, label = player.NAME, "pc98play (the player of axp98)"
    programs = (player.NAME,)
    clock_key, own_example = "machine.mhz", "machine.bios = rom"
    READS = frozenset({"D88", "FDI", "HDM", "NFD", "HDI", "NHD"})
    # These are turned into one of the others when the private copy is made.
    CONVERTS = frozenset({"VFDD", "DCP", "FIM", "HDB", "THD"})
    formats = READS | CONVERTS
    MACHINE = {"slow": "pc9801vx", "normal": "pc9801ra", "fast": "pc9821ap"}
    CLOCKS = (("pc9801vx", 8), ("pc9801vx", 10), ("pc9801rs", 16),
              ("pc9801ra", 20), ("pc9821as", 33), ("pc9821ap", 66))
    CLASS_9821 = ("pc9821as", "pc9821ap")
    LARGEST = 512 * 1024 * 1024
    # A folder becomes a hard disk. With more than this it gets one with
    # 512-byte sectors.
    SMALL_FOLDER, ROOM = 41_000_000, 4 << 20

    def command(self):
        return player.find()

    def refuses(self, job):
        if job.root:
            if job.platform != detect.PC98:
                return "%s is a PC-98, and this is a program for the IBM PC" \
                    % player.NAME
            if job.overlay:
                return ("%s needs a private copy of the whole folder, and "
                        "this title keeps only what has changed. --saves "
                        "copy makes a copy, which starts without the changes "
                        "that were kept so far" % player.NAME)
            return ""
        if job.starts == detect.NEEDS_DOS:
            return ("%s cannot start a program that is on a disk without "
                    "DOS. Copy the files of the disk into a folder and open "
                    "the program there: for folders it has a DOS of its own%s"
                    % (player.NAME, ". Or start it without \"--engine "
                       "pc98play\": DOSBox-X can start it from the disk"
                       if BY_NAME["dosbox-x"].command() else ""))
        if any(shape[0] * shape[1] * shape[2] * shape[3] > self.LARGEST
               for shape in job.shapes):
            return "%s takes hard disks up to 512 MB" % player.NAME
        if job.in_place:
            wrong = sorted(job.formats & self.CONVERTS)
            if wrong or job.several:
                return ("%s cannot save into %s. Start it without \"--saves "
                        "original\": then it uses a private copy" % (
                            player.NAME, "%s images" % ", ".join(wrong)
                            if wrong else "a file with several disks, such "
                            "as " + os.path.basename(job.several)))
        return self._formats(job)

    def machine(self, job):
        """The computer: the disk decides first, then the user's word.
        Returns (model, MHz or None, notes)."""
        named, notes = job.settings.get("machine", ""), []
        large = "This disk image" if any(
            shape[0] == 512 for shape in job.shapes) else ""
        folder = job.root if os.path.isdir(job.root) else job.source
        if folder and _disk_space(folder) + self.ROOM > self.SMALL_FOLDER:
            large = "This large folder"
        wanted = None if job.speed in self.MACHINE else \
            megahertz(job.speed, self)
        if named:
            if large and named not in self.CLASS_9821:
                notes.append("%s needs the PC-9821 class, so it will "
                             "probably not open with machine = %s, which was "
                             "chosen for this title" % (large, named))
            return named, wanted, notes
        if wanted is None:
            model = self.MACHINE[job.speed]
            if large and model not in self.CLASS_9821:
                model = "pc9821as"
        else:
            model, clock = min(
                (one for one in self.CLOCKS
                 if not large or one[0] in self.CLASS_9821),
                key=lambda one: abs(one[1] - wanted))
            if clock != wanted:
                notes.append("speed: %s MHz becomes %d MHz, the nearest that "
                             "pc98play has" % (job.speed, clock))
        if large:
            notes.append("%s needs the PC-9821 class." % large)
        return model, wanted, notes

    def plan(self, job):
        model, clock, notes = self.machine(job)
        view = self.view(job)
        out = {
            "format": 1,
            "title": {"id": job.title_id, "name": player.line(job.name),
                      "app_id": job.app_id},
            "title_folder": job.title_folder,
            "machine": {"model": model, "boot": "dos"},
            "sound": {"board": job.sound},
            "saves": "original" if job.in_place else "copy",
            "settings_file": os.path.join(job.folder, "changed.json"),
            "window": {"display": job.display, "drawing": job.drawing}}
        if clock is not None:
            out["machine"]["mhz"] = clock
        if job.control:
            out["control"] = {"socket": job.control}
        if job.root:
            self._folder(job, out)
        else:
            self._disks(job, out)
        try:
            for key, text in job.settings.items():
                player.put(out, player.SETTINGS[key],
                           player.value_of(key, text))
            out["machine"]["model"] = model
            for place, text in job.extras.items():
                player.put(out, place, player.raw_value(text))
        except ValueError as error:
            raise EngineError(str(error)) from None
        return Plan(self.name, [self.command() or self.name, "--job",
                                os.path.join(job.folder, "job.json")],
                    job.folder, {"job.json": json.dumps(out, indent=1)},
                    notes=notes + view.notes, view=view, explains=True)

    def add_notes(self, plan, notes):
        """They are shown in the window. It has room for three."""
        out = json.loads(plan.files["job.json"])
        out["notes"] = [player.line(note) for note in notes[:3]]
        plan.files["job.json"] = json.dumps(out, indent=1)

    def _folder(self, job, out):
        out["folder"] = job.root
        path, arguments = job.program, job.arguments.strip()
        if "\\" in path or re.search(r"[\x00-\x1f\x7f]", path + arguments):
            raise EngineError("cannot start a program with the name %r" % path)
        if len(arguments.encode("cp932", "replace")) > 126:
            raise EngineError("the arguments of the program are longer than "
                              "the 126 letters that DOS allows")
        # Its last words stay on the screen until a key is pressed.
        out["program"] = {"on": "folder", "path": path,
                          "arguments": arguments, "at_end": "wait"}

    def _disks(self, job, out):
        inserted = (job.drives or job.floppies)[:2]
        disks = []
        for path in job.floppies:
            disk = {"number": job.numbers[path], "file": path,
                    "label": player.line(job.labels.get(path, ""), "Disk")}
            if path in inserted:
                disk["drive"] = "fdd%d" % (inserted.index(path) + 1)
            disks.append(disk)
        if disks:
            out["floppies"] = disks
        if job.hard_disks:
            out["hard_disks"] = [
                {"file": path, "label": player.line(
                    job.labels.get(path, ""), "Disk"), "drive": drive}
                for path, drive in zip(job.hard_disks, ("hdd1", "hdd2"))]
        # A real PC-98 looks into the floppy drives first.
        starts = (detect.DOS, detect.LOADER)
        first = next((path for path in inserted
                      if job.boots.get(path) in starts), "")
        out["machine"]["boot"] = \
            "fdd%d" % (inserted.index(first) + 1) if first else \
            "hdd1" if job.hard_disks else "fdd1"

    def routes(self):
        return display.WAYLAND, display.X11

    def view(self, job):
        view = super().view(job)
        view.notes = []
        view.drawing_text = {
            "auto": "chosen by pc98play: Vulkan, OpenGL or the processor, "
                    "the first that works",
            "gpu": "Vulkan, as asked; if it does not work, OpenGL or the "
                   "processor",
            "opengl": "OpenGL, as asked; if it does not work, the processor",
            "software": "software, as asked"}[job.drawing]
        return view


def _disk_space(root):
    """How much room the files of a folder need on a DOS disk, in the largest
    units that such a disk can have."""
    unit, total = 16384, 0
    for folder, folders, files in os.walk(root):
        total += unit * len(folders)
        for name in files:
            with contextlib.suppress(OSError):
                size = os.path.getsize(os.path.join(folder, name))
                total += -(-size // unit) * unit
    return total


# --------------------------------------------------------- Neko Project II

class NekoProject(Engine):
    """xnp21kai and xnp2 read one settings file, given with --config, and
    keep fonts and saved states in the folder of that file."""

    SOUND = {"26k": "02", "86": "04", "86+26k": "06", "none": "00"}
    section = ""
    outline_font = False
    clock_key, own_example = "clk_mult", "clk_mult = 10"

    def own_speed(self, number):
        return str(max(1, min(255, int(number))))

    def clock(self, job):
        """(multiplier, notes)"""
        if job.speed in CLOCK:
            return CLOCK[job.speed], []
        wanted = megahertz(job.speed, self)
        steps = max(1, min(255, round(wanted / CLOCK_STEP)))
        return steps, [] if self.clock_key in job.extras else [
            "speed: %s MHz becomes %.1f MHz, the nearest that %s has"
            % (job.speed, steps * CLOCK_STEP, self.label)]

    def private_home(self, job):
        """Both programs also look for menu settings (`gtkrc`, `accels`)
        beside the user's own configuration, so point them elsewhere."""
        raise NotImplementedError

    def refuses(self, job):
        if job.root:
            return "%s starts disk images, not programs in a folder" \
                % self.label
        if job.starts == detect.NEEDS_DOS:
            return "%s has no DOS of its own, and these disks need one" \
                % self.label
        return self._formats(job)

    def plan(self, job):
        steps, notes = self.clock(job)
        settings = {
            "pc_model": "VX", "clk_base": "2457600",
            "clk_mult": str(steps),
            "ExMemory": "13", "SNDboard": self.SOUND[job.sound],
            "Seek_Snd": "false", "s_NOWAIT": "false", "e_resume": "false",
            "np2title": _window_title(job)}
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
        links, fonts = {}, {}
        bitmap = _first_file(FREE_FONTS)
        outline = _first_file(OUTLINE_FONTS) if self.outline_font else ""
        if bitmap:
            fonts["font.bmp"] = bitmap
        elif outline:
            links["default.ttf"] = outline
        else:
            notes.append("no Japanese font was found; text may be missing")
        view = self.view(job)
        # GTK's own options set what a task bar uses to find the icon.
        return Plan(self.name, [self.command() or self.programs[0],
                                "--name=" + job.app_id,
                                "--class=" + job.app_id,
                                "--config",
                                os.path.join(job.folder, "np2rc")] + inserted,
                    job.folder, {"np2rc": text}, links, fonts,
                    folders=["settings"], environment=self.private_home(job),
                    notes=notes + view.notes, view=view)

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

    def private_home(self, job):
        return {"XDG_CONFIG_HOME": os.path.join(job.folder, "settings")}


class Xnp2(NekoProject):
    name, label = "xnp2", "Neko Project II (xnp2)"
    programs = ("xnp2",)
    section = "NekoProjectII"
    formats = frozenset({"D88", "FDI", "HDM", "HDI", "NHD", "THD"})

    def private_home(self, job):
        # It only knows ~/.np2. Everything else that is found through the
        # home folder keeps its usual place.
        home = os.path.expanduser("~")
        kept = {"XDG_CONFIG_HOME": ".config", "XDG_DATA_HOME": ".local/share",
                "XDG_CACHE_HOME": ".cache", "XAUTHORITY": ".Xauthority",
                "GTK2_RC_FILES": ".gtkrc-2.0"}
        out = {"HOME": os.path.join(job.folder, "settings")}
        for name, place in kept.items():
            out[name] = os.environ.get(name) or os.path.join(home, place)
        return out


# ---------------------------------------------------------------- DOSBox-X

# The names that DOSBox-X 2026.12.01 found when each sign was tried.
_SIGNS = r"!#$&'()*0-9?@A-Z^_`a-z{}~-"
_DOS_FOLDER = re.compile(r"[%s]{1,8}(?:\.[%s]{1,3})?" % (_SIGNS, _SIGNS))
_SIGNS = r"+,;\[\]" + _SIGNS
_DOS_NAME = re.compile(r"[%s]{1,8}(?:\.[%s]{1,3})?" % (_SIGNS, _SIGNS))


class DosboxX(Engine):
    name, label = "dosbox-x", "DOSBox-X"
    programs = ("dosbox-x",)
    formats = frozenset({"D88", "FDI", "HDM", "NFD", "HDI", "NHD"})
    can_use_gpu = True
    BOARD = {"26k": "board26k", "86": "board86", "86+26k": "board86",
             "none": "off"}
    clock_key, own_example = "cpu.cycles", "cpu.cycles = fixed 20000"

    def own_speed(self, number):
        return "fixed %d" % max(100, min(1000000, int(number)))

    def clock(self, job):
        """(cycles in a millisecond, notes)"""
        if job.speed in CYCLES:
            return CYCLES[job.speed], []
        cycles = round(megahertz(job.speed, self) * CYCLES_PER_MHZ)
        return cycles, [] if self.clock_key in job.extras else [
            "speed: DOSBox-X has no clock in MHz. %s MHz becomes %d cycles, "
            "which is an estimate" % (job.speed, cycles)]

    def refuses(self, job):
        if not job.root and job.platform != detect.PC98:
            return "disk images are only started as PC-98 disks"
        return self._formats(job)

    def check_program(self, job):
        """In a folder names can be longer than DOS knows them, or hold other
        letters. DOSBox-X finds these only with settings that the user can
        write into the profile."""
        if not job.root or not job.program or \
                {"dos.lfn", "dos.ver"} & set(job.extras):
            return
        *folders, name = job.program.split("/")
        wrong = [one for one in folders if not _DOS_FOLDER.fullmatch(one)]
        if not _DOS_NAME.fullmatch(name):
            wrong.append(name)
        if wrong:
            raise EngineError(
                "DOSBox-X cannot start %s, because %r is no name that DOS "
                "knows. Such a name has up to 8 Latin letters or digits, and "
                "perhaps a dot and up to 3 more. Give this file or folder "
                "another name" % (job.program if folders else "this program",
                                  wrong[0]))

    def plan(self, job):
        pc98 = job.platform == detect.PC98
        cycles, notes = self.clock(job)
        view = self.view(job)
        swaps = len(job.floppies) > 1
        settings = {
            "sdl": {"showmenu": "true" if swaps else "false",
                    "output": "opengl" if view.gpu else "surface",
                    "titlebar": _window_title(job), "showbasic": "false"},
            "dosbox": {"machine": "pc98" if pc98 else "svga_s3",
                       "fastbioslogo": "true", "startbanner": "false",
                       "quit warning": "false", "memsize": "14",
                       "working directory option": "noprompt"},
            "cpu": {"cycles": "fixed %d" % cycles}}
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
                                 os.path.join(job.folder, "settings"),
                                 "SDL_VIDEO_X11_WMCLASS": job.app_id,
                                 "SDL_VIDEO_WAYLAND_WMCLASS": job.app_id},
                    folders=["settings"], notes=notes + view.notes, view=view)
        if view.route:
            plan.environment["SDL_VIDEODRIVER"] = view.route
        lines = self._disks(job) if not job.root else self._folder(job, plan)
        text += "[autoexec]\n@echo off\n" + "\n".join(lines) + "\n"
        plan.files["dosbox-x.conf"] = text
        return plan

    def routes(self):
        """The usual build uses SDL 1 and with it X11. A build with SDL 2
        can also open a Wayland window."""
        return (display.X11, display.WAYLAND) if _uses_sdl2(self.command()) \
            else (display.X11,)

    def _folder(self, job, plan):
        self.check_program(job)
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
                "menu Drive, A, Swap disk, or hold F12 and press O. "
                "Drive B: stays empty.")


def _uses_sdl2(program):
    try:
        with open(program, "rb") as handle:
            head = handle.read(1 << 20)        # library names are near the top
    except OSError:
        return False
    return b"libSDL2-2.0.so" in head


def _window_title(job):
    return re.sub(r"[\x00-\x1f]", " ", job.name)[:60].strip() or "PC-98"


def _start_lines(program, arguments):
    folder, _, name = program.replace("\\", "/").rpartition("/")
    for part in (folder, name, arguments):
        if re.search(r"[\x00-\x1f<>|%\"]", part):
            raise EngineError("cannot start a program with the name %r"
                              % program)
    lines = ["cd \\" + folder.replace("/", "\\")] if folder else []
    call = "call " if name.lower().endswith(".bat") else ""
    if name[:1] in ("#", "@", "["):       # a note, a switch or a section here
        name = ".\\" + name
    return lines + [(call + name + " " + arguments).rstrip(), "exit"]


# ------------------------------------------------------------------ Neetan

class Neetan(Engine):
    """Written from Neetan's documentation; it has never been run with it."""

    name, label = "neetan", "Neetan"
    programs = ("neetan",)
    formats = frozenset({"D88", "FDI", "HDM", "NFD", "HDI", "NHD", "THD"})
    tested = False
    can_use_gpu = True
    own_example = "machine = PC9821AP"
    MACHINE = {"slow": "PC9801VX", "normal": "PC9801RA", "fast": "PC9821AS"}
    # Its models with their clocks in MHz. Only the PC-9821 class takes hard
    # disk images with 512-byte sectors.
    CLOCKS = {"PC9801VX": 10, "PC9801RS": 16, "PC9801RA": 20, "PC9821AS": 33,
              "PC9821AP": 66}
    CLASS_9821 = ("PC9821AS", "PC9821AP")
    # Hard disks with 256-byte sectors: sectors, heads, cylinders.
    SIZES = {(33, 4, 153), (33, 4, 310), (33, 6, 310), (33, 8, 310),
             (33, 4, 615), (33, 6, 615), (33, 8, 615)}

    def refuses(self, job):
        if job.root:
            return "Neetan cannot open a folder as a drive"
        if job.starts == detect.NEEDS_DOS:
            return "starting a program on a disk without DOS is not set up " \
                   "for Neetan"
        return self._formats(job)

    def refuses_unasked(self, job):
        return "Neetan can change the layout of a hard disk image, so it is " \
            "only used for one with --engine neetan" if job.hard_disks else ""

    def may_rewrite(self, job):
        return bool(job.hard_disks)

    def machine(self, job):
        """The model, chosen by the disk image first and then by the speed.
        Returns (name, notes)."""
        named, notes = job.extras.get("machine", ""), []
        large = any(shape[0] == 512 for shape in job.shapes)
        if any(shape[0] != 512 and shape[1:] not in self.SIZES
               for shape in job.shapes):
            notes.append("Neetan is known to refuse hard disk images of this "
                         "size. Another emulator may open it")
        if large:
            notes.append("Neetan may move the contents of this hard disk "
                         "image to another layout, which other emulators may "
                         "then not start")
        if named:
            if large and named.upper() not in self.CLASS_9821:
                notes.append("this disk image needs the PC-9821 class; "
                             "machine = %s in the profile will probably not "
                             "open it" % named)
            return named, notes
        models = [name for name in self.CLOCKS
                  if not large or name in self.CLASS_9821]
        if job.speed in self.MACHINE:
            name = self.MACHINE[job.speed]
            if large:
                name = models[job.speed == "fast"]
        else:
            wanted = megahertz(job.speed, self)
            name = min(models, key=lambda one: abs(self.CLOCKS[one] - wanted))
            notes.append("speed: %s MHz becomes %d MHz, the nearest that "
                         "Neetan has" % (job.speed, self.CLOCKS[name]))
        if large:
            notes.append("this disk image needs the PC-9821 class, so the "
                         "machine is a %s with %d MHz"
                         % (name, self.CLOCKS[name]))
        return name, notes

    def plan(self, job):
        machine, notes = self.machine(job)
        options = {"machine": machine, "soundboard": job.sound}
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
                    notes=["the Neetan adapter is untested"] + notes,
                    view=self.view(job))

    def routes(self):
        return display.WAYLAND, display.X11

    def view(self, job):
        view = super().view(job)
        view.drawing_text = "chosen by Neetan itself (untested)"
        view.notes = []
        return view

    def disk_help(self, job):
        if len(job.floppies) < 2:
            return ""
        return "To change a disk: Right Ctrl+1 for drive 1, Right Ctrl+2 " \
               "for drive 2."


ENGINES = [Pc98Play(), Xnp21kai(), Xnp2(), Neetan(), DosboxX()]
BY_NAME = {engine.name: engine for engine in ENGINES}


def offered():
    """The engines that a user is told about. Everybody can install the other
    ones; pc98play is named only where it is."""
    return [engine for engine in ENGINES
            if engine.name != player.NAME or engine.command()]


def pick(job, wanted="", known=None):
    """The engine for a job. `wanted` is the user's own choice, `known` are
    the engines to choose from, the best one first."""
    if wanted:
        engine = BY_NAME.get(wanted)
        if engine not in offered():
            raise EngineError("unknown emulator '%s'; known: %s"
                              % (wanted, ", ".join(
                                  one.name for one in offered())))
        reason = engine.refuses(job)
        if reason:
            raise EngineError(reason)
        if not engine.command():
            raise EngineError("%s is not installed" % engine.label)
        return engine
    reasons = []
    for engine in known or offered():
        reason = engine.refuses(job) or engine.refuses_unasked(job)
        if not reason and engine.command():
            return engine
        reasons.append(reason or "%s could do it but is not installed"
                       % engine.label)
    if job.starts == detect.NEEDS_DOS and not job.root and not job.in_place:
        raise EngineError(
            "%s is on a disk without DOS, so it cannot start by itself. %s" % (
                job.program or "The program", _way_without_dos(job)))
    raise EngineError("no emulator can run this:\n  " + "\n  ".join(reasons))


def _way_without_dos(job):
    """What the user can do about a program on a disk without DOS."""
    dosbox = BY_NAME["dosbox-x"]
    folder = "copy the files of the disk into a folder and open the program " \
        "there"
    wrong = dosbox.refuses(job)
    if dosbox.command() and wrong:
        return "%s. What helps: %s" % (wrong, folder)
    install = "install DOSBox-X, which has a DOS of its own"
    if BY_NAME[player.NAME].command():
        return "There are two ways: %s; or %s" % (install, folder)
    if wrong:
        return "What helps: %s, %s" % (install, folder)
    return "What helps: %s" % install
