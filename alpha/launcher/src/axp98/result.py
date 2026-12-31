# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""How did the program end? Exit codes, their meaning, and the report.

The numbers are explained in alpha/docs/settings.md.
"""

import os
import platform
import re
import time
from dataclasses import dataclass

from . import __version__
from .libs import disc_command
from .ui import Stop, offer, tell

# Exit codes of axp98 itself. A program can use them too.
REFUSED = 120               # a message was shown and nothing was started
NOT_READY = 121             # axp98 is not installed or prepared completely
STOPPED = 122               # the program stopped with an error
ENGINE = 123                # axp98 made an error

ENGINE_DEFECT = 0xE0A80001  # what wow64axp.dll ends the process with
ENGINE_DEFECT_OLD = 0xC00000E5      # STATUS_INTERNAL_ERROR, used until then
NO_LIBRARY = 0xC0000135
BAD_LIBRARY = (0xC000007B, 0xC0000138, 0xC0000139, 0xC0000142)
CLOSED = (0xC000013A,)      # Ctrl+C, or the console window was closed
NO_FUNCTION = 0x80000100    # Wine: the function is only a name
OTHER_ERRORS = (0x80000002, 0x80000003, 0x80000101, 0xE06D7363)


RUNNING = "running"


@dataclass
class End:
    code: int = 0           # all 32 bits
    error: int = 0          # Windows error: the program was not started
    known: bool = True      # False: the user closed it, or it was ended
    address: str = ""
    function: str = ""
    libraries: str = ""

    @property
    def stopped(self):
        """Did an error end the program, and not the program itself?"""
        return self.known and self.code not in CLOSED and (
            0xC0000000 <= self.code <= 0xC000FFFF or
            self.code in OTHER_ERRORS or self.engine or
            self.code == NO_FUNCTION)

    @property
    def engine(self):
        return self.code in (ENGINE_DEFECT, ENGINE_DEFECT_OLD)

    def exit_code(self):
        if self.error:
            return REFUSED
        if self.engine:
            return ENGINE
        if self.stopped:
            return STOPPED
        low = self.code & 0xFF
        return low if low or not self.code else 1


def read(path):
    """What the helper wrote: None (nothing yet), RUNNING or an End."""
    try:
        with open(path, encoding="ascii", errors="replace") as handle:
            line = handle.read()
    except OSError:
        return None
    word, _, value = line.strip().partition(" ")
    if not line.endswith("\n") or not value:
        return None
    try:
        if word == "exit":
            return End(int(value, 16))
        if word == "error":
            return End(error=int(value) or 1)
    except ValueError:
        return None
    return RUNNING


def add_log(end, path):
    """Find the place of an error in what Wine wrote."""
    try:
        with open(path, "rb") as handle:
            handle.seek(max(0, os.path.getsize(path) - (1 << 18)))
            log = handle.read().decode("utf-8", "replace")
    except (OSError, TypeError):
        return end
    if end.engine:
        found = re.findall(r"defect in the CPU engine.* at pc ([0-9a-fA-F]+)",
                           log)
    else:
        found = re.findall(r"^wine: .* at address (?:0x)?([0-9a-fA-F]+)", log,
                           re.M)
    if found:
        end.address = "%08X" % (int(found[-1], 16) & 0xFFFFFFFF)
    found = re.findall(r"^wine: Unimplemented function (\S+) called", log,
                       re.M)
    if found and end.code == NO_FUNCTION:
        end.function = found[-1]
    if end.code == NO_LIBRARY:
        # One name on each line: "    mfc42.dll (needed by program.exe)". Some
        # versions of our Wine write it as one line with \\n in it.
        found = re.search(r"^wine: [^\n]*libraries that are missing"
                          r"(.*?)They are not part", log, re.M | re.S)
        if found:
            names = re.findall(r"^\s*(\S[^\n(]*?)\s*(?:\(|$)",
                               found[1].lstrip(":").replace("\\n", "\n"),
                               re.M)
            end.libraries = ", ".join(dict.fromkeys(names))
    return end


def report_text(info, digest, end, chosen, wine_version):
    """No name, no path, no computer: only what is needed to find the error."""
    lines = [
        "axp98 error report, " + time.strftime("%Y-%m-%d"),
        "axp98:      " + __version__,
        "Wine:       " + wine_version,
        "Linux:      " + platform.release().split("-")[0],
        "processors: %d" % (os.cpu_count() or 0),
        "",
        "program:    SHA-256 " + digest,
        "size:       %d bytes" % info.size,
        "kind:       " + info.what,
        "linker:     " + info.linker,
        "libraries:  " + ", ".join(info.imports),
        "",
        "exit code:  %08X" % end.code,
        "address:    " + (end.address or "not known"),
        "whose:      " + ("axp98 (engine)" if end.engine else
                          "program or Windows library"),
    ]
    if end.function:
        lines.append("function:   " + end.function)
    lines += ["", "cores:      %s" % (chosen.cores or "all"),
              "jit:        " + (chosen.jit or "default"),
              "windows:    " + chosen.windows,
              "own files:  " + (", ".join(chosen.libraries) or "none")]
    return "\n".join(lines) + "\n"


class Reports:
    def __init__(self, data):
        self.last = os.path.join(data, "last-error.txt")
        self.folder = os.path.join(data, "reports")

    def keep(self, text):
        with open(self.last, "w", encoding="utf-8") as handle:
            handle.write(text)

    def save(self, target=""):
        """Copy the last report to a place where the user can find it."""
        try:
            with open(self.last, encoding="utf-8") as handle:
                text = handle.read()
        except OSError:
            raise Stop("report-none") from None
        # Never write over a file: the name can be a slip, for example the
        # program itself.
        if os.path.lexists(target):
            raise Stop("report-exists", file=target)
        try:
            if not target:
                os.makedirs(self.folder, exist_ok=True)
                target = self.free_name()
            with open(target, "x", encoding="utf-8") as handle:
                handle.write(text)
        except OSError as error:
            raise Stop("report-failed", file=target or self.folder,
                       reason=error.strerror) from None
        tell("report-saved", error=False, file=target)

    def free_name(self):
        base = os.path.join(self.folder,
                            time.strftime("axp98-report-%Y%m%d-%H%M%S"))
        target, number = base + ".txt", 1
        while os.path.lexists(target):
            number += 1
            target = "%s-%d.txt" % (base, number)
        return target


def explain(info, end, reports, guest_told):
    """Tell the user why the program ended, if that needs words."""
    if end.error:
        if end.error == 193:            # not a valid program
            tell("damaged", name=info.name)
        else:
            tell("start-failed", name=info.name, code=end.error)
        return
    if not end.stopped:
        return
    values = {"name": info.name, "code": "%08X" % end.code}
    if end.engine:
        message = "engine"
    elif end.code == NO_LIBRARY:
        if guest_told:                  # Wine showed a window of its own
            return
        if end.libraries:
            tell("missing-libraries", name=info.name, libraries=end.libraries,
                 command=disc_command(info))
        else:
            tell("library-start", **values)
        return
    elif end.code in BAD_LIBRARY:
        message = "library-start"
    elif end.function:
        message, values["function"] = "missing-function", end.function
    elif end.address:
        message, values["address"] = "stopped-at", end.address
    else:
        message = "stopped"
    if offer("button-report", message, **values):
        try:
            reports.save()
        except Stop as stop:            # the exit code stays that of the crash
            tell(stop.message, **stop.values)
