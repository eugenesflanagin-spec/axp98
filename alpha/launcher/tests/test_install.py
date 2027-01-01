# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Tests of alpha/wine/apply.sh and install.py with small stand-ins for the source and the build of Wine.

Run: python3 -m unittest discover alpha/launcher/tests
"""

import importlib.util
import io
import contextlib
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.normpath(os.path.join(HERE, "../../wine/install.py"))
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("install", SCRIPT)
install = importlib.util.module_from_spec(spec)
spec.loader.exec_module(install)

# As makedep of Wine writes it: long lines with a backslash, variables, a link, a man page with a new name. The recipe of
# a file that cannot be built is there too, because make -n shows it.
MAKEFILE = """prefix = /usr/local
exec_prefix = ${prefix}
bindir = ${exec_prefix}/bin
libdir = ${exec_prefix}/lib
datadir = ${prefix}/share
srcdir = %s
FLAGS =
dlls/hal/alpha-windows/hal.dll dlls/a/alpha-windows/a.dll:
\tfalse a command that fails
install install-lib:: dlls/a/alpha-windows/a.dll dlls/hal/alpha-windows/hal.dll
\ttools/install -m 644 --strip-program="tools/winebuild/winebuild --builtin --strip-cmd=none" $(FLAGS) \\
\t\t-t $(DESTDIR)$(libdir)/wine/alpha-windows dlls/hal/alpha-windows/hal.dll \\
\t\tdlls/a/alpha-windows/a.dll dlls/icu/alpha-windows/icu.dll
\ttools/install -m 644 $(FLAGS) -t $(DESTDIR)$(libdir)/wine/x86_64-windows dlls/a/x86_64-windows/a.dll
\ttools/install -m 644 $(FLAGS) -t $(DESTDIR)$(datadir)/wine loader/wine.inf
\ttools/install $(FLAGS) -t $(DESTDIR)$(bindir) server/wineserver "tools/wine/wine"
\ttools/install -L wine $(DESTDIR)$(bindir)/notepad
\ttools/install -m 644 $(FLAGS) notepad.man \\
\t\t$(DESTDIR)$(datadir)/man/man1/notepad.1
\ttools/install -m 644 $(FLAGS) programs/winedbg/alpha-windows/winedbg.man \\
\t\t$(DESTDIR)$(datadir)/man/man1/winedbg.1
"""
# Copies like the install tool of Wine: a file that is missing is an error, and nothing after it is copied.
TOOL = """#!/usr/bin/env python3
import os, shutil, sys
words, folder, files = sys.argv[1:], None, []
while words:
    word = words.pop(0)
    if word == "-m": words.pop(0)
    elif word == "-t": folder = words.pop(0)
    elif word == "-L":
        os.makedirs(os.path.dirname(words[1]), exist_ok=True)
        os.symlink(*words); sys.exit()
    elif not word.startswith("--"): files.append(word)
if folder is None:
    place = files.pop(); os.makedirs(os.path.dirname(place), exist_ok=True); shutil.copy(files[0], place); sys.exit()
os.makedirs(folder, exist_ok=True)
for name in files: shutil.copy(name, folder)
"""


class Install(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = os.path.realpath(scratch.name)
        self.build, self.out = self.base + "/build", self.base + "/out"
        for name in install.NEEDED + (
                "Makefile", "dlls/a/alpha-windows/a.dll", "tools/wine/wine",
                "dlls/a/x86_64-windows/a.dll", "notepad.man",
                install.CPU + "/wow64axp.dll"):
            self.write(name)
        self.write("Makefile", MAKEFILE % self.base)
        self.write("tools/install", TOOL, 0o755)
        # the two compilers are not needed for these tests
        real, self.built = install.run, []

        def without_compilers(command, **options):
            if command[0].endswith("build.sh"):
                self.built.append(command)
                if "axpcon" in command[0]:
                    os.makedirs(command[1])
                    for name in ("axpcon.exe", "axpwin.exe"):
                        open(os.path.join(command[1], name), "wb").close()
                return ""
            return real(command, **options)

        install.run = without_compilers
        self.addCleanup(setattr, install, "run", real)

    def write(self, name, text="x", mode=0o644):
        path = os.path.join(self.build, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            file.write(text)
        os.chmod(path, mode)

    def do(self, out=None):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            install.install(self.build, out or self.out)
        return said.getvalue()

    def files(self):
        found = set()
        for folder, _, names in os.walk(self.out):
            found |= {os.path.relpath(os.path.join(folder, name), self.out)
                      for name in names}
        return found

    def test_everything_but_the_parts_that_were_not_built(self):
        said = self.do()
        found = self.files()
        for name in ("wine/bin/wineserver", "wine/bin/wine",
                     "wine/share/wine/wine.inf",
                     "wine/lib/wine/alpha-windows/a.dll",
                     "wine/lib/wine/x86_64-windows/a.dll",
                     "wine/lib/wine/x86_64-windows/wow64axp.dll",
                     "wine/share/man/man1/notepad.1",
                     "launcher/bin/axp98", "launcher/messages.json",
                     "launcher/src/axp98/cli.py", "launcher/axpcon/axpcon.exe",
                     "launcher/axpcon/axpwin.exe", "tools/axpdlls",
                     "menu/bin/axp98-menu", "menu/axp98menu/safe.py",
                     "menu/icons/windows.txt",
                     "LICENSE", "axp98-alpha.txt"):
            self.assertIn(name, found)
        self.assertEqual(os.readlink(self.out + "/wine/bin/notepad"), "wine")
        self.assertFalse([name for name in found if ".new" in name or
                          "__pycache__" in name or "winedbg" in name])
        self.assertIn("hal.dll, icu.dll, winedbg.man", said)
        self.assertNotIn("WARNING", said)
        self.assertIn(self.out + "/launcher/bin/axp98 PROGRAM.EXE", said)
        self.assertEqual(self.built[0][1:], [
            self.base, self.build, self.build + "/" + install.CPU])

    def test_the_command_finds_its_wine(self):
        self.do()
        done = subprocess.run(
            [self.out + "/launcher/bin/axp98", "--info"], check=False,
            env={"PATH": os.environ["PATH"], "HOME": self.base},
            capture_output=True, text=True)
        self.assertEqual(done.returncode, 121, done)    # not made executable
        for name in ("wine", "wineserver"):
            os.chmod(self.out + "/wine/bin/" + name, 0o755)
        done = subprocess.run(
            [self.out + "/launcher/bin/axp98", "--info"], check=False,
            env={"PATH": os.environ["PATH"], "HOME": self.base},
            capture_output=True, text=True)
        self.assertIn("(%s/wine)" % self.out, done.stdout)

    def test_folder_with_a_blank_in_its_name(self):
        for name in ("my axp98", "a'b \"c\" $HOME #1 \\x;y"):
            self.out = self.base + "/" + name
            said = self.do()
            self.assertIn("wine/bin/wineserver", self.files())
            self.assertIn("wine/share/man/man1/notepad.1", self.files())
            self.assertIn("%s PROGRAM.EXE" % shlex.quote(
                self.out + "/launcher/bin/axp98"), said)
        self.assertEqual(sorted(os.listdir(self.base)), sorted(
            ["build", "my axp98", name]))

    def test_showing_something_writes_nothing(self):
        self.do()
        before = self.files()
        for words in (["--version"], ["--help"], ["--info"]):
            subprocess.run([self.out + "/launcher/bin/axp98", *words],
                           check=False, capture_output=True, env={
                               "PATH": os.environ["PATH"], "HOME": self.base})
        for words in ([], ["--help"]):
            done = subprocess.run(
                [self.out + "/menu/bin/axp98-menu", *words], check=False,
                capture_output=True, text=True, env={
                    "PATH": os.environ["PATH"], "HOME": self.base})
            self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(self.files(), before)

    def test_again_over_an_older_one(self):
        self.do()
        old = self.out + "/wine/lib/wine/alpha-windows/old.dll"
        open(old, "wb").close()
        self.do()
        self.assertFalse(os.path.exists(old))
        self.assertIn("wine/bin/wineserver", self.files())

    def test_folder_with_other_files_stays_as_it_is(self):
        os.makedirs(self.out + "/wine")
        open(self.out + "/wine/mine", "wb").close()
        self.assertRaisesRegex(install.Problem, "other files", self.do)
        self.assertEqual(self.files(), {"wine/mine"})

    def test_empty_folder_is_taken(self):
        os.makedirs(self.out)
        self.do()

    def test_incomplete_build(self):
        os.unlink(self.build + "/dlls/a/x86_64-windows/a.dll")
        self.assertRaisesRegex(install.Problem, "not complete.*a.dll",
                               self.do)
        self.assertNotIn("wine/bin/wineserver", self.files())

    def test_more_missing_for_alpha_than_expected(self):
        os.unlink(self.build + "/dlls/a/alpha-windows/a.dll")
        self.assertIn("WARNING: this is more than expected: a.dll.",
                      self.do())

    def test_a_part_that_every_program_needs(self):
        os.unlink(self.build + "/dlls/ntdll/alpha-windows/ntdll.dll")
        self.assertRaisesRegex(install.Problem, "not complete.*ntdll.dll",
                               self.do)
        self.assertFalse(os.path.exists(self.out))

    def test_no_build(self):
        shutil.rmtree(self.build)
        self.assertRaisesRegex(install.Problem, "Build Wine first", self.do)

    def test_not_while_programs_run(self):
        self.do()
        program = self.out + "/wine/bin/sleeper"
        shutil.copy(shutil.which("sleep"), program)
        with subprocess.Popen([program, "60"]) as process:
            try:
                os.stat("/proc/%d/exe" % process.pid)
                self.assertRaisesRegex(install.Problem, "still running",
                                       self.do)
            finally:
                process.kill()

    def test_wrong_use(self):
        for words, code in (((), 2), (("a",), 2), (("--help",), 0)):
            done = subprocess.run([sys.executable, "-B", SCRIPT, *words],
                                  capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, code)
            self.assertIn("install.py BUILD FOLDER", done.stdout)


class Apply(unittest.TestCase):
    """apply.sh with a made-up Wine of one file and a series of two."""

    PATCH = """--- a/%(name)s
+++ b/%(name)s
@@ -1 +1 @@
-%(old)s
+%(new)s
"""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.here, self.source = scratch.name + "/w", scratch.name + "/src"
        for folder in ("/patches", "/../src/tools", "/../src/libs/winecrt0"):
            os.makedirs(self.here + folder)
        shutil.copy(os.path.dirname(SCRIPT) + "/apply.sh", self.here)
        self.write("w/WINE_VERSION", "wine-1.0-rc1 0123\n")
        self.write("w/series", "one.patch\ntwo.sh\n")
        self.write("w/patches/one.patch",
                   self.PATCH % {"name": "file", "old": "a", "new": "b"})
        self.write("w/patches/two.sh", "echo two >>file\n")
        self.write("src/VERSION", "Wine version 1.0-rc1\n")
        self.write("src/file", "a\n")
        self.write("src/configure.ac", "AC_INIT([x], [1])\nAC_OUTPUT\n")
        self.write("src/tools/make_requests",
                   "open(F, '>requests'); print F 'x';\n")

    def write(self, name, text):
        with open(os.path.join(os.path.dirname(self.here), name), "w",
                  encoding="utf-8") as file:
            file.write(text)

    def do(self):
        done = subprocess.run(
            ["bash", self.here + "/apply.sh", self.source], check=False,
            capture_output=True, text=True, stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout + done.stderr

    def test_all(self):
        code, said = self.do()
        self.assertEqual(code, 0, said)
        with open(self.source + "/file", encoding="utf-8") as file:
            self.assertEqual(file.read(), "b\ntwo\n")
        for name in ("configure", "requests"):
            self.assertTrue(os.path.exists(self.source + "/" + name), name)

    def test_another_version(self):
        self.write("src/VERSION", "Wine version 2.0\n")
        code, said = self.do()
        self.assertEqual(code, 1)
        self.assertIn("not the source code of wine-1.0-rc1", said)

    def test_not_twice(self):
        self.write("src/libs/winecrt0/alpha.c", "")
        code, said = self.do()
        self.assertEqual(code, 1)
        self.assertIn("already", said)

    def test_stops_at_the_first_error(self):
        self.write("src/file", "other\n")
        code, said = self.do()
        self.assertEqual(code, 1)
        self.assertIn("one.patch does not fit", said)
        self.assertFalse(os.path.exists(self.source + "/configure"))


if __name__ == "__main__":
    unittest.main()
