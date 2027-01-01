# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""axp98-menu: look at the entries that axp98 has made, and change them."""

import argparse
import os
import shutil
import subprocess
import sys

from . import dialog, entry, names, programs, records
from .menu import ALPHA, TOOL
from .records import ASIDE, GONE, HIDDEN, SHOWN, SINGLE, TITLE

OK, FAILED, USAGE = 0, 1, 2
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(TOOL)))
LAUNCHERS = {
    "axp98": ("launcher/bin/axp98", "alpha/launcher/bin/axp98"),
    "pc98run": ("pc98run/bin/pc98run",)}
HELP = """commands:
  (none)           list all entries
  add FILE         put a program into the menu; also a disk image or folder
                   for PC-98, if this version of pc98run makes entries
  hide NAME        take an entry out of the menu; the program stays
  show NAME        put it back; "show all" for all of them
  rename NAME NEW  give it another name
  remove NAME      uninstall the program
  off | on | ask   make no entries | make them (the default) | ask before a
                   program without a setup gets one

NAME is the name in the menu or the ID in the list."""


class Refused(Exception):
    """The text says why nothing was done."""


def launcher(name):
    """The command that belongs to this axp98-menu."""
    places = [os.path.join(ROOT, place) for place in LAUNCHERS[name]]
    found = next(filter(records.runs, places), "") or shutil.which(name)
    if not found:
        raise Refused("%s is not installed." % name)
    return found


def path_of(record):
    """The launcher that a record names, or the one that is here."""
    path = record.get("launcher", "")
    return path if records.runs(path) else launcher(
        "axp98" if record["half"] == "alpha" else "pc98run")


def is_there(record):
    """Is the file of the program there? A title of pc98run has a private
    copy, and with several programs in a folder nobody has chosen yet."""
    if record["kind"] == TITLE or record.get("choices"):
        return True
    return os.path.isfile(record.get("path", ""))


def state(record, store):
    if record["want"] == GONE:
        return "removed"
    if record["want"] == ASIDE:
        return "put aside"
    if record["want"] == HIDDEN:
        return "hidden"
    if store.entry_text(record["id"]) is None:
        return "blocked by another file"
    if store.is_hidden(record):
        return "hidden"             # by hand, or in a menu editor
    return "in the menu" if is_there(record) else "file is missing"


def select(store, wanted):
    """The record that the user means."""
    found = [record for record in store.all() if record["id"] == wanted]
    if not found:
        found = [record for record in store.all()
                 if record["want"] != GONE and names.same(wanted) in (
                     names.same(store.shown_name(record)),
                     names.same(record.get("shown", "")),
                     names.same(record["name"]))]
        exact = [record for record in found
                 if names.same(store.shown_name(record)) == names.same(wanted)]
        found = exact if len(exact) == 1 else found
    if not found:
        raise Refused('There is no entry "%s". axp98-menu without a word '
                      "behind it lists all." % wanted)
    if len(found) > 1:
        raise Refused("This name fits more than once. Use the ID:\n" +
                      "\n".join("  %s  %s" % (
                          record["id"], store.shown_name(record))
                          for record in found))
    return found[0]


def show_list(store):
    rows = [(store.shown_name(record), state(record, store),
             record["id"]) for record in store.all()
            if record["want"] != GONE]
    if not rows:
        print("axp98 has no programs in the menu yet.")
    else:
        rows.sort(key=lambda row: names.same(row[0]))
        rows.insert(0, ("NAME", "STATE", "ID"))
        wide = [max(map(_width, column)) for column in zip(*rows)]
        for row in rows:
            print("  ".join(text + " " * (size - _width(text))
                            for text, size in zip(row, wide)).rstrip())
    error = os.path.join(store.folder, "last-error.txt")
    if os.path.isfile(error):
        print("Something went wrong with an entry the last time. The details "
              "are in\n%s" % error)
    if store.setting() != "on":
        print("New entries: %s (axp98-menu on: make them again)"
              % store.setting())
    return OK


def _width(text):
    """Japanese letters take two places in a terminal."""
    return sum(1 + (0x1100 <= ord(sign) < 0xFF61 or ord(sign) > 0x1F000)
               for sign in text)


def put(store, record):
    store.unhide(record)
    if not store.bring_back(record, record.get("launcher") or
                            path_of(record), record.get("tool") or TOOL):
        raise Refused("%s is there already and is not ours." %
                      store.entry_path(record["id"]))


def put_all(store, chosen):
    """One entry that cannot be made does not stop the others. Returns
    (how many are in the menu, what is wrong with the rest)."""
    done, wrong = 0, []
    for record in chosen:
        try:
            put(store, record)
            done += 1
        except entry.BadPath as error:
            wrong.append('"%s": the path %s cannot stand in a menu entry.' % (
                record["name"], error))
        except Refused as error:
            wrong.append('"%s": %s' % (record["name"], error))
    return done, wrong


# ---------------------------------------------------------------- commands

def add(store, files):
    paths = [os.path.abspath(path) for path in files]
    for path in paths:
        if not os.path.exists(path):
            raise Refused("%s was not found." % path)
    kind = programs.Program("") if os.path.isdir(paths[0]) else \
        programs.look(paths[0])
    if kind.kind == programs.PE and kind.machine != ALPHA:
        raise Refused("%s is a Windows program, but not for DEC Alpha."
                      % os.path.basename(paths[0]))
    if kind.kind == programs.NE:
        raise Refused("%s is a 16-bit Windows program. axp98 cannot start "
                      "it from here." % os.path.basename(paths[0]))
    if kind.kind == programs.PE:
        command = launcher("axp98")
    else:
        command = launcher("pc98run")
        if "--add" not in subprocess.run(
                [command, "--help"], stdout=subprocess.PIPE, text=True,
                errors="replace", check=False).stdout:
            raise Refused("This version of pc98run does not make entries in "
                          "the menu yet.")
    return subprocess.run([command, "--add", *paths], check=False).returncode


def hide(store, record):
    name = store.shown_name(record)
    with store.lock():
        store.take_out(record, HIDDEN)
    dialog.note('"%s" is no longer in the menu. To put it back: '
                "axp98-menu show %s" % (name, record["id"]))
    return OK


def show(store, wanted):
    if wanted == "all":
        chosen = [record for record in store.all() if is_there(record) and (
            record["want"] == HIDDEN or record["want"] == SHOWN and
            not store.is_in_menu(record))]
    else:
        chosen = [select(store, wanted)]
        if chosen[0]["want"] in (GONE, ASIDE) or not is_there(chosen[0]):
            raise Refused('"%s" is not installed now.' % chosen[0]["name"])
    with store.lock():
        done, wrong = put_all(store, chosen)
    if done or not wrong:
        print("%d %s in the menu again." % (
            done, "entry is" if done == 1 else "entries are"))
    if wrong:
        raise Refused("\n".join(wrong))
    return OK


def rename(store, wanted, new):
    record, name = select(store, wanted), names.clean(new)
    if not name:
        raise Refused("This name has no letters in it.")
    record.update(name=name, named_by="user", shown="")
    with store.lock():
        if record["want"] == SHOWN and store.entry_text(record["id"]):
            store.put(record, record["launcher"], record["tool"])
        else:
            store.name_it(record)
            store.save(record)
    print('The name is "%s" now.' % name)
    return OK


def remove(store, record):
    if record["kind"] == SINGLE:
        raise Refused('"%s" has no setup, so there is nothing to uninstall. '
                      "The file belongs to you: %s\nTo take it out of the "
                      "menu: axp98-menu hide %s" % (
                          store.shown_name(record), record.get("path", ""),
                          record["id"]))
    return subprocess.run([path_of(record), "--entry", record["id"],
                           "--uninstall"], check=False).returncode


def switch(store, value):
    store.choose(value)
    if value == "off":
        with store.lock():
            for record in store.all():
                if record["want"] == SHOWN and not record.get("foreign"):
                    record["off"] = True
                    store.take_out(record, ASIDE)
        print("axp98 makes no entries in the menu any more. Those that were "
              "there have been taken out. axp98-menu on brings them back.")
        return OK
    with store.lock():
        _, wrong = put_all(store, [
            record for record in store.all()
            if record.pop("off", False) and record["want"] == ASIDE and
            is_there(record)])
    print("Programs get an entry in the menu." if value == "on" else
          "axp98 asks before a program without a setup gets an entry.")
    if wrong:
        raise Refused("\n".join(wrong))
    return OK


def run(store, words):
    if not words:
        return show_list(store)
    word, rest = words[0], words[1:]
    count = {"add": None, "hide": 1, "show": 1, "rename": 2, "remove": 1,
             "off": 0, "on": 0, "ask": 0, "list": 0}
    if word not in count or (not rest if count[word] is None else
                             len(rest) != count[word]):
        print("axp98-menu: this is not a command. See axp98-menu --help",
              file=sys.stderr)
        return USAGE
    if word == "list":
        return show_list(store)
    if word == "add":
        return add(store, rest)
    if word == "show":
        return show(store, rest[0])
    if word == "rename":
        return rename(store, *rest)
    if word in ("hide", "remove"):
        return {"hide": hide, "remove": remove}[word](
            store, select(store, rest[0]))
    return switch(store, word)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="axp98-menu", usage="axp98-menu [COMMAND]", epilog=HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Shows and changes the entries of axp98 in the menu of "
        "your desktop. Entries of other programs are never touched.")
    parser.add_argument("words", nargs="*", help=argparse.SUPPRESS)
    words = parser.parse_args(argv).words
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            # A file name can hold bytes that are no text.
            stream.reconfigure(errors="backslashreplace")
    try:
        return run(records.Store(), words)
    except Refused as error:
        dialog.tell(str(error))
    except records.Later:
        dialog.tell("Another part of axp98 is writing. Try again.")
    except records.LaterFormat as error:
        dialog.tell("%s was made by a later version of axp98." % error)
    except entry.BadPath as error:
        dialog.tell("The path %s cannot stand in a menu entry." % error)
    except (records.NotHere, OSError) as error:
        dialog.tell(str(error))
    return FAILED
