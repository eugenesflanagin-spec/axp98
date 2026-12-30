#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""The PC-98 yardstick: the same titles in pc98run and in Neetan's test runner.

    yardstick.py prepare PLAN WORK [ID ...]     fresh copies, checksums
    yardstick.py v1      PLAN WORK [ID ...]     pc98run on a private screen
    yardstick.py neetan  PLAN WORK [ID ...]     neetan-auto, one script a title
    yardstick.py check   PLAN WORK              the originals are unchanged
    yardstick.py sheet   OUT.png PICTURE ...    many pictures on one page

PLAN is a private JSON file, see plan.example.json. WORK is a folder outside
the collection and outside every repository. Titles run one after another, and
each finished run adds one line to WORK/results.jsonl, so a stop loses one run.

A machine cannot say that a picture is a title screen. These commands measure
how much is drawn; a person looks at the pictures and decides.
"""

import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import headless                                             # noqa: E402

SPEEDS = ("slow", "normal", "fast")
SIDES = ("v1", "neetan")
BLOCK = 1 << 20


class PlanError(Exception):
    """The plan or the work folder cannot be used."""


def _plain(name, what):
    if not isinstance(name, str) or name in ("", ".", "..") or \
            "/" in name or "\0" in name:
        raise PlanError("%s: %r is not a plain name" % (what, name))
    return name


def load_plan(path):
    with open(path, encoding="utf-8") as source:
        plan = json.load(source)
    if plan.get("format") != 1:
        raise PlanError("the plan has no \"format\": 1")
    seen = set()
    for title in plan["titles"]:
        name = _plain(title.get("id"), "title id")
        if name in seen:
            raise PlanError("title id %s is used twice" % name)
        seen.add(name)
        for disk in title["disks"]:
            _plain(disk.get("as"), name)
            disk.setdefault("for", list(SIDES))
            disk["from"] = os.path.expanduser(disk["from"])
    plan["folder"] = os.path.dirname(os.path.abspath(path))
    return plan


def sources(plan):
    """Every original file once, in the order of the plan."""
    return list(dict.fromkeys(disk["from"] for title in plan["titles"]
                              for disk in title["disks"]))


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for block in iter(lambda: source.read(BLOCK), b""):
            digest.update(block)
    return digest.hexdigest()


def checksums(plan):
    return {path: sha256(path) for path in sources(plan)}


def _record(work):
    return os.path.join(work, "originals.json")


def changed_originals(plan, work):
    with open(_record(work), encoding="utf-8") as source:
        before = json.load(source)
    return [path for path, value in before.items()
            if not os.path.isfile(path) or sha256(path) != value]


def _save_json(path, value):
    with open(path + ".new", "w", encoding="utf-8") as out:
        json.dump(value, out, ensure_ascii=False, indent=1, sort_keys=True)
        out.write("\n")
    os.replace(path + ".new", path)


def _copy(disk, target):
    if "member" in disk:
        with zipfile.ZipFile(disk["from"]) as packed, \
                packed.open(disk["member"]) as source, \
                open(target, "wb") as out:
            shutil.copyfileobj(source, out, BLOCK)
    else:
        shutil.copyfile(disk["from"], target)
    os.chmod(target, 0o644)


def _refuse_mixing(plan, work):
    work = os.path.realpath(work)
    for path in sources(plan):
        folder = os.path.dirname(os.path.realpath(path))
        if os.path.commonpath([work, folder]) in (work, folder):
            raise PlanError("the work folder and the collection overlap: %s"
                            % folder)


def prepare(plan, work, only=()):
    """Checksums of the originals once, and fresh copies every time."""
    _refuse_mixing(plan, work)
    os.makedirs(work, exist_ok=True)
    before = {}
    if os.path.exists(_record(work)):
        changed = changed_originals(plan, work)
        if changed:
            raise PlanError("changed since the first run: %s" % changed)
        with open(_record(work), encoding="utf-8") as source:
            before = json.load(source)
    for path in sources(plan):
        if path not in before:
            before[path] = sha256(path)
    _save_json(_record(work), before)
    for title in plan["titles"]:
        if only and title["id"] not in only:
            continue
        for side, folder in (("v1", os.path.join(work, "v1", title["id"])),
                             ("neetan", os.path.join(
                                 work, "neetan", "media", title["id"]))):
            shutil.rmtree(folder, ignore_errors=True)
            os.makedirs(folder)
            for disk in title["disks"]:
                if side not in disk["for"]:
                    continue
                # pc98run finds the other disks of a set by their names.
                name = disk["as"] if side == "neetan" else os.path.basename(
                    disk.get("member", disk["from"]))
                _copy(disk, os.path.join(folder, name))


def add_result(path, result):
    line = json.dumps(dict({"format": 1}, **result), ensure_ascii=False,
                      sort_keys=True)
    with open(path, "a", encoding="utf-8") as out:
        out.write(line + "\n")
        out.flush()
        os.fsync(out.fileno())


def measure(path, area=None):
    """How much is drawn: at least 3 colours, and 2 % of the points are not
    in the commonest colour."""
    from PIL import Image
    with Image.open(path) as picture:
        picture = picture.convert("RGB")
        if area:
            picture = picture.crop(area)
        points = picture.width * picture.height
        counts = picture.getcolors(points)
    share = 1 - max(count for count, _ in counts) / points
    return {"colours": len(counts), "share": round(share, 4),
            "draws": len(counts) >= 3 and share >= 0.02}


def sheet(out, pictures, columns=3, width=400, area=None):
    from PIL import Image, ImageDraw
    tiles = []
    for path in pictures:
        with Image.open(path) as picture:
            picture = picture.convert("RGB")
            if area:
                picture = picture.crop(area)
            height = picture.height * width // picture.width
            tile = Image.new("RGB", (width, height + 14), (60, 60, 60))
            tile.paste(picture.resize((width, height)), (0, 14))
        ImageDraw.Draw(tile).text((3, 1), os.path.basename(path)[:60],
                                  fill=(255, 255, 0))
        tiles.append(tile)
    if not tiles:
        raise PlanError("no pictures for the sheet")
    high = max(tile.height for tile in tiles)
    rows = (len(tiles) + columns - 1) // columns
    page = Image.new("RGB", (width * columns, high * rows))
    for number, tile in enumerate(tiles):
        page.paste(tile, (number % columns * width, number // columns * high))
    page.save(out)


def _chosen(plan, only):
    known = {title["id"] for title in plan["titles"]}
    if set(only) - known:
        raise PlanError("not in the plan: %s" % sorted(set(only) - known))
    return [t for t in plan["titles"] if not only or t["id"] in only]


def run_v1(plan, work, only, launcher, wm):
    for title in _chosen(plan, only):
        job, name = title["v1"], title["id"]
        base = os.path.join(work, "v1-home", name)
        shutil.rmtree(base, ignore_errors=True)
        folder = os.path.join(work, "v1", name)
        command = [sys.executable, launcher, "--no-ask",
                   *job.get("options", [])]
        command += [os.path.join(folder, f) for f in job["open"]]
        out = os.path.join(work, "shots", "v1", name, name)
        shutil.rmtree(os.path.dirname(out), ignore_errors=True)
        begin = time.time()
        pictures, code = headless.run(
            command, headless.parse_events(job["events"]), base, out, wm)
        add_result(os.path.join(work, "results.jsonl"), {
            "side": "v1", "title": name, "options": job.get("options", []),
            "ended": code, "seconds": round(time.time() - begin, 1),
            "pictures": [os.path.relpath(p, work) for p in pictures],
            "last": measure(pictures[-1]) if pictures else None,
            "level": "not judged"})
        print(name, "ended with %s" % code if code is not None else "ran",
              len(pictures), "pictures")


def join_script(title_script, target):
    """yard.scm and the script of one title become one program."""
    with open(target, "w", encoding="utf-8") as out:
        for path in (os.path.join(HERE, "yard.scm"), title_script):
            with open(path, encoding="utf-8") as source:
                out.write(source.read() + "\n")


def run_neetan(plan, work, only, runner, speeds, limit):
    folder = os.path.join(work, "neetan")
    for title in _chosen(plan, only):
        name = title["id"]
        script = os.path.join(folder, name + ".scm")
        join_script(os.path.join(plan["folder"], "scripts", name + ".scm"),
                    script)
        for speed in speeds:
            out = os.path.join(work, "shots", "neetan", name, speed)
            shutil.rmtree(out, ignore_errors=True)
            os.makedirs(out)
            base = os.path.join(work, "neetan-home")
            begin = time.time()
            with open(os.path.join(out, "run.log"), "wb") as log:
                code = subprocess.run(
                    [runner, "run", script, "--artifacts", out,
                     "--timeout", str(limit), "--", speed],
                    env=headless.private_environment(base, ""), stdout=log,
                    stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                    check=False).returncode
            pictures = sorted(f for f in os.listdir(out)
                              if f.endswith(".png"))
            add_result(os.path.join(work, "results.jsonl"), {
                "side": "neetan", "title": name, "speed": speed,
                "ended": code, "seconds": round(time.time() - begin, 1),
                "pictures": [os.path.relpath(os.path.join(out, p), work)
                             for p in pictures],
                "last": measure(os.path.join(out, pictures[-1]))
                if pictures else None, "level": "not judged"})
            print(name, speed, "exit", code, len(pictures), "pictures",
                  "%.0f s" % (time.time() - begin))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("command",
                        choices=("prepare", "v1", "neetan", "check", "sheet"))
    parser.add_argument("first", metavar="PLAN or OUT.png")
    parser.add_argument("rest", nargs="*", metavar="WORK, ID or PICTURE")
    parser.add_argument("--runner", default=os.environ.get("NEETAN_AUTO", ""),
                        help="path of neetan-auto, or $NEETAN_AUTO")
    parser.add_argument("--launcher", default=os.path.normpath(os.path.join(
        HERE, "..", "..", "..", "pc98run", "bin", "pc98run")))
    parser.add_argument("--speed", choices=SPEEDS, action="append",
                        help="may be given more than once; default: normal")
    parser.add_argument("--wm", default="metacity",
                        help="window manager of the private screen")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--columns", type=int, default=3)
    parser.add_argument("--area", help="x1,y1,x2,y2 of every picture")
    args = parser.parse_args()
    try:
        if args.command == "sheet":
            area = tuple(map(int, args.area.split(","))) if args.area else None
            sheet(args.first, args.rest, args.columns, area=area)
            return 0
        if not args.rest:
            parser.error("the work folder is missing")
        plan, work, only = load_plan(args.first), args.rest[0], args.rest[1:]
        work = os.path.abspath(work)
        if args.command == "prepare":
            prepare(plan, work, only)
        elif args.command == "v1":
            run_v1(plan, work, only, args.launcher, args.wm)
        elif args.command == "neetan":
            if not args.runner:
                parser.error("name neetan-auto with --runner")
            run_neetan(plan, work, only, args.runner,
                       args.speed or ["normal"], args.timeout)
        else:
            changed = changed_originals(plan, work)
            for path in changed:
                print("CHANGED", shlex.quote(path))
            print(len(sources(plan)), "originals,", len(changed), "changed")
            return 1 if changed else 0
    except PlanError as error:
        print("yardstick:", error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
