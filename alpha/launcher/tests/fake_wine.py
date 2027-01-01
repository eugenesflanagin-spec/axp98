#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""A stand-in for the Wine of axp98: `wine` and `wineserver` in one file.

It writes down how it was called (calls.jsonl) and does what play.json says.
"""

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(sys.argv[0])))


def play():
    try:
        with open(os.path.join(HERE, "play.json"), encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        return {}


def note(**values):
    with open(os.path.join(HERE, "calls.jsonl"), "a",
              encoding="utf-8") as file:
        file.write(json.dumps(values) + "\n")


def unix(name):
    prefix = os.environ["WINEPREFIX"]
    return os.path.join(prefix, "dosdevices", name[:2].lower(),
                        *name[3:].split("\\"))


def wineboot(plan):
    prefix = os.environ["WINEPREFIX"]
    windows = os.path.join(prefix, "drive_c", "windows")
    for path in ("sysalpha/ntdll.dll", "sysalpha/user32.dll",
                 "sysalpha/kernel32.dll", "sysalpha/msvcrt.dll",
                 "system32/wow64axp.dll"):
        path = os.path.join(windows, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb"):
            pass
    if plan.get("incomplete"):
        os.unlink(os.path.join(windows, "system32", "wow64axp.dll"))
    user = os.path.join(prefix, "drive_c", "users", "somebody")
    os.makedirs(user, exist_ok=True)
    for name in ("Documents", "Desktop"):
        link = os.path.join(user, name)
        if not os.path.lexists(link):
            # Wine links to the user's folders, or to what HOME says.
            os.symlink(os.path.join(plan.get("home", os.environ["HOME"]),
                                    name), link)
    z = os.path.join(prefix, "dosdevices", "z:")
    if plan.get("makes_z") and not os.path.lexists(z):
        os.symlink("/", z)
    return plan.get("wineboot", 0)


def helper(words, plan):
    result = unix(words[words.index("/result") + 1])
    if plan.get("broken"):
        return 1

    def write(text):
        with open(result, "w", encoding="ascii") as file:
            file.write(text + "\n")

    if "error" in plan:
        write("error %d" % plan["error"])
        return 1
    program = unix(words[words.index("--") + 1])
    announced = ""
    if "/drives" in words:
        with open(unix(words[words.index("/drives") + 1]),
                  encoding="utf-8", errors="surrogateescape") as file:
            announced = file.read()
    note(announced=announced, program_exists=os.path.isfile(program),
         drives=sorted(os.listdir(os.path.join(os.environ["WINEPREFIX"],
                                               "dosdevices"))))
    write("run 1")
    if plan.get("log"):
        print(plan["log"], file=sys.stderr, flush=True)
    time.sleep(plan.get("seconds", 0))
    if plan.get("closed"):
        return 0x3A
    code = plan.get("code", 0)
    write("exit %08X" % code)
    time.sleep(plan.get("lingers", 0))
    return code & 0xFF


def main():
    name, words, plan = os.path.basename(sys.argv[0]), sys.argv[1:], play()
    note(name=name, words=words, env=dict(os.environ), cwd=os.getcwd())
    if name == "wineserver":
        if words == ["-k0"]:
            return 0 if plan.get("running") else 1
        return 0
    if words == ["--version"]:
        print("wine-0.0-stand-in")
        return 0
    if words[0] == "wineboot":
        return wineboot(plan)
    if words[0] in ("regedit", "winecfg"):
        if words[0] == "regedit":
            with open(unix(words[-1]), encoding="utf-8") as file:
                note(registry=file.read())
        return 0
    return helper(words, plan)


sys.exit(main())
