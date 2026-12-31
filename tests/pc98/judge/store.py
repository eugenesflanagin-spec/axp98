# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""The private folder: approved pictures, the page for a person, the 60 screens.

Everything here shows or names programs of a person. So it lies outside the
repository, in $AXP98_TEST_DATA or $XDG_DATA_HOME/axp98-test, and every
function that writes refuses a folder inside a project that is kept in git.
"""

import base64
import hashlib
import html
import io
import json
import os
import shutil

import numpy as np
from PIL import Image

import levels
import look

SCREENS = {
    "title": "Is this the title screen, complete and without a fault?",
    "second": "Is this a later screen of the program, and right?",
    "after-change": "Is this the right screen after the disk change?",
    "after-load": "Is this the right screen after loading the saved state?",
}
GROUPS = ("failure", "good", "program")
EACH, RIGHT = 20, 57            # the test of the judge
ENTRY = "title", "screen", "sha256"     # of an approved picture


class StoreError(ValueError):
    """Told to the person as it is."""


def folder():
    chosen = os.environ.get("AXP98_TEST_DATA")
    if not chosen:
        chosen = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(
            os.path.expanduser("~"), ".local", "share"), "axp98-test")
    return os.path.abspath(chosen)


def outside_git(path):
    """The path, when it lies in no project that is kept in git. Some people
    keep the settings in their home folder in git. Everything of theirs lies
    in that one, also the usual place for private data, so it does not count."""
    place = os.path.realpath(path)
    home = os.path.realpath(os.path.expanduser("~"))
    while place not in (home, os.path.dirname(place)):
        if os.path.lexists(os.path.join(place, ".git")):
            raise StoreError("%s lies in the git folder %s; pictures and "
                             "results stay private" % (path, place))
        place = os.path.dirname(place)
    return path


def a_list(value, other=None):
    """The value, or `other` when it is no list."""
    return value if isinstance(value, list) else other


def read(path, default=None, holds=None, texts=()):
    """The JSON object in a file. `holds` names a list of objects that has to
    be in it, `texts` what each of them has to say."""
    try:
        with open(path, encoding="utf-8") as source:
            value = json.load(source)
    except FileNotFoundError:
        if default is None:
            raise StoreError("there is no file " + path) from None
        return default
    except ValueError as error:
        raise StoreError("%s: %s" % (path, error)) from None
    if not isinstance(value, dict) or holds and not all(
            isinstance(entry, dict) and all(
                isinstance(entry.get(name), str) for name in texts)
            for entry in a_list(value.get(holds), [None])):
        raise StoreError("%s does not have the right form%s" % (
            path, ": %s must be a list of objects%s" % (
                holds, " with " + ", ".join(texts) if texts else "")
            if holds else ""))
    return value


def write(path, text):
    outside_git(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "w", encoding="utf-8") as out:
        out.write(text)
    os.replace(path + ".new", path)


def write_json(path, value):
    write(path, json.dumps(value, ensure_ascii=False, indent=1,
                           sort_keys=True) + "\n")


def sha256(path):
    with open(path, "rb") as source:
        return hashlib.sha256(source.read()).hexdigest()


# ------------------------------------------------------- approved pictures
def approved(place=None):
    """{title: entries}. A picture that was changed later is an error: the
    person approved another one."""
    place = place or folder()
    found = {}
    for entry in read(os.path.join(place, "approved.json"),
                      {"entries": []}, "entries", ENTRY)["entries"]:
        path = os.path.join(place, "approved", entry["sha256"] + ".png")
        if not os.path.isfile(path) or sha256(path) != entry["sha256"]:
            raise StoreError("the approved picture %s is missing or changed"
                             % path)
        found.setdefault(entry["title"], []).append(dict(entry, file=path))
    return found


# ---------------------------------------------------------- the question page
def load_items(path):
    """The proposals for one page: a JSON file with "format": 1, "kind":
    "approve" or "sixty", "name", and "items". See the README."""
    page = read(path, holds="items")
    if page.get("format") != 1 or page.get("kind") not in (
            "approve", "sixty") or not isinstance(page.get("name"), str):
        raise StoreError("%s is not a list of proposals" % path)
    base = os.path.dirname(os.path.abspath(path))
    ids = set()
    for number_, item in enumerate(page["items"], 1):
        wrong = _wrong(item, page["kind"])
        if wrong:
            raise StoreError("%s, item %d: %s" % (path, number_, wrong))
        if item["id"] in ids:
            raise StoreError("two items have the id %s" % item["id"])
        ids.add(item["id"])
        names = ["picture"]
        if page["kind"] == "sixty":
            names.append("reference")
            if item.get("group") not in GROUPS:
                raise StoreError("%s: the group must be one of %s"
                                 % (item["id"], ", ".join(GROUPS)))
        elif item.get("screen") not in SCREENS:
            raise StoreError("%s: the screen must be one of %s"
                             % (item["id"], ", ".join(SCREENS)))
        for name in names:
            item[name] = os.path.join(base, item[name])
            item[name + "_sha256"] = sha256(item[name])
    return page


def _box(value):
    """[left, top, right, bottom] in points"""
    return isinstance(value, list) and len(value) == 4 and all(
        type(n) is int for n in value) and value[0] < value[2] and \
        value[1] < value[3]


def _wrong(item, kind):
    """What does not have the right form in one item, or ''."""
    for name in ("id", "title", "picture") + (
            ("reference",) if kind == "sixty" else ()):
        if not isinstance(item.get(name), str) or not item[name]:
            return "%s must be a text" % name
    if not isinstance(item.get("proposal") or "", str):
        return "proposal must be a text"
    for name in ("crop", "reference_crop", "area"):
        if item.get(name) and not _box(item[name]):
            return "%s must be [left, top, right, bottom]" % name
    if not all(map(_box, a_list(item.get("leave_out") or [], [0]))):
        return "leave_out must be a list of [left, top, right, bottom]"
    window = item.get("window")
    if window and not (isinstance(window, list) and len(window) == 2 and all(
            type(n) in (int, float) for n in window) and
                       window[0] <= window[1]):
        return "window must be [first second, last second]"
    return ""


def alike(page):
    """The ids of later screens that the judge cannot tell from the title
    screen of the same title. Approved like this they never count."""
    def entry(item):
        return dict(item, file=item["picture"])
    if page["kind"] != "approve":
        return []
    titles = [entry(item) for item in page["items"]
              if item["screen"] == "title"]
    return [item["id"] for item in page["items"]
            if item["screen"] in ("second", "after-load") and
            levels.like_the_title(entry(item), [
                title for title in titles if title["title"] == item["title"]])]


def nearly_empty(page):
    """The ids of pictures with so little in them that L1 alone would not call
    them drawn, and without an area. They are mostly a few lines of text, and
    the judge does not read words."""
    return [item["id"] for item in page["items"]
            if page["kind"] == "approve" and not item.get("area") and
            not look.measure(look.load(item["picture"], item.get("crop")))[
                "draws"]]


def number(page):
    """Changes when a picture, an area or a question changes."""
    items = [{key: value for key, value in item.items()
              if key not in ("picture", "reference")}
             for item in page["items"]]
    return hashlib.sha256(json.dumps([page["kind"], items], sort_keys=True)
                          .encode()).hexdigest()


def _shown(path, crop):
    """The picture for the page, as text. Its points are not changed."""
    with Image.open(path) as picture:
        size = picture.size
        if crop:
            picture = picture.crop(crop)
            size = picture.size
        out = io.BytesIO()
        picture.convert("RGB").save(out, "PNG")
    return size, base64.b64encode(out.getvalue()).decode("ascii")


def _figure(item, name, caption):
    crop = item.get("crop") if name == "picture" else item.get(
        "reference_crop")
    (width, height), data = _shown(item[name], crop)
    marks = []
    for kind, boxes in (("use", [item["area"]] if item.get("area") else []),
                        ("skip", item.get("leave_out") or [])):
        for left, top, right, bottom in boxes:
            marks.append('<rect class="%s" x="%d" y="%d" width="%d" '
                         'height="%d"/>' % (kind, left, top, right - left,
                                            bottom - top))
    return ('<figure><svg viewBox="0 0 %d %d"><image width="%d" height="%d" '
            'href="data:image/png;base64,%s"/>%s</svg><figcaption>%s'
            '</figcaption></figure>' % (width, height, width, height, data,
                                        "".join(marks), html.escape(caption)))


def make_page(page, out):
    """One page with all pictures. Nothing is chosen beforehand."""
    parts = []
    for item in page["items"]:
        if page["kind"] == "sixty":
            question = "Do both pictures show the same screen?"
            figures = (_figure(item, "picture", "the picture to judge") +
                       _figure(item, "reference", "what it should show"))
        else:
            question = SCREENS[item["screen"]]
            figures = _figure(item, "picture",
                              "blue frame: this part will be compared; "
                              "red: left out" if item.get("area") or
                              item.get("leave_out") else "all of it will be "
                              "compared")
        proposal = item.get("proposal")
        parts.append(
            '<section data-id="%s"><h2>%s</h2>%s<p>%s</p>%s'
            '<p><label><input type="radio" name="%s" value="yes"> Yes</label>'
            '<label><input type="radio" name="%s" value="no"> No</label></p>'
            '</section>' % (
                html.escape(item["id"], True),
                html.escape("%s: %s" % (item["id"], item["title"])), figures,
                question,
                "<p class=\"note\">Proposal of the program, not a decision: "
                "%s</p>" % html.escape(proposal) if proposal else "",
                html.escape(item["id"], True), html.escape(item["id"], True)))
    with open(os.path.join(levels.HERE, "page.html"),
              encoding="utf-8") as source:
        text = source.read()
    for word, value in (("@NAME@", html.escape(page["name"])),
                        ("@COUNT@", str(len(parts))),
                        ("@PAGE@", number(page)),
                        ("@ITEMS@", "\n".join(parts))):
        text = text.replace(word, value)
    write(out, text)


def read_answers(page, path):
    """{id: True or False}. A question without an answer is left out."""
    given = read(path)
    if given.get("format") != 1 or given.get("page") != number(page):
        raise StoreError("these answers belong to another page, or a picture "
                         "was changed after the page was made")
    known = {item["id"] for item in page["items"]}
    answers = {}
    if not isinstance(given.get("answers"), dict):
        raise StoreError("%s holds no answers" % path)
    for name, answer in given["answers"].items():
        if name not in known or answer not in ("yes", "no"):
            raise StoreError("unknown answer: %s: %s" % (name, answer))
        answers[name] = answer == "yes"
    return answers


def approve(page, answers, place=None):
    """Take the pictures up that a person said yes to. A new answer to the
    same picture and question replaces the old one. Returns how many."""
    if page["kind"] != "approve":
        raise StoreError("this page approves nothing")
    place = outside_git(place or folder())
    path = os.path.join(place, "approved.json")
    entries = read(path, {"entries": []}, "entries", ENTRY)["entries"]
    ready = []
    for item in page["items"]:
        if item["id"] not in answers:
            continue
        points = look.load(item["picture"], item.get("crop"))
        entry = {"title": item["title"], "screen": item["screen"]}
        for name in ("area", "leave_out", "window"):
            if item.get(name):
                entry[name] = item[name]
        if answers[item["id"]] and not look.contrast(
                points, item.get("area"), item.get("leave_out") or ()):
            raise StoreError("%s: the chosen area is empty, so every empty "
                             "screen would pass" % item["id"])
        ready.append((entry, points, answers[item["id"]]))

    def stored(entry):
        return os.path.join(place, "approved", entry["sha256"] + ".png")

    def same_question(old, entry, points):
        """The points count as well: another version of zlib packs the same
        picture into another file."""
        return old["title"] == entry["title"] and \
            old["screen"] == entry["screen"] and (
                old["sha256"] == entry["sha256"] or
                os.path.isfile(stored(old)) and
                np.array_equal(look.load(stored(old)), points))
    taken, files = 0, set()
    for entry, points, yes in ready:
        out = io.BytesIO()
        Image.fromarray(points.astype("uint8")).save(out, "PNG")
        entry["sha256"] = hashlib.sha256(out.getvalue()).hexdigest()
        kept = [old for old in entries
                if not same_question(old, entry, points)]
        files.update(stored(old) for old in entries if old not in kept)
        entries = kept
        if yes:
            os.makedirs(os.path.join(place, "approved"), exist_ok=True)
            with open(stored(entry) + ".new", "wb") as new:
                new.write(out.getvalue())
            os.replace(stored(entry) + ".new", stored(entry))
            entries.append(entry)
            taken += 1
    write_json(path, {"format": 1, "entries": entries})
    # Only approved pictures stay in the folder "approved".
    for name in files - {stored(entry) for entry in entries}:
        if os.path.isfile(name):
            os.unlink(name)
    return taken


# ------------------------------------------------- the judge is judged first
def keep_sixty(page, answers, place=None):
    """Store the labels of a person, with copies of the pictures."""
    if page["kind"] != "sixty":
        raise StoreError("this is not the page with the 60 screens")
    place = outside_git(place or folder())
    items = []
    for item in page["items"]:
        kept = {name: item[name] for name in (
            "id", "title", "group", "area", "leave_out", "crop",
            "reference_crop") if name in item}
        for name in ("picture", "reference"):
            kept[name] = item[name + "_sha256"] + ".png"
            target = os.path.join(place, "sixty", kept[name])
            os.makedirs(os.path.dirname(target), exist_ok=True)
            if os.path.abspath(item[name]) != target:
                shutil.copyfile(item[name], target)
        if item["id"] in answers:
            kept["same"] = answers[item["id"]]
        items.append(kept)
    write_json(os.path.join(place, "sixty", "sixty.json"),
               {"format": 1, "items": items})


def sixty(place=None):
    """The test of the judge: {"state", "reason", "wrong": [ids]}.

    Right means: the judge finds the wanted screen exactly where the person
    sees it. No failure may pass, and 57 of 60 must be right."""
    base = os.path.join(place or folder(), "sixty")
    items = read(os.path.join(base, "sixty.json"), {"items": []}, "items",
                 ("id", "group", "picture", "reference"))["items"]
    if not items:
        return {"state": levels.NOT_JUDGED, "wrong": [],
                "reason": "no person has labelled the %d screens yet"
                % (EACH * len(GROUPS))}
    count = dict.fromkeys(GROUPS, 0)
    wrong, passed_failures, open_ = [], [], []
    for item in items:
        for name in ("picture", "reference"):
            if sha256(os.path.join(base, item[name])) != \
                    item[name].partition(".")[0]:
                raise StoreError("a picture of the 60 screens was changed")
        if "same" not in item:
            open_.append(item["id"])
            continue
        if item["group"] == "failure" and item["same"] or \
                item["group"] == "good" and not item["same"]:
            open_.append(item["id"])        # the person contradicts the group
            continue
        count[item["group"]] += 1
        state, _ = levels.seen(
            levels.Run({"area": item.get("crop"), "pictures": [
                {"file": os.path.join(base, item["picture"]), "at": 0}]}),
            [{"screen": "title",
              "file": os.path.join(base, item["reference"]),
              "crop": item.get("reference_crop"), "area": item.get("area"),
              "leave_out": item.get("leave_out")}], "title")
        same = state == levels.PASSED
        if same != item["same"]:
            wrong.append(item["id"])
            if same:
                passed_failures.append(item["id"])
    total = sum(count.values())
    if passed_failures:
        state = levels.FAILED
        reason = "a wrong screen passed: " + ", ".join(passed_failures)
    elif any(count[group] != EACH for group in GROUPS):
        state = levels.NOT_JUDGED
        reason = "%s; needed are %d of each kind%s" % (
            ", ".join("%d %s" % (count[group], group) for group in GROUPS),
            EACH, "; without a clear label: " + ", ".join(open_)
            if open_ else "")
    else:
        state = levels.PASSED if total - len(wrong) >= RIGHT else \
            levels.FAILED
        reason = "%d of %d right%s" % (
            total - len(wrong), total, ", wrong: " + ", ".join(wrong)
            if wrong else "")
    return {"state": state, "reason": reason, "wrong": wrong}
