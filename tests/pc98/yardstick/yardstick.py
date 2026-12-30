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

Exit codes: 0 done, 1 an original has changed or has no checksum, 2 a mistake
in the call, in the plan or with a file.

A machine cannot say that a picture is a title screen. These commands measure
how much is drawn; a person looks at the pictures and decides.
"""

import argparse
import hashlib
import json
import os
import re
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


def _need(right, *words):
    if not right:
        raise PlanError(" ".join(words))


def original_name(disk):
    """The file name that version 1 sees. pc98run finds the other disks of a
    set by their names."""
    return disk.get("name") or os.path.basename(
        disk.get("member", disk["from"]))


def disks_of(title, side):
    return [disk for disk in title["disks"] if side in disk["for"]]


def _check_disks(title):
    name = title["id"]
    disks = title.get("disks")
    _need(isinstance(disks, list) and disks, name, "has no list of \"disks\"")
    for disk in disks:
        _need(isinstance(disk, dict) and isinstance(disk.get("from"), str)
              and isinstance(disk.get("member", ""), str), name,
              "has a disk without a file name in \"from\" or \"member\"")
        disk["from"] = os.path.abspath(os.path.expanduser(disk["from"]))
        _plain(disk.get("as"), name + ", \"as\"")
        _plain(original_name(disk), name + ", name of a disk")
        disk.setdefault("for", list(SIDES))
        _need(isinstance(disk["for"], list) and
              all(side in SIDES for side in disk["for"]), name,
              "has a disk with \"for\" other than", str(list(SIDES)))
    for side, names in (
            ("v1", [original_name(d) for d in disks_of(title, "v1")]),
            ("neetan", [d["as"] for d in disks_of(title, "neetan")])):
        twice = sorted({n for n in names if names.count(n) > 1})
        _need(not twice, name, "has two disks called %s for %s; give one of "
              "them another \"%s\"" % (", ".join(twice), side,
                                      "as" if side == "neetan" else "name"))


def _check_v1(title):
    """Version 1 gets copies only, so nothing here may name another file."""
    job, name = title["v1"], title["id"]
    _need(isinstance(job, dict), name, "has a wrong \"v1\"")
    known = [original_name(disk) for disk in disks_of(title, "v1")]
    files = job.get("open")
    _need(isinstance(files, list) and files, name, "has no list \"open\"")
    for file in files:
        _need(file in known, name, "opens %r, but the disks for version 1 are"
              % (file,), ", ".join(known) or "none")
    options = job.setdefault("options", [])
    _need(isinstance(options, list) and all(
        isinstance(o, str) and "/" not in o for o in options), name,
        "has wrong \"options\": a list without paths is needed")
    try:
        job["events"] = headless.parse_events(job.get("events", []))
    except (ValueError, TypeError, AttributeError) as error:
        raise PlanError("%s: %s" % (name, error)) from None


def load_plan(path):
    try:
        with open(path, encoding="utf-8") as source:
            plan = json.load(source)
    except ValueError as error:                 # no JSON, or no UTF-8
        raise PlanError("%s: %s" % (path, error)) from None
    _need(isinstance(plan, dict) and plan.get("format") == 1,
          "the plan has no \"format\": 1")
    _need(isinstance(plan.get("titles"), list),
          "the plan has no list of \"titles\"")
    seen = set()
    for title in plan["titles"]:
        _need(isinstance(title, dict), "a title is not an object:", str(title))
        name = _plain(title.get("id"), "title id")
        _need(name not in seen, "title id %s is used twice" % name)
        seen.add(name)
        _check_disks(title)
        if "v1" in title:
            _check_v1(title)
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


def recorded(work):
    """{original: checksum} from the first run of prepare."""
    try:
        with open(_record(work), encoding="utf-8") as source:
            return json.load(source)
    except FileNotFoundError:
        raise PlanError("no checksums in %s; run prepare first"
                        % work) from None
    except ValueError as error:
        raise PlanError("%s: %s" % (_record(work), error)) from None


def changed_originals(plan, work):
    """Originals that differ from their checksum. unrecorded() names those
    that have none; a check needs both."""
    return [path for path, value in recorded(work).items()
            if not os.path.isfile(path) or sha256(path) != value]


def unrecorded(plan, work):
    before = recorded(work)
    return [path for path in sources(plan) if path not in before]


def _save_json(path, value):
    with open(path + ".new", "w", encoding="utf-8") as out:
        json.dump(value, out, ensure_ascii=False, indent=1, sort_keys=True)
        out.write("\n")
    os.replace(path + ".new", path)


def _copy(disk, target):
    if "member" in disk:
        try:
            with zipfile.ZipFile(disk["from"]) as packed, \
                    packed.open(disk["member"]) as source, \
                    open(target, "wb") as out:
                shutil.copyfileobj(source, out, BLOCK)
        except (zipfile.BadZipFile, KeyError, RuntimeError) as error:
            raise PlanError("cannot read %s in %s: %s" % (
                disk["member"], disk["from"], error)) from None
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


def copies(title, side, work):
    """[(disk, path of its copy)] for one side."""
    folder = os.path.join(work, "v1", title["id"]) if side == "v1" else \
        os.path.join(work, "neetan", "media", title["id"])
    return [(disk, os.path.join(folder, original_name(disk) if side == "v1"
                                else disk["as"]))
            for disk in disks_of(title, side)]


def prepare(plan, work, only=()):
    """Checksums of the originals once, and fresh copies every time."""
    chosen = _chosen(plan, only)
    _refuse_mixing(plan, work)
    os.makedirs(work, exist_ok=True)
    before = {}
    if os.path.exists(_record(work)):
        changed = changed_originals(plan, work)
        if changed:
            raise PlanError("changed since the first run: %s" % changed)
        before = recorded(work)
    for path in sources(plan):
        if path not in before:
            before[path] = sha256(path)
    _save_json(_record(work), before)
    for title in chosen:
        for folder in (os.path.join(work, "v1", title["id"]),
                       os.path.join(work, "neetan", "media", title["id"])):
            shutil.rmtree(folder, ignore_errors=True)
            os.makedirs(folder)
        for side in SIDES:
            for disk, target in copies(title, side, work):
                _copy(disk, target)


def add_result(path, result):
    line = json.dumps(dict({"format": 1}, **result), ensure_ascii=False,
                      sort_keys=True)
    with open(path, "a", encoding="utf-8") as out:
        out.write(line + "\n")
        out.flush()
        os.fsync(out.fileno())


def measure(path, area=None):
    """How much is drawn: at least 3 colours, and 2 % of the points are not
    in the commonest colour. The checksum covers the points, not the file."""
    from PIL import Image
    with Image.open(path) as picture:
        picture = picture.convert("RGB")
        checksum = hashlib.sha256(picture.tobytes()).hexdigest()
        if area:
            picture = picture.crop(area)
        points = picture.width * picture.height
        counts = picture.getcolors(points)
    share = 1 - max(count for count, _ in counts) / points
    return {"colours": len(counts), "share": round(share, 4),
            "draws": len(counts) >= 3 and share >= 0.02,
            "checksum": checksum}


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
    try:
        page.save(out)
    except ValueError as error:                 # no known picture format
        raise PlanError("%s: %s" % (out, error)) from None


def _chosen(plan, only):
    known = {title["id"] for title in plan["titles"]}
    if set(only) - known:
        raise PlanError("not in the plan: %s" % sorted(set(only) - known))
    return [t for t in plan["titles"] if not only or t["id"] in only]


def _need_copies(title, side, work):
    for _, path in copies(title, side, work):
        _need(os.path.isfile(path), "no copy %s; run prepare first" % path)


def _first_line(command, env):
    lines = subprocess.run(
        command, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL, check=False).stdout.decode(
            "utf-8", "replace").splitlines()
    return lines[0].strip() if lines else ""


def _used(disks):
    """Names and checksums of the disks in the machine, before the run."""
    return [{"file": original_name(disk), "sha256": sha256(path)}
            for disk, path in disks]


def finish(work, line, pictures, begin):
    """Add what both sides have in common and store the line. The figures
    describe the last picture. A person sets the level, not this program."""
    last = measure(pictures[-1]) if pictures else {}
    checksum = last.pop("checksum", None)
    add_result(os.path.join(work, "results.jsonl"), dict({
        "seconds": round(time.time() - begin, 1),
        "pictures": [os.path.relpath(path, work) for path in pictures],
        "last": last or None, "checksum": checksum,
        "level": None, "state": "not judged"}, **line))


def ask_launcher(command, base, out):
    """What a dry run names as (engine, words of its command)."""
    headless.run(command + ["--dry-run"], [(60.0, "shot", "")], base, out,
                 folder=os.path.join(base, "home"))
    found = {}
    with open(out + ".log", encoding="utf-8", errors="replace") as log:
        for line in log:
            word, _, rest = line.partition(":")
            found.setdefault(word, rest.strip())
    try:
        return found.get("engine"), shlex.split(found.get("command", ""))
    except ValueError:
        return found.get("engine"), []


def inserted(words, title, work):
    """The copies that the engine's command names. The launcher may put words
    in front of a file name. A command without disks, as for a hard disk,
    leaves the ones that the plan opens."""
    disks = copies(title, "v1", work)
    found = []
    for word in words[1:]:
        fits = [pair for pair in disks if word.lower().endswith(
            original_name(pair[0]).lower())]
        if fits:
            found.append(max(fits, key=lambda p: len(original_name(p[0]))))
    return found or [pair for name in title["v1"]["open"] for pair in disks
                     if original_name(pair[0]) == name]


def run_v1(plan, work, only, launcher, wm, version=None):
    chosen = _chosen(plan, only)
    launcher = os.path.abspath(launcher)
    _need(os.path.isfile(launcher), "no launcher", launcher)
    for title in chosen:
        _need("v1" in title, title["id"], "has no \"v1\" in the plan")
        _need_copies(title, "v1", work)
    for title in chosen:
        job, name = title["v1"], title["id"]
        base = os.path.join(work, "v1-home", name)
        shutil.rmtree(base, ignore_errors=True)
        command = [sys.executable, launcher, "--no-ask", *job["options"]]
        command += [os.path.join(work, "v1", name, f) for f in job["open"]]
        out = os.path.join(work, "shots", "v1", name, name)
        shutil.rmtree(os.path.dirname(out), ignore_errors=True)
        engine, words = ask_launcher(command, base, out + "-plan")
        program = shutil.which(words[0]) if words else None
        line = {
            "side": "v1", "title": name, "engine": engine, "version": version,
            "program": sha256(program) if program else None,
            "launcher": _first_line([sys.executable, launcher, "--version"],
                                    headless.private_environment(base, "")),
            "settings": {"options": job["options"]},
            "disks": _used(inserted(words, title, work)),
            "emulated_seconds": None}
        begin = time.time()
        # In the private home folder a bare file name means no file of yours.
        pictures, code = headless.run(command, job["events"], base, out, wm,
                                      folder=os.path.join(base, "home"))
        finish(work, dict(line, ended=code, cause="" if code is None else
                          "the program ended by itself, exit code %d" % code),
               pictures, begin)
        print(name, "ended with %s" % code if code is not None else "ran",
              len(pictures), "pictures", flush=True)


def join_script(title_script, target):
    """yard.scm and the script of one title become one program."""
    with open(target, "w", encoding="utf-8") as out:
        for path in (os.path.join(HERE, "yard.scm"), title_script):
            with open(path, encoding="utf-8") as source:
                out.write(source.read() + "\n")


def _script(plan, title, work):
    """(path, disks in the order in which the script names them)"""
    path = os.path.join(plan["folder"], "scripts", title["id"] + ".scm")
    with open(path, encoding="utf-8") as source:
        names = re.findall(r'"media/%s/([^"]*)"' % re.escape(title["id"]),
                           source.read())
    known = {disk["as"]: (disk, target)
             for disk, target in copies(title, "neetan", work)}
    for name in names:
        _need(name in known, path, "names the disk %s, the plan does not"
              % name)
    return path, [known[name] for name in dict.fromkeys(names)]


def _said(log, word):
    """The last word of the first line of the runner that begins with `word`.
    The runner also writes progress, which ends with a carriage return."""
    with open(log, encoding="utf-8", errors="replace") as source:
        for line in re.split("[\r\n]+", source.read()):
            if line.startswith(word + " "):
                return line.split()[-1]
    return None


def run_neetan(plan, work, only, runner, speeds, limit, version=None):
    chosen = _chosen(plan, only)
    _need(shutil.which(runner), "no program", runner)
    scripts = [_script(plan, title, work) for title in chosen]
    for title in chosen:
        _need_copies(title, "neetan", work)
    folder = os.path.join(work, "neetan")
    env = headless.private_environment(os.path.join(work, "neetan-home"), "")
    engine, _, own = _first_line([runner, "--version"], env).partition(" ")
    for title, (title_script, disks) in zip(chosen, scripts):
        name = title["id"]
        script = os.path.join(folder, name + ".scm")
        join_script(title_script, script)
        for speed in speeds:
            out = os.path.join(work, "shots", "neetan", name, speed)
            shutil.rmtree(out, ignore_errors=True)
            os.makedirs(out)
            line = {"side": "neetan", "title": name, "engine": engine,
                    "version": version or own or None,
                    "program": sha256(shutil.which(runner)),
                    "disks": _used(disks)}
            begin = time.time()
            run_log = os.path.join(out, "run.log")
            with open(run_log, "wb") as log:
                code = subprocess.run(
                    [runner, "run", script, "--artifacts", out,
                     "--timeout", str(limit), "--", speed],
                    env=env, stdout=log, stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL, check=False).returncode
            emulated = _said(run_log, "emulated")
            pictures = sorted(os.path.join(out, f) for f in os.listdir(out)
                              if f.endswith(".png"))
            finish(work, dict(
                line, settings={"speed": speed,
                                "model": _said(run_log, "model")},
                emulated_seconds=float(emulated) if emulated else None,
                ended=code, cause="" if code == 0 else "exit code %d" % code),
                pictures, begin)
            print(name, speed, "exit", code, len(pictures), "pictures",
                  "%.0f s" % (time.time() - begin), flush=True)


def _area(text):
    found = re.fullmatch(r"(\d+),(\d+),(\d+),(\d+)", text)
    corners = tuple(map(int, found.groups())) if found else (0, 0, 0, 0)
    if corners[0] >= corners[2] or corners[1] >= corners[3]:
        raise argparse.ArgumentTypeError("%r is not x1,y1,x2,y2" % text)
    return corners


def _positive(text):
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError("%r is not a number above 0" % text)
    return int(text)


def main(arguments=None):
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
    parser.add_argument("--engine-version", metavar="TEXT",
                        help="version of the emulator for the result lines, "
                        "when it cannot say so itself")
    parser.add_argument("--timeout", type=_positive, default=600)
    parser.add_argument("--columns", type=_positive, default=3)
    parser.add_argument("--area", type=_area,
                        help="x1,y1,x2,y2 of every picture")
    args = parser.parse_args(arguments)
    try:
        if args.command == "sheet":
            sheet(args.first, args.rest, args.columns, area=args.area)
            return 0
        if not args.rest:
            parser.error("the work folder is missing")
        plan, work, only = load_plan(args.first), args.rest[0], args.rest[1:]
        work = os.path.abspath(work)
        if args.command == "prepare":
            prepare(plan, work, only)
        elif args.command == "v1":
            run_v1(plan, work, only, args.launcher, args.wm,
                   args.engine_version)
        elif args.command == "neetan":
            if not args.runner:
                parser.error("name neetan-auto with --runner")
            run_neetan(plan, work, only, args.runner,
                       args.speed or ["normal"], args.timeout,
                       args.engine_version)
        else:
            changed, missed = changed_originals(plan, work), \
                unrecorded(plan, work)
            for word, paths in (("CHANGED", changed), ("NO CHECKSUM", missed)):
                for path in paths:
                    print(word, shlex.quote(path))
            print("%d originals, %d changed, %d without a checksum" % (
                len(set(sources(plan)) | set(recorded(work))), len(changed),
                len(missed)))
            return 1 if changed or missed else 0
    except (PlanError, OSError, ImportError) as error:
        print("yardstick:", error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
