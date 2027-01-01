#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""install.py BUILD FOLDER: puts everything that `axp98 PROGRAM.EXE` needs into one folder of your choice.

BUILD is the folder in which Wine was built, see README.md. FOLDER gets

  wine/       the Wine of axp98: bin, lib, share
  launcher/   the launcher; the command is launcher/bin/axp98
  tools/      axpdlls, which takes missing libraries from your own disc
  menu/       entries in the menu of the desktop, and the command menu/bin/axp98-menu

Nothing is written anywhere else, except the processor module, which is built inside BUILD. To remove it all, delete FOLDER.

Why not `make install`: a few parts of Wine cannot be built for Alpha, and make then installs nothing. This script asks make
for its install commands and carries them out without the files that are not there.
"""

import os
import shlex
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ALPHA = os.path.dirname(HERE)                   # the folder alpha/ of the project
MARKER = "axp98-alpha.txt"
NOTE = """This folder was made by alpha/wine/install.py of axp98. It holds a version of Wine for Alpha programs and the
command launcher/bin/axp98. Your settings and the Windows folder of your Alpha programs are not in here. You can
delete this folder. axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""
PARTS = ("wine", "launcher", "tools", "menu")
PLACE = "/axp98-place-of-wine"                  # stands for the target folder in what make prints
CPU = "dlls/wow64axp/x86_64-windows"
# Without one of these no Alpha program can start.
NEEDED = ("server/wineserver", "tools/install", "tools/winebuild/winebuild", "loader/wine.inf",
          "dlls/ntdll/ntdll.so", "dlls/ntdll/x86_64-windows/ntdll.dll", "dlls/ntdll/alpha-windows/ntdll.dll",
          "dlls/kernel32/alpha-windows/kernel32.dll", "dlls/user32/alpha-windows/user32.dll")
# These cannot be built for Alpha at present, see README.md. If more is missing, something went wrong.
KNOWN = ("hal", "icu", "ntoskrnl", "vcomp", "vcomp100", "vcomp110", "vcomp120", "vcomp140", "winedbg", "winsqlite3")


class Problem(Exception):
    pass


def run(command, **options):
    """Run a command; the end of what it says is shown when it fails."""
    done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="replace", check=False, **options)
    if done.returncode:
        raise Problem("this command failed:\n  %s\n%s" % (shlex.join(command)[:300], done.stdout[-2000:]))
    return done.stdout


def check_build(build):
    if not os.path.isfile(os.path.join(build, "Makefile")):
        raise Problem("there is no Wine build in %s. Build Wine first, see README.md" % build)
    lost = [name for name in NEEDED if not os.path.exists(os.path.join(build, name))]
    if lost:
        raise Problem("the build in %s is not complete. Run make -k again and look at its first error. Missing: %s"
                      % (build, ", ".join(lost)))


def check_folder(folder):
    """Only an empty folder or one that this script made may be changed."""
    if not os.path.lexists(folder):
        return
    if not os.path.isdir(folder):
        raise Problem("%s is not a folder" % folder)
    if os.listdir(folder) and not os.path.isfile(os.path.join(folder, MARKER)):
        raise Problem("%s has other files in it. Name a new folder" % folder)
    inside = os.path.join(os.path.realpath(folder), "wine") + os.sep
    for process in filter(str.isdigit, os.listdir("/proc")):
        try:
            program = os.readlink("/proc/%s/exe" % process)
        except OSError:
            continue
        if program.startswith(inside):
            raise Problem("Alpha programs are still running. Close them and try again")


def processor_module(build):
    """Built every time, so that it always fits to the version of axp98 that is installed."""
    source = ""
    with open(os.path.join(build, "Makefile"), encoding="utf-8", errors="replace") as makefile:
        for line in makefile:
            if line.startswith("srcdir ="):
                source = os.path.join(build, line.split("=", 1)[1].strip())
                break
    run([os.path.join(ALPHA, "wow64axp", "build.sh"), source, build, os.path.join(build, CPU)])


def install_commands(build, target):
    """The commands of `make install`, each as a list of words. The name of the target is put in after the lines were divided
    into words, because it can have a blank or another sign in it that has a meaning there."""
    text = run(["make", "-n", "-i", "--no-print-directory", "-C", build, "install-lib", "prefix=" + PLACE])
    found = [[word.replace(PLACE, target) for word in shlex.split(line)] for line in text.replace("\\\n", " ").splitlines()
             if line.strip().startswith("tools/install ")]
    if not found:
        raise Problem("make named no install commands")
    return found


def without_missing(words, build):
    """The command without files that were not built, and the names of those files. The command is None when no file is
    left."""
    keep, files, missing, folder = [], 0, [], False
    position = 1
    while position < len(words):
        word = words[position]
        if word in ("-m", "-t"):
            folder = folder or word == "-t"
            keep += words[position:position + 2]
            position += 2
            continue
        last = position == len(words) - 1
        if word == "-L":                        # a link: its target is a name, not a file
            return words, []
        if word.startswith("-") or (last and not folder):
            keep.append(word)                   # an option, or the place where the one file goes
        elif os.path.exists(os.path.join(build, word)):
            keep.append(word)
            files += 1
        else:
            missing.append(word)
        position += 1
    return (words[:1] + keep if files else None), missing


def install_wine(build, target):
    missing = []
    for words in install_commands(build, target):
        command, lost = without_missing(words, build)
        missing += lost
        if any("alpha-windows/" not in name for name in lost):
            raise Problem("the build in %s is not complete. Run make -k again and look at its first error. Missing: %s"
                          % (build, ", ".join(lost[:10])))
        if command:
            run(command, cwd=build)
    place = os.path.join(target, "lib", "wine", "x86_64-windows")
    shutil.copy(os.path.join(build, CPU, "wow64axp.dll"), place)
    return sorted({os.path.basename(name) for name in missing})


def install_launcher(target):
    source = os.path.join(ALPHA, "launcher")
    leave = shutil.ignore_patterns("__pycache__")
    for name in ("bin", "src"):
        shutil.copytree(os.path.join(source, name), os.path.join(target, name), ignore=leave)
    shutil.copy(os.path.join(source, "messages.json"), target)
    run([os.path.join(source, "axpcon", "build.sh"), os.path.join(target, "axpcon")])


def install_menu(target):
    source = os.path.join(os.path.dirname(ALPHA), "menu")
    for name in ("bin", "axp98menu", "icons"):
        shutil.copytree(os.path.join(source, name), os.path.join(target, name),
                        ignore=shutil.ignore_patterns("__pycache__"))


def install(build, folder):
    build, folder = os.path.realpath(build), os.path.abspath(folder)
    check_build(build)
    check_folder(folder)
    print("building the processor module and copying, this takes a minute or two", flush=True)
    processor_module(build)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, MARKER), "w", encoding="utf-8") as note:
        note.write(NOTE)
    # The new parts are made beside the old ones and change places with them at the end.
    for part in PARTS:
        shutil.rmtree(os.path.join(folder, part + ".new"), ignore_errors=True)
    missing = install_wine(build, os.path.join(folder, "wine.new"))
    install_launcher(os.path.join(folder, "launcher.new"))
    install_menu(os.path.join(folder, "menu.new"))
    os.makedirs(os.path.join(folder, "tools.new"))
    shutil.copy(os.path.join(ALPHA, "tools", "axpdlls"), os.path.join(folder, "tools.new"))
    shutil.copy(os.path.join(os.path.dirname(ALPHA), "LICENSE"), folder)
    for part in PARTS:
        place = os.path.join(folder, part)
        shutil.rmtree(place, ignore_errors=True)
        os.rename(place + ".new", place)
    if missing:
        print("not there, because Wine could not build them for Alpha: " + ", ".join(missing))
    more = [name for name in missing if os.path.splitext(name)[0] not in KNOWN]
    if more:
        print("WARNING: this is more than expected: %s. Programs that need it will not start. Run make -k again, look at its "
              "first error, and then run this script again." % ", ".join(more))
    print("axp98 is in %s\nStart a program with\n  %s PROGRAM.EXE" % (
        folder, shlex.quote(os.path.join(folder, "launcher", "bin", "axp98"))))


def main():
    if len(sys.argv) != 3 or sys.argv[1].startswith("-"):
        print(__doc__)
        return 0 if sys.argv[1:] in (["-h"], ["--help"]) else 2
    try:
        install(*sys.argv[1:])
    except (Problem, OSError) as problem:
        print("install.py: %s" % problem, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
