#!/usr/bin/env python3
"""test_scripts.py: tests of the scripts in this folder themselves.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

Wine is played by a small shell script and the "programs" are shell scripts too, so neither a build nor a desktop is needed,
only bash, bwrap and Python 3. The closed box of desktop-run.sh is the real one. Nothing opens a window. Takes under a minute.
Run it with: python3 -B alpha/tests/sessions/test_scripts.py
"""
import math
import os
import re
import shlex
import socket
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.realpath(__file__))
TOP = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
import parts  # noqa: E402

# "wine FILE ARGUMENTS" runs the file as a shell script in the folder of the program
FAKE_WINE = """#!/bin/sh
case $1 in
wineboot) mkdir -p "$WINEPREFIX"; echo made >"$WINEPREFIX/user.reg" ;;
reg) ;;
*) file=$1; shift; case $file in /*) ;; *) file=./$file ;; esac; exec /bin/sh "$file" "$@" ;;
esac
"""

# what a curious program can find out and change; it reports on its standard output
PROBE = """
echo "secrets: $(find / \\( -path /proc -o -path /usr -o -path /sys \\) -prune -o -name 'secret*' -print 2>/dev/null | sort | paste -sd' ')"
for place in /program /work /work/run /work/run/programs /work/build /work/src /work/src/nls /usr; do
    if echo x 2>/dev/null >$place/planted; then echo "wrote: $place"; fi
done
echo x >"$WINEPREFIX/drive" && echo "wrote: prefix"
echo "arguments: $*"
exit 7
"""


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(text if isinstance(text, bytes) else text.encode())
    os.chmod(path, mode)
    return path


def tree(folder):
    """every file below the folder with its content"""
    result = {}
    for place, _, names in os.walk(folder):
        for name in names:
            path = os.path.join(place, name)
            if os.path.isfile(path):
                with open(path, "rb") as f:
                    result[os.path.relpath(path, folder)] = f.read()
    return result


def pe_file(machine):
    """the smallest file that names a processor in the way of a Windows program"""
    return b"MZ".ljust(60, b"\0") + struct.pack("<I", 64) + b"PE\0\0" + struct.pack("<H", machine) + bytes(18)


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="axp98-scripts-")
        self.addCleanup(folder.cleanup)
        self.tmp = os.path.realpath(folder.name)
        self.work = os.path.join(self.tmp, "work")
        write(self.work + "/build/wine", FAKE_WINE, 0o755)
        write(self.work + "/build/server/wineserver", "#!/bin/sh\n", 0o755)
        for name in ("nls", "fonts"):
            write(self.work + "/src/%s/file" % name, "x")
        os.makedirs(self.work + "/run")

    def script(self, name, *args, **env):
        """runs a script of this folder; the result has all of its output in stdout"""
        base = {"PATH": env.pop("PATH", os.environ["PATH"]), "HOME": self.tmp + "/home", "LC_ALL": "C.UTF-8"}
        return subprocess.run([os.path.join(HERE, name), *args], env={**base, **env}, text=True, timeout=120, check=False,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


class DesktopRun(Base):
    """desktop-run.sh: what the program can see and change, and what the plan says"""

    def setUp(self):
        super().setUp()
        self.runtime = self.tmp + "/runtime"
        os.makedirs(self.runtime)
        self.sockets = []
        self.listen(self.runtime + "/wayland-0")
        os.makedirs(self.tmp + "/home")
        write(self.tmp + "/home/secret-home", "x")
        write(self.work + "/secret-work", "x")
        write(self.work + "/src/secret-source", "x")
        write(self.work + "/run/secret-run", "x")
        write(self.work + "/run/programs/secret-program", "x")
        self.program = write(self.tmp + "/apps/one/probe.exe", PROBE)
        write(self.tmp + "/apps/secret-neighbour", "x")

    def listen(self, path):
        s = socket.socket(socket.AF_UNIX)
        s.bind(path)
        self.sockets.append(s)
        self.addCleanup(s.close)

    def start(self, *args, **env):
        base = {"AXP98_DESKTOP": self.work, "XDG_RUNTIME_DIR": self.runtime, "WAYLAND_DISPLAY": "wayland-0"}
        base.update(env)
        return self.script("desktop-run.sh", *args, **{k: v for k, v in base.items() if v is not None})

    def refused(self, text, *args, **env):
        """the script must end with an error, say why, and start nothing, with and without --yes"""
        for yes in ((), ("--yes",)):
            before = tree(self.tmp)
            r = self.start(*yes, *args, **env)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            self.assertIn(text, r.stdout)
            self.assertNotIn("command:", r.stdout)
            self.assertEqual(tree(self.tmp), before)

    def test_program_sees_and_changes_nothing_else(self):
        before = tree(self.tmp)
        r = self.start("--yes", self.program, "a b", "c")
        self.assertEqual(r.returncode, 7, r.stdout)
        self.assertIn("secrets: \n", r.stdout)
        self.assertEqual(re.findall("wrote: (.*)", r.stdout), ["prefix"])
        self.assertIn("arguments: a b c\n", r.stdout)
        after = {k: v for k, v in tree(self.tmp).items() if not k.startswith("work/run/desktop-prefix")}
        self.assertEqual(after, before)

    def test_write_opens_only_the_folder_of_the_program(self):
        before = tree(self.tmp)
        r = self.start("--yes", "--write", self.program)
        self.assertEqual(r.returncode, 7, r.stdout)
        self.assertIn("secrets: \n", r.stdout)
        self.assertEqual(re.findall("wrote: (.*)", r.stdout), ["/program", "prefix"])
        after = {k: v for k, v in tree(self.tmp).items() if not k.startswith("work/run/desktop-prefix")}
        self.assertEqual(after.pop("apps/one/planted"), b"x\n")
        self.assertEqual(after, before)

    def test_plan_says_what_the_program_gets(self):
        before = tree(self.tmp)
        r = self.start(self.program)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertRegex(r.stdout, r"(?m)^program folder: +%s \(1 entry\)$" % re.escape(self.tmp + "/apps/one"))
        self.assertIn("It can read all of this folder and change nothing in it.", r.stdout)
        self.assertIn("Nothing was started.", r.stdout)
        r = self.start("--write", self.program)
        self.assertIn("It can read, CHANGE AND DELETE everything in this folder.", r.stdout)
        self.assertEqual(tree(self.tmp), before)

    def test_plan_prints_the_command_as_it_would_be_typed(self):
        path = write(self.tmp + "/apps/two words/my probe.exe", PROBE)
        r = self.start(path, "x  y")
        line = r.stdout.split("command:\n")[1].split("\n")[0]
        words = shlex.split(line)
        self.assertEqual(words[-2:], ["my probe.exe", "x  y"])
        self.assertEqual(words[words.index("/program") - 1], self.tmp + "/apps/two words")
        self.assertNotRegex(line.strip().replace("x\\ \\ y", ""), "  ")
        r = self.start("--wait-prefix")
        self.assertIn("bwrap", shlex.split(r.stdout.split("command:\n")[1].split("\n")[0]))

    def test_link_is_refused(self):
        os.symlink(self.program, self.tmp + "/apps/link.exe")
        self.refused("is a link to %s" % self.program, self.tmp + "/apps/link.exe")

    def test_folder_that_holds_too_much_is_refused(self):
        self.refused("a folder of its own", write(self.tmp + "/home/probe.exe", PROBE))
        self.refused("a folder of its own", write(self.tmp + "/probe.exe", PROBE))
        self.refused("a folder of its own", write(self.work + "/probe.exe", PROBE), HOME="/nowhere")

    def test_originals_are_never_opened_for_writing(self):
        original = write(self.tmp + "/originals/disc/probe.exe", PROBE)
        folder = self.tmp + "/originals"
        self.refused("must not be changed", "--write", original, AXP98_PROGRAMS=folder)
        self.refused("must not be changed", "--write", write(self.work + "/build/programs/x/probe.exe", PROBE))
        r = self.start("--yes", original, AXP98_PROGRAMS=folder)
        self.assertEqual(r.returncode, 7, r.stdout)
        self.assertEqual(sorted(tree(folder)), ["disc/probe.exe"])

    def test_display_of_another_computer_is_refused(self):
        for display in ("otherhost:0", "localhost:10.0", "tcp/otherhost:0", ":../x", ":"):
            self.refused("Only a screen of this computer", self.program, WAYLAND_DISPLAY=None, DISPLAY=display)

    def test_missing_connections_are_named(self):
        self.refused("/tmp/.X11-unix/X59999 is not there", self.program, WAYLAND_DISPLAY=None, DISPLAY=":59999")
        self.refused("/tmp/.X11-unix/X59999 is not there", "--x11", self.program, DISPLAY="unix:59999.0")
        self.refused(self.runtime + "/wayland-7 is not there", self.program, WAYLAND_DISPLAY="wayland-7")
        self.refused("/pulse/native is not there", "--sound", self.program)
        os.makedirs(self.runtime + "/pulse")
        self.listen(self.runtime + "/pulse/native")
        r = self.start("--sound", self.program)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_one_windows_folder_is_not_used_twice_at_once(self):
        """each box has its own Wine server, and two servers would overwrite each other's registry"""
        ready = self.runtime + "/ready"
        os.mkfifo(ready)
        write(self.work + "/run/desktop-prefix/user.reg", "x")
        waiting = write(self.tmp + "/apps/two/wait.exe", "echo running; read line; exit 0\n")
        env = {"PATH": os.environ["PATH"], "HOME": self.tmp + "/home", "AXP98_DESKTOP": self.work, "XDG_RUNTIME_DIR": self.runtime,
               "WAYLAND_DISPLAY": "wayland-0"}
        with subprocess.Popen([os.path.join(HERE, "desktop-run.sh"), "--yes", waiting], env=env, text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as first:
            for line in first.stdout:
                if line == "running\n":
                    break
            r = self.start("--yes", self.program)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("another program is still running", r.stdout)
            first.communicate("go\n", timeout=30)
        self.assertEqual(first.returncode, 0)
        self.assertEqual(self.start("--yes", self.program).returncode, 7)


class WineTests(Base):
    """wine-tests.sh: only two complete results of this run that are really equal may count as the same"""
    GOOD = "0124:x.c:10:0.100 Test failed: got %s expected 0\n0124:x: 50 tests executed (0 marked as todo, 1 failure), 0 skipped.\n"

    def setUp(self):
        super().setUp()
        self.out = self.tmp + "/out"

    def put(self, arch, text, code=1, test="x"):
        body = "cat <<'EOT'\n%sEOT\n%s\nexit %d\n" % (text, "sleep 30" if code is None else "", code or 0)
        write(self.work + "/build/dlls/some/tests/%s-windows/some_test.exe" % arch, body)
        return "some:" + test

    def compare(self, *tests):
        return self.script("wine-tests.sh", self.out, *tests, AXP98_BUILD=self.work + "/build", AXP98_SESSION="x11", LIMIT="2",
                           WINEPREFIX=self.tmp + "/prefix")

    def test_same(self):
        self.put("alpha", self.GOOD % "7")
        t = self.put("i386", (self.GOOD % "7").replace("0124:", "0a28:").replace("0.100", "3.217"))
        r = self.compare(t)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertRegex(r.stdout, r"^same x11 some:x: 50 tests executed .*; alpha \d+ s, i386 \d+ s\n$")

    def test_different(self):
        self.put("alpha", self.GOOD % "7")
        r = self.compare(self.put("i386", self.GOOD % "8"))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertRegex(r.stdout, "^DIFF x11 some:x: .*2 lines differ\n$")

    def test_different_long_numbers(self):
        """an error code or a colour has eight digits, so such a difference must be shown"""
        self.put("alpha", self.GOOD % "0x12345678")
        r = self.compare(self.put("i386", self.GOOD % "0xdeadbeef"))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertRegex(r.stdout, r"^DIFF x11 some:x: .*2 lines differ, only in long numbers \(addresses, error codes, colours\)\n$")

    def test_results_of_an_earlier_run_do_not_count(self):
        for name in ("x11-some-x-alpha.txt", "x11-some-x-i386.txt", "x11-some-x-alpha.log", "x11-some-x-i386.log"):
            write(self.out + "/" + name, "x: 50 tests executed\nexit code 0\n")
        r = self.compare("some:x")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(r.stdout, "NONE x11 some:x: no test program for alpha i386\n")
        self.assertEqual(os.listdir(self.out), [])

    def test_one_program_missing(self):
        r = self.compare(self.put("i386", self.GOOD % "7"))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(r.stdout, "NONE x11 some:x: no test program for alpha\n")

    def test_no_complete_result(self):
        for arch in ("alpha", "i386"):
            t = self.put(arch, "0124:x.c:10:0.1 Test failed: x\n")
        r = self.compare(t)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertRegex(r.stdout, "^NONE x11 some:x: no complete result, alpha: exit code 1, i386: exit code 1; alpha")

    def test_result_of_a_child_is_not_the_result_of_the_test(self):
        """a test can start itself again; the child says "tests executed" too, long before its parent is ready"""
        child = "0128:x: 19 tests executed (0 marked as todo, 0 failures), 0 skipped.\n0124:x.c:20:0.300 Test failed: no answer\n"
        self.put("alpha", child, 1)
        r = self.compare(self.put("i386", child, 1))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertRegex(r.stdout, "^NONE x11 some:x: no complete result, alpha: exit code 1, i386: exit code 1; alpha")
        self.put("alpha", child, None)
        r = self.compare(self.put("i386", child, None))
        self.assertRegex(r.stdout, r"^TIME x11 some:x: stopped after 2 s \(alpha i386\); alpha")

    def test_nothing_was_tested(self):
        for arch in ("alpha", "i386"):
            t = self.put(arch, "0124:x: 0 tests executed (0 marked as todo, 0 failures), 0 skipped.\n", 0)
        r = self.compare(t)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertRegex(r.stdout, "^NONE x11 some:x: no complete result, alpha: 0 tests, i386: 0 tests; alpha")

    def test_time_limit(self):
        self.put("alpha", "started\n", None)
        r = self.compare(self.put("i386", self.GOOD % "7"))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertRegex(r.stdout, r"^TIME x11 some:x: stopped after 2 s \(alpha\); alpha")

    def test_124_failures_are_not_the_time_limit(self):
        for arch in ("alpha", "i386"):
            t = self.put(arch, self.GOOD % "7", 124)
        self.assertRegex(self.compare(t).stdout, "^same ")


class Sound(Base):
    """sound.sh: the tone must arrive AND the program must end by itself; a stand-in plays the part of the sound server"""

    def setUp(self):
        super().setUp()
        tone = array_of_tone(440, 3)
        write(self.tmp + "/tone.raw", tone)
        write(self.tmp + "/silence.raw", bytes(len(tone)))
        write(self.tmp + "/bin/parec", "#!/bin/sh\ncat \"$RECORDING\"\nexec sleep 60\n", 0o755)

    def play(self, program, recording="tone.raw", **env):
        path = write(self.tmp + "/apps/play.exe", program)
        return self.script("sound.sh", path, "/play", "@WAV", AXP98_BUILD=self.work + "/build", AXP98_SESSION="x11", LIMIT="2",
                           WINEPREFIX=self.tmp + "/prefix", RECORDING=self.tmp + "/" + recording,
                           PATH=self.tmp + "/bin:" + os.environ["PATH"], **env)

    def test_plays_and_ends(self):
        r = self.play("echo \"file: $2\"; exit 1\n")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertRegex(r.stdout, r"(?m)^file: Z:\\.*\\tone\.wav$")
        self.assertRegex(r.stdout, r"(?m)^ok   the program ended by itself, exit code 1$")
        self.assertRegex(r.stdout, r"(?m)^ok   3\.0 s of sound, 100 %")

    def test_program_that_never_ends_is_a_failure(self):
        r = self.play("exec sleep 30\n")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertRegex(r.stdout, r"(?m)^FAIL the program did not end by itself and was stopped after 2 s$")
        self.assertRegex(r.stdout, r"(?m)^ok   3\.0 s of sound")

    def test_program_that_is_meant_to_be_stopped(self):
        r = self.play("exec sleep 30\n", STOP="1")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertRegex(r.stdout, r"(?m)^     the program was stopped after 2 s, as asked with STOP=1$")

    def test_silence_is_a_failure(self):
        r = self.play("exit 0\n", "silence.raw")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("FAIL no sound arrived", r.stdout)


def array_of_tone(freq, seconds):
    return b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * freq * n / 22050))) for n in range(seconds * 22050))


class FindProgram(Base):
    """show.sh takes the user's programs from any folder, but only those for Alpha"""

    def find(self, name, **env):
        # without a home folder and with a socket as input bash would read the user's settings, and these write files here
        r = subprocess.run(["bash", "--norc", "-c", '. "$0/wine-env.sh"; find_program "$1"', HERE, name], text=True, check=False,
                           env={"PATH": os.environ["PATH"], "HOME": self.tmp, "ORIG": self.tmp + "/orig", **env}, cwd=self.tmp,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        return r.returncode, r.stdout.strip().replace(self.tmp + "/orig/", "")

    def test_plain_folder(self):
        write(self.tmp + "/orig/WINVER.EXE", pe_file(0x184))
        self.assertEqual(self.find("winver.exe"), (0, "WINVER.EXE"))

    def test_other_processors_are_passed_over(self):
        write(self.tmp + "/orig/a/winver.exe", pe_file(0x14c))
        write(self.tmp + "/orig/b/winver.exe", pe_file(0x284))
        write(self.tmp + "/orig/c/winver.exe", b"MZ")
        self.assertEqual(self.find("winver.exe"), (1, ""))
        write(self.tmp + "/orig/d/winver.exe", pe_file(0x184))
        self.assertEqual(self.find("winver.exe"), (0, "d/winver.exe"))

    def test_part_of_the_path_chooses(self):
        write(self.tmp + "/orig/a/winver.exe", pe_file(0x184))
        write(self.tmp + "/orig/i386/winver.exe", pe_file(0x14c))
        self.assertEqual(self.find("winver.exe", ORIG_PART="i386"), (0, "i386/winver.exe"))


class Parts(Base):
    """parts.py: a damaged file is a fault of the build and not of the script"""

    def test_machine(self):
        for data, expected in ((pe_file(0x184), 0x184), (pe_file(0x14c), 0x14c), (b"", None), (b"MZ" + bytes(8), None),
                               (b"MZ".ljust(60, b"\0") + struct.pack("<I", 1 << 31), None), (bytes(200), None),
                               (pe_file(0x184)[:69], None)):
            self.assertEqual(parts.machine(write(self.tmp + "/file.dll", data)), expected)

    def test_damaged_files_are_reported(self):
        dlls = self.work + "/build/dlls/"
        for arch, number in (("alpha", 0x184), ("i386", 0x14c), ("x86_64", 0x8664)):
            write(dlls + "winex11.drv/%s-windows/winex11.drv" % arch, pe_file(number))
        write(dlls + "winex11.drv/alpha-windows/winex11.drv", b"MZ damaged")
        write(dlls + "winex11.drv/winex11.so", b"no library")
        r = self.script("parts.py", self.work + "/build")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertNotIn("Traceback", r.stdout)
        self.assertRegex(r.stdout, "winex11.drv/alpha-windows/winex11.drv is not a complete Windows file")
        self.assertRegex(r.stdout, "winex11.drv/winex11.so is not a complete Linux library")
        self.assertIn("0 of %d parts complete" % len(parts.PARTS), r.stdout)


class Texts(unittest.TestCase):
    def test_nothing_is_left_behind(self):
        self.assertEqual([n for n in os.listdir(HERE) if n.startswith(".") or n == "__pycache__"], [])

    def test_every_file_names_its_licence(self):
        line = "axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later."
        files = [os.path.join(HERE, n) for n in os.listdir(HERE) if os.path.isfile(os.path.join(HERE, n))]
        for path in files + [os.path.join(TOP, "alpha/wine/configure-desktop.sh")]:
            with open(path, encoding="utf-8") as f:
                self.assertIn(line, " ".join(f.read().split()), path)


if __name__ == "__main__":
    unittest.main()
