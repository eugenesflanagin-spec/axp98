#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Put the examples and wrong files of the contract to its JSON schemas.

usage: check_schemas.py [--program PATH/TO/pc98-check] [--tries N] [--seed N]
       check_schemas.py --manifest FILE...

1. Every example fits its schema.
2. Every file of contract/tests/wrong.json is refused by its schema, or is listed there as one that only the program
   can tell.
3. With --program: the schemas and the program agree. N examples (2000) are changed at random and given to both. What
   a schema refuses, the program must refuse too. What only the program refuses is counted by its message, because a
   schema cannot compare two values.

--manifest checks manifest.json files that pc98run has written.

Needs the Python package jsonschema. The exit code is 0 when nothing was found, 1 for a fault, 2 when it cannot run.
"""
import argparse
import collections
import copy
import json
import os
import random
import re
import subprocess
import sys
import tempfile

try:
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import ValidationError
    from jsonschema.validators import extend
    from referencing import Registry
    from referencing.jsonschema import DRAFT202012
except ImportError:
    print("check_schemas.py needs the Python package jsonschema", file=sys.stderr)
    sys.exit(2)

HERE = os.path.dirname(os.path.abspath(__file__))
CONTRACT = os.path.join(HERE, os.pardir, "contract")
ONLY = "only the program can tell: "
FORMS = {"job": "job", "piece": "piece", "question": "control", "message": "control", "manifest": "manifest",
         "commands": "control", "events": "control", "settings": "control"}


def load(*name):
    with open(os.path.join(CONTRACT, *name), encoding="utf-8") as handle:
        return json.load(handle)


def _pattern(_validator, pattern, value, _schema):
    # In a JSON schema `$` is the end of the text. In Python it may also stand before a last line end.
    if isinstance(value, str) and not re.search(re.sub(r"\$(?=$|\)|\|)", r"\\Z", pattern), value):
        yield ValidationError("%r does not match %r" % (value, pattern))


def validators():
    schemas = {name: load(name + ".schema.json") for name in ("job", "control", "piece", "manifest")}
    kind = extend(Draft202012Validator, {"pattern": _pattern})
    for schema in schemas.values():
        kind.check_schema(schema)
        # With this line jsonschema would go back to its own class, without our `pattern`.
        if schema.pop("$schema") != Draft202012Validator.META_SCHEMA["$id"]:
            sys.exit("check_schemas.py: this script knows only JSON Schema 2020-12")
    registry = Registry().with_resources(
        (schema["$id"], DRAFT202012.create_resource(schema)) for schema in schemas.values())
    found = {}
    for form, name in FORMS.items():
        part = {"commands": "#/$defs/command", "events": "#/$defs/event", "question": "#/$defs/question",
                "settings": "#/$defs/settings",
                "message": "#/$defs/question"}.get(form, "")
        found[form] = kind({"$ref": schemas[name]["$id"] + part}, registry=registry)
    return found


def form_of(name):
    return re.split(r"[-.]", name)[0]


def examples():
    for name in sorted(os.listdir(os.path.join(CONTRACT, "examples"))):
        if name.endswith(".json"):
            yield name, load("examples", name)
        elif name.endswith(".jsonl"):
            with open(os.path.join(CONTRACT, "examples", name), encoding="utf-8") as handle:
                for line in handle:
                    yield name, json.loads(line)


def change(whole, place, new):
    for step in place[:-1]:
        whole = whole[step]
    if new is None:
        del whole[place[-1]]
    else:
        whole[place[-1]] = new


def check_examples(forms):
    faults = count = 0
    for name, value in examples():
        count += 1
        for error in forms[form_of(name)].iter_errors(value):
            faults += 1
            print("%s: %s: %s" % (name, error.json_path, error.message))
    print("%d examples, %d faults" % (count, faults))
    return faults


def check_wrong(forms):
    faults = count = 0
    for group, cases in load("tests", "wrong.json").items():
        if not group:
            continue
        name = group.removeprefix(ONLY)
        for case in cases:
            count += 1
            if len(case) == 2:
                value = json.loads(case[0])
            else:
                value = load("examples", name)
                change(value, case[0], case[1])
            fits = forms[form_of(name)].is_valid(value)
            if fits != group.startswith(ONLY):
                faults += 1
                print("%s: the schema %s %s" % (group, "takes" if fits else "refuses", json.dumps(case)[:200]))
    print("%d wrong files, %d faults" % (count, faults))
    return faults


# ------------------------------------------------- do the schemas and the program agree?

VALUES = [None, True, False, 0, 1, 2, 3, -1, 0.5, 80, 1e6, 1e12, "", " ", "a", "auto", "space", "fdd1", "fdd2", "hdd1",
          "cd", "dos", "86", "/", "/a", "/a/../b", "a/b", "../a", ".", "a\\b", "x\n", "\n", "\x7f", "\u3042", "\u3000",
          "/\udc83Q", "\udc83", "0x00", "0xF9900", "0xfd", "1993-04-01T12:00:00", "2099-01-01T00:00:00", [], [1],
          ["a"], ["left"], ["left", "left"], {}, {"a": 1}, {"a": "space"}, "0" * 64]


# Values that are right somewhere, or nearly.
LIKELY = {
    "boot": ["fdd1", "fdd2", "hdd1", "hdd2", "dos", "cd"], "drive": ["fdd1", "fdd2", "hdd1", "hdd2", "cd"],
    "on": ["folder", "fdd1", "fdd2", "hdd1", "hdd2", "cd", "dos"], "number": [0, 1, 2, 3, 999, 1000, 1.0, 1.5],
    "model": ["pc9801vm", "pc9801ra", "pc9821as", "pc9821ap", "pc9801f"],
    "mhz": [1, 0.99, 1000, 1000.1, 9.8304],
    "date": ["1980-01-01T00:00:00", "1979-12-31T23:59:59", "2079-12-31T23:59:59", "2080-01-01T00:00:00",
             "1993-02-29T00:00:00", "1993-06-31T00:00:00"],
    "volume": [0, 100, 101, -1], "scale": ["auto", 1, 16, 17, 0], "cores": ["auto", 1, 1024, 1025],
    "pad": ["joystick", "keys", "off"], "pad_keys": [{}, {"a": "a"}, {"guide": "f1"}, {"A": "a"}],
    "path": ["A.EXE", "A/B.EXE", "A//B", "./A", "A/..", "..A/B..", "A/", "A B.EXE", "\u3042.EXE"],
    "arguments": ["", "a" * 126, "a" * 127, "\u3042" * 63, "\u3042" * 64, "\t"],
    "label": ["x", "", " x ", "x\n", "\u0085"],
    "name": ["x", "", " x ", "x\n", "\u0085"], "id": [0, 1.0, 4294967295, 4294967296, -1, "a", "A-1", "a_1", "a" * 81],
    "socket": ["/" + "a" * 106, "/" + "a" * 107, "a"], "pieces": [[], ["/a"], ["a"]], "notes": [[], ["x"], [""]],
    "address": ["0xC0000", "0xBFFFF", "0xFFFFF", "0x0FFFFF", "0xE8000", "0xf9900", "0x01000000", "0xFFFFFFFF",
                "0x0ffffff0", "0x100000000"], "base": [True, False, 0],
    "file": ["/a", "/", "a", "piece.bin", ".bin", "/\udc83Q.fdi", "/a\n"], "sha256": ["0" * 64, "F" * 64, "0" * 63],
    "offset": ["0x0000", "0x0010", "0x000F"], "vectors": [[]], "dx": [-32768, -32769, 32767, 32768, 0.5],
    "port": [1, 2, 3, "0x0000", "0x00000"], "session": ["a", ".a", "a/b", "a.b"], "seconds": [0, 1e6, 1000000.5, -0.1],
    "value": ["auto", True, False, 0, 100, 16, 17, "4:3", "ja", "real", "off", "character", "F12", "0x0000"],
    "setting": ["window.scale", "sound.volume", "input.panel_key", "window.smooth", "machine.model"],
    "text": ["", "x", "a\nb", "a\tb", "\udc83"], "choices": [["a"], ["a", "b"], [], ["a", ""]], "default": [0, 1, 3, 4],
    "cursor": [[0, 0], [99, 79], [100, 0], [0], [0, 0, 0]], "time": [0, -1, 1e9, 1.1e9], "count": [0, 1, 1.5],
    "codes": [["0020" * 40], ["0020" * 80], ["0020" * 41], []], "attributes": [["E1" * 40], ["E1" * 80], []],
}


def places(value, here=()):
    yield here
    steps = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    for step, inner in steps:
        yield from places(inner, here + (step,))


def damaged(value, chance):
    """The value with one or two random changes."""
    value = copy.deepcopy(value)
    for _ in range(chance.choice((1, 1, 2))):
        inside = [place for place in places(value) if place]
        if not inside:
            break
        place = chance.choice(inside)
        whole = value
        for step in place[:-1]:
            whole = whole[step]
        what, similar = chance.random(), LIKELY.get(place[-1])
        if similar and what < 0.6:
            whole[place[-1]] = copy.deepcopy(chance.choice(similar))
        elif what < 0.2:
            del whole[place[-1]]
        elif what < 0.3 and isinstance(whole, dict):
            whole[chance.choice(("extra", "format", "drive", "file", "disk", "pad", "id"))] = chance.choice(VALUES)
        elif what < 0.4 and isinstance(whole, list):
            whole.append(copy.deepcopy(chance.choice(whole)))
        else:
            whole[place[-1]] = copy.deepcopy(chance.choice(VALUES))
    return value


def check_agreement(forms, program, tries, seed):
    chance = random.Random(seed)
    sources = [(name, value) for name, value in examples() if form_of(name) != "manifest"]
    faults, alone, both = 0, collections.Counter(), collections.Counter()
    with tempfile.TemporaryDirectory() as folder:
        raw = os.path.join(CONTRACT, "examples", "piece.bin")
        os.symlink(os.path.abspath(raw), os.path.join(folder, "piece.bin"))
        cases = collections.defaultdict(list)
        for number in range(tries):
            name, value = chance.choice(sources)
            form = form_of(name)
            kind = "question" if form == "message" else form
            path = os.path.join(folder, "%d.json" % number)
            value = damaged(value, chance)
            with open(path, "w", encoding="utf-8") as out:
                json.dump(value, out)
            cases[kind].append((path, forms[form].is_valid(value)))
        for kind, files in cases.items():
            done = subprocess.run([program, kind] + [path for path, _ in files], capture_output=True, text=True,
                                  timeout=300, check=False)
            said = dict(line.split(": ", 1) for line in (done.stdout + done.stderr).splitlines())
            for path, fits in files:
                answer = said.get(path, "nothing")
                both[fits, answer == "good"] += 1
                if fits and answer != "good":
                    answer = answer.replace(path + ": ", "").replace(folder + "/", "")
                    alone[kind + ": " + re.sub(r"\b[0-9A-F]+h\b|\b\d+\b|\b[0-9a-f]{64}\b", "N", answer)] += 1
                elif answer == "good" and not fits:
                    faults += 1
                    with open(path, encoding="utf-8") as handle:
                        value = json.load(handle)
                    why = next(forms[kind].iter_errors(value))
                    print("only the schema refuses this %s: %s: %s" % (kind, why.json_path, why.message[:200]))
    for message, times in sorted(alone.items()):
        print("  only the program refuses, %d times: %s" % (times, message))
    print("%d changed files (seed %d): both take %d, both refuse %d, only the program refuses %d, only the schema "
          "refuses %d" % (tries, seed, both[True, True], both[False, False], both[True, False], both[False, True]))
    return faults


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--program", help="the program pc98-check")
    parser.add_argument("--tries", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--manifest", nargs="+", metavar="FILE", help="check these manifest.json files only")
    options = parser.parse_args()
    forms = validators()
    faults = 0
    if options.manifest:
        for path in options.manifest:
            with open(path, encoding="utf-8") as handle:
                for error in forms["manifest"].iter_errors(json.load(handle)):
                    faults += 1
                    print("%s: %s: %s" % (path, error.json_path, error.message))
        print("%d manifests, %d faults" % (len(options.manifest), faults))
    else:
        faults = check_examples(forms) + check_wrong(forms)
        if options.program:
            faults += check_agreement(forms, options.program, options.tries, options.seed)
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
