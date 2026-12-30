# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""The pc98run command."""

import argparse
import configparser
import os
import shlex
import signal
import subprocess
import sys
import time

from . import (__version__, ask, detect, display, engines, profiles, titles,
               workdir)

OK, FAILED, USAGE, NO_ANSWER, CANNOT = 0, 1, 2, 3, 4

BASIC_NOTE = ("This is a disk in N88-BASIC format. It may need the BASIC ROM "
              "of a real PC-98, which pc98run does not have. If the screen "
              "stays empty or asks \"How many files\", that is the reason.")


def parser():
    p = argparse.ArgumentParser(
        prog="pc98run", description="Open PC-98 disk images, DOS programs and "
        "folders in their own window.",
        epilog="Saves go into a private copy; the files you open are not "
               "changed unless you use --saves original.")
    p.add_argument("files", nargs="*", metavar="FILE",
                   help="disk images, one program (.EXE .COM .BAT) or one "
                        "folder")
    p.add_argument("--engine", choices=sorted(engines.BY_NAME),
                   help="use this emulator")
    p.add_argument("--platform", choices=profiles.CHOICES["platform"],
                   help="what the program was written for")
    p.add_argument("--start", metavar="PROGRAM",
                   help="the program to start, relative to the folder or disk")
    p.add_argument("--speed", help="slow, normal, fast or the engine's own "
                                   "number")
    p.add_argument("--sound", choices=profiles.CHOICES["sound"],
                   help="sound board")
    p.add_argument("--saves", choices=profiles.CHOICES["saves"],
                   help="where changes go: a private copy (the default for "
                        "most), an overlay over a folder, or the original")
    p.add_argument("--display", choices=profiles.CHOICES["display"],
                   help="use this display system instead of choosing one")
    p.add_argument("--drawing", choices=profiles.CHOICES["drawing"],
                   help="draw with the graphics driver or with the processor")
    p.add_argument("--drives", metavar="N[,N]",
                   help="numbers of the disks to insert at the start")
    p.add_argument("--no-siblings", action="store_true",
                   help="use only the disks named here")
    p.add_argument("--remember", action="store_true",
                   help="keep the options of this run in the title's profile")
    p.add_argument("--reset-saves", action="store_true",
                   help="start again from the originals; the old copy is kept "
                        "under another name")
    p.add_argument("--no-ask", action="store_true",
                   help="stop instead of asking a question")
    p.add_argument("--dry-run", action="store_true",
                   help="show what would be done and change nothing")
    p.add_argument("--info", action="store_true",
                   help="show what the files are, or without files the "
                        "display route and graphics driver of each emulator, "
                        "then stop")
    p.add_argument("--list-engines", action="store_true",
                   help="show the known emulators, then stop")
    p.add_argument("--version", action="version",
                   version="pc98run " + __version__)
    return p


def main(argv=None):
    options = parser().parse_args(argv)
    try:
        if options.list_engines:
            return list_engines()
        if options.info and not options.files:
            return show_display(options)
        if not options.files:
            parser().print_usage(sys.stderr)
            return USAGE
        if options.info:
            return show_info(options.files)
        return Run(options).go()
    except ask.NoAnswer as error:
        ask.tell("stopped, nothing was started: %s" % error)
        return NO_ANSWER
    except (titles.TitleError, engines.EngineError, workdir.WorkError,
            detect.ImageError, configparser.Error) as error:
        ask.tell(str(error))
        return CANNOT
    except OSError as error:
        ask.tell("%s" % error)
        return FAILED


def list_engines():
    for engine in engines.ENGINES:
        print("%-9s %-36s %s%s" % (
            engine.name, engine.label,
            engine.command() or "not installed",
            "" if engine.tested else "  (untested)"))
    return OK


def show_display(options):
    """Which way each emulator's window takes to the screen."""
    offered = display.session()
    common = profiles.common()
    print("session:       " + (", ".join(offered) or "none"))
    print("OpenGL driver: %s" % display.driver())
    for engine in engines.ENGINES:
        job = engines.Job(engine.name, "")
        job.display = options.display or common.get("display", "auto")
        job.drawing = options.drawing or common.get("drawing", "auto")
        print("\n%s%s" % (engine.label, "" if engine.command() else
                          " (not installed)"))
        try:
            view = engine.view(job)
        except engines.EngineError as error:
            print("  %s" % error)
            continue
        print("  display: " + view.route_text)
        print("  drawing: " + view.drawing_text)
    return OK


def show_info(files):
    status = OK
    for path in files:
        if os.path.isdir(path):
            title = titles.from_paths([path])
            print("%s: folder, %d programs" % (
                path, len(titles.program_files(path))))
            for report in title.reports:
                print("  %s" % os.path.basename(report.path))
            continue
        if path.lower().endswith(titles.PROGRAMS):
            report = detect.program(path)
            print("%s: %s (PC-98 %.1f, IBM PC %.1f points)" % (
                path, report.platform, report.pc98, report.ibmpc))
            for reason in report.reasons:
                print("  " + reason)
            continue
        try:
            report = detect.image(path)
        except detect.ImageError as error:
            print("%s: %s" % (path, error))
            status = CANNOT
            continue
        print("%s: %s %s%s" % (path, report.format, "hard disk"
                               if report.hard_disk else "floppy",
                               "" if report.certain else
                               " (recognised by size and name)"))
        for number, disk in enumerate(report.disks, 1):
            print("  disk %d: %s: %s" % (number, disk.start, disk.reason))
            if disk.command:
                print("    starts: " + disk.command)
            if disk.installer:
                print("    installer: " + disk.installer)
            if disk.basic:
                print("    N88-BASIC format")
        note = detect.install_note([report])
        if note:
            print("  " + note)
    return status


class Run:
    """One start of one title."""

    def __init__(self, options):
        self.options = options
        self.dry = options.dry_run
        self.title = titles.from_paths(options.files,
                                       not options.no_siblings)
        self.profile = profiles.load(self.title.title_id, self.title.source)
        self.common = profiles.common()
        self.work = workdir.Work(profiles.title_folder(self.profile.title_id))
        self.notes = list(self.title.notes)
        self.unsettled = []

    # ---- settings

    def setting(self, key, default=""):
        """Command line first, then the title's profile, then settings.ini,
        then the default."""
        value = getattr(self.options, key, None)
        if value:
            if self.options.remember:
                self.profile.set(key, value)
            return value
        value = self.profile.get(key) or self.common.get(key) or default
        allowed = profiles.CHOICES.get(key)
        if allowed and value and value not in allowed and key != "speed":
            raise engines.EngineError(
                "%s = %s in %s or settings.ini is not known; use one of: %s"
                % (key, value, self.profile.path, ", ".join(allowed)))
        return value

    def question(self, text, choices):
        if self.dry:
            self.unsettled.append("would ask: " + text + " [" +
                                  " / ".join(choices[:12]) + "]")
            return 0
        if self.options.no_ask:
            raise ask.NoAnswer(text)
        return ask.choose(self.title.name, text, choices)

    # ---- the steps

    def go(self):
        job = engines.Job(self.title.name, "")
        job.speed = self.setting("speed", "normal")
        job.sound = self.setting("sound", "86")
        job.display = self.setting("display", "auto")
        job.drawing = self.setting("drawing", "auto")
        if self.title.root:
            self.choose_program(job)
            self.choose_platform(job)
        else:
            self.look_at_disks(job)
        saves = self.setting("saves", "auto")
        if not self.dry:
            self.work.lock()
        if self.options.reset_saves:
            self.reset()
        steps = self.prepare_folder(job, saves) if self.title.root else \
            self.prepare_disks(job, saves)
        engine = engines.pick(job, self.setting("engine"))
        job.folder = os.path.join(self.work.folder, "engine-" + engine.name)
        job.extras = self.profile.extras(engine.name)
        if not self.title.root and saves == "original":
            self.link_originals(job)
        plan = engine.plan(job)
        plan.links.update(getattr(self, "links", {}))
        self.notes += plan.notes
        help_text = engine.disk_help(job)
        if help_text:
            self.notes.append("%d disks: %s" % (len(job.floppies), help_text))
        if self.dry:
            return self.show(plan, engine, steps, job)
        if not plan.view.route:
            raise engines.EngineError("no window can be opened. Display: "
                                      + plan.view.route_text)
        for step in steps:
            step[1]()
        plan.write()
        self.remember_title()
        for note in self.notes:
            ask.tell(note)
        return self.launch(plan)

    def reset(self):
        if self.dry:
            self.notes.append("would put the old working copy aside")
            return
        for path in self.work.put_aside():
            self.notes.append("the old copy is now " + path)

    def choose_program(self, job):
        title = self.title
        files = titles.program_files(title.root)
        wanted = self.options.start or title.program or \
            self.profile.get("start")
        if wanted:
            name, arguments = titles._split_command(wanted) \
                if self.options.start or not title.program else (wanted, "")
            found = titles._look_up(name, files)
            if not found:
                raise titles.TitleError("%s is not in %s" % (wanted,
                                                             title.root))
            job.program, job.arguments = found, arguments
            if self.options.start and self.options.remember:
                self.profile.set("start", wanted)
            return
        self.pick_program(job, files, titles.folder_command(title.root))

    def pick_program(self, job, files, command):
        name, arguments, why = titles.suggest(files, command, self.title.name)
        if name:
            job.program, job.arguments = name, arguments
            self.notes.append("starting %s, because %s" % (name, why))
            return
        if not why:
            raise titles.TitleError("no program to start was found")
        number = self.question("Which program starts this title?", why)
        job.program = why[number]
        self.profile.set("start", job.program)

    def choose_platform(self, job):
        path = os.path.join(self.title.root, job.program)
        report = detect.program(path)
        if report.platform == detect.WINDOWS:
            raise titles.TitleError("%s is a Windows program. Open it with "
                                    "Wine; pc98run does not run Windows "
                                    "programs." % job.program)
        if report.platform == detect.NOT_A_PROGRAM:
            raise titles.TitleError("%s is not a DOS program" % job.program)
        known = self.options.platform or \
            self.profile.get(job.program, section="programs")
        if self.options.platform and self.options.remember:
            self.profile.set(job.program, known, "programs")
        if known not in (detect.PC98, detect.IBMPC):
            known = report.platform
        if known == detect.UNKNOWN:
            number = self.question(
                "%s: is this a PC-98 program or an IBM PC program? The file "
                "itself does not show it clearly. The answer is remembered."
                % job.program, ["PC-98", "IBM PC"])
            known = (detect.PC98, detect.IBMPC)[number]
            self.profile.set(job.program, known, "programs")
        job.platform = known

    def look_at_disks(self, job):
        title = self.title
        disks = [disk for report in title.reports for disk in report.disks]
        foreign = [disk for disk in disks if disk.foreign]
        if len(foreign) == len(disks):
            raise titles.TitleError("this is " + foreign[0].reason)
        job.starts = title.starts
        note = detect.install_note(title.reports)
        if note:
            self.notes.append(note)
        first = title.reports[0].disks[0]
        if first.basic and first.start == detect.LOADER:
            self.notes.append(BASIC_NOTE)
        if job.starts == detect.DATA:
            self.notes.append("None of these disks starts by itself. Open "
                              "the first disk of the title as well.")
        if job.starts == detect.NEEDS_DOS:
            self.choose_from_disk(job)

    def choose_from_disk(self, job):
        """Files on a disk without DOS: DOSBox-X has a DOS of its own."""
        reports = self.title.reports
        for position, report in enumerate(reports):
            disk = report.disks[0]
            programs = [name for name in disk.names
                        if name.lower().endswith(titles.PROGRAMS)]
            if not programs:
                continue
            if position and not report.hard_disk:
                reports.insert(0, reports.pop(position))
            wanted = self.options.start or self.profile.get("start")
            if wanted:
                name, job.arguments = titles._split_command(wanted)
                job.program = titles._look_up(name, programs)
                if not job.program:
                    raise titles.TitleError("%s is not on the disk" % wanted)
                return
            self.pick_program(job, programs, disk.command)
            return
        raise titles.TitleError("these disks do not start by themselves and "
                                "hold no program that could be started")

    # ---- working copies

    def prepare_disks(self, job, saves):
        if saves == "overlay":
            raise engines.EngineError("an overlay is only possible for a "
                                      "folder; use --saves copy")
        reports = self.title.reports
        items, notes = workdir.plan_images(reports, self.work.media,
                                           saves == "original")
        self.notes += notes
        self.items = items
        endings = {".hdm": "HDM"}
        by_path = {report.path: report for report in reports}
        for item in items:
            report = by_path[item.source]
            ending = os.path.splitext(item.target)[1]
            job.formats.add(endings.get(ending, report.format))
            (job.hard_disks if report.hard_disk else job.floppies).append(
                item.target)
        self.choose_drives(job)
        if saves == "original":
            self.notes.append("changes go into the original disk images")
            return []
        sources = [report.path for report in reports]
        for path in self.work.changed_sources(sources):
            self.notes.append(
                "%s changed after your working copy was made; the copy is "
                "still used. --reset-saves takes the new one"
                % os.path.basename(path))
        text = "\n".join("copy%s\n     %s\n  to %s" % (
            " (as plain sectors)" if item.convert else "", item.source,
            item.target) for item in items
            if not os.path.exists(item.target))
        return [(text or "use the working copy in %s" % self.work.media,
                 lambda: self.work.copy_images(items))]

    def choose_drives(self, job):
        wanted = self.setting("drives")
        if not wanted:
            return
        try:
            numbers = [int(part) for part in wanted.split(",")]
            if not 1 <= len(numbers) <= 2 or min(numbers) < 1:
                raise ValueError
            job.drives = [job.floppies[number - 1] for number in numbers]
        except (ValueError, IndexError):
            raise engines.EngineError(
                "drives must be one or two disk numbers from 1 to %d, such "
                "as 1,2" % len(job.floppies)) from None

    def link_originals(self, job):
        """Give each original a link with the ending that fits its content."""
        self.links, moved = {}, {}
        for item in self.items:
            name = os.path.join("original", os.path.basename(item.target))
            self.links[name] = item.source
            moved[item.target] = os.path.join(job.folder, name)
        for group in (job.floppies, job.hard_disks, job.drives):
            group[:] = [moved[path] for path in group]

    def prepare_folder(self, job, saves):
        root = self.title.root
        copy = os.path.join(self.work.folder, "drive_c")
        overlay = os.path.join(self.work.folder, "overlay")
        if saves == "auto":
            if os.path.isdir(copy):
                saves = "copy"
            elif os.path.isdir(overlay) or not workdir.fits_copy(root):
                saves = "overlay"
            else:
                saves = "copy"
        if saves == "original":
            job.root = root
            self.notes.append("changes go into the original folder")
            return []
        if saves == "overlay":
            job.root, job.overlay = root, overlay
            return [("keep changes to %s in %s" % (root, overlay),
                     lambda: os.makedirs(overlay, exist_ok=True))]
        job.root = copy
        return [("use the working copy %s" % copy if os.path.isdir(copy)
                 else "copy the folder\n     %s\n  to %s" % (root, copy),
                 lambda: self.work.copy_folder(root, copy))]

    def remember_title(self):
        self.profile.set("name", self.title.name, "title")
        self.profile.set("source", self.title.source, "title")
        self.profile.save()

    # ---- the end

    def show(self, plan, engine, steps, job):
        print("title:   %s" % self.title.name)
        print("profile: %s%s" % (self.profile.path, "" if os.path.exists(
            self.profile.path) else " (not written yet)"))
        print("engine:  %s%s" % (engine.label, "" if engine.command()
                                 else " (not installed)"))
        for number, path in enumerate(job.floppies, 1):
            print("disk %d:  %s" % (number, os.path.basename(path)))
        if job.root:
            print("starts:  %s %s (%s)" % (job.program, job.arguments,
                                           job.platform))
        for text, _ in steps:
            print("step:    " + text)
        for name, target in plan.links.items():
            print("link:    %s -> %s" % (name, target))
        for name, source in plan.fonts.items():
            print("font:    %s from %s" % (name, source))
        for key, value in plan.environment.items():
            print("setting: %s=%s" % (key, value))
        print("display: " + plan.view.route_text)
        print("drawing: " + plan.view.drawing_text)
        print("command: " + shlex.join(plan.command))
        for name, text in plan.files.items():
            print("\n--- %s\n%s" % (os.path.join(plan.folder, name),
                                    text.rstrip()))
        print()
        for note in self.notes + self.unsettled:
            print("note:    " + note)
        return OK

    def launch(self, plan):
        started = time.monotonic()
        process = subprocess.Popen(plan.command, cwd=plan.folder,
                                   env=plan.full_environment(),
                                   stdin=subprocess.DEVNULL)

        def stop(_signal, _frame):
            process.terminate()

        for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(number, stop)
        code = process.wait()
        if code > 0 and time.monotonic() - started < 5:
            ask.tell("the emulator stopped at once (code %d); try another "
                     "one with --engine" % code)
            return FAILED
        return OK
