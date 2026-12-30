#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Run one program on a private virtual screen, send keys, take pictures.

    headless.py --base DIR --out PREFIX EVENT ... -- COMMAND ...

An EVENT is SECONDS:KIND[:VALUE]. Kinds: shot, key (Return, ctrl+F1), type
(text), click (x,y). The program gets a home folder and settings folders below
DIR, no sound device and no graphics card. Only the program that was started
here is stopped at the end.

Needs Xvfb, xdotool and the ImageMagick command "import". The option --wm names
a window manager, which some programs need to get the keyboard.
"""

import argparse
import math
import os
import signal
import subprocess
import sys
import time

KINDS = {"shot": False, "key": True, "type": True, "click": True}
SILENT = "pcm.!default { type null }\nctl.!default { type null }\n"


def parse_event(text):
    when, _, rest = text.partition(":")
    kind, _, value = rest.partition(":")
    try:
        seconds = float(when)
    except ValueError:
        raise ValueError("no time in the event %r" % text) from None
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("wrong time in the event %r" % text)
    if kind not in KINDS:
        raise ValueError("unknown kind in the event %r" % text)
    if KINDS[kind] and not value:
        raise ValueError("the event %r needs a value" % text)
    return seconds, kind, value


def parse_events(texts):
    return sorted((parse_event(text) for text in texts), key=lambda e: e[0])


def private_environment(base, display, _user=None):
    """A complete environment. Nothing is taken over from the caller's."""
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "DISPLAY": display,
           "XAUTHORITY": "/dev/null", "SDL_AUDIODRIVER": "dummy",
           "SDL_VIDEODRIVER": "x11", "GDK_BACKEND": "x11",
           "QT_QPA_PLATFORM": "xcb", "LIBGL_ALWAYS_SOFTWARE": "1",
           "NO_AT_BRIDGE": "1", "GTK_USE_PORTAL": "0",
           "PULSE_SERVER": "unix:/nonexistent",
           "PIPEWIRE_REMOTE": "nonexistent",
           "DBUS_SESSION_BUS_ADDRESS": "disabled:"}
    folders = {"HOME": "home", "XDG_CONFIG_HOME": "config",
               "XDG_DATA_HOME": "data", "XDG_CACHE_HOME": "cache",
               "XDG_STATE_HOME": "state", "XDG_RUNTIME_DIR": "run"}
    for name, folder in folders.items():
        env[name] = os.path.join(base, folder)
        os.makedirs(env[name], mode=0o700, exist_ok=True)
    os.chmod(env["XDG_RUNTIME_DIR"], 0o700)
    env["ALSA_CONFIG_PATH"] = os.path.join(base, "silent.conf")
    with open(env["ALSA_CONFIG_PATH"], "w", encoding="ascii") as out:
        out.write(SILENT)
    return env


def start_screen(size):
    reader, writer = os.pipe()
    server = subprocess.Popen(
        ["Xvfb", "-displayfd", str(writer), "-screen", "0", size + "x24",
         "-nolisten", "tcp"], pass_fds=[writer], stderr=subprocess.DEVNULL)
    os.close(writer)
    with os.fdopen(reader) as pipe:
        number = pipe.readline().strip()
    if not number:
        server.wait()
        raise RuntimeError("Xvfb did not start")
    return server, ":" + number


def stop(process):
    """End one process group that was started here."""
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def do_event(kind, value, picture, env):
    def tool(*command):
        subprocess.run(command, env=env, stderr=subprocess.DEVNULL,
                       check=False)
    if kind == "shot":
        tool("import", "-window", "root", picture)
    elif kind == "click":
        tool("xdotool", "mousemove", *value.split(","), "click", "1")
    elif kind == "type":
        tool("xdotool", "type", "--delay", "120", value)
    else:
        keys = value.split("+")
        for key in keys:
            tool("xdotool", "keydown", key)
            time.sleep(0.15)
        for key in reversed(keys):
            tool("xdotool", "keyup", key)
            time.sleep(0.05)


def run(command, events, base, out, wm="", size="1024x768"):
    """Returns (pictures, exit code or None when it was stopped here)."""
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    server, display = start_screen(size)
    manager = program = None
    pictures = []
    try:
        env = private_environment(base, display)
        if wm:
            manager = subprocess.Popen(
                [wm], env=env, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=True)
            time.sleep(1)
        with open(out + ".log", "wb") as log:
            program = subprocess.Popen(
                command, env=env, stdout=log, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, start_new_session=True)
        begin = time.monotonic()
        for when, kind, value in events:
            while time.monotonic() - begin < when and program.poll() is None:
                time.sleep(0.05)
            if program.poll() is not None:
                break
            picture = "%s-%05.1f.png" % (out, when)
            do_event(kind, value, picture, env)
            if kind == "shot" and os.path.isfile(picture):
                pictures.append(picture)
        return pictures, program.poll()
    finally:
        for process in (program, manager):
            if process:
                stop(process)
        server.terminate()
        server.wait()


def main():
    if "--" not in sys.argv:
        sys.exit("usage: headless.py [options] EVENT ... -- COMMAND ...")
    cut = sys.argv.index("--")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--wm", default="")
    parser.add_argument("--size", default="1024x768")
    parser.add_argument("events", nargs="+")
    args = parser.parse_args(sys.argv[1:cut])
    pictures, code = run(sys.argv[cut + 1:], parse_events(args.events),
                         args.base, args.out, args.wm, args.size)
    for picture in pictures:
        print(picture)
    if code is not None:
        print("the program ended by itself, exit code", code)


if __name__ == "__main__":
    main()
