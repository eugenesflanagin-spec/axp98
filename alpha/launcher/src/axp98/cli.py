# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""The axp98 command."""

import argparse
import contextlib
import os
import select
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import traceback

from . import (__version__, drives, libs, menu, passon, peinfo, result,
               settings, ui)
from .ui import Stop, show
from .wine import HELPER_FOLDER, Prefix, Wine, graphics

USAGE = 2
# Letters in the command line of a Windows program, without the two quotation
# marks that Wine puts around the name of the helper (measured with our Wine)
LONGEST_LINE = 32764
KINDS = {peinfo.WIDE: "alpha64", peinfo.SYSTEM: "system",
         peinfo.LIBRARY: "library", peinfo.DAMAGED: "damaged"}
# Options that are followed by a value
WITH_VALUE = {"--cores", "--jit", "--windows", "--display", "--share",
              "--own-library", "--console", "--debug", "--entry", "--add"}


def parser():
    p = argparse.ArgumentParser(
        prog="axp98", usage="axp98 [OPTIONS] PROGRAM [ARGUMENTS]",
        allow_abbrev=False,     # split() knows only the whole names
        description="Start a Windows NT or Windows 2000 program for DEC "
        "Alpha in its own window.",
        epilog="Everything after PROGRAM is given to the program. It sees "
        "drive C: of axp98 and its own folder, not your other files.")
    p.add_argument("--cores", metavar="N", help="let the program see and use "
                   "only N processor cores (default: all)")
    p.add_argument("--jit", choices=settings.CHOICES["jit"],
                   help="how Alpha code is translated; has no effect yet")
    p.add_argument("--windows", choices=settings.CHOICES["windows"],
                   help="the Windows version that the program is told")
    p.add_argument("--display", choices=settings.CHOICES["display"],
                   help="use this display system instead of the desktop's own")
    p.add_argument("--share", action="append", default=[], metavar="FOLDER",
                   help="let the program also see this folder")
    p.add_argument("--own-library", action="append", default=[],
                   metavar="FILE", help="use this library of yours for the "
                   "program; it is copied and remembered")
    p.add_argument("--remember", action="store_true",
                   help="keep the options of this start for this program")
    p.add_argument("--console", choices=("auto", "terminal", "window"),
                   default="auto", help="where a text program writes")
    p.add_argument("--info", action="store_true", help="show what a file is, "
                   "or without a file what axp98 uses, and start nothing")
    p.add_argument("--dry-run", action="store_true",
                   help="show what would be done and change nothing")
    p.add_argument("--debug", metavar="CHANNELS",
                   help="messages of Wine, as in WINEDEBUG")
    p.add_argument("--prepare", action="store_true",
                   help="only make the Windows folder of axp98")
    p.add_argument("--reset-alpha", action="store_true",
                   help="start again with a new Windows folder; the old one "
                   "is kept under another name")
    p.add_argument("--add", metavar="FILE", help="put a program into the menu "
                   "of the desktop and do not start it")
    p.add_argument("--entry", metavar="ID",
                   help="start the program of this entry in the menu")
    p.add_argument("--uninstall", action="store_true",
                   help="with --entry: uninstall that program")
    p.add_argument("--save-report", nargs="?", const="", metavar="FILE",
                   help="save the report about the last error; a file that is "
                   "there already is never replaced")
    p.add_argument("--version", action="version",
                   version="axp98 " + __version__)
    return p


def split(argv):
    """Our options end at the program; the rest belongs to the program.

    Returns our options, the program or None, and its arguments.
    """
    position = 0
    while position < len(argv):
        word = argv[position]
        if word == "--save-report":
            return argv, None, []
        if word == "--" or not word.startswith("-") or word == "-":
            start = position + (word == "--")
            return argv[:position], (argv[start:] or [None])[0], \
                argv[start + 1:]
        position += 2 if word in WITH_VALUE else 1
    return argv, None, []


def main(argv=None):
    ours, program, rest = split(list(sys.argv[1:] if argv is None else argv))
    options = parser().parse_args(ours)
    options.program = program
    for stream in (sys.stdout, sys.stderr):
        if stream:              # a file name can hold bytes that are no text
            stream.reconfigure(errors="backslashreplace")
    try:
        return run(options, rest)
    except Stop as stop:
        if stop.message.startswith(("no-wine", "no-helper", "setup")):
            stop.code = stop.code or result.NOT_READY
        ui.tell(stop.message, **stop.values)
        return stop.code or result.REFUSED
    except OSError as error:
        # A full disk, a folder without permission: say it, also when there
        # is no terminal that would show an error of Python.
        ui.tell("refused", reason=": ".join(
            str(part) for part in (error.strerror or error, error.filename)
            if part))
        return result.NOT_READY
    except Exception as error:      # a mistake in axp98, not of the user
        if options.debug:
            traceback.print_exc()
        ui.tell("own-error", place=place_of(error))
        return result.ENGINE


def place_of(error):
    """Kind and place of an error of our own, without any name of the user."""
    here = os.path.dirname(os.path.abspath(__file__))
    places = ["%s, line %d" % (os.path.basename(step.filename), step.lineno)
              for step in traceback.extract_tb(error.__traceback__)
              if os.path.dirname(os.path.abspath(step.filename)) == here]
    return ", ".join([type(error).__name__] + places[-1:])


def run(options, rest):
    if options.save_report is not None:
        result.Reports(settings.data_folder()).save(options.save_report)
        return 0
    if options.dry_run and (options.add or options.reset_alpha):
        parser().error("--dry-run is only for starting a program")
    entries = menu.load(ourselves(), options.info or options.dry_run)
    if options.reset_alpha:
        prefix = Prefix(Wine())
        old = prefix.marker()
        prefix.reset()
        if old and not os.path.isdir(prefix.folder):
            entries.set_aside(menu.SOURCE)
            menu.say(entries)
        return 0
    if options.add:
        return menu.add(entries, options.add)
    if options.entry:
        plan = menu.plan(entries, Prefix(Wine()), options.entry,
                         options.uninstall)
        options.program = plan.path
        return open_file(options, [], entries, plan)
    if options.prepare:
        Prefix(Wine()).prepare()
        return 0
    if options.uninstall:
        parser().error("--uninstall needs --entry")
    if options.info and not options.program:
        return show_setup()
    if not options.program:
        parser().print_usage(sys.stderr)
        return USAGE
    return open_file(options, rest, entries)


def ourselves():
    return os.path.realpath(sys.argv[0])


def open_file(options, arguments, entries, plan=None):
    path = os.path.realpath(options.program)
    name = os.path.basename(options.program.rstrip("/")) or options.program
    if os.path.isdir(path):
        raise Stop("no-program", name=name)
    try:
        info = peinfo.read(path)
    except FileNotFoundError:
        raise Stop("no-file", name=options.program) from None
    except (OSError, ValueError) as error:
        raise Stop("no-access", name=name, reason=getattr(
            error, "strerror", None) or error) from None
    if options.info:
        return show_file(info)
    if info.kind == peinfo.OTHER and \
            not menu.is_ours(info, Prefix(None), plan):
        if plan:
            raise Stop("entry-other", name=entries.find(plan.ident)["name"],
                       file=path, what=info.what)
        return passon.pass_on(info, ourselves(), options.dry_run)
    if info.kind not in (peinfo.PROGRAM, peinfo.OTHER):
        raise Stop(KINDS[info.kind], name=info.name)
    return Start(options, info, arguments, entries, plan).go()


def show_file(info):
    show("%s: %s" % (info.path, info.what))
    if info.kind == peinfo.PROGRAM:
        digest = peinfo.sha256(info.path)
        show("SHA-256:   " + digest)
        show("libraries: " + (", ".join(info.imports) or "none"))
        path = settings.program_file(digest)
        show("settings:  %s%s" % (
            path, "" if os.path.exists(path) else " (none yet)"))
    return 0 if info.kind == peinfo.PROGRAM else result.REFUSED


def show_setup():
    wine = Wine()
    prefix = Prefix(wine)
    show("axp98:          " + __version__)
    show("Wine:           %s (%s)" % (version(wine), wine.folder))
    show("display:        " + graphics(wine))
    show("Windows folder: %s%s" % (prefix.folder, "" if os.path.isdir(
        prefix.folder) else " (not made yet)"))
    show("settings:       " + settings.config_folder())
    return 0


def version(wine):
    try:
        return subprocess.run(
            [wine.program, "--version"], capture_output=True, text=True,
            check=False, env=Prefix(wine).environment(), timeout=20,
            errors="replace").stdout.strip() or "not known"
    except (OSError, subprocess.TimeoutExpired):
        return "not known"


class Start:
    """One start of one program."""

    def __init__(self, options, info, arguments, entries, plan=None):
        self.options, self.info = options, info
        self.arguments = list(arguments)
        self.digest = peinfo.sha256(info.path)
        self.folder = os.path.dirname(info.path)
        given = {key: getattr(options, key) for key in
                 ("cores", "jit", "windows", "display")
                 if getattr(options, key)}
        if options.share:
            given["share"] = [os.path.realpath(one) for one in options.share]
        self.given = given
        self.chosen = settings.load(self.digest, given)
        self.wine = Wine()
        self.prefix = Prefix(self.wine)
        self.reports = result.Reports(self.prefix.data)
        self.drives = drives.Drives(self.prefix)
        self.in_terminal = self.where()
        self.log = self.output = ""
        self.plan = plan
        self.menu = menu.Run(entries, plan, info, self.digest)
        self.left = False

    def where(self):
        """Does a text program write into a terminal, file or pipe that is
        already there? If not, it needs a window."""
        if self.options.console != "auto":
            return self.options.console == "terminal"
        if ui.visible_terminal():
            return True
        # A desktop starts programs with an empty input. A script without a
        # terminal, that wants the output, gives a pipe or a file.
        try:
            return not os.path.samestat(os.fstat(0), os.stat(os.devnull))
        except OSError:
            return False

    # ---- the steps

    def go(self):
        self.check_place()
        if self.options.own_library and not self.options.dry_run:
            folder = self.prefix.own_folder(self.digest)
            self.given["libraries"] = [libs.add_own(path, folder)
                                       for path in self.options.own_library]
            settings.remember(self.digest, self.info.name,
                              {"libraries": self.given["libraries"]})
            self.chosen = settings.load(self.digest, self.given)
        if self.options.remember and not self.options.dry_run:
            settings.remember(self.digest, self.info.name, self.given)
        if self.options.dry_run:
            return self.show()
        self.prefix.prepare(self.info.name)
        self.check_libraries()
        self.prefix.choose(self.info.name, self.chosen)
        self.give_drives()
        self.menu.begin(self.prefix, self.drives.folders)
        try:
            end = self.run(self.command())
            if not self.left:
                self.menu.finish()
        finally:
            self.drives.release()
            if self.output:
                for name in (self.output, self.output + ".drives",
                             self.output + ".line"):
                    with contextlib.suppress(OSError):
                        os.unlink(name)
        result.add_log(end, self.log)
        if end.stopped:
            self.reports.keep(result.report_text(
                self.info, self.digest, end, self.chosen, version(self.wine)))
        result.explain(self.info, end, self.reports,
                       not self.info.console)
        return end.exit_code()

    def check_place(self):
        name = self.info.name
        if not drives.windows_name(name):
            raise Stop("bad-name", name=name)
        if drives.device_name(name):
            raise Stop("device-name", name=name)
        if not self.info.console and not ui.screen():
            raise Stop("no-screen", name=name)
        for folder in self.chosen.share:
            if not os.path.isdir(folder):
                raise Stop("bad-share", folder=folder)
        wide = [os.path.realpath(os.path.expanduser("~")), "/", "/home",
                "/tmp", "/mnt", "/media"]
        for folder in self.own_folders():
            if folder in wide:
                self.agree([folder], "wide-folder" if folder == self.folder
                           else "wide-drive", folder=folder)

    def agree(self, about, message, **values):
        """Ask before the start. The same question about the same program is
        not asked again after it was answered with yes."""
        new = [one for one in about if one not in self.chosen.agreed]
        if not new:
            return
        if not ui.offer("button-start", message, name=self.info.name,
                        **values):
            raise SystemExit(result.REFUSED)
        if not self.options.dry_run:
            settings.remember(self.digest, self.info.name, {"agreed": new})

    def own_folders(self):
        """The folder of the program. For an entry of a setup that left it on
        another drive than C:, this is the folder of that drive, and its own
        one only when it lies somewhere else, behind a link."""
        base = self.plan.base if self.plan else ""
        if not base:
            return [self.folder]
        inside = (self.folder + "/").startswith(base.rstrip("/") + "/")
        return [base] if inside else [base, self.folder]

    def visible(self):
        """The folders that the program can see."""
        return self.own_folders() + [os.path.realpath(one)
                                     for one in self.chosen.share]

    def give_drives(self):
        wish = self.plan.letter if self.plan else ""
        self.drives.give(self.visible(), wish)
        if wish and self.drives.folders.get(wish) != self.plan.base:
            ui.note(ui.text("entry-drive", name=self.info.name,
                            letter=wish.upper()))

    def own_libraries(self):
        """The user's own libraries that are on the list: name -> file. Others
        may lie in the folder, because a name can be taken from the list."""
        folder = self.prefix.own_folder(self.digest)
        found = {name: os.path.join(folder, name)
                 for name in self.chosen.libraries}
        return {name: path for name, path in found.items()
                if os.path.isfile(path)}

    def check_libraries(self):
        """Name what is missing before the start, not after it."""
        if self.info.kind != peinfo.PROGRAM:
            return                      # not for Alpha: Wine has them all
        found = libs.Search(self.info, self.prefix.windows,
                            self.own_libraries())
        self.agree(found.missing, "missing-libraries",
                   libraries=", ".join(found.missing),
                   command=libs.disc_command(self.info))
        new = [name for name in found.foreign
               if name not in self.chosen.without]
        if new:
            if not ui.offer("button-start", "foreign-library" if len(new) == 1
                            else "foreign-libraries", name=self.info.name,
                            libraries=", ".join(new)):
                raise SystemExit(result.REFUSED)
            settings.remember(self.digest, self.info.name, {"without": new})
        self.chosen.without = found.foreign

    def environment(self):
        env = self.prefix.environment(self.chosen.libraries,
                                      self.chosen.without, self.options.debug)
        env.pop(passon.MARK, None)
        # The name of every window, so that the task bar finds the entry.
        env["AXP98_APP_ID"] = self.menu.app_id()
        if self.chosen.cores:
            env["AXP98_CPUS"] = str(self.chosen.cores)
        if self.chosen.jit:
            env["AXP_JIT"] = self.chosen.jit
        own = self.own_libraries()
        if own:
            env["AXP98_OWN_DLLS"] = self.link_own(own)
        return env

    def link_own(self, own):
        """The user's own libraries get a folder on drive C:. Wine looks there
        first, so it holds links to those of the list and nothing else."""
        name = "own-" + self.digest[:16]
        folder = os.path.join(self.prefix.windows, HELPER_FOLDER, name)
        if os.path.islink(folder):      # never work in the real folder
            os.unlink(folder)
        os.makedirs(folder, exist_ok=True)
        for old in os.listdir(folder):
            link = os.path.join(folder, old)
            if os.path.islink(link) and os.readlink(link) != own.get(old):
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(link)
        for library, path in own.items():
            with contextlib.suppress(FileExistsError):
                os.symlink(path, os.path.join(folder, library))
        return "C:\\windows\\%s\\%s" % (HELPER_FOLDER, name)

    def program_arguments(self):
        """A file that is named as Linux names it gets its Windows name."""
        found = []
        if self.info.screen_saver and not self.arguments:
            found.append("/s")      # what a double-click means in Windows
        for word in self.arguments:
            if word.startswith(("/", "./", "../")) and os.path.isfile(word):
                path = os.path.realpath(word)
                name = self.drives.path(path)
                if not name:
                    raise Stop("hidden-file", name=self.info.name, file=path,
                               folder=os.path.dirname(path))
                word = name
            found.append(word)
        return found

    def command(self):
        try:
            here = os.path.realpath(os.getcwd())
            folder = self.drives.path(here)
        except FileNotFoundError:
            folder = ""
        if self.plan:               # an entry starts where its shortcut says
            here = self.plan.folder or self.plan.place
            folder = self.plan.folder or self.drives.path(self.plan.place)
        if not folder:              # the program cannot see that folder
            here, folder = self.folder, self.drives.path(self.folder)
        if len(folder.encode("utf-16-le", "surrogatepass")) > \
                2 * drives.LONGEST_FOLDER:
            raise Stop("entry-folder" if self.plan else "long-folder",
                       name=self.info.name, folder=here)
        if drives.device_name(folder.split("\\")[-1]):
            raise Stop("entry-folder" if self.plan else "device-folder",
                       name=self.info.name, folder=here)
        arguments = self.program_arguments()
        temp = os.path.join(self.prefix.windows, "temp")
        os.makedirs(temp, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=temp, prefix="axp98-",
                                         delete=False) as handle:
            output = self.output = handle.name
        window = self.info.console and not self.in_terminal
        helper = "axpcon.exe" if self.info.console and self.in_terminal \
            else "axpwin.exe"
        line = [self.wine.program,
                "C:\\windows\\%s\\%s" % (HELPER_FOLDER, helper),
                "/result", "C:\\windows\\temp\\" + os.path.basename(output),
                "/dir", folder]
        if self.drives.folders:
            with open(output + ".drives", "wb") as handle:
                handle.write(self.drives.announcement())
            line += ["/drives",
                     "C:\\windows\\temp\\" + os.path.basename(output) +
                     ".drives"]
        if self.chosen.cores:
            line += ["/cpus", str(self.chosen.cores)]
        if window:
            line += ["/window", ui.text("console-end").replace('"', "'")]
        elif not self.info.console:
            line += ["/desktop"]
        program = self.drives.path(self.info.path)
        if self.plan and self.plan.arguments:
            # The arguments of a shortcut stay as they are, to the last sign.
            text = ('"%s" %s' % (program, self.plan.arguments)).encode(
                "utf-16-le", "surrogatepass")
            if len(text) > 2 * LONGEST_LINE:
                raise Stop("entry-arguments", name=self.info.name)
            with open(output + ".line", "wb") as handle:
                handle.write(text)
            return line + ["/line", "C:\\windows\\temp\\" +
                           os.path.basename(output) + ".line"]
        line += ["--", program, *arguments]
        # Windows has one text for all of this, and a limit for its length.
        text = subprocess.list2cmdline(line[1:])
        if len(text.encode("utf-16-le", "surrogatepass")) > 2 * LONGEST_LINE:
            raise Stop("long-arguments", name=self.info.name)
        return line

    def run(self, command):
        """Start the helper and wait until the program has ended."""
        self.log = ""
        streams = {}
        if not self.in_terminal or not self.info.console:
            streams["stdin"] = subprocess.DEVNULL
        if not self.options.debug and not (self.info.console and
                                           self.in_terminal):
            self.log = self.prefix.new_log("program")
        output = open(self.log, "wb") if self.log else None
        if output:
            streams["stdout"] = streams["stderr"] = output
        # Ctrl+C in a terminal is for the program, not for the launcher.
        old = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            process = subprocess.Popen(
                command, env=self.environment(), cwd=self.prefix.drive_c,
                preexec_fn=lambda: signal.signal(signal.SIGINT,
                                                 signal.SIG_DFL), **streams)
            return self.wait(process)
        finally:
            signal.signal(signal.SIGINT, old)
            if output:
                output.close()

    def wait(self, process):
        begin = time.monotonic()
        while True:
            self.menu.tick()
            try:
                process.wait(0.2)
            except subprocess.TimeoutExpired:
                pass
            end = result.read(self.output)
            if process.returncode is not None and not end:
                raise Stop("wine-failed", result.NOT_READY,
                           name=self.info.name,
                           file=self.log or self.prefix.logs)
            if end != result.RUNNING and end:
                break
            if process.returncode is not None:
                # The console window was closed, or the session ends.
                return result.End(process.returncode & 0xFF, known=False)
        self.menu.ended(end, time.monotonic() - begin)
        # The program has ended. The helper may still be there: either its
        # console window waits for a key, or a second program goes on.
        if self.info.console and not self.in_terminal:
            process.wait()
        else:
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(1)
            if process.returncode is None:
                self.leave_watcher(process.pid)
        return end

    def leave_watcher(self, pid):
        """Keep the drive letter while programs that it started go on. They
        may also be the ones that make or remove the shortcuts."""
        waiter = os.pidfd_open(pid)
        self.left = True
        if os.fork():
            os.close(waiter)
            # The letter stays locked by the copy in the other process.
            return
        os.setsid()
        null = os.open(os.devnull, os.O_RDWR)
        for number in (0, 1, 2):
            os.dup2(null, number)
        while not select.select([waiter], [], [], 1)[0]:
            self.menu.tick()
        with contextlib.suppress(Exception):
            self.menu.finish()
        with contextlib.suppress(Exception):
            self.drives.release()
        os._exit(0)

    def show(self):
        """--dry-run"""
        show("program:   %s (%s)" % (self.info.path, self.info.what))
        show("settings:  %s" % settings.program_file(self.digest))
        for key in settings.KEYS:
            value = getattr(self.chosen, key)
            if key == "cores":
                value = value or "all"
            elif key == "jit":
                value = value or "default"
            elif isinstance(value, list):
                value = ", ".join(value) or "none"
            show("  %-10s %s" % (key, value))
        show("sees:      drive C: in %s" % self.prefix.drive_c)
        for folder in self.visible():
            show("           " + folder)
        show("display:   " + graphics(self.wine, self.chosen.display))
        if self.info.console:
            show("writes to: " + ("the terminal, file or pipe that is there"
                                  if self.in_terminal else "a console window"))
        env = self.prefix.environment(self.chosen.libraries, (),
                                      self.options.debug)
        for name in sorted(env):
            if name not in os.environ or env[name] != os.environ[name]:
                show("variable:  %s=%s" % (name, shlex.quote(env[name])))
        if not os.path.isdir(self.prefix.folder):
            show("first:     the Windows folder must be made")
        return 0
