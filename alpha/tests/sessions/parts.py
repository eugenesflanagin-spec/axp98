#!/usr/bin/env python3
"""parts.py BUILD_DIR: is every part of the desktop there, for Alpha programs and on the side of the PC?

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

An Alpha program needs two halves of each driver: a DLL for Alpha, which the engine runs, and a library for Linux, which
talks to the desktop. The script reads the finished files, not the settings of the build. Exit code 1 if a part is missing.
"""
import os
import re
import struct
import subprocess
import sys

ALPHA, I386, AMD64 = 0x184, 0x14c, 0x8664

# purpose, DLLs for programs, libraries for Linux, names that these libraries must use (linked or loaded by name)
PARTS = [
    ("window on Wayland", ["winewayland.drv"], ["winewayland.drv/winewayland.so"], ["libwayland-client", "libxkbcommon"]),
    ("window on X11", ["winex11.drv"], ["winex11.drv/winex11.so"], ["libX11", "libXext", "libXi", "libXrandr"]),
    ("fonts and drawing", ["gdi32.dll", "win32u.dll"], ["win32u/win32u.so"], ["libfreetype", "libfontconfig"]),
    ("OpenGL", ["opengl32.dll", "glu32.dll"], ["opengl32/opengl32.so", "win32u/win32u.so"], ["libEGL"]),
    ("Vulkan, for Direct3D", ["winevulkan.dll", "vulkan-1.dll"], ["winevulkan/winevulkan.so", "win32u/win32u.so"], ["libvulkan"]),
    ("DirectDraw, Direct3D", ["ddraw.dll", "d3drm.dll", "d3d9.dll", "wined3d.dll"], [], []),
    ("sound, PulseAudio or PipeWire", ["mmdevapi.dll", "winmm.dll", "dsound.dll"], ["winepulse.drv/winepulse.so"], ["libpulse"]),
    ("sound, ALSA", ["mmdevapi.dll", "winmm.dll"], ["winealsa.drv/winealsa.so"], ["libasound"]),
    ("printing", ["winspool.drv", "localspl.dll", "wineps.drv"],
     ["winspool.drv/winspool.so", "localspl/localspl.so", "wineps.drv/wineps.so"], ["libcups"]),
    ("game controllers", ["dinput.dll", "dinput8.dll", "xinput1_3.dll", "hid.dll"], ["winebus.sys/winebus.so"], ["libudev", "libSDL2"]),
]


def machine(path):
    """number of the processor that a Windows file is made for, None if it is not a complete Windows file"""
    with open(path, "rb") as f:
        head = f.read(4096)
    try:
        pe = struct.unpack_from("<I", head, 60)[0]
        number = struct.unpack_from("<H", head, pe + 4)[0]
    except struct.error:
        return None
    return number if head[:2] == b"MZ" and head[pe:pe + 4] == b"PE\0\0" else None


def uses(path):
    """libraries that a Linux library is linked with, and those that it loads by name; None if it is damaged"""
    linked = subprocess.run(["readelf", "-d", path], capture_output=True, text=True, check=False)
    if linked.returncode or "NEEDED" not in linked.stdout:
        return None
    with open(path, "rb") as f:
        names = re.findall(rb"lib[A-Za-z0-9_+.-]+\.so\.[0-9]+", f.read())
    return set(re.findall(r"NEEDED.*\[(.*)\]", linked.stdout)) | {n.decode() for n in names}


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    dlls = os.path.join(sys.argv[1], "dlls")
    bad = 0
    for purpose, guest, host, libs in PARTS:
        problems, found = [], set()
        for name in guest:
            folder = name[:-4] if name.endswith(".dll") else name
            for arch, number in (("alpha", ALPHA), ("i386", I386), ("x86_64", AMD64)):
                path = os.path.join(dlls, folder, arch + "-windows", name)
                if not os.path.exists(path):
                    problems.append("%s for %s is missing" % (name, arch))
                    continue
                is_for = machine(path)
                if is_for is None:
                    problems.append("%s is not a complete Windows file" % path)
                elif is_for != number:
                    problems.append("%s has machine 0x%x" % (path, is_for))
        for name in host:
            path = os.path.join(dlls, name)
            if not os.path.exists(path):
                problems.append("%s is missing" % name)
                continue
            names = uses(path)
            if names is None:
                problems.append("%s is not a complete Linux library" % path)
            else:
                found |= names
        for lib in libs:
            if not any(f.startswith(lib) for f in found):
                problems.append("%s is not used" % lib)
        print("%-4s %-30s Alpha: %s" % ("ok" if not problems else "FAIL", purpose, " ".join(guest)))
        print("%36sLinux: %s" % ("", " ".join(os.path.basename(h) for h in host) or "through OpenGL and Vulkan"))
        if libs:
            print("%36suses:  %s" % ("", " ".join(sorted(f for f in found if any(f.startswith(l) for l in libs)))))
        for text in problems:
            print("%36s%s" % ("", text))
        bad += bool(problems)
    print("%d of %d parts complete" % (len(PARTS) - bad, len(PARTS)))
    sys.exit(bad != 0)


if __name__ == "__main__":
    main()
