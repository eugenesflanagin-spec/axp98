# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""The pc98run command."""

import argparse
import configparser
import contextlib
import dataclasses
import errno
import io
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time

from . import (__version__, ask, detect, display, engines, folders, images,
               library, manifest, menu, player, profiles, titles, workdir)

OK, FAILED, USAGE, NO_ANSWER, CANNOT = 0, 1, 2, 3, 4

BASIC_NOTE = ("This is a disk in N88-BASIC format. It may need the BASIC ROM "
              "of a real PC-98, which pc98run does not have. If the screen "
              "stays empty or asks \"How many files\", that is the reason.")


def parser():
    has_player = bool(player.find())
    p = argparse.ArgumentParser(
        prog="pc98run", description="Open PC-98 disk images, DOS programs and "
        "folders in their own window.",
        epilog="Saves go into a private copy; the files you open are not "
               "changed unless you use --saves original.")
    p.add_argument("files", nargs="*", metavar="FILE",
                   help="disk images, one program (.EXE .COM .BAT) or one "
                        "folder")
    p.add_argument("--engine", choices=sorted(
        engine.name for engine in engines.offered()),
                   help="use this emulator")
    p.add_argument("--platform", choices=profiles.CHOICES["platform"],
                   help="what the program was written for")
    p.add_argument("--start", metavar="PROGRAM",
                   help="the program to start, relative to the folder or disk")
    p.add_argument("--speed", help="slow, normal, fast or a number of MHz")
    p.add_argument("--sound", choices=profiles.CHOICES["sound"],
                   help="sound board")
    p.add_argument("--saves", choices=profiles.CHOICES["saves"],
                   help="where changes go: a private copy (the default for "
                        "most), an overlay over a folder, or the original")
    p.add_argument("--display", choices=profiles.CHOICES["display"],
                   help="use this display system instead of choosing one")
    p.add_argument("--drawing", choices=[
        way for way in profiles.CHOICES["drawing"]
        if has_player or way != "opengl"],      # the others mean gpu by it
                   help="draw with the graphics driver or with the processor")
    p.add_argument("--drives", metavar="N[,N]",
                   help="numbers of the disks to insert at the start")
    p.set_defaults(sets=[], control=False)
    if has_player:
        _add_player_options(p)
    p.add_argument("--no-siblings", action="store_true",
                   help="use only the disks named here")
    p.add_argument("--remember", action="store_true",
                   help="keep the options of this run in the title's profile")
    p.add_argument("--reset-saves", action="store_true",
                   help="start again from the originals; the old copy is kept "
                        "under another name")
    p.add_argument("--choose-saves", action="store_true",
                   help="ask which saves belong to these disks, also when "
                        "that was answered before")
    p.add_argument("--no-ask", action="store_true",
                   help="never ask: stop, or give the disks saves of their "
                        "own when only the title is in question")
    p.add_argument("--add", action="store_true",
                   help="put the title into the menu of the desktop without "
                        "starting it")
    p.add_argument("--entry", metavar="ID",
                   help="start the title of a menu entry")
    p.add_argument("--uninstall", action="store_true",
                   help="with --entry: take the title away; its saves are "
                        "kept")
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


def _add_player_options(p):
    """They mean something only where pc98play is installed."""
    p.add_argument("--set", metavar="KEY=VALUE", action="append",
                   type=_setting, dest="sets",
                   help="another setting of pc98play, for example scale=3; "
                        "the keys are: %s" % ", ".join(sorted(
                            player.SETTINGS)))
    p.add_argument("--control", action="store_true",
                   help="for tests and tools: let pc98play open a control "
                        "socket, and print its path")


def _setting(text):
    """KEY=VALUE. A key with a dot goes into the job file as it is."""
    key, equals, value = text.partition("=")
    key, value = key.strip(), value.strip()
    if not equals or not value:
        raise argparse.ArgumentTypeError("write it as KEY=VALUE")
    if key not in player.SETTINGS and "." not in key:
        raise argparse.ArgumentTypeError("%s is not known; use one of: %s" % (
            key, ", ".join(sorted(player.SETTINGS))))
    allowed = profiles.CHOICES.get(key)
    if allowed and value not in allowed:
        raise argparse.ArgumentTypeError("%s can be: %s" % (
            key, ", ".join(allowed)))
    return key, value


def main(argv=None):
    options = parser().parse_args(argv)
    # A window with a message waits for somebody who reads it.
    may_wait = not (options.dry_run or options.no_ask or options.info)
    try:
        if options.list_engines:
            return list_engines()
        if options.info and not options.files:
            return show_display(options)
        if bool(options.files) == bool(options.entry) or \
                options.uninstall and not options.entry:
            parser().print_usage(sys.stderr)
            return USAGE
        if options.uninstall:
            menu.uninstall(options)
            return OK
        if options.info:
            return show_info(options.files)
        try:
            run = Run(options)
        except LookupError:
            menu.gone(options)
            return CANNOT
        try:
            return run.go()
        finally:
            run.close()
    except ask.NoAnswer as error:
        ask.tell("stopped, nothing was started: %s" % error)
        return NO_ANSWER
    except (titles.TitleError, engines.EngineError, workdir.WorkError,
            detect.ImageError, player.PlayerError,
            configparser.Error) as error:
        ask.stop(str(error), may_wait)
        return CANNOT
    except NotStarted as error:
        ask.stop("%s. Nothing was started, and no save was changed" % error,
                 may_wait)
        return FAILED
    except OSError as error:
        ask.stop(system_text(error), may_wait)
        return FAILED


class NotStarted(Exception):
    """The system refused something that the start needs."""


def system_text(error):
    """What the system refused, in plain words and with the place."""
    own = [os.path.abspath(path) for path in (
        profiles.data_home(), profiles.config_home())]
    place = error.filename or ""
    if isinstance(place, bytes):
        place = os.fsdecode(place)
    if error.errno in workdir.NO_ROOM:
        # The system does not say where: it is the fuller one of these.
        return "there is no room left on the drive that holds %s. Make " \
            "room there and try again" % (min(own, key=_room))
    if error.errno == errno.EROFS:
        return "the drive that holds %s can only be read at the moment" % (
            os.path.dirname(place) or own[0])
    if error.errno in (errno.EACCES, errno.EPERM) and os.path.isabs(place):
        if any(os.path.commonpath([one, place]) == one or
               os.path.commonpath([one, place]) == place for one in own):
            return "pc98run may not write in %s. Look at the rights of " \
                "that folder" % os.path.dirname(place)
        return "pc98run may not open %s" % place
    return "%s" % error


def _room(path):
    """How many bytes are free where this folder is or will be."""
    while not os.path.exists(path) and path != os.path.dirname(path):
        path = os.path.dirname(path)
    with contextlib.suppress(OSError):
        info = os.statvfs(path)
        return info.f_bavail * info.f_frsize
    return 0


def list_engines():
    for engine in engines.offered():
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
    for engine in engines.offered():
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
        self.entry = menu.Entry(options)
        self.opened = []                 # its disks, see manifest.Opened
        self.manifest = None
        self.folder = None               # the same for a folder, folders.py
        if options.entry:
            self.title, known, self.opened = menu.open_title(options)
            if self.title.root:
                self.folder = known
            else:
                self.manifest = known
        else:
            self.title = titles.from_paths(options.files,
                                           not options.no_siblings)
        self.common = profiles.common()
        self.sets = dict(options.sets)
        self.notes = list(self.title.notes)
        self.unsettled = []
        self.is_new = False              # a title that was never started
        self.profile = self.work = self.look = None
        self.in_place = False            # the title changes its own files
        self.before = None               # the manifest before --reset-saves
        self.numbers = {}                # private copy -> number of the disk
        self.links = {}
        self.fresh = set()               # private copies that this run makes

    def close(self):
        if self.work:
            self.work.unlock()

    # ---- which title is it?

    def open_title(self):
        """Find the title's profile and folder, and lock the folder."""
        answers, again = {}, self.options.choose_saves
        if self.title.root:
            self.look = folders.Look(self.title.root)
        elif not self.manifest:
            self.opened = manifest.look(self.title.reports)
        known = self.manifest or self.folder
        if known:                        # the menu entry says which title
            self.profile = profiles.Profile(known.title_id)
            self.work = workdir.Work(known.folder)
            if not self.dry:
                self.work.lock()
        while not self.profile:
            try:
                with contextlib.nullcontext() if self.dry else \
                        library.short_lock():
                    self.take_title(folders.find(
                        self.title, self.look, answers, again)
                        if self.look else library.find(
                            self.title.name, self.opened, answers, again,
                            self.options.reset_saves, self.dry,
                            self.options.entry and menu.title_id_of(
                                self.options.entry)))
            except library.Question as asked:
                # Nothing is locked while a person thinks.
                answers[asked.key] = self.answer(asked)

    def answer(self, asked):
        try:
            return self.question(asked.text, asked.choices)
        except ask.Cancelled:
            raise
        except ask.NoAnswer:
            if asked.can_wait:
                return library.NOBODY
            raise

    def take_title(self, found):
        self.work, self.is_new = workdir.Work(found.title.folder), \
            found.is_new
        if not self.dry:
            self.work.lock()
            for source, target in found.asides:
                if os.path.lexists(target):
                    raise workdir.WorkError("%s is in the way" % target)
                os.rename(source, target)
            if self.options.reset_saves and not self.look and not self.is_new:
                self.before = self.work.read(manifest.NAME)
            found.title.save()
        if self.look:
            self.folder = found.title
        else:
            self.manifest = found.title
        self.notes += found.notes
        self.profile = profiles.Profile(found.title.title_id)

    # ---- settings

    def setting(self, key, default=""):
        """Command line first, then the title's profile, then settings.ini,
        then the default."""
        value = getattr(self.options, key, None) or self.sets.get(key)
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

    def question(self, text, choices, way=""):
        """`way`: the option that answers it without a question."""
        shown = "%s [%s%s]" % (text, " / ".join(choices[:12]), " / and %d more"
                               % (len(choices) - 12)
                               if len(choices) > 12 else "")
        if self.dry:
            self.unsettled.append("would ask: " + shown)
            return 0
        try:
            if self.options.no_ask:
                raise ask.NoAnswer(text)
            return ask.choose(self.title.name, text, choices)
        except ask.Cancelled:
            raise
        except ask.NoAnswer:
            raise ask.NoAnswer(shown + way) from None

    # ---- the steps

    def go(self):
        if not self.title.root:
            self.refuse_other_computers()
        try:
            self.open_title()
            self.take_changes()
            job, engine, steps, plan = self.prepare()
            if self.dry:
                return self.show(plan, engine, steps, job)
            if not plan.view.route and not self.options.add:
                raise engines.EngineError("no window can be opened. Display: "
                                          + plan.view.route_text)
            for step in steps:
                step[1]()
            if engine.name == player.NAME:
                plan = self.settle_for_player(job, engine)
            self.remember_title(engine, job)
            plan.write()
            # A start that is refused before this leaves `own` as it was.
            (self.manifest or self.folder).save()
        except BaseException as error:
            if self.work and not self.dry:
                self.undo()
            if isinstance(error, OSError):
                raise NotStarted(system_text(error)) from error
            raise
        for note in self.notes:
            ask.tell(note, only_print=engine.name == player.NAME)
        if self.options.add:
            return OK if self.entry.add() else FAILED
        try:
            return self.launch(plan, engine)
        finally:
            if job.control:
                player.remove_socket(job.control)

    def undo(self):
        """Nothing was started: take away the private copies that this start
        has made. They hold no saves, and the drive may be full."""
        for path in self.fresh:
            with contextlib.suppress(OSError):
                if os.path.isdir(path):
                    shutil.rmtree(path)
                elif path.startswith(self.work.folder + os.sep):
                    os.unlink(path)
        for path in self.work.take_back():
            ask.tell("the old copy is now " + path)
        if self.before is not None:
            with contextlib.suppress(OSError):
                profiles.write_whole(os.path.join(
                    self.work.folder, manifest.NAME), self.before)
        if self.is_new:
            self.work.discard()

    def prepare(self):
        """Settle everything before the first file is written."""
        job = engines.Job(self.title.name, "")
        job.sound = self.setting("sound", "86")
        job.display = self.setting("display", "auto")
        job.drawing = self.setting("drawing", "auto")
        if self.title.root:
            self.choose_program(job)
            self.choose_platform(job)
        else:
            self.look_at_disks(job)
        job.title_id, job.title_folder = self.profile.title_id, \
            self.work.folder
        self.entry.settle(self.title, job)
        saves = self.setting("saves", "auto")
        if saves == "original" and not self.may_change_originals(job):
            saves = "auto"
        if self.options.reset_saves:
            self.reset()
        steps = self.prepare_folder(job, saves) if self.title.root else \
            self.prepare_disks(job, saves)
        engine = engines.pick(job, self.setting("engine"))
        job.folder = os.path.join(self.work.folder, "engine-" + engine.name)
        self.set_speed(job, engine)
        self.set_player(job, engine)
        if engine.name == player.NAME and not job.in_place:
            wrong = sorted(job.formats & engine.CONVERTS)
            if wrong:
                steps.append((
                    "put the copies of %s images into a form that pc98play "
                    "can save into" % ", ".join(wrong), lambda: None))
        if not self.title.root and saves == "original":
            self.link_originals(job, engine)
        elif engine.may_rewrite(job) and self.profile.get(
                "last_engine", section="state") != engine.name:
            steps += [self.keep_before(path, engine)
                      for path in job.hard_disks if os.path.exists(path)]
        plan = engine.plan(job)
        plan.links.update(self.links)
        self.notes += plan.notes
        help_text = engine.disk_help(job)
        if help_text:
            self.notes.append("%d disks: %s" % (len(job.floppies), help_text))
        return job, engine, steps, plan

    def set_player(self, job, engine):
        """The settings that only pc98play has. For another emulator they mean
        nothing, so a strange value must not stop the title."""
        for key in player.SETTINGS:
            if engine.name != player.NAME and key not in self.sets:
                continue
            value = self.setting(key)
            if value:
                job.settings[key] = value
        for key in [key for key in self.sets if "." in key]:
            job.extras[key] = self.sets[key]
            if self.options.remember:
                self.profile.set(key, self.sets[key], player.NAME)
        before = self.profile.get("last_engine", section="state")
        if engine.name != player.NAME:
            if self.sets:
                self.notes.append("%s does not use: %s" % (
                    engine.label, ", ".join(sorted(self.sets))))
            if self.options.control:
                self.notes.append("--control works only with pc98play")
        elif before in engines.BY_NAME and before != engine.name and \
                not self.setting("engine"):
            self.notes.insert(0, "This title now runs in pc98play, with the "
                              "same saves. To go back: --engine %s --remember"
                              % before)

    def settle_for_player(self, job, engine):
        """What can only be settled when the private copies are there. The
        notes are shown in the window of pc98play."""
        if not job.root and not job.in_place:
            self.convert_copies(job)
        if self.options.control:
            job.control = player.new_socket(job.title_id)
            print("pc98run: control socket: " + job.control, file=sys.stderr)
        plan = engine.plan(job)
        engine.add_notes(plan, self.notes)
        return plan

    def convert_copies(self, job):
        """pc98play saves into a few common kinds of image. A copy of another
        kind is put into one of these. The other emulators can open them as
        well, so all go on using the same saves."""
        came_from_other = self.profile.get(
            "last_engine", section="state") != player.NAME
        temporary = os.path.join(self.work.folder, ".converted")
        moved = {}
        try:
            self.convert_each(job, temporary, came_from_other, moved)
        finally:
            _unlink_forms(temporary)
        self.move_paths(job, moved)

    def convert_each(self, job, temporary, came_from_other, moved):
        for path in job.floppies + job.hard_disks:
            if path in job.hard_disks and not came_from_other and \
                    path not in self.fresh and \
                    path.lower().endswith((".hdi", ".nhd")):
                continue                 # it was looked at, and can be large
            _unlink_forms(temporary)
            try:
                ending = player.convert(path, temporary)
            except player.PlayerError as error:
                raise engines.EngineError("%s cannot use %s: %s" % (
                    player.NAME, os.path.basename(path), error)) from None
            if not ending:
                continue
            is_fresh = path in self.fresh
            keep = "" if is_fresh else os.path.join(
                self.work.media, workdir.dated_name(
                    self.work.media, os.path.basename(path),
                    "before-" + player.NAME))
            moved[path] = self.manifest.exchange(path, temporary + ending,
                                                 ending, keep)
            if keep:
                self.notes.append("the copy of a disk was put into another "
                                  "form; the old file is now " + keep)
            if is_fresh:
                self.fresh = self.fresh - {path} | {moved[path]}

    def take_changes(self):
        """What the user changed in the window of pc98play becomes part of
        the profile. After a forced end that happens at the next start."""
        path = os.path.join(self.work.folder, "engine-" + player.NAME,
                            "changed.json")
        changed = player.read_changed(path)
        for key, value in changed.items():
            if value in profiles.CHOICES.get(key, (value,)):
                with contextlib.suppress(ValueError):
                    player.value_of(key, value)
                    self.profile.set(key, value)
        if changed and not self.dry:
            self.profile.save()
            os.unlink(path)

    def set_speed(self, job, engine):
        """The speed, and the user's own entries for this engine."""
        self.move_old_speed(job, engine)
        job.speed = self.setting("speed", "normal")
        job.extras = self.profile.extras(engine.name)
        if self.options.speed and engine.clock_key in job.extras:
            self.notes.append("--speed is used instead of %s = %s, which the "
                              "profile has for %s" % (
                                  engine.clock_key, job.extras.pop(
                                      engine.clock_key), engine.label))
            if self.options.remember:
                self.profile.remove(engine.clock_key, engine.name)

    def move_old_speed(self, job, engine):
        """In version 0.1.0 a number in `speed` was the emulator's own, not
        MHz. It goes into the section of that emulator, once."""
        old = self.profile.get("speed")
        if not old.isdecimal() or self.profile.get("format", section="title"):
            return
        with contextlib.suppress(engines.EngineError):
            engine = engines.pick(job, self.profile.get("engine") or
                                  self.common.get("engine", ""),
                                  [one for one in engines.ENGINES
                                   if one.name != player.NAME])
        self.profile.remove("speed")
        if engine.clock_key and engine.clock_key not in \
                self.profile.extras(engine.name):
            self.profile.set(engine.clock_key, engine.own_speed(old),
                             engine.name)
        self.profile.set("format", profiles.FORMAT, "title")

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
            found, arguments = titles._look_up(wanted, files), ""
            if not found and (self.options.start or not title.program):
                name, arguments = titles._split_command(wanted)
                found = titles._look_up(name, files)
            if not found:
                raise titles.TitleError("%s is not in %s" % (
                    profiles.shown(wanted), title.root))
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
        self.refuse_before_a_question(job)
        number = self.question("Which program starts this title?", why,
                               ". The option --start names one: --start=%s"
                               % shlex.quote(why[0]))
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
            self.refuse_before_a_question(job)
            number = self.question(
                "%s: is this a PC-98 program or an IBM PC program? The file "
                "itself does not show it clearly. The answer is remembered."
                % job.program, ["PC-98", "IBM PC"],
                ". The option --platform answers it: pc98 or ibmpc")
            known = (detect.PC98, detect.IBMPC)[number]
            self.profile.set(job.program, known, "programs")
        job.platform = known

    def refuse_before_a_question(self, job,
                                 platforms=(detect.IBMPC, detect.PC98)):
        """Nobody is asked when no answer can lead to a start, for example
        because no emulator is installed."""
        wanted = self.setting("engine")
        hard = [disk for disk in self.opened if disk.shape]
        for platform in platforms:
            try:
                trial = dataclasses.replace(
                    job, root=self.title.root, platform=platform,
                    formats={images.BY_ENDING.get(
                        os.path.splitext(disk.line["file"])[1],
                        disk.report.format) for disk in self.opened},
                    hard_disks=[disk.path for disk in hard],
                    shapes=[disk.shape for disk in hard])
                engine = engines.pick(trial, wanted)
                trial.extras = self.profile.extras(engine.name)
                engine.check_program(trial)
                return
            except engines.EngineError as error:
                why = error
        raise why

    def refuse_other_computers(self):
        disks = [disk for report in self.title.reports
                 for disk in report.disks]
        if all(disk.foreign for disk in disks):
            raise titles.TitleError("this is " + disks[0].reason)

    def look_at_disks(self, job):
        title = self.title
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
        elif self.options.start:
            self.notes.append(
                "%s cannot be started directly, because this disk starts by "
                "itself. If it leads to the prompt of DOS, type the name of "
                "the program there" % self.options.start)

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
                    raise titles.TitleError("%s is not on the disk" %
                                            profiles.shown(wanted))
                return
            self.pick_program(job, programs, disk.command)
            return
        raise titles.TitleError("these disks do not start by themselves and "
                                "hold no program that could be started")

    # ---- working copies

    def may_change_originals(self, job):
        """`saves = original` in the profile of a title means the disks or
        the folder in its list `own`. Only the user puts them there, all of
        one start, by --saves original or a Yes in have_moved(). Its entry
        does not."""
        title, files = (self.folder, [self.look.root]) if self.look else (
            self.manifest, [report.path for report in self.title.reports])
        other = [path for path in files if not title.owns(path)]
        if (other or not self.options.entry) and profiles.wants_originals(
                self.options) or self.have_moved(title, job):
            if len(files) < len(title.own):
                self.notes.append(
                    "this title %s into fewer files than before: %s. If you "
                    "want all of them, start them together once with --saves "
                    "original" % ("would save" if self.dry else "now saves",
                                  _first(files)))
            title.data["own"] = files
        elif other and (title.own or self.profile.get("saves") == "original"):
            text = "%(path)s is not %(one)s that this title saves into: " \
                "%(own)s. So" if title.own else "pc98run does not know into " \
                "which %(disks)s this title saves, so"
            self.notes.append((
                text + " %(yours)s changed, and %(copy)s is used, which can "
                "hold older saves. To let the title save into your %(disks)s, "
                "start %(them)s once with --saves original") % {
                    **title.WORDS, "path": other[0],
                    "own": _first(title.own or other)})
            return False
        return True

    def have_moved(self, title, job):
        """Nothing of the list is left: then only the user knows whether these
        are the same disks or a backup. --add starts nothing, asks nothing."""
        if not title.own or self.options.add or \
                any(map(os.path.exists, title.own)):
            return False
        self.refuse_before_a_question(job, [job.platform])
        words = {**title.WORDS, "own": _first(title.own)}
        # kdialog and zenity do not break long lines.
        return self.answer(library.Question("moved", (
            "The %(disks)s that this title saves into %(are)s not at "
            "%(their)s place:\n%(own)s\nHave you moved %(them)s, and %(are)s "
            "the %(disks)s that you have opened now the same?\nAnother copy, "
            "such as a backup, is not the same.") % words, [
                "No. %(They)s not changed. The title uses %(copy)s, which can "
                "hold older saves" % words,
                "Yes. From now on the title saves into the opened %(disks)s"
                % words], can_wait=True)) == 1

    def prepare_disks(self, job, saves):
        if saves == "overlay":
            raise engines.EngineError("an overlay is only possible for a "
                                      "folder; use --saves copy")
        opened = [disk for report in self.title.reports  # in today's order
                  for disk in self.opened if disk.report is report]
        items, notes = workdir.plan_images(opened, self.work.media,
                                           saves == "original")
        self.notes += notes
        self.items = items
        job.in_place = self.in_place = saves == "original"
        for item in items:
            disk = next(disk for disk in opened if (disk.path, disk.index) ==
                        (item.source, item.disk))
            job.formats.add(images.BY_ENDING.get(
                os.path.splitext(item.target)[1], disk.report.format))
            self.numbers[item.target] = disk.line["n"]
            job.labels[item.target] = disk.line.get("label") or disk.label
            job.boots[item.target] = disk.report.disks[disk.index].start
            if job.in_place and disk.count > 1:
                job.several = disk.path
            if not os.path.exists(item.target):
                self.fresh.add(item.target)
                if not job.in_place:     # this is what the copy is made of
                    disk.line["sectors_sha256"] = disk.sectors
                    disk.line["container_sha256"] = disk.container
            if disk.shape:
                job.hard_disks.append(item.target)
                job.shapes.append(disk.shape)
            else:
                job.floppies.append(item.target)
        # Later starts find a disk that changes itself by its place. All disks
        # of a file have one, also those that --saves original does not use.
        for disk in opened:
            if saves == "original":
                disk.line.update(in_place=True, in_place_sha256=disk.sectors)
            elif self.profile.get("saves") != "original":
                disk.line.pop("in_place", None)
        self.add_disks(job)
        self.choose_drives(job)
        job.numbers = self.numbers
        if saves == "original":
            self.notes.append("changes go into the original disk images")
            if self.manifest.changed():
                self.notes.append(
                    "the private copy of this title also holds saves. They "
                    "are separate and are not joined with those in your "
                    "disks. --saves copy uses them")
            return []
        sources = [report.path for report in self.title.reports]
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

    def add_disks(self, job):
        """Disks that came to the title in the window of pc98play."""
        if self.profile.get("last_engine", section="state") != player.NAME \
                and not any(line.get("added") for line in self.manifest.disks):
            return
        for line in self.manifest.added():
            path = self.manifest.path_of(line)
            if self.options.no_siblings or path in self.numbers:
                continue
            job.floppies.append(path)
            job.formats.add(images.BY_ENDING.get(
                os.path.splitext(path)[1], "D88"))
            self.numbers[path] = line["n"]
            job.labels[path] = line["label"]

    def choose_drives(self, job):
        wanted = self.setting("drives")
        if not wanted:
            return
        try:
            disks = {self.numbers[path]: path for path in job.floppies}
            job.drives = [disks[int(part)] for part in wanted.split(",")]
            if len(job.drives) > 2:
                raise ValueError
        except (ValueError, KeyError):
            raise engines.EngineError(
                "drives must be one or two disk numbers, such as 1,2. The "
                "opened disks have the numbers %s" % ", ".join(
                    map(str, sorted(disks)))) from None

    def link_originals(self, job, engine):
        """Give each original a link with the ending that fits its content.
        pc98play looks at the content and gets the file itself."""
        if engine.name == player.NAME:
            self.move_paths(job, {item.target: item.source
                                  for item in self.items})
            return
        moved = {}
        for item in self.items:
            name = os.path.join("original", os.path.basename(item.target))
            self.links[name] = item.source
            moved[item.target] = os.path.join(job.folder, name)
        self.move_paths(job, moved)

    def move_paths(self, job, moved):
        """Some disks have another path than before."""
        for group in (job.floppies, job.hard_disks, job.drives):
            group[:] = [moved.get(path, path) for path in group]
        for facts in (self.numbers, job.labels, job.boots):
            for old, new in moved.items():
                facts[new] = facts.pop(old)

    def keep_before(self, path, engine):
        """An engine that may change the layout of a hard disk image gets it
        only after a copy was put away."""
        folder, name = os.path.split(path)
        target = os.path.join(folder, workdir.dated_name(
            folder, name, "before-" + engine.name))
        return ("keep a copy of %s\n  as %s" % (path, target),
                lambda: workdir.copy_file(path, target))

    def prepare_folder(self, job, saves):
        root, title = self.title.root, self.folder
        job.source, places = root, {"copy": title.copy,
                                    "overlay": title.overlay}
        own = self.own_saves(places)
        if saves == "auto":
            saves = own or ("copy" if workdir.fits_copy(root) else "overlay")
        if saves in places and self.profile.get(
                "saves", section="state") != (own or saves):
            self.profile.set("saves", own or saves, "state")
        for name, place in places.items():
            if name != saves and self.holds_saves(name):
                self.notes.append(
                    "other changes to this title are separate and stay in %s. "
                    "They are not joined with those that are used now. "
                    "--saves %s uses them" % (place, name))
        if saves == "original":
            job.root, job.in_place = root, True
            self.in_place = True
            self.notes.append("changes go into the original folder")
            return []
        # A menu entry can start the private copy without the original.
        differ = [] if self.options.reset_saves or root == title.copy else \
            title.compared(self.look)
        if saves == "overlay":
            job.root, job.overlay = root, title.overlay
            if differ and self.holds_saves("overlay"):
                self.notes.append(
                    "%s changed. The changes that this title has made are "
                    "kept and lie over the new files"
                    % folders.count(differ, root))
            return [("keep changes to %s in %s" % (root, title.overlay),
                     lambda: os.makedirs(title.overlay, exist_ok=True))]
        job.root, is_there = title.copy, os.path.isdir(title.copy)
        if not is_there and os.path.realpath(title.folder).startswith(
                os.path.join(os.path.realpath(root), "")):
            raise workdir.WorkError(
                "%s cannot be copied, because pc98run keeps its private "
                "copies in there. Put the program and its files into a folder "
                "of their own" % root)
        if differ and is_there:
            self.notes.append(
                "%s changed after your working copy was made; the copy is "
                "still used. --reset-saves takes the new files"
                % folders.count(differ, root))
        return [("use the working copy %s" % title.copy if is_there else
                 "copy the folder\n     %s\n  to %s" % (root, title.copy),
                 self.copy_folder)]

    def own_saves(self, places):
        """Where a plain start of this title keeps its changes: where the
        first start did. One run with another option does not change that."""
        kept = [name for name, place in places.items() if os.path.isdir(place)]
        noted = self.profile.get("saves", section="state")
        return noted if noted in kept else kept[0] if kept else ""

    def holds_saves(self, name):
        folder = self.folder
        return bool(folder.changed_copy() if name == "copy" else
                    folder.changed_overlay())

    def copy_folder(self):
        if self.work.copy_folder(self.title.root, self.folder.copy):
            self.fresh.add(self.folder.copy)
        names = sorted(self.work.left_out)
        if names:
            self.notes.append(
                "not in the private copy: %s%s. Links to folders, links that "
                "lead nowhere, pipes and devices are not copied" % (
                    ", ".join(names[:5]), " and %d more" % (len(names) - 5)
                    if len(names) > 5 else ""))

    def remember_title(self, engine, job):
        if self.folder:
            if self.fresh or not os.path.isdir(self.folder.copy):
                self.folder.start_from(self.look)
            self.folder.complete(self.look)
            self.folder.data["program"] = job.program
        # A part of the disks does not give the whole title another name.
        if not self.manifest or self.is_new or \
                len(self.opened) >= len(self.manifest.disks):
            self.profile.set("name", self.title.name, "title")
            self.profile.set("source", self.title.source, "title")
        self.profile.set("last_engine", engine.name, "state")
        self.profile.save()

    def remember_originals(self):
        """The title has changed its own files, not a private copy. It is
        known again by them when they get another place."""
        with contextlib.suppress(OSError, images.ImageError):
            if self.manifest:
                self.manifest.remember_originals(self.opened)
                return
            now = folders.Look(self.title.root)
            if not os.path.isdir(self.folder.copy):
                self.folder.start_from(now)
            self.folder.data["own_files"] = now.total
            self.folder.save()

    # ---- the end

    def show(self, plan, engine, steps, job):
        print("title:   %s" % self.title.name)
        print("profile: %s%s" % (self.profile.path, "" if os.path.exists(
            self.profile.path) else " (not written yet)"))
        print("engine:  %s%s" % (engine.label, "" if engine.command()
                                 else " (not installed)"))
        for path in job.floppies:
            print("disk %d:  %s" % (self.numbers[path],
                                    os.path.basename(path)))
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

    def launch(self, plan, engine):
        started, stopped, said = time.monotonic(), [], []
        process = subprocess.Popen(
            plan.command, cwd=plan.folder, env=plan.full_environment(),
            stdin=subprocess.DEVNULL, pass_fds=self.work.held(),
            stderr=subprocess.PIPE if plan.explains else None)
        listener = threading.Thread(target=_pass_on, daemon=True,
                                    args=(process.stderr, said))
        if plan.explains:
            listener.start()

        def stop(number, _frame):
            stopped.append(number)
            process.terminate()

        for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(number, stop)
        code = self.entry.wait(process, stopped)
        if plan.explains:
            listener.join(2)
            # The user may have edited the profile in the meantime.
            self.profile = profiles.Profile(self.profile.title_id)
            try:
                self.take_changes()
            except OSError as error:
                ask.tell("the settings that you have changed are kept at the "
                         "next start, because %s" % system_text(error))
        if self.in_place:
            self.remember_originals()
        self.work.unlock()
        if not code or stopped:
            return OK
        if plan.explains and code > 0:
            text, was_shown = player_text(code, player.last_words(said))
        else:
            was_shown, seconds = not plan.explains, time.monotonic() - started
            text = end_text(engine.label, code, seconds,
                            plan.view.route == display.X11 and seconds < 5 and
                            display.driver().error == display.NO_X11)
        if was_shown:
            ask.tell(text)
        else:
            ask.stop(text, not self.options.no_ask)
        return CANNOT if plan.explains and code == CANNOT else FAILED


def _first(paths):
    return paths[0] + (" and %d more" % (len(paths) - 1)
                       if len(paths) > 1 else "")


def _unlink_forms(stem):
    """What is left of a copy that did not get its other form."""
    for ending in images.ENDINGS.values():
        with contextlib.suppress(OSError):
            os.unlink(stem + ending)


def _pass_on(stream, said):
    """What pc98play writes goes to the terminal, and the last lines are kept
    for the message at the end."""
    with stream:
        for line in io.TextIOWrapper(stream, "utf-8", "replace"):
            said.append(line.rstrip())
            del said[:-20]
            with contextlib.suppress(OSError, ValueError):
                sys.stderr.write(line)
                sys.stderr.flush()


def player_text(code, words):
    """One sentence for each exit code of pc98play, and whether its window
    has said the same already."""
    words = (words or "it did not say why").rstrip(".")
    if code == CANNOT:
        return ("pc98play cannot run this title: %s. Another emulator may be "
                "able to, see --list-engines and --engine" % words, True)
    if code == USAGE:
        return ("pc98play does not accept what pc98run gave it: %s. Look at "
                "the values given with --set and in the profile. If they are "
                "right, the two programs do not belong together: take both "
                "from the same version of axp98" % words, False)
    return ("pc98play ended because something failed: %s. What it had saved "
            "by then is kept" % words, True)


def end_text(name, code, seconds, no_display=False):
    """One sentence for every way in which an emulator can fail."""
    how = "with an error (code %d)" % code
    if code < 0:
        crashes = (signal.SIGSEGV, signal.SIGABRT, signal.SIGBUS,
                   signal.SIGFPE, signal.SIGILL)
        try:
            number = signal.Signals(-code).name
        except ValueError:
            number = "signal %d" % -code
        how = "%s (%s)" % ("in a crash" if -code in crashes else
                           "because another program stopped it", number)
    if no_display:
        return "%s stopped at once, %s, because %s: DISPLAY is \"%s\", and " \
            "nothing answers there" % (name, how, display.NO_X11,
                                       os.environ.get("DISPLAY", ""))
    if seconds < 5:
        return "%s stopped at once, %s. Try another emulator with --engine" \
            % (name, how)
    after = "%d seconds" % seconds if seconds < 120 else \
        "%d minutes" % (seconds / 60)
    return ("%s ended %s after %s. What the title had written to its disks "
            "by then is kept. If this happens again, try another emulator "
            "with --engine" % (name, how, after))
