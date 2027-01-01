#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""The command run Mn: nothing that was not tested may be called passed."""

import importlib.machinery
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True


def _load():
    loader = importlib.machinery.SourceFileLoader(
        "axp98_run", os.path.join(HERE, "..", "run"))
    module = importlib.util.module_from_spec(
        importlib.util.spec_from_loader("axp98_run", loader))
    loader.exec_module(module)
    return module


run = _load()
P, F, N = run.PASSED, run.FAILED, run.NOT_JUDGED


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = folder.name
        env = {key: value for key, value in os.environ.items()
               if not key.startswith("AXP98_")}
        env["AXP98_TEST_DATA"] = os.path.join(self.top, "private")
        for patch in (mock.patch.dict(os.environ, env, clear=True),
                      mock.patch.object(run, "TOP", self.top)):
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, name, text, mode=0o644):
        path = os.path.join(self.top, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as out:
            out.write(text)
        os.chmod(path, mode)
        return path


class Parts(Case):
    def test_together(self):
        for states, wanted in (([P, P], P), ([P, N], N), ([N, F, P], F),
                               ([], N)):
            self.assertEqual(run.together(states), wanted)

    def small(self, *bodies):
        self.write("t/test_x.py", "import unittest\n"
                   "class A(unittest.TestCase):\n" + "".join(
                       "    def test_%d(self): %s\n" % pair
                       for pair in enumerate(bodies)) + "    x = 1\n")
        return run.python_tests("t", ["test_x"])

    def test_python_tests(self):
        self.assertEqual(self.small("pass", "pass"), (P, "2 tests"))
        self.assertEqual(self.small("pass", "self.skipTest('no tool')"),
                         (N, "2 tests, 1 of them left out"))
        state, reason = self.small("pass", "self.fail()")
        self.assertEqual((state, "FAILED (failures=1)" in reason), (F, True))
        self.assertEqual(self.small()[0], F)            # nothing ran
        self.assertEqual(run.python_tests("t", ["test_x.B"])[0], F)
        self.assertEqual(run.python_tests("t", ["test_y.B"])[0], N)

    def rust(self, version=0, said="", code=0):
        self.write("crate/Cargo.toml", "")
        self.write("said", said)
        self.write("pc98/tools/private-rust.sh",
                   "#!/bin/sh\n[ \"$3\" = --version ] && exit %d\n"
                   "cat %s/said; exit %d\n" % (version, self.top, code), 0o755)
        return run.rust_tests("crate", ["a"])

    def test_rust_tests(self):
        line = "test result: %s. %d passed; %d failed; %d ignored; 0 measured\n"
        self.assertEqual(run.rust_tests("none", [])[0], N)
        self.assertEqual(self.rust(version=1)[0], N)
        self.assertEqual(self.rust(said=line % ("ok", 3, 0, 0) +
                                   line % ("ok", 4, 0, 0)), (P, "7 tests"))
        self.assertEqual(self.rust(said=line % ("ok", 3, 0, 1)),
                         (N, "3 tests, 1 more left out"))
        self.assertEqual(self.rust(said=line % ("FAILED", 3, 1, 0),
                                   code=101)[0], F)
        self.assertEqual(self.rust(said="error: does not build", code=101)[0],
                         F)
        self.assertEqual(self.rust()[0], F)             # no test ran

    def test_a_part_that_hangs_is_stopped(self):
        code, _ = run.start(["sleep", "60"], seconds=0.3)
        self.assertEqual((code, run.result(code, "")[0]), (None, F))

    def test_the_memory_limit_is_put_in_front(self):
        with mock.patch.dict(os.environ, {"AXP98_CAPPED": "echo 'a b'"}):
            self.assertEqual(run.start(["false"]), (0, "a b false\n"))

    def test_what_is_not_there_yet(self):
        self.assertEqual(run.run_part({"later": "needs P5"}), (N, "needs P5"))
        part = {"command": ["true"], "needs": "engine/Cargo.toml"}
        self.assertEqual(run.run_part(part)[0], N)
        self.write("engine/Cargo.toml", "")
        self.assertEqual(run.run_part(part)[0], P)

    def test_private_commands(self):
        self.assertEqual(run.run_part({"private": "M9.1"})[0], N)
        self.write("private/private.json", json.dumps({
            "format": 1, "commands": {
                "M9.1": ["sh", "-c", "echo three titles"],
                "M9.2": ["sh", "-c", "echo no titles; exit 77"],
                "M9.3": ["sh", "-c", "echo broken; exit 3"]}}))
        for name, wanted in (("M9.1", (P, "three titles")),
                             ("M9.2", (N, "no titles")),
                             ("M9.3", (F, "broken")), ("M9.4", None)):
            found = run.run_part({"private": name})
            self.assertEqual(found if wanted else found[0], wanted or N)

    def test_a_broken_private_file_fails_and_does_not_end_the_run(self):
        self.write("private/private.json", "{")
        out = io.StringIO()
        self.assertEqual(run.check("M9", 1, {"text": "x", "parts": [
            {"what": "y", "private": "M9.1"}]}, out), F)
        self.assertIn("private.json", out.getvalue())

    def test_a_private_file_of_the_wrong_form(self):
        for value in ([1], "x", {"format": 1, "commands": [1]},
                      {"format": 1, "commands": {"M9.1": 5}}):
            self.write("private/private.json", json.dumps(value))
            out = io.StringIO()
            self.assertEqual(run.check("M9", 1, {"text": "x", "parts": [
                {"what": "y", "private": "M9.1"}]}, out), F, value)


class Always(Case):
    def test_privacy(self):
        self.assertEqual(run.privacy()[0], N)           # there is no scan
        os.environ["AXP98_PRIVACY_SCAN"] = self.write("scan.py", """
import sys
print(*sys.argv[1:]); print("CLEAN: 3 commits, 12 files, 0 findings")
sys.exit(int(open(%r).read()))
""" % os.path.join(self.top, "code"))
        # The folder for temporary files may lie in somebody's repository.
        os.environ["GIT_CEILING_DIRECTORIES"] = os.path.dirname(self.top)
        self.assertEqual(run.privacy(), (N, "no branch is checked out"))
        run.start(["git", "init", "-q", "-b", "work", self.top])
        for code, wanted in ((0, P), (1, F), (2, F), (77, N)):
            self.write("code", str(code))
            self.assertEqual(run.privacy(), (
                wanted, "CLEAN: 3 commits, 12 files, 0 findings"))

    def test_a_scan_that_read_nothing_is_not_passed(self):
        run.start(["git", "init", "-q", "-b", "work", self.top])
        for said in ("CLEAN: 0 commits, 0 files, 0 findings",
                     "CLEAN: 2 commits, 0 files", "clean", ""):
            self.write(run.SCAN, "print(%r)" % said)
            self.assertEqual(run.privacy()[0], N, said)
        self.write(run.SCAN, "print('FOUND: 0 commits, 0 files'); exit(1)")
        self.assertEqual(run.privacy()[0], F)

    def test_the_scan_in_the_tree_reads_the_whole_branch(self):
        """Without --all it leaves out what is on a server already."""
        self.write(run.SCAN, "import sys\n"
                   "print([word for word in sys.argv if '/' not in word], "
                   "'1 commits, 1 files')")
        run.start(["git", "init", "-q", "-b", "work", self.top])
        os.environ["AXP98_PRIVACY_OPTIONS"] = "--titles 'my list'"
        state, said = run.privacy()
        self.assertEqual(state, P)
        for word in ("'--all'", "'--titles', 'my list'", "'work'"):
            self.assertIn(word, said)

    def clone(self):
        """A copy of a repository whose only branch is on the server."""
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
        old, new = (os.path.join(self.top, name) for name in ("old", "new"))
        run.start([*git, "init", "-q", "-b", "main", old])
        for name, text in (("a", "x"), ("b", "y")):
            self.write("old/" + name, text)
            run.start([*git, "-C", old, "add", name])
            run.start([*git, "-C", old, "commit", "-qm", name])
        self.assertEqual(run.start([*git, "clone", "-q", old, new])[0], 0)
        return new

    def test_the_clean_check_reads_every_commit(self):
        """Also when all of them are on the server, and when there is none."""
        with mock.patch.object(run, "TOP", self.clone()), \
                mock.patch.object(run, "HERE", self.write(
                    "here/ci/clean.py", "import os, sys\n"
                    "print(os.popen('git rev-list --count ' + sys.argv[2])"
                    ".read().strip() if sys.argv[1:] else 9, 'files')\n")
                                  .rpartition("/ci/")[0]):
            self.assertEqual(run.clean(), (P, "9 files; 2 files"))

    def test_clean_reads_this_tree(self):
        with mock.patch.object(run, "TOP", os.path.normpath(
                os.path.join(HERE, "..", "..", ".."))):
            state, reason = run.clean()
        self.assertEqual(state, P, reason)
        for count in re.findall(r"(\d+) files", reason):
            self.assertGreater(int(count), 100)


class Gates(Case):
    """Stop 0, Stop 1 and the sample, with judged lines in place of runs."""

    def judge(self, lines, sixty=P, gate=None, word="results"):
        module = mock.Mock()
        module.store.folder.return_value = self.top
        module.store.read.return_value = {
            "format": 1, "gate": gate or ["t%d" % n for n in range(14)],
            word: ["x.jsonl"]}
        module.store.sixty.return_value = {"state": sixty, "reason": ""}
        module.judge_lines.return_value = lines
        from importlib import import_module
        sys.path.insert(0, os.path.join(HERE, "..", "judge"))
        module.levels = import_module("levels")
        return module

    @staticmethod
    def lines(side, *states):
        return [{"title": "t%d" % n, "side": side, "second": N,
                 "levels": {"L1": P, "L3": state}}
                for n, state in enumerate(states)]

    def test_gate_v1(self):
        for count, wanted in ((14, P), (13, F)):
            self.assertEqual(run.own_gate_v1(self.judge(self.lines(
                "v1", *[N] * count)))[0], wanted)
        self.assertEqual(run.own_gate_v1(self.judge([], gate=["a"]))[0], N)

    def test_stop0(self):
        def state(*states, **more):
            return run.own_stop0(self.judge(self.lines("neetan", *states),
                                            **more))[0]
        self.assertEqual(state(*[P] * 8, *[F] * 6), P)
        self.assertEqual(state(*[P] * 7, *[F] * 7), F)
        self.assertEqual(state(*[P] * 7, N, *[F] * 6), N)
        self.assertEqual(state(*[P] * 7), N)            # seven never ran
        self.assertEqual(state(*[P] * 14, sixty=N), N)  # the judge first
        self.assertEqual(state(*[P] * 14, sixty=F), N)

    def test_stop0_takes_the_best_setting(self):
        lines = self.lines("neetan", *[F] * 14) + self.lines(
            "neetan", *[P] * 8)
        self.assertEqual(run.own_stop0(self.judge(lines))[0], P)

    def test_stop1(self):
        def state(old, new, **more):
            return run.own_stop1(self.judge(
                self.lines("v1", *old) + self.lines("own", *new), **more))[0]
        self.assertEqual(state([P] * 14, [P] * 11 + [F] * 3), P)
        self.assertEqual(state([P] * 14, [P] * 10 + [F] * 4), F)
        self.assertEqual(state([P] * 14, [P] * 10 + [F] * 3 + [N]), N)
        self.assertEqual(state([F] * 14, [F] * 14), P)
        self.assertEqual(state([P] * 14, [P] * 14, sixty=N), N)

    def test_sample(self):
        def state(old, new, **more):
            return run.own_sample(self.judge(
                self.lines("v1", *old) + self.lines("own", *new),
                word="sample", **more))[0]
        self.assertEqual(state([P] * 50 + [F] * 50, [P] * 30 + [F] * 70), P)
        self.assertEqual(state([P] * 50 + [F] * 50, [P] * 29 + [F] * 71), F)
        self.assertEqual(state([P] * 50 + [F] * 50, [P] * 29 + [F] * 70), N)
        self.assertEqual(state([P] * 50, [P] * 50), N)      # not 100 titles
        self.assertEqual(state([P] * 100, [P] * 100, sixty=N), N)


class Table(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(HERE, "..", "milestones.json"),
                  encoding="utf-8") as source:
            self.table = {name: entry for name, entry in
                          json.load(source).items() if name[0] == "M"}

    def parts(self):
        for name, entry in self.table.items():
            for number, line in enumerate(entry["lines"], 1):
                for part in line["parts"]:
                    yield "%s.%d" % (name, number), part

    def test_every_line_of_the_design_is_there(self):
        self.assertEqual(
            {name: len(entry["lines"]) for name, entry in self.table.items()},
            {"M0": 7, "M1": 7, "M2": 4, "M3": 8, "M4": 5, "M5": 3, "M6": 3,
             "M7": 5})

    def test_every_part_can_be_run(self):
        kinds = {"later", "tests", "cargo", "command", "private", "own"}
        names = []
        for place, part in self.parts():
            self.assertEqual(len(kinds & set(part)), 1, (place, part))
            self.assertLessEqual(set(part), kinds | {
                "what", "names", "packages", "needs"}, place)
            if "own" in part:
                self.assertIn(part["own"], run.OWN)
            if "private" in part:
                self.assertTrue(part["private"].startswith(place), part)
                names.append(part["private"])
        self.assertEqual(len(names), len(set(names)))

    def test_named_test_classes_exist(self):
        for place, part in self.parts():
            for name in part.get("names", ()):
                module, *inside = name.split(".")
                path = os.path.join(HERE, "..", "..", "..", part["tests"],
                                    module + ".py")
                if os.path.isfile(path) and inside:
                    with open(path, encoding="utf-8") as source:
                        text = source.read()
                    self.assertRegex(text, r"(?m)^class %s\(" % re.escape(
                        inside[0]), place)
                    for test in inside[1:]:
                        self.assertIn("def %s(" % test, text)


class Command(Case):
    def main(self, *arguments):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            try:
                code = run.main(arguments)
            except SystemExit as end:
                code = end.code
        return code, out.getvalue()

    def test_exit_codes_and_the_text(self):
        for states, wanted in (([P, P], 0), ([P, N], 77), ([N, F], 1)):
            with mock.patch.object(run, "run_part", side_effect=[
                    (state, "why") for state in states] * 9):
                code, said = self.main("M5", "--line", "2", "--line", "2")
            self.assertEqual(code, wanted, said)
            self.assertIn("M5.2", said)
            self.assertIn("why", said)

    def test_line_0_belongs_to_every_milestone(self):
        self.write(run.SCAN, "raise SystemExit(1)")
        run.start(["git", "init", "-q", "-b", "work", self.top])
        with mock.patch.object(run, "run_part", return_value=(P, "")), \
                mock.patch.dict(run.ALWAYS["parts"][0],
                                run=lambda: (P, "")):
            code, said = self.main("M5")
        self.assertEqual(code, 1)           # the privacy scan found something
        self.assertRegex(said, "M5: 3 passed, 1 failed, 0 not judged")

    def test_wrong_use(self):
        for words in ((), ("M9",), ("M5", "--line", "4")):
            self.assertEqual(self.main(*words)[0], 2)
        code, said = self.main("--list")
        self.assertEqual((code, said.count("\n")), (0, 8 + 42))


if __name__ == "__main__":
    unittest.main()
