# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""What the user's session offers: Wayland, X11 and an OpenGL driver.

Nothing here assumes a desktop, a graphics card maker or a distribution. The
OpenGL driver is asked in a separate short process, so that a broken driver
cannot take pc98run down with it.
"""

import ctypes
import ctypes.util
import os
import subprocess
import sys
from dataclasses import dataclass

WAYLAND, X11 = "wayland", "x11"
NO_X11 = "the X11 display cannot be opened"
# Names that Mesa and others give to drawing done by the processor.
SOFTWARE = ("llvmpipe", "softpipe", "swrast", "software rasterizer",
            "swiftshader", "gdi generic")


@dataclass
class Driver:
    renderer: str = ""
    version: str = ""
    error: str = ""

    @property
    def software(self):
        return any(name in self.renderer.lower() for name in SOFTWARE)

    @property
    def usable(self):
        """A graphics driver that is worth using."""
        return bool(self.renderer) and not self.software

    def __str__(self):
        if not self.renderer:
            return "none (%s)" % (self.error or "no answer")
        return "%s, OpenGL %s%s" % (
            self.renderer, self.version,
            " (software: the processor draws)" if self.software else "")


def session():
    """The display systems a program can reach now, the native one first."""
    found = []
    if os.environ.get("WAYLAND_DISPLAY"):
        found.append(WAYLAND)
    if os.environ.get("DISPLAY"):
        found.append(X11)
    return found


def driver():
    """The OpenGL driver that X11 programs get on this display."""
    if not os.environ.get("DISPLAY"):
        return Driver(error="there is no X11 or Xwayland display")
    try:
        result = subprocess.run(
            [sys.executable, "-I", os.path.abspath(__file__)], timeout=10,
            capture_output=True, text=True, errors="replace", check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return Driver(error=str(error).splitlines()[0])
    lines = result.stdout.splitlines()
    if result.returncode or len(lines) < 2:
        return Driver(error=(result.stderr.strip().splitlines() or
                             ["the driver test stopped"])[-1])
    return Driver(lines[0], lines[1])


def _probe():
    """Make a tiny off-screen GLX context and print what drives it."""
    x11 = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
    gl = ctypes.CDLL(ctypes.util.find_library("GL") or "libGL.so.1")
    pointer, number = ctypes.c_void_p, ctypes.c_int
    x11.XOpenDisplay.restype = pointer
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XDefaultScreen.argtypes = [pointer]
    gl.glXChooseFBConfig.restype = ctypes.POINTER(pointer)
    gl.glXChooseFBConfig.argtypes = [pointer, number, ctypes.POINTER(number),
                                     ctypes.POINTER(number)]
    gl.glXCreatePbuffer.restype = ctypes.c_ulong
    gl.glXCreatePbuffer.argtypes = [pointer, pointer, ctypes.POINTER(number)]
    gl.glXCreateNewContext.restype = pointer
    gl.glXCreateNewContext.argtypes = [pointer, pointer, number, pointer,
                                       number]
    gl.glXMakeContextCurrent.argtypes = [pointer, ctypes.c_ulong,
                                         ctypes.c_ulong, pointer]
    gl.glGetString.restype = ctypes.c_char_p
    gl.glGetString.argtypes = [ctypes.c_uint]

    display = x11.XOpenDisplay(None)
    if not display:
        sys.exit(NO_X11)
    count = number()
    # GLX_DRAWABLE_TYPE = GLX_PBUFFER_BIT, GLX_RENDER_TYPE = GLX_RGBA_BIT
    wanted = (number * 5)(0x8010, 4, 0x8011, 1, 0)
    configs = gl.glXChooseFBConfig(display, x11.XDefaultScreen(display),
                                   wanted, ctypes.byref(count))
    if not configs or not count.value:
        sys.exit("the display offers no OpenGL")
    size = (number * 5)(0x8041, 16, 0x8040, 16, 0)      # width, height
    surface = gl.glXCreatePbuffer(display, configs[0], size)
    context = gl.glXCreateNewContext(display, configs[0], 0x8014, None, 1)
    if not context or not gl.glXMakeContextCurrent(display, surface, surface,
                                                   context):
        sys.exit("no OpenGL context could be made")
    for name in (0x1F01, 0x1F02):                       # renderer, version
        print((gl.glGetString(name) or b"").decode("utf-8", "replace"))


if __name__ == "__main__":
    _probe()
