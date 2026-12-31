#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Judge screens of PC-98 programs. A person approves pictures; this program
only compares with them.

    judge.py look PICTURE ...             colours, drawn share
    judge.py compare PICTURE REFERENCE    are both the same screen?
    judge.py area SCREEN REFERENCE        where is the machine's picture?
    judge.py lines RESULTS --goal L3      judge the lines of the yardstick
    judge.py against RESULTS neetan v1    the first at least as good as the other?
    judge.py page PROPOSALS PAGE.html     make the page for a person
    judge.py approve PROPOSALS ANSWERS    take the person's answers over
    judge.py sixty                        the test of the judge itself

Pictures, answers and results stay in $AXP98_TEST_DATA or
$XDG_DATA_HOME/axp98-test. Needs Python 3.9 or newer, Pillow and numpy.
"""

import argparse
import json
import os
import re
import sys

import levels
import look
import store


def _area(text):
    try:
        area = tuple(int(part) for part in text.split(","))
        if len(area) != 4:
            raise ValueError
    except ValueError:
        raise argparse.ArgumentTypeError(
            "%r is not LEFT,TOP,RIGHT,BOTTOM" % text) from None
    return area


def _named_area(text):
    name, _, area = text.partition("=")
    return name, _area(area)


def read_lines(path):
    """The result lines of a file. Only what the judge itself uses is checked;
    result.schema.json describes the rest."""
    lines = []
    with open(path, encoding="utf-8") as source:
        for number, text in enumerate(source, 1):
            if not text.strip():
                continue
            try:
                line = json.loads(text)
            except ValueError as error:
                line = error
            if not isinstance(line, dict) or not all(
                    isinstance(line.get(name), str)
                    for name in ("title", "side")) or not all(
                        isinstance(name, str) for name in
                        store.a_list(line.get("pictures") or [], [0])):
                raise store.StoreError("%s, line %d: this is no result line"
                                       % (path, number))
            lines.append(line)
    return lines


def second_of(path):
    """The yardstick writes the second into the name of a picture:
    0040.png, 0040_2.png or t01-030.0.png."""
    found = re.search(r"(?:^|-)(\d+(?:\.\d+)?)(?:_\d+)?\.png$",
                      os.path.basename(path))
    if not found:
        raise store.StoreError("the name of %s tells no second" % path)
    return float(found.group(1))


def evidence(line, base, areas):
    """The evidence in one line of the yardstick. Pictures lie in `base`."""
    pictures = [{"file": os.path.join(base, name), "at": second_of(name)}
                for name in line.get("pictures") or ()]
    outside = line["side"] == "v1"
    found = {
        "outside": outside, "pictures": pictures,
        "area": areas.get(line.get("engine")) or areas.get(line["side"]),
        # Neetan's runner ends with 0 when its script is over.
        "ended": line.get("ended") not in ((None,) if outside else (None, 0)),
        "cause": line.get("cause") or ""}
    if not outside:
        found["events"] = []
        for picture in pictures:
            path = os.path.splitext(picture["file"])[0] + ".txt"
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as source:
                    found["events"].append({
                        "event": "text", "time": picture["at"],
                        "lines": source.read().splitlines()})
    return found


def judge_lines(lines, base, areas, goal, approved):
    """The same lines with level, state and the reasons filled in."""
    for line in lines:
        yield dict(line, **levels.judge(
            evidence(line, base, areas), approved.get(line["title"], ()),
            goal))


def _look(args):
    for path in args.pictures:
        found = look.measure(look.load(path, args.area))
        print("%s: %d colours, %.1f %% drawn, %s" % (
            path, found["colours"], found["share"] * 100,
            "a picture" if found["draws"] else "not a picture"))
    return 0


def _compare(args):
    found = look.compare(look.load(args.picture, args.area),
                         look.load(args.reference, args.reference_area),
                         args.part, args.leave_out)
    print("%s: difference %.4f (limit %.2f), part %.3f (limit %.2f)" % (
        "the same screen" if found.same else "another screen", found.mean,
        look.LIMIT, found.part, look.PART))
    return 0 if found.same else 1


def _find(args):
    screen, reference = look.load(args.screen), look.load(args.reference)
    area = look.find_area(screen, reference)
    found = look.compare(look.load(args.screen, area), reference)
    print(",".join(str(part) for part in area))
    if not found.same:
        print("but the pictures differ there: difference %.4f, part %.3f"
              % (found.mean, found.part), file=sys.stderr)
    return 0 if found.same else 1


def _lines(args):
    out = store.outside_git(os.path.abspath(args.out)) if args.out else None
    judged = []
    for line in judge_lines(
            read_lines(args.results), os.path.dirname(
                os.path.abspath(args.results)), dict(args.area), args.goal,
            store.approved()):
        judged.append(line)
        print("%s %s %s: %s, level %s; %s" % (
            line["side"], line["title"],
            (line.get("settings") or {}).get("speed", ""), line["state"],
            line["level"], line["reasons"][levels.decides(
                line["levels"], args.goal)]))
    if out:
        store.write(out, "".join(json.dumps(
            line, ensure_ascii=False, sort_keys=True) + "\n"
            for line in judged))
    return 0


def _against(args):
    found = levels.compare_engines(read_lines(args.results), args.ours,
                                   args.theirs)
    for title, (state, reason) in found.items():
        print("%-8s %-10s %s" % (title, state, reason))
    states = [state for state, _ in found.values()]
    print("%d of %d at least as good, %d not judged" % (
        states.count(levels.PASSED), len(states),
        states.count(levels.NOT_JUDGED)))
    return 0


def _page(args):
    page = store.load_items(args.proposals)
    store.make_page(page, os.path.abspath(args.page))
    for name in store.alike(page):
        print("%s: the judge cannot tell this later screen from the title "
              "screen, so it will never count. Give it an area around the "
              "difference." % name, file=sys.stderr)
    for name in store.nearly_empty(page):
        print("%s: this screen shows only a little text. The judge does not "
              "read words, so give it an area around the line that decides."
              % name, file=sys.stderr)
    print("Open this page, answer, and press the button:", args.page)
    return 0


def _approve(args, answer=input):
    page = store.load_items(args.proposals)
    answers = store.read_answers(page, args.answers)
    print("%d of %d questions are answered: %d yes, %d no." % (
        len(answers), len(page["items"]), sum(answers.values()),
        len(answers) - sum(answers.values())))
    # A program may propose, only a person approves.
    if not sys.stdin.isatty():
        raise store.StoreError("a person has to confirm this in a terminal")
    if answer("Did you look at these pictures yourself? Type yes: "
              ).strip().lower() != "yes":
        print("Nothing was approved.")
        return 1
    if page["kind"] == "sixty":
        store.keep_sixty(page, answers)
        return _sixty(args)
    print("%d pictures approved." % store.approve(page, answers))
    return 0


def _sixty(_args):
    found = store.sixty()
    print("%s: %s" % (found["state"], found["reason"]))
    return {levels.PASSED: 0, levels.FAILED: 1}.get(found["state"], 77)


def main(arguments=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    one = commands.add_parser("look")
    one.add_argument("pictures", nargs="+")
    one.add_argument("--area", type=_area)
    one.set_defaults(do=_look)

    one = commands.add_parser("compare")
    one.add_argument("picture")
    one.add_argument("reference")
    one.add_argument("--area", type=_area,
                     help="the machine's picture inside PICTURE")
    one.add_argument("--reference-area", type=_area)
    one.add_argument("--part", type=_area, help="compare only this part")
    one.add_argument("--leave-out", type=_area, action="append", default=[])
    one.set_defaults(do=_compare)

    one = commands.add_parser("area")
    one.add_argument("screen")
    one.add_argument("reference")
    one.set_defaults(do=_find)

    one = commands.add_parser("lines")
    one.add_argument("results")
    one.add_argument("--goal", choices=levels.LEVELS, default="L3")
    one.add_argument("--area", type=_named_area, action="append", default=[],
                     metavar="ENGINE=L,T,R,B",
                     help="the machine's picture in the pictures of an engine")
    one.add_argument("--out", help="write the judged lines to this file")
    one.set_defaults(do=_lines)

    one = commands.add_parser("against")
    one.add_argument("results", help="lines that were judged")
    one.add_argument("ours")
    one.add_argument("theirs")
    one.set_defaults(do=_against)

    one = commands.add_parser("page")
    one.add_argument("proposals")
    one.add_argument("page")
    one.set_defaults(do=_page)

    one = commands.add_parser("approve")
    one.add_argument("proposals")
    one.add_argument("answers")
    one.set_defaults(do=_approve)

    one = commands.add_parser("sixty")
    one.set_defaults(do=_sixty)

    args = parser.parse_args(arguments)
    try:
        return args.do(args)
    except (store.StoreError, look.PictureError, OSError, ValueError) as error:
        print("judge.py:", error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
