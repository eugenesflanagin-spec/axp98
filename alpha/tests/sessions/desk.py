#!/usr/bin/env python3
"""desk.py: looks at and operates the private test session from outside of Wine.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

It asks the desktop, not Wine, so its answers do not depend on the part that is tested.

  desk.py windows              list of the windows as JSON: title, class, frame and client area, who draws the frame
  desk.py wait TITLE SECONDS   wait for a window whose title contains the text (=TITLE: is the text); prints it as JSON
  desk.py gone TITLE SECONDS   wait until no such window is left
  desk.py shot FILE.png        picture of the whole screen
  desk.py click X Y [BUTTON]   mouse click at a place of the screen
  desk.py move X Y             pointer
  desk.py drag X1 Y1 X2 Y2     move with the left button held
  desk.py key NAME...          keys, for example Return, a, F2, alt+F4

X11 is asked with xprop and xdotool, Wayfire over its own socket, KWin on Wayland over its message bus. Pictures come from
ImageMagick on X11 and from grim on Wayfire. KWin gives none in the box, see session.sh.
"""
import json
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import time

KIND = os.environ.get("AXP98_SESSION", "")
WAYFIRE = KIND in ("wayland", "xwayland")
HERE = os.path.dirname(os.path.realpath(__file__))
DESK = None
INPUT_DIR = os.environ.get("AXP98_INPUT_DIR", "/work/run/tools")

# numbers of linux/input-event-codes.h
KEYS = {"Escape": 1, "Return": 28, "space": 57, "Tab": 15, "BackSpace": 14, "ctrl": 29, "shift": 42, "alt": 56,
        "Up": 103, "Down": 108, "Left": 105, "Right": 106, "Home": 102, "End": 107, "Delete": 111, "period": 52,
        "minus": 12, "equal": 13, "slash": 53, "comma": 51, "backslash": 43}
KEYS.update({"F%d" % n: 58 + n for n in range(1, 11)})
KEYS.update({"F11": 87, "F12": 88})
KEYS.update({c: 2 + n for n, c in enumerate("1234567890")})
KEYS.update({c: 16 + n for n, c in enumerate("qwertyuiop")})
KEYS.update({c: 30 + n for n, c in enumerate("asdfghjkl")})
KEYS.update({c: 44 + n for n, c in enumerate("zxcvbnm")})

# Wayfire wants the names of these numbers
EVDEV_NAMES = {"Escape": "KEY_ESC", "Return": "KEY_ENTER", "ctrl": "KEY_LEFTCTRL", "shift": "KEY_LEFTSHIFT",
               "alt": "KEY_LEFTALT", "period": "KEY_DOT"}

KWIN_SCRIPT = """
var list = [];
for (const w of workspace.windowList()) {
    if (w.desktopWindow || w.dock || w.specialWindow) continue;
    list.push({title: w.caption, "class": w.resourceClass, name: w.resourceName, pid: w.pid, active: w.active,
               minimized: w.minimized, icon: !!w.icon,
               desktop_frame: w.frameGeometry.height > w.clientGeometry.height,
               frame: [w.frameGeometry.x, w.frameGeometry.y, w.frameGeometry.width, w.frameGeometry.height],
               client: [w.clientGeometry.x, w.clientGeometry.y, w.clientGeometry.width, w.clientGeometry.height]});
}
callDBus("org.axp98.Desk", "/", "org.axp98.Desk", "Report", JSON.stringify(list));
"""


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, check=False).stdout


def kwin_windows():
    """KWin has no call that lists windows, but it runs small scripts; the script sends its answer to us."""
    import dbus
    import dbus.service
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib
    global DESK
    loop = GLib.MainLoop()
    if DESK is None:
        class Desk(dbus.service.Object):
            """the object that KWin's script calls"""
            @dbus.service.method("org.axp98.Desk", in_signature="s")
            def Report(self, text):
                self.answer = json.loads(str(text))
                self.loop.quit()

        DBusGMainLoop(set_as_default=True)
        DESK = Desk(dbus.service.BusName("org.axp98.Desk", dbus.SessionBus()), "/")
    DESK.answer, DESK.loop = None, loop
    bus = dbus.SessionBus()
    with tempfile.NamedTemporaryFile("w", suffix=".js") as script:
        script.write(KWIN_SCRIPT)
        script.flush()
        # loadScript exists with one and with two texts, so its description must not be asked for
        scripting = dbus.Interface(bus.get_object("org.kde.KWin", "/Scripting", introspect=False),
                                   "org.kde.kwin.Scripting")
        title = "axp98-%d-%d" % (os.getpid(), time.monotonic_ns())
        number = scripting.loadScript(script.name, title)
        dbus.Interface(bus.get_object("org.kde.KWin", "/Scripting/Script%d" % number, introspect=False),
                       "org.kde.kwin.Script").run()
        limit = GLib.timeout_add(5000, loop.quit)
        loop.run()
        if DESK.answer is not None:
            GLib.source_remove(limit)
        scripting.unloadScript(title)
    if DESK.answer is None:
        raise SystemExit("desk.py: KWin did not answer")
    return DESK.answer


def numbers(text):
    return [int(n) for n in re.findall(r"-?\d+", text)]


def x11_windows():
    ids = re.findall(r"0x[0-9a-f]+", run("xprop", "-root", "_NET_CLIENT_LIST"))
    active = re.findall(r"0x[0-9a-f]+", run("xprop", "-root", "_NET_ACTIVE_WINDOW"))
    result = []
    for wid in ids:
        info = run("xprop", "-id", wid, "_NET_WM_NAME", "WM_NAME", "WM_CLASS", "_NET_WM_PID", "_NET_FRAME_EXTENTS")
        prop = dict(re.findall(r"^(\w+)\([^)]*\) = (.*)$", info, re.M))
        geo = dict(re.findall(r"^(X|Y|WIDTH|HEIGHT)=(-?\d+)$", run("xdotool", "getwindowgeometry", "--shell", wid), re.M))
        if not geo:
            continue
        x, y, w, h = (int(geo[k]) for k in ("X", "Y", "WIDTH", "HEIGHT"))
        left, right, top, bottom = (numbers(prop.get("_NET_FRAME_EXTENTS", "")) + [0] * 4)[:4]
        names = re.findall(r'"([^"]*)"', prop.get("WM_CLASS", ""))
        icon = "_NET_WM_ICON" in run("xprop", "-id", wid, "-notype", "_NET_WM_ICON").split("=")[0].split(":")[0]
        icon = icon and "not found" not in run("xprop", "-id", wid, "_NET_WM_ICON")[:80]
        result.append({"id": wid, "title": prop.get("_NET_WM_NAME", prop.get("WM_NAME", "")).strip('"'),
                       "class": names[-1] if names else "", "name": names[0] if names else "",
                       "pid": (numbers(prop.get("_NET_WM_PID", "")) or [0])[0], "active": active == [wid],
                       "icon": icon, "desktop_frame": top > 0,
                       "frame": [x - left, y - top, w + left + right, h + top + bottom], "client": [x, y, w, h]})
    return result


def wayfire(method, **data):
    """one question to Wayfire: length and JSON text in both directions"""
    text = json.dumps({"method": method, "data": data}).encode()
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(10)
        conn.connect(os.environ["WAYFIRE_SOCKET"])
        conn.sendall(struct.pack("<I", len(text)) + text)
        size = struct.unpack("<I", conn.recv(4, socket.MSG_WAITALL))[0]
        answer = json.loads(conn.recv(size, socket.MSG_WAITALL))
    if isinstance(answer, dict) and "error" in answer:
        raise SystemExit("desk.py: %s: %s" % (method, answer["error"]))
    return answer


def wayfire_windows():
    result = []
    for view in wayfire("window-rules/list-views"):
        if not view["mapped"] or view["role"] == "desktop-environment":
            continue
        frame, client = ([int(view[k][n]) for n in ("x", "y", "width", "height")] for k in ("geometry", "base-geometry"))
        result.append({"id": view["id"], "title": view["title"], "class": view["app-id"], "name": view["app-id"],
                       "pid": view["pid"], "active": view["activated"], "minimized": view["minimized"],
                       "desktop_frame": frame[3] > client[3], "frame": frame, "client": client})
    return result


def windows():
    if WAYFIRE:
        return wayfire_windows()
    if KIND == "x11":
        return x11_windows()
    if KIND == "kwin":
        return kwin_windows()
    raise SystemExit("desk.py: no session")


def find(title):
    if title.startswith("="):
        return [w for w in windows() if title[1:] == w["title"]]
    return [w for w in windows() if title.lower() in w["title"].lower()]


def shot(path):
    if WAYFIRE:
        subprocess.run(["grim", path], check=True, env=dict(os.environ, WAYLAND_DISPLAY=os.environ["AXP98_WAYLAND"]))
    elif KIND == "x11":
        subprocess.run(["import", "-window", "root", path], check=True)
    else:
        raise SystemExit("desk.py: no pictures in this kind of session")


def input_tool():
    """builds deskinput once; KDE's description of the protocol is read from the system and not copied"""
    tool = os.path.join(INPUT_DIR, "deskinput")
    source = os.path.join(HERE, "deskinput.c")
    if os.path.exists(tool) and os.path.getmtime(tool) > os.path.getmtime(source):
        return tool
    xml = "/usr/share/plasma-wayland-protocols/fake-input.xml"
    os.makedirs(INPUT_DIR, exist_ok=True)
    head, code = os.path.join(INPUT_DIR, "fake-input-client.h"), os.path.join(INPUT_DIR, "fake-input.c")
    subprocess.run(["wayland-scanner", "client-header", xml, head], check=True)
    subprocess.run(["wayland-scanner", "private-code", xml, code], check=True)
    subprocess.run(["cc", "-O2", "-Wall", "-I" + INPUT_DIR, "-o", tool, source, code, "-lwayland-client", "-lm"], check=True)
    return tool


def kwin_input(*args):
    env = dict(os.environ, WAYLAND_DISPLAY=os.environ["AXP98_WAYLAND"])
    subprocess.run([input_tool(), *map(str, args)], check=True, env=env)


def move(x, y):
    if WAYFIRE:
        wayfire("stipc/move_cursor", x=float(x), y=float(y))
    elif KIND == "kwin":
        kwin_input("move", x, y)
    else:
        subprocess.run(["xdotool", "mousemove", str(x), str(y)], check=True)
    time.sleep(0.06)


def button(number, pressed):
    if WAYFIRE:
        name = {1: "BTN_LEFT", 2: "BTN_MIDDLE", 3: "BTN_RIGHT"}[int(number)]
        wayfire("stipc/feed_button", combo=name, mode="press" if pressed else "release")
    else:
        subprocess.run(["xdotool", "mousedown" if pressed else "mouseup", str(number)], check=True)
    time.sleep(0.05)


def click(x, y, number=1):
    if KIND == "kwin":
        kwin_input("move", x, y, "sleep", 60, "click", number)
        return
    move(x, y)
    button(number, True)
    button(number, False)


def drag(x1, y1, x2, y2):
    """press at the first place, go to the second in steps, release there"""
    x1, y1, x2, y2 = (float(v) for v in (x1, y1, x2, y2))
    if KIND == "kwin":
        steps = [("move", x1 + (x2 - x1) * n / 10, y1 + (y2 - y1) * n / 10) for n in range(1, 11)]
        kwin_input("move", x1, y1, "down", 1, *(a for step in steps for a in step), "up", 1)
        return
    move(x1, y1)
    button(1, True)
    for step in range(1, 11):
        move(x1 + (x2 - x1) * step / 10, y1 + (y2 - y1) * step / 10)
    button(1, False)


def key(*names):
    if KIND == "x11":
        subprocess.run(["xdotool", "key", "--delay", "60", *names], check=True)
        return
    for name in names:
        *held, last = name.split("+")
        steps = [(k, True) for k in held] + [(last, True), (last, False)] + [(k, False) for k in reversed(held)]
        if KIND == "kwin":
            # in one call: KWin releases all keys of an input device when it goes away
            kwin_input(*(a for part, pressed in steps for a in ("keydown" if pressed else "keyup", KEYS[part])))
            continue
        for part, pressed in steps:
            wayfire("stipc/feed_key", key=EVDEV_NAMES.get(part, "KEY_" + part.upper()), state=pressed)
            time.sleep(0.03)


def wait(title, seconds, want=True):
    end = time.time() + float(seconds)
    while True:
        found = find(title)
        if bool(found) == want:
            return found
        if time.time() > end:
            raise SystemExit("desk.py: %s window '%s' after %s s; windows: %s" % (
                "no" if want else "still a", title, seconds, [w["title"] for w in windows()]))
        time.sleep(0.2)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "windows":
        print(json.dumps(windows(), indent=1))
    elif cmd == "wait":
        print(json.dumps(wait(args[0], args[1])[0]))
    elif cmd == "gone":
        wait(args[0], args[1], False)
    elif cmd == "shot":
        shot(args[0])
    elif cmd == "click":
        click(*args)
    elif cmd == "move":
        move(*args)
    elif cmd == "drag":
        drag(*args)
    elif cmd == "key":
        key(*args)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
