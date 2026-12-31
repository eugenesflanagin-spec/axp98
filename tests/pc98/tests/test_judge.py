#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""The judge: with pictures that these tests draw themselves, and, when
NEETAN_AUTO names neetan-auto, with the free test disks. The disks that fail on
purpose must never reach a good level."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
for folder in ("judge", "disks", "yardstick"):
    sys.path.insert(0, os.path.join(TOP, "tests/pc98", folder))

import build                                                # noqa: E402
import headless                                             # noqa: E402
import judge                                                # noqa: E402
import levels                                               # noqa: E402
import look                                                 # noqa: E402
import store                                                # noqa: E402

RUNNER = os.environ.get("NEETAN_AUTO", "")
P, F, N = levels.PASSED, levels.FAILED, levels.NOT_JUDGED


def title(word="AXP", colour=(255, 200, 40), bright=1.0):
    """A dark title screen as many programs have it: little is drawn."""
    picture = Image.new("RGB", (640, 400))
    draw = ImageDraw.Draw(picture)
    for number, letter in enumerate(word):
        left, top = 100 + 150 * number, 30 + 30 * (ord(letter) % 6)
        draw.rectangle((left, top, left + 60, top + 50), outline=colour,
                       width=8)
        draw.line((left, top, left + 10 * (ord(letter) % 7), top + 60),
                  fill=(90, 90, 255), width=6)
    draw.text((260, 300), "PUSH ANY KEY", fill=(255, 255, 255))
    return picture.point(lambda value: int(value * bright))


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.count = 0

    def save(self, picture, name=None):
        self.count += 1
        path = os.path.join(self.folder, name or "p%d.png" % self.count)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        picture.save(path)
        return path

    def run_of(self, *pictures, start=10, step=5, **more):
        return dict({"outside": True, "pictures": [
            {"file": self.save(picture), "at": start + step * n}
            for n, picture in enumerate(pictures)]}, **more)

    def entry(self, picture, screen="title", **more):
        return dict({"screen": screen, "file": self.save(picture)}, **more)


BLACK = Image.new("RGB", (640, 400))


class Pictures(Case):
    def compare(self, one, two, **more):
        return look.compare(look.load(self.save(one)),
                            look.load(self.save(two)), **more)

    def test_what_counts_as_drawn(self):
        self.assertFalse(look.measure(look.load(self.save(BLACK)))["draws"])
        self.assertTrue(look.measure(look.load(self.save(title())))["draws"])
        two = BLACK.copy()                      # many points, two colours
        two.paste((255, 255, 255), (0, 0, 640, 200))
        self.assertFalse(look.measure(look.load(self.save(two)))["draws"])
        few = BLACK.copy()                      # many colours, few points
        for number in range(60):
            few.putpixel((number, 7), (number * 4, 99, 255 - number))
        self.assertFalse(look.measure(look.load(self.save(few)))["draws"])

    def test_a_black_screen_is_not_a_dark_title(self):
        """The limit of the design alone would accept it."""
        found = self.compare(BLACK, title())
        self.assertLess(found.mean, look.LIMIT)
        self.assertAlmostEqual(found.part, 1)
        self.assertFalse(found.same)

    def test_half_faded_and_wrong_titles(self):
        self.assertFalse(self.compare(title(bright=.6), title()).same)
        self.assertFalse(self.compare(title("QZJ"), title()).same)

    def test_a_bright_picture_has_to_be_near_as_well(self):
        """Here the limit of the design is the stricter one."""
        bright = BLACK.copy()
        bright.paste((255, 255, 255), (0, 0, 640, 199))
        other = bright.copy()
        other.paste((0, 0, 0), (0, 0, 640, 25))
        found = self.compare(other, bright)
        self.assertLess(found.part, look.PART)
        self.assertGreater(found.mean, look.LIMIT)
        self.assertFalse(found.same)

    def test_small_differences_are_allowed(self):
        self.assertTrue(self.compare(title(bright=.93), title()).same)
        other = title()                         # another font
        ImageDraw.Draw(other).rectangle((260, 300, 272, 310), fill=0)
        self.assertTrue(self.compare(other, title()).same)

    def words(self, lines, shapes):
        """A text screen. `shapes` draws a character in a cell of 8 x 16."""
        picture = BLACK.copy()
        draw = ImageDraw.Draw(picture)
        for row, line in enumerate(lines):
            for column, letter in enumerate(line):
                if letter != " ":
                    shapes(draw, column * 8, row * 16, ord(letter))
        return picture

    def test_the_same_text_in_two_fonts(self):
        """Two emulators, two fonts: hardly one point is the same, but the
        same cells are filled."""
        def thin(draw, x, y, code):
            draw.line((x + 1, y + 3, x + 5, y + 12), fill="white")
            draw.line((x + 1 + code % 3, y + 3, x + 1, y + 12), fill="white")

        def tall(draw, x, y, code):
            draw.line((x + 6, y + 2, x + 6, y + 11), fill="white")
            draw.line((x + 2, y + 2 + code % 3, x + 6, y + 11), fill="white")
        lines = ["", "MEMORY 640KB OK", "Press the space bar", "", "A START"]
        one, two = self.words(lines, thin), self.words(lines, tall)
        points = np.abs(np.asarray(one).astype(int) - np.asarray(two)).mean()
        self.assertGreater(points / np.asarray(two).mean(), 1)
        self.assertTrue(self.compare(one, two).same)
        other = self.words(["Bad command", "", "", "or file name"], thin)
        self.assertFalse(self.compare(other, two).same)

    def test_a_line_that_is_missing_is_only_seen_in_its_own_area(self):
        """A known limit of the judge, see the README."""
        late = title()
        late.paste(0, (250, 290, 400, 320))
        self.assertTrue(self.compare(late, title()).same)
        self.assertFalse(self.compare(late, title(),
                                      area=(240, 280, 420, 330)).same)

    def test_a_menu_that_opened_is_another_screen(self):
        menu = title()
        draw = ImageDraw.Draw(menu)
        draw.rectangle((200, 250, 420, 390), outline=(255, 60, 60), width=8)
        self.assertFalse(self.compare(menu, title()).same)
        self.assertFalse(self.compare(title(), menu).same)

    def test_a_height_that_is_no_number_of_cells(self):
        box = (0, 0, 637, 391)
        self.assertTrue(self.compare(title(bright=.95).crop(box),
                                     title().crop(box)).same)
        self.assertAlmostEqual(self.compare(BLACK.crop(box),
                                            title().crop(box)).part, 1)

    def test_a_moving_part_is_left_out(self):
        moving = title()
        moving.paste((0, 200, 0), (0, 230, 640, 280))
        self.assertFalse(self.compare(moving, title()).same)
        self.assertTrue(self.compare(
            moving, title(), leave_out=[(0, 230, 640, 280)]).same)
        self.assertTrue(self.compare(
            moving, title(), area=(80, 20, 500, 199)).same)

    def test_what_cannot_be_compared(self):
        for words, more in (
                ("empty", {"area": (0, 0, 50, 50)}),
                ("nothing is left", {"leave_out": [(0, 0, 640, 400)]})):
            with self.assertRaisesRegex(look.PictureError, words):
                self.compare(title(), title(), **more)
        with self.assertRaisesRegex(look.PictureError, "different sizes"):
            self.compare(title().resize((320, 200)), title())
        with self.assertRaisesRegex(look.PictureError, "not inside"):
            look.load(self.save(title()), (0, 0, 641, 400))

    def test_the_place_inside_a_whole_screen(self):
        screen = Image.new("RGB", (900, 700), (70, 90, 120))
        ImageDraw.Draw(screen).rectangle((100, 100, 760, 130), fill="gray")
        screen.paste(title(bright=.95), (111, 131))
        self.assertEqual(
            look.find_area(np.asarray(screen).astype(np.int16),
                           np.asarray(title()).astype(np.int16)),
            (111, 131, 751, 531))


class Texts(unittest.TestCase):
    def test_failures(self):
        for lines in (
                ["A>GAME", "Bad command or file name", "", "A>"],
                ["", "  コマンドまたはファイル名が違います．", ""],
                ["System   ERROR: NOT READY reading drive B"],
                ["Ｄｉｖｉｄｅ　ｏｖｅｒｆｌｏｗ"],
                ["   システムディスクをセット", "してください"],
                ["A:\\>"], ["C:¥GAME>", "", ""], ["b", "A>"]):
            with self.subTest(lines):
                self.assertTrue(levels.failure_text(lines))

    def test_no_failures(self):
        for lines in ([], [""], ["PUSH ANY KEY"], ["HP 100>", ""],
                      ["A>GAME", "Loading..."], ["LEVEL A> 1"]):
            with self.subTest(lines):
                self.assertEqual(levels.failure_text(lines), "")

    def test_the_list_holds_no_comment_and_no_doubles(self):
        found = [phrase.casefold() for phrase in levels.phrases()]
        self.assertEqual(len(found), len(set(found)))
        self.assertFalse([p for p in found if p.startswith("#")])
        self.assertGreater(len(found), 20)


HELLO = {"event": "hello", "time": 0}


def text(at, *lines):
    return {"event": "text", "time": at, "lines": list(lines)}


class Levels(Case):
    def states(self, evidence, approved=(), goal="L3"):
        found = levels.judge(evidence, approved, goal)
        self.assertEqual(set(found["reasons"]), set(levels.LEVELS))
        return found

    def test_without_an_approved_picture_nothing_is_a_title(self):
        found = self.states(self.run_of(title(), title()))
        self.assertEqual((found["level"], found["state"]), ("L1", N))
        self.assertEqual(found["levels"]["L3"], N)

    def test_title_in_an_outside_engine(self):
        entries = [self.entry(title())]
        found = self.states(self.run_of(BLACK, title(), title()), entries)
        self.assertEqual((found["level"], found["state"]), ("L3", P))
        self.assertEqual(found["levels"]["L2"], N)      # it cannot be read
        found = self.states(self.run_of(BLACK, title("QZJ"), title("QZJ")),
                            entries)
        self.assertEqual((found["level"], found["state"]), ("L1", F))

    def test_a_program_that_ended_fails(self):
        found = self.states(self.run_of(title(), title(), ended=True,
                                        cause="exit code 4"),
                            [self.entry(title())])
        self.assertEqual((found["level"], found["state"]), (None, F))
        self.assertEqual(found["reasons"]["L0"], "exit code 4")

    def test_drawn_for_two_seconds(self):
        for pictures, step, wanted in (
                ([title()], 1, N), ([title(), title()], 1, N),
                ([title(), title(), title()], 1, P),
                ([title(), BLACK, title()], 1.5, N), ([BLACK, BLACK], 5, F),
                ([], 1, N)):
            found = self.states(self.run_of(*pictures, step=step))
            self.assertEqual(found["levels"]["L1"], wanted, (step, wanted))

    def test_time_window(self):
        run = self.run_of(title(), BLACK, BLACK, start=5)
        for window, wanted in ((None, P), ([0, 6], P), ([8, 60], F),
                               ([40, 60], N)):
            found = self.states(run, [self.entry(title(), window=window)])
            self.assertEqual(found["levels"]["L3"], wanted, window)

    def test_one_of_two_approved_pictures_is_enough(self):
        found = self.states(self.run_of(title(), title()), [
            self.entry(title("QZJ")), self.entry(title())])
        self.assertEqual(found["levels"]["L3"], P)

    def test_our_engine_tells_of_stops_and_resets(self):
        def state(*events):
            return self.states(self.run_of(
                title(), title(), outside=False,
                events=list(events)))["levels"]["L0"]
        reset = {"event": "reset", "time": 3}
        self.assertEqual(state(HELLO), P)
        self.assertEqual(state(HELLO, reset, reset), P)
        self.assertEqual(state(HELLO, reset, reset, reset), F)
        self.assertEqual(state(HELLO, {"event": "halted", "time": 4}), F)
        self.assertEqual(state(HELLO, {"event": "stopped", "time": 4,
                                       "reason": "failed"}), F)
        self.assertEqual(state(HELLO, {"event": "stopped", "time": 4,
                                       "reason": "quit"}), P)
        self.assertEqual(state(text(3, "x")), N)    # this engine is silent

    def test_the_last_text_screen_counts(self):
        def state(*events):
            return self.states(self.run_of(
                title(), title(), outside=False,
                events=[HELLO, *events]))["levels"]["L2"]
        self.assertEqual(state(), N)
        self.assertEqual(state(text(3, "PUSH ANY KEY")), P)
        self.assertEqual(state(text(3, "Bad command or file name"),
                               text(9, "PUSH ANY KEY")), P)
        self.assertEqual(state(text(3, "PUSH ANY KEY"), text(9, "A>")), F)

    def test_failure_text_beats_the_title(self):
        found = self.states(self.run_of(
            title(), title(), outside=False,
            events=[HELLO, text(9, "Divide overflow")]), [self.entry(title())])
        self.assertEqual((found["level"], found["state"]), ("L1", F))

    def test_twin_run(self):
        def state(*twin, key=12):
            run = self.run_of(title(), title("QZJ"), outside=False,
                              events=[HELLO], key_at=key)
            run["twin"] = self.run_of(*twin)["pictures"]
            return self.states(run, goal="L4")["levels"]["L4"]
        self.assertEqual(state(title(), title()), P)
        self.assertEqual(state(title(), title("QZJ")), F)   # no reaction
        self.assertEqual(state(BLACK, title()), N)      # differs before
        self.assertEqual(state(title()), N)             # other moments
        self.assertEqual(state(title(), title(), key=1), N)
        self.assertEqual(self.states(self.run_of(
            title(), outside=False), goal="L4")["levels"]["L4"], N)

    def test_an_outside_engine_reacts_with_a_second_picture(self):
        entries = [self.entry(title()), self.entry(title("QZJ"), "second")]
        found = self.states(self.run_of(title(), title("QZJ")), entries, "L4")
        self.assertEqual((found["level"], found["state"], found["second"]),
                         ("L4", P, P))
        found = self.states(self.run_of(title(), title()), entries, "L4")
        self.assertEqual((found["level"], found["state"]), ("L3", F))

    def test_nothing_above_the_title_counts_without_the_title(self):
        entries = [self.entry(title("QZJ"), "second")]
        found = self.states(self.run_of(title(), title("QZJ")), entries)
        self.assertEqual(found["levels"]["L4"], P)
        self.assertEqual((found["level"], found["state"]), ("L1", N))

    def test_sound(self):
        def state(**more):
            return self.states(self.run_of(title(), title(), outside=False,
                                           **more), goal="L5")["levels"]["L5"]
        note = {"event": "key-on", "time": 4, "count": 1}
        late = dict(note, time=31)
        self.assertEqual(state(events=[HELLO, note], sound_at=4.2), P)
        self.assertEqual(state(events=[HELLO, note], sound_at=None), F)
        self.assertEqual(state(events=[HELLO, note], sound_at=31), F)
        self.assertEqual(state(events=[HELLO, late], sound_at=2), F)
        self.assertEqual(state(events=[HELLO], sound_at=2), F)
        self.assertEqual(state(events=[HELLO, note]), N)

    def test_disk_change(self):
        entries = [self.entry(title("QZJ"), "after-change")]
        run = self.run_of(title("QZJ"), title(), title("QZJ"), change_at=12)
        self.assertEqual(self.states(run, entries)["levels"]["L6"], P)
        run = self.run_of(title("QZJ"), title(), title(), change_at=12)
        self.assertEqual(self.states(run, entries)["levels"]["L6"], F)
        self.assertEqual(self.states(self.run_of(title()), entries)
                         ["levels"]["L6"], N)

    def test_saves(self):
        entries = [self.entry(title("QZJ"), "after-load")]
        good = self.run_of(title("QZJ"))
        for second, unchanged, wanted in (
                (good, True, P), (good, False, F), (good, None, N),
                (self.run_of(title()), True, F), (None, True, N)):
            found = self.states(self.run_of(
                title(), second=second, originals_unchanged=unchanged),
                entries, "L7")
            self.assertEqual(found["levels"]["L7"], wanted)

    def test_a_reason_for_every_level_is_words(self):
        for reason in self.states(self.run_of(title()))["reasons"].values():
            self.assertRegex(reason, "[a-z]{3}")


class Engines(unittest.TestCase):
    """Three states for a side: L1, L3, the second approved picture."""

    def state(self, theirs, ours):
        def lines(side, runs):
            return [{"title": "a", "side": side, "second": second,
                     "levels": {"L1": one, "L3": three}}
                    for one, three, second in runs]
        return levels.compare_engines(
            lines("v1", theirs) + lines("own", ours), "own", "v1")["a"][0]

    def test_at_least_as_good(self):
        for theirs, ours, wanted in (
                ((P, P, N), (P, P, N), P), ((P, P, N), (P, F, N), F),
                ((P, F, N), (P, P, N), P), ((F, F, N), (F, F, N), P),
                ((P, F, N), (F, F, N), F), ((P, P, P), (P, P, F), F)):
            self.assertEqual(self.state([theirs], [ours]), wanted,
                             (theirs, ours))

    def test_the_best_run_of_each_side_counts(self):
        self.assertEqual(self.state([(P, P, N)], [(P, F, N), (P, P, N),
                                                  (F, F, N)]), P)
        self.assertEqual(self.state([(P, F, N), (P, P, N)], [(P, F, N)]), F)

    def test_nothing_is_approved(self):
        self.assertEqual(self.state([(P, N, N)], [(P, N, N)]), N)
        self.assertEqual(self.state([(P, N, N)], [(F, N, N)]), N)

    def test_a_later_screen_stands_in_for_an_unknown_title_screen(self):
        self.assertEqual(self.state([(P, N, P)], [(P, N, P)]), P)
        self.assertEqual(self.state([(P, N, P)], [(P, N, F)]), F)

    def test_what_is_open_on_one_side_can_be_either(self):
        for theirs, ours, wanted in (
                ((P, P, F), (P, N, F), N),      # ours may lack the title
                ((P, N, F), (P, F, F), N), ((P, N, F), (P, P, F), P),
                ((P, N, N), (P, P, N), P), ((P, P, P), (P, P, N), N),
                ((P, P, P), (P, N, F), F)):
            self.assertEqual(self.state([theirs], [ours]), wanted,
                             (theirs, ours))

    def test_a_side_without_a_run(self):
        self.assertEqual(self.state([(P, P, P)], []), N)
        self.assertEqual(self.state([], [(P, P, P)]), N)

    def test_lines_that_were_not_judged(self):
        with self.assertRaises(ValueError):
            levels.compare_engines([{"title": "a", "side": "v1"}], "own", "v1")


class Private(Case):
    """With a private folder of its own."""

    def setUp(self):
        super().setUp()
        self.place = os.path.join(self.folder, "private")
        patch = mock.patch.dict(os.environ, {"AXP98_TEST_DATA": self.place})
        patch.start()
        self.addCleanup(patch.stop)

    def proposals(self, items, kind="approve"):
        path = os.path.join(self.folder, "proposals.json")
        with open(path, "w", encoding="utf-8") as out:
            json.dump({"format": 1, "kind": kind, "name": "Test page",
                       "items": items}, out)
        return path

    def item(self, name="a", picture=None, **more):
        path = self.save(picture or title(), "in/%s.png" % name)
        return dict({"id": name, "title": "t01", "screen": "title",
                     "picture": os.path.relpath(path, self.folder)}, **more)

    def answers(self, page, **given):
        path = os.path.join(self.folder, "answers.json")
        with open(path, "w", encoding="utf-8") as out:
            json.dump({"format": 1, "page": store.number(page),
                       "answers": given}, out)
        return path


class Store(Private):
    def test_approve_and_judge(self):
        screen = Image.new("RGB", (900, 700), (70, 90, 120))
        screen.paste(title(), (111, 131))
        path = self.proposals([
            self.item("a", screen, crop=[111, 131, 751, 531],
                      area=[100, 50, 600, 200], window=[0, 60]),
            self.item("b", title("QZJ")), self.item("c", title("UVW"))])
        page = store.load_items(path)
        given = store.read_answers(page, self.answers(page, a="yes", b="no"))
        self.assertEqual(given, {"a": True, "b": False})
        self.assertEqual(store.approve(page, given), 1)
        entry, = store.approved()["t01"]
        self.assertEqual((entry["window"], entry["area"]),
                         ([0, 60], [100, 50, 600, 200]))
        run = self.run_of(title(), title())
        self.assertEqual(levels.judge(run, [entry])["state"], P)
        # A person may change the answer.
        self.assertEqual(store.approve(page, {"a": False}), 0)
        self.assertEqual(store.approved(), {})

    def test_answers_belong_to_one_page_and_its_pictures(self):
        path = self.proposals([self.item("a")])
        given = self.answers(store.load_items(path), a="yes")
        self.save(title("QZJ"), "in/a.png")         # changed afterwards
        with self.assertRaisesRegex(store.StoreError, "another page"):
            store.read_answers(store.load_items(path), given)

    def test_wrong_answers(self):
        page = store.load_items(self.proposals([self.item("a")]))
        for given in ({"b": "yes"}, {"a": "maybe"}):
            with self.assertRaisesRegex(store.StoreError, "unknown answer"):
                store.read_answers(page, self.answers(page, **given))

    def test_an_approved_picture_that_changed_is_an_error(self):
        page = store.load_items(self.proposals([self.item("a")]))
        store.approve(page, {"a": True})
        name = store.approved()["t01"][0]["file"]
        title("QZJ").save(name)
        with self.assertRaisesRegex(store.StoreError, "missing or changed"):
            store.approved()

    def test_an_empty_picture_cannot_be_approved(self):
        page = store.load_items(self.proposals([
            self.item("a"), self.item("b", BLACK)]))
        with self.assertRaisesRegex(store.StoreError, "empty"):
            store.approve(page, {"a": True, "b": True})
        self.assertEqual(store.approved(), {})      # none of them was taken

    def test_nothing_is_written_into_a_repository(self):
        os.makedirs(os.path.join(self.folder, "repo", ".git"))
        inside = os.path.join(self.folder, "repo", "deep", "axp98-test")
        page = store.load_items(self.proposals([self.item("a")]))
        for job in (lambda: store.approve(page, {"a": True}, inside),
                    lambda: store.keep_sixty(dict(page, kind="sixty"), {},
                                             inside),
                    lambda: store.make_page(page, inside + "/page.html")):
            with self.assertRaisesRegex(store.StoreError, "git folder"):
                job()
        self.assertFalse(os.path.exists(inside))

    def test_a_home_folder_in_git_is_no_project(self):
        home = os.path.join(self.folder, "home")
        os.makedirs(os.path.join(home, ".git"))
        os.makedirs(os.path.join(home, "work", "axp98", ".git"))
        with mock.patch.dict(os.environ, {"HOME": home}):
            place = os.path.join(home, ".local", "share", "axp98-test")
            self.assertEqual(store.outside_git(place), place)
            with self.assertRaisesRegex(store.StoreError, "git folder"):
                store.outside_git(os.path.join(home, "work", "axp98", "x"))

    def test_the_page_chooses_nothing_and_shows_all(self):
        path = self.proposals([
            self.item("a", proposal="L3, says <the program>"),
            self.item("b", area=[1, 2, 30, 40], leave_out=[[5, 5, 9, 9]])])
        out = os.path.join(self.folder, "page.html")
        store.make_page(store.load_items(path), out)
        with open(out, encoding="utf-8") as source:
            text_ = source.read()
        self.assertEqual(text_.count("<section"), 2)
        self.assertEqual(text_.count("data:image/png;base64,"), 2)
        self.assertNotIn(" checked", text_)
        self.assertIn("&lt;the program&gt;", text_)
        self.assertIn('width="29" height="38"', text_)
        self.assertNotRegex(text_, "@[A-Z]+@")
        self.assertNotRegex(text_, r"https?://")

    @unittest.skipUnless(shutil.which("node"), "node is missing")
    def test_the_button_saves_what_the_command_reads(self):
        page = store.load_items(self.proposals([self.item("a"),
                                                self.item("b")]))
        out = os.path.join(self.folder, "page.html")
        store.make_page(page, out)
        with open(out, encoding="utf-8") as source:
            script = source.read().split("<script>")[1].split("</script>")[0]
        # The few parts of a browser that the script uses.
        done = subprocess.run(["node", "-e", """
const parts = {}, on = {};
const part = name => parts[name] = parts[name] || {
  addEventListener: (kind, job) => on[name + kind] = job, click() {}};
globalThis.document = {getElementById: part, createElement: part,
  addEventListener: (kind, job) => on[kind] = job};
let saved;
URL.createObjectURL = blob => { saved = blob; return ""; };
""" + script + """
const answer = (id, value) => on.change({target: {value: value,
  closest: () => ({dataset: {id: id}})}});
answer("a", "no"); answer("a", "yes"); answer("b", "no");
on.saveclick();
saved.text().then(text => {
  if (text !== parts.text.value) throw "the two texts differ";
  process.stdout.write(text); });
"""], capture_output=True, check=False)
        self.assertEqual(done.stderr, b"")
        path = os.path.join(self.folder, "answers.json")
        with open(path, "wb") as answers:
            answers.write(done.stdout)
        self.assertEqual(store.read_answers(page, path),
                         {"a": True, "b": False})

    def test_only_a_person_at_a_terminal_approves(self):
        path = self.proposals([self.item("a")])
        given = self.answers(store.load_items(path), a="yes")
        args = mock.Mock(proposals=path, answers=given)
        with mock.patch("sys.stdin.isatty", return_value=False), \
                self.assertRaisesRegex(store.StoreError, "a person"):
            judge._approve(args)
        with mock.patch("sys.stdin.isatty", return_value=True):
            self.assertEqual(judge._approve(args, lambda _: ""), 1)
            self.assertEqual(store.approved(), {})
            self.assertEqual(judge._approve(args, lambda _: "yes"), 0)
        self.assertIn("t01", store.approved())


class Sixty(Private):
    """The 60 screens, drawn here in place of real ones."""

    def labelled(self, change=None):
        items, answers = [], {}
        words = [a + b + "X" for a in "ABCDE" for b in "ABCD"]
        for number, word in enumerate(words):
            good = self.save(title(word), "in/r%d.png" % number)
            for group, picture in (
                    ("good", title(word, bright=.96)),
                    ("failure", BLACK if number % 2 else
                     title(word, bright=.5)),
                    ("program", title(word) if number % 2 else
                     title("QZJ", (0, 255, 0)))):
                name = "%s%d" % (group, number)
                items.append(self.item(name, picture, group=group,
                                       reference=good))
                answers[name] = group == "good" or (
                    group == "program" and bool(number % 2))
        page = store.load_items(self.proposals(items, "sixty"))
        for name, answer in (change or {}).items():
            if answer is None:
                del answers[name]
            else:
                answers[name] = answer
        store.keep_sixty(page, answers)
        return store.sixty()

    def test_before_a_person_labelled_them_nothing_counts(self):
        self.assertEqual(store.sixty()["state"], N)

    def test_all_right(self):
        found = self.labelled()
        self.assertEqual((found["state"], found["reason"]),
                         (P, "60 of 60 right"))

    def test_three_wrong_ones_are_allowed_four_not(self):
        wrong = {"program%d" % n: True for n in (0, 2, 4)}
        found = self.labelled(wrong)
        self.assertEqual((found["state"], len(found["wrong"])), (P, 3))
        found = self.labelled(dict(wrong, program6=True))
        self.assertEqual((found["state"], len(found["wrong"])), (F, 4))

    def test_one_wrong_screen_that_passes_is_too_many(self):
        found = self.labelled({"program1": False})
        self.assertEqual(found["state"], F)
        self.assertIn("a wrong screen passed", found["reason"])

    def test_a_weaker_judge_fails(self):
        """With the limit of the design alone, a black screen would pass."""
        with mock.patch.object(look, "PART", 9):
            found = self.labelled()
        self.assertEqual(found["state"], F)
        self.assertIn("failure1", found["reason"])

    def test_open_labels_and_labels_against_the_group(self):
        for change in ({"good0": None}, {"good0": False},
                       {"failure0": True}):
            found = self.labelled(change)
            self.assertEqual(found["state"], N, change)
            self.assertIn(*change, found["reason"])

    def test_a_changed_picture_is_an_error(self):
        self.labelled()
        folder = os.path.join(self.place, "sixty")
        name = next(n for n in os.listdir(folder) if n.endswith(".png"))
        title("UVW").save(os.path.join(folder, name))
        with self.assertRaisesRegex(store.StoreError, "changed"):
            store.sixty()


class Lines(Private):
    def results(self, *lines):
        path = os.path.join(self.folder, "work", "results.jsonl")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as out:
            for line in lines:
                out.write(json.dumps(line) + "\n")
        return path

    @staticmethod
    def line(side, *pictures, **more):
        line = {
            "format": 1, "side": side, "title": "t01", "engine": "stub",
            "version": None, "program": None, "settings": {}, "disks": [],
            "emulated_seconds": None, "seconds": 1.0, "ended": None,
            "cause": "", "pictures": list(pictures), "last": None,
            "checksum": None, "level": None, "state": "not judged"}
        if side == "v1":
            line["launcher"] = "pc98run 0.1.0"
        return dict(line, **more)

    def test_both_sides_and_the_schema(self):
        page = store.load_items(self.proposals([self.item("a")]))
        store.approve(page, {"a": True})
        screen = Image.new("RGB", (900, 700), (70, 90, 120))
        screen.paste(title(), (111, 131))
        for name in ("s/t01-010.0.png", "s/t01-020.0.png"):
            self.save(screen, "work/" + name)
        for name in ("n/0010.png", "n/0020.png", "n/0020_2.png"):
            self.save(title(), "work/" + name)
        with open(os.path.join(self.folder, "work/n/0020.txt"), "w",
                  encoding="utf-8") as out:
            out.write("PUSH ANY KEY\n")
        path = self.results(
            self.line("v1", "s/t01-010.0.png", "s/t01-020.0.png"),
            self.line("neetan", "n/0010.png", "n/0020.png", "n/0020_2.png",
                      ended=0, settings={"speed": "slow", "model": "x"}))
        out = os.path.join(self.folder, "judged.jsonl")
        self.assertEqual(judge.main([
            "lines", path, "--area", "v1=111,131,751,531", "--out", out]), 0)
        old, new = judge.read_lines(out)
        self.assertEqual((old["level"], old["state"]), ("L3", P))
        self.assertEqual((new["level"], new["state"]), ("L3", P))
        self.assertEqual(new["levels"]["L0"], N)
        self.assertEqual(new["levels"]["L2"], P)
        self.assertEqual({t: s for t, (s, _) in levels.compare_engines(
            [old, new], "neetan", "v1").items()}, {"t01": P})
        self.check([old, new])

    def check(self, lines, good=True):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema is missing")
        with open(os.path.join(TOP, "tests/pc98/result.schema.json"),
                  encoding="utf-8") as source:
            schema = json.load(source)
        jsonschema.Draft202012Validator.check_schema(schema)
        judge_ = jsonschema.Draft202012Validator(schema)
        for line in lines:
            wrong = [error.message for error in judge_.iter_errors(line)]
            self.assertEqual(not wrong, good, (line, wrong))

    def test_the_schema(self):
        line = self.line("v1", "a/0010.png")
        full = levels.judge(self.run_of(title()))
        self.check([line, dict(line, **full), dict(line, proposed={
            "level": "L3", "by": "a program", "approved": False})])
        self.check([
            dict(line, more=1), dict(line, side="other"),
            dict(line, state="passed"),             # without a judgement
            dict(line, level="L9"), dict(line, format=2),
            dict(line, pictures=["/srv/0010.png"]),
            dict(line, pictures=["../0010.png"]),
            dict(line, checksum="12"), dict(line, state=None),
            {k: v for k, v in line.items() if k != "launcher"},
            {k: v for k, v in line.items() if k != "cause"},
            dict(line, proposed={"level": "L3", "by": "a program",
                                 "approved": True})], good=False)

    def test_the_yardstick_writes_such_lines(self):
        import yardstick
        work = os.path.join(self.folder, "work")
        picture = self.save(title(), "work/n/0010.png")
        yardstick.finish(work, {
            "side": "neetan", "title": "t01", "engine": "neetan-auto",
            "version": "1", "program": "0" * 64, "disks": [],
            "settings": {"speed": "slow", "model": "pc9801vx"},
            "emulated_seconds": 10.0, "ended": 0, "cause": ""}, [picture], 0)
        self.check(judge.read_lines(os.path.join(work, "results.jsonl")))

    def test_a_runner_that_failed(self):
        self.save(title(), "work/n/0010.png")
        for cause in ("exit code 1", ""):
            found, = judge.judge_lines(
                [self.line("neetan", "n/0010.png", ended=1, cause=cause)],
                os.path.join(self.folder, "work"), {}, "L3", {})
            self.assertEqual((found["level"], found["state"]), (None, F))


@unittest.skipUnless(RUNNER and shutil.which("nasm"),
                     "needs NEETAN_AUTO and nasm")
class WithDisks(Case):
    """The free test disks in neetan-auto. It tells neither stops nor resets,
    so the disks that fail are found by what they show."""

    def play(self, name, events):
        work = tempfile.mkdtemp(dir=self.folder)
        build.build(work, [name])
        with open(os.path.join(TOP, "tests/pc98/yardstick/yard.scm"),
                  encoding="utf-8") as source:
            script = source.read()
        with open(os.path.join(work, "run.scm"), "w", encoding="utf-8") as out:
            out.write(script + "(yard 'floppy '((boot-device . fdd1) (media . "
                      "((floppy 0 \"%s.hdm\")))) '(%s))\n" % (name, events))
        code = subprocess.run(
            [RUNNER, "run", os.path.join(work, "run.scm"), "--artifacts",
             os.path.join(work, "out"), "--", "normal"],
            env=headless.private_environment(os.path.join(work, "base"), ""),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            check=False).returncode
        names = sorted(n for n in os.listdir(os.path.join(work, "out"))
                       if n.endswith(".png"))
        return judge.evidence(
            {"side": "neetan", "ended": code, "pictures": names},
            os.path.join(work, "out"), {})

    def test_text_disk_reaches_l4_and_no_fault_reaches_l3(self):
        shots = "(4 shot) (7 shot) %s (9 shot)"
        run = self.play("text", shots % "(8 key return)")
        run.update(key_at=8, twin=self.play("text", shots % "")["pictures"])
        good = {"screen": "title", "file": run["pictures"][1]["file"]}
        found = levels.judge(run, [good], "L4")
        self.assertEqual((found["level"], found["state"]), ("L4", P),
                         found["reasons"])
        for name in ("halt", "reset", "black", "message", "still", "back"):
            with self.subTest(name):
                bad = self.play("fault-" + name, shots % "")
                found = levels.judge(bad, [good])
                self.assertEqual((found["state"], found["levels"]["L3"]),
                                 (F, F), found["reasons"])
                self.assertEqual(found["levels"]["L1"], F)
                self.assertEqual(found["levels"]["L2"], F if name in (
                    "message", "back") else P)


if __name__ == "__main__":
    unittest.main()
