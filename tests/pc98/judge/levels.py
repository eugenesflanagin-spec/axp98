# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""The levels L0 to L7 of one run.

What a run left behind is called the evidence, a dictionary:

  outside      True for an emulator of others: only its pictures can be seen
  pictures     [{"file": path, "at": seconds}], in the order of time
  area         place of the machine's picture inside these pictures
  ended        True when the program ended before the run was over
  cause        why, in words
  events       the events of interface I3 (pc98/contract/control.schema.json);
               missing when the engine tells none
  sound_at     first second with a signal above silence, from the sound output
  key_at       second of the key press; `twin` are the pictures of the same
               run without the key
  change_at    second of the disk change
  second       evidence of the run after "save, stop, start, load";
               `originals_unchanged` tells whether the original disks are
               still the same

A missing key means "nobody looked", and then the level is not judged. A level
is never called passed because something was not seen.
"""

import os
import re
import unicodedata

import look

HERE = os.path.dirname(os.path.abspath(__file__))
LEVELS = ("L0", "L1", "L2", "L3", "L4", "L5", "L6", "L7")
PASSED, FAILED, NOT_JUDGED = "passed", "failed", "not judged"
STEADY = 2.0            # L1: seconds
SOUND = 30.0            # L5: seconds
RESETS = 2              # L0: a program may start the machine again, not often
PROMPT = re.compile(r"[A-Z]:?(\\[^<>|]*)?>$")


def plain(text):
    """Wide letters become narrow, capitals small, spaces single."""
    text = unicodedata.normalize("NFKC", text).replace("\u00a5", "\\")
    return " ".join(text.split())


def phrases(path=os.path.join(HERE, "phrases.txt")):
    with open(path, encoding="utf-8") as source:
        lines = [plain(line) for line in source]
    return [line for line in lines if line and not line.startswith("#")]


def failure_text(lines, known=None):
    """What is wrong on this text screen, or ''."""
    lines = [plain(line) for line in lines]
    # Japanese is written without spaces, and a line may break inside a word.
    whole = "".join(lines).replace(" ", "").casefold()
    for phrase in known or phrases():
        if phrase.replace(" ", "").casefold() in whole:
            return "the text screen says \"%s\"" % phrase
    last = next((line for line in reversed(lines) if line), "")
    if PROMPT.fullmatch(last):
        return "DOS waits for a command"
    return ""


class Run:
    """The evidence, with its pictures loaded once."""

    def __init__(self, evidence):
        self.evidence = evidence
        self.area = evidence.get("area")
        self.loaded = {}

    def get(self, name, default=None):
        return self.evidence.get(name, default)

    def points(self, picture):
        path = picture["file"]
        if path not in self.loaded:
            self.loaded[path] = look.load(path, self.area)
        return self.loaded[path]

    def events(self, *names):
        return [event for event in self.get("events") or ()
                if event["event"] in names]


def _runs(run):
    if run.get("ended"):
        return FAILED, run.get("cause") or "the program ended by itself"
    if run.get("cause"):
        return FAILED, run.get("cause")
    if run.get("outside"):
        return PASSED, "the process lived to the end"
    if not run.events("hello"):         # the first event of our own engine
        return NOT_JUDGED, "this engine does not tell when the processor " \
            "stops"
    for event in run.events("halted", "not-bootable", "stopped"):
        if event["event"] != "stopped" or event["reason"] == "failed":
            return FAILED, "%s at %.1f s" % (event["event"], event["time"])
    resets = len(run.events("reset"))
    if resets > RESETS:
        return FAILED, "the machine started again %d times" % resets
    return PASSED, "no stop and no reset loop"


def _draws(run):
    pictures = run.get("pictures") or ()
    if not pictures:
        return NOT_JUDGED, "no pictures"
    since = best = None
    for picture in pictures:
        if not look.measure(run.points(picture))["draws"]:
            since = None
            continue
        since = picture["at"] if since is None else since
        best = max(best or 0, picture["at"] - since)
        if best >= STEADY:
            return PASSED, "drawn from %.1f s on" % since
    if best is None:
        return FAILED, "no picture has %d colours on %d %% of its points" % (
            look.COLOURS, look.SHARE * 100)
    return NOT_JUDGED, "no two pictures of the drawn screen are %d seconds " \
        "apart" % STEADY


def _no_failure_text(run):
    if run.get("outside"):
        return NOT_JUDGED, "the text of this engine cannot be read"
    screens = run.events("text")
    if not screens:
        return NOT_JUDGED, "no text screen was read"
    wrong = failure_text(screens[-1]["lines"])
    return (FAILED, wrong) if wrong else (PASSED, "no failure text")


def seen(run, approved, screen, after=None):
    """Did an approved picture of this kind appear? (state, reason)"""
    wanted = [entry for entry in approved if entry["screen"] == screen]
    if not wanted:
        return NOT_JUDGED, "no approved picture (%s)" % screen
    nearest, looked, problem = None, 0, ""
    for entry in wanted:
        reference = look.load(entry["file"], entry.get("crop"))
        begin, end = entry.get("window") or (0, float("inf"))
        for picture in run.get("pictures") or ():
            if not begin <= picture["at"] <= end or (
                    after is not None and picture["at"] <= after):
                continue
            try:
                found = look.compare(run.points(picture), reference,
                                     entry.get("area"),
                                     entry.get("leave_out") or ())
            except look.PictureError as error:
                problem = str(error)
                continue
            looked += 1
            if found.same:
                return PASSED, "the approved picture was there at %.1f s " \
                    "(difference %.3f, part %.2f)" % (
                        picture["at"], found.mean, found.part)
            if nearest is None or found.part < nearest.part:
                nearest = found
    if not looked:
        return NOT_JUDGED, problem or "no picture was taken at that time"
    return FAILED, "the approved picture did not appear; the nearest has " \
        "difference %.3f, part %.2f" % (nearest.mean, nearest.part)


def _reacts(run, approved):
    if run.get("outside"):
        return seen(run, approved, "second")
    key, twin = run.get("key_at"), run.get("twin")
    if key is None or twin is None:
        return NOT_JUDGED, "no twin run"
    def split(pictures):
        points = {p["at"]: run.points(p).tobytes() for p in pictures}
        return ({at: p for at, p in points.items() if at < key},
                {at: p for at, p in points.items() if at >= key})
    before, after = split(run.get("pictures") or ())
    twin_before, twin_after = split(twin)
    if before.keys() != twin_before.keys() or \
            after.keys() != twin_after.keys() or not before or not after:
        return NOT_JUDGED, "the twin runs need pictures at the same moments, " \
            "before and after the key"
    if before != twin_before:
        return NOT_JUDGED, "the twin runs differ before the key"
    if after == twin_after:
        return FAILED, "the key changed nothing"
    return PASSED, "the key changed the picture"


def _sounds(run):
    if run.get("outside"):
        return NOT_JUDGED, "the sound of this engine is not measured"
    if not run.events("hello") or "sound_at" not in run.evidence:
        return NOT_JUDGED, "the sound was not measured"
    notes = run.events("key-on")
    signal = run.get("sound_at")
    if not notes or notes[0]["time"] > SOUND:
        return FAILED, "no note within %d seconds" % SOUND
    if signal is None or signal > SOUND:
        return FAILED, "nothing to hear within %d seconds" % SOUND
    return PASSED, "a note at %.1f s, to hear at %.1f s" % (
        notes[0]["time"], signal)


def _changes_disks(run, approved):
    if run.get("change_at") is None:
        return NOT_JUDGED, "no disk was changed"
    return seen(run, approved, "after-change", run.get("change_at"))


def _saves(run, approved):
    second = run.get("second")
    if second is None:
        return NOT_JUDGED, "no second run after a save"
    if run.get("originals_unchanged") is None:
        return NOT_JUDGED, "nobody looked whether the original disks changed"
    if not run.get("originals_unchanged"):
        return FAILED, "an original disk was changed"
    return seen(Run(second), approved, "after-load")


def judge(evidence, approved=(), goal="L3"):
    """{"levels": {L0: state}, "reasons": {L0: text}, "level": the highest
    passed one without a failed one below it, or None, "state": against the
    goal}. `approved` are the entries of this title in the store."""
    run = Run(evidence)
    found = dict(zip(LEVELS, (
        _runs(run), _draws(run), _no_failure_text(run),
        seen(run, approved, "title"), _reacts(run, approved), _sounds(run),
        _changes_disks(run, approved), _saves(run, approved))))
    states = {level: state for level, (state, _) in found.items()}
    level = None
    for name in LEVELS:
        if states[name] == FAILED or name > "L3" and states["L3"] != PASSED:
            break
        if states[name] == PASSED:
            level = name
    below = LEVELS[:LEVELS.index(goal) + 1]
    if any(states[name] == FAILED for name in below):
        state = FAILED
    else:
        state = states[goal]
    # Two engines can only be compared by what is seen on both (Stop 1), so
    # the second approved picture is looked for in our own engine as well.
    return {"goal": goal, "level": level, "state": state, "levels": states,
            "second": seen(run, approved, "second")[0],
            "reasons": {name: reason for name, (_, reason) in found.items()}}


def compare_engines(lines, ours, theirs):
    """{title: (state, reason)}: does our side reach at least what the other
    reaches? Only what both sides can show counts: L1, L3 and the second
    approved picture. The best run of each side counts.

    What is open on both sides, because no picture is approved, is left out.
    What is open on one side could be either: then the answer is given only
    when it is the same both ways."""
    def steps(line):
        return line["levels"]["L1"], line["levels"]["L3"], line["second"]

    def rank(line, counted=(1, 2, 3), good=(PASSED,)):
        return max((n for n, state in enumerate(steps(line), 1)
                    if n in counted and state in good), default=0)
    best = {}
    for line in lines:
        if "levels" not in line:
            raise ValueError("a result line was not judged yet")
        key = line["title"], line["side"]
        if key not in best or rank(line) > rank(best[key]):
            best[key] = line
    names = "nothing", "a picture", "the title screen", "the second screen"
    found = {}
    for title in sorted({title for title, _ in best}):
        mine, other = best.get((title, ours)), best.get((title, theirs))
        if not mine or not other:
            found[title] = NOT_JUDGED, "no run in " + (
                theirs if mine else ours)
            continue
        counted = [n for n, pair in enumerate(zip(steps(mine), steps(other)),
                                              1) if set(pair) != {NOT_JUDGED}]
        if not {2, 3} & set(counted):
            found[title] = NOT_JUDGED, "no picture is approved"
            continue
        perhaps = PASSED, NOT_JUDGED
        if rank(mine, counted) >= rank(other, counted, perhaps):
            state = PASSED
        elif rank(mine, counted, perhaps) < rank(other, counted):
            state = FAILED
        else:
            state = NOT_JUDGED
        found[title] = state, "%s: %s, %s: %s%s" % (
            ours, names[rank(mine, counted)], theirs,
            names[rank(other, counted)],
            "; a picture is missing at the right time"
            if state == NOT_JUDGED else "")
    return found
