#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Check docs/GUIDE.md, README.md and docs/axp98-Guide.pdf.

usage: [PRIVATE_WORDS="WORD,WORD"] python3 docs/check_guide.py [--pc98run PATH]

1. Every link inside the project leads somewhere, a chapter number in a link text is that of its target, and the
   list of contents matches the headings. Every row of a table has as many cells as its first row.
2. Every glossary word in bold is in the glossary, which is in alphabetical order and has no unused words.
3. Every command and option shown for pc98run and axp98 is accepted by its --help, and every option of --help is in
   the chapter about this command. This runs `pc98run --help` and `axp98 --help` and nothing else. --pc98run names a
   copy of pc98run in another place.
4. No private details: home folders, network addresses, serial numbers, other people's e-mail, and the names of this
   PC and its user. This also looks at CHANGELOG.md, CREDITS.md, the scripts, the drawings and the properties of the
   PDF (needs pdfinfo). A name that is an everyday word or shorter than 3 letters cannot be looked for, and the
   script says so. PRIVATE_WORDS names more words that must not appear, in any mix of capital and small letters.
   Commit messages are not checked.
5. Every heading is in the PDF, so the PDF is not an old one. Needs pdftotext.

The exit code is 0 when nothing was found.
"""
import getpass
import os
import re
import shlex
import socket
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import build_guide as build  # noqa: E402

GUIDE = os.path.join(HERE, "GUIDE.md")
README = os.path.join(ROOT, "README.md")
CREDITS = os.path.join(ROOT, "CREDITS.md")
CHANGELOG = os.path.join(ROOT, "CHANGELOG.md")
MAIL = "eflanagin@pm.me"
FENCE = re.compile(r"^```.*?^```\n", re.MULTILINE | re.DOTALL)
OTHER_TOOLS = re.compile(r"^.*\b(?:axpdlls|desktop-run\.sh|install\.py)\b.*$", re.MULTILINE)  # not options of pc98run or axp98
LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")
problems = []


def problem(path, text):
    problems.append("%s: %s" % (os.path.relpath(path, ROOT), text))


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def without_code(text):
    return re.sub(r"`[^`\n]*`", "", FENCE.sub("", text))


def anchor(heading):
    """The anchor that GitHub and pandoc make from a heading."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


def headings(text):
    return [match.group(2).strip() for match in re.finditer(r"^(#+) (.+)$", FENCE.sub("", text), re.MULTILINE)]


# ----------------------------------------------------------------- 1 links

def check_links(path):
    text = read(path)
    names = {anchor(title): title for title in headings(text)}
    if len(names) != len(headings(text)):
        problem(path, "two headings have the same text")
    for label, target in LINK.findall(without_code(text).replace("![", "[")):
        if re.match(r"[a-z]+:", target):
            continue
        name, _, place = target.partition("#")
        if name and not os.path.exists(os.path.join(os.path.dirname(path), name)):
            problem(path, "the link to %s leads nowhere" % target)
        if name or not place:
            continue
        if place not in names:
            problem(path, "the link [%s](%s) leads nowhere" % (label, target))
            continue
        said = re.search(r"\b\d+(?:\.\d+)?$", label)
        if said and not re.match(re.escape(said.group()) + r"\.? ", names[place]):
            problem(path, "the link says %s but leads to '%s'" % (said.group(), names[place]))


def check_contents(text):
    block = build.CONTENTS.search(text)
    listed = [target for _, target in LINK.findall(block.group())] if block else []
    rest = build.CONTENTS.sub("", text)
    chapters = ["#" + anchor(title) for title in re.findall(r"^## (.+)$", FENCE.sub("", rest), re.MULTILINE)]
    if listed != chapters:
        problem(GUIDE, "the list of contents does not match the chapters: %s"
                % (sorted(set(listed) ^ set(chapters)) or "another order"))


def check_tables(path):
    """A row with another number of cells than the head of its table shifts or loses text."""
    wanted = 0
    for line in FENCE.sub("", read(path)).splitlines():
        row = re.fullmatch(r"\|(.*?)(?:(?<!\\)\|)?\s*", line)      # the last | may be missing
        cells = len(re.findall(r"(?<!\\)\|", row.group(1))) + 1 if row else 0
        if cells and wanted and cells != wanted:
            problem(path, "a row with %d cells in a table with %d: %s" % (cells, wanted, line[:60]))
        wanted = wanted or cells if cells else 0


# -------------------------------------------------------------- 2 glossary

def check_glossary(text):
    start = text.index("\n## 13. Glossary")
    end = text.index("\n## ", start + 1)
    rows = re.findall(r"^\| \*\*(.+?)\*\* \|", text[start:end], re.MULTILINE)
    if rows != sorted(rows, key=str.lower):
        problem(GUIDE, "the glossary is not in alphabetical order")
    words, used = build.glossary(rows), set()
    for bold in re.findall(r"\*\*(.+?)\*\*", without_code(text[:start] + text[end:])):
        if build.is_term(bold):
            found = build.find_term(bold, words)
            used.add(found)
            if not found:
                problem(GUIDE, "'%s' is in bold but not in the glossary" % bold)
    for word, place in words.items():
        if place not in used and not any(place == words[other] for other in words if words[other] in used):
            problem(GUIDE, "'%s' is in the glossary but never in bold in the text" % word)
    return len(words)


# ------------------------------------------------------ 3 pc98run and axp98

def options_of(program):
    """Read --help: every option, with its fixed choices, or True when it takes any value, or False when none."""
    text = subprocess.run([sys.executable, program, "--help"], capture_output=True, text=True, check=True,
                          timeout=30, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", COLUMNS="200")).stdout
    found = {}
    for line in text.splitlines():
        match = re.match(r"\s+(-\w, )?(--[\w-]+)(?: (\{[^}]*\}|[A-Z][^\s]*))?(?:\s|$)", line)
        if match:
            value = match.group(3)
            choices = value[1:-1].split(",") if value and value[0] == "{" else bool(value)
            found[match.group(2)] = choices
            if match.group(1):
                found[match.group(1)[:2]] = choices
    return found


def commands(text, tool, folder):
    """Every command with this tool in the text, as a list of words."""
    lines = [line for block in FENCE.findall(text) for line in block.splitlines()[1:-1]]
    lines += re.findall(r"`([^`\n]+)`", FENCE.sub("", text))
    for line in lines:
        match = re.match(r"(?:\$ )?(?:python3 )?(?:%s/)?%s (.+)$" % (re.escape(folder), tool), line)
        if match:
            try:
                words = shlex.split(match.group(1))
            except ValueError:
                problem(GUIDE, "cannot read the command '%s'" % line)
                continue
            if words[0].startswith("-") or line.startswith(("$ ", folder + "/")):
                yield line, words


def check_command(text, program, tool, folder, number):
    """The commands of one tool, and its options in the one chapter that describes only this tool."""
    known, count = options_of(program), 0
    for line, words in commands(text, tool, folder):
        count += 1
        for position, word in enumerate(words):
            if word == "--" or not word.startswith("-"):
                continue
            name, equals, value = word.partition("=")
            if name not in known:
                problem(GUIDE, "%s has no option %s: %s" % (tool, name, line))
            elif known[name]:
                value = value if equals else (words[position + 1:] or [""])[0]
                if not value or (known[name] is not True and value not in known[name]):
                    problem(GUIDE, "%s %s does not take '%s': %s" % (tool, name, value, line))
    chapter = text[text.index("\n## %d. " % number):text.index("\n## %d. " % (number + 1))]
    shown = set(re.findall(r"(?<![\w-])--[a-z][\w-]*", OTHER_TOOLS.sub("", chapter)))
    for name in sorted(shown - set(known)):
        problem(GUIDE, "chapter %d shows %s, which %s does not have" % (number, name, tool))
    for name in sorted(option for option in known if option.startswith("--") and option not in shown):
        problem(GUIDE, "chapter %d does not explain the option %s of %s" % (number, name, tool))
    for name, choices in known.items():
        row = re.search(r"^\| `%s[` ].*$" % re.escape(name), chapter, re.MULTILINE)
        if isinstance(choices, list) and row:
            for choice in choices:
                if "`%s`" % choice not in row.group():
                    problem(GUIDE, "chapter %d does not name the choice '%s' of %s" % (number, choice, name))
    return count


# --------------------------------------------------------------- 4 privacy

PRIVATE = (
    (r"/home/(?!you\b|yourname\b)[\w.-]+", "a home folder"),
    (r"/(?:run/media|media|mnt|Users)/\w+", "a folder of one person's PC"),
    (r"\b(?:10|127)\.\d{1,3}\.\d{1,3}\.\d{1,3}\b|\b192\.168\.\d{1,3}\.\d{1,3}\b"
     r"|\b172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}\b", "a private network address"),
    (r"\b(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b", "a network card address"),
    (r"(?i)\bserial(?: number| no\.?)?\s*[:=]\s*\w+", "a serial number"),
)


EVERYDAY = ("user", "root", "admin", "guest", "linux", "localhost", "home", "test")


def private_names():
    """Patterns for the names that must not be in the text. Tells about each name that cannot be looked for."""
    found = [(r"(?i)(?<!\w)%s(?!\w)" % re.escape(word.strip()), "a word from PRIVATE_WORDS")
             for word in os.environ.get("PRIVATE_WORDS", "").split(",") if word.strip()]
    for name, what in ((socket.gethostname().split(".")[0], "the name of this PC"),
                       (getpass.getuser(), "the name of the user of this PC")):
        if name.lower() in EVERYDAY:
            print("%s was not looked for: it is an everyday word" % what)
        elif len(name) < 3:
            print("%s was not looked for: it is too short" % what)
        else:
            # A short name is easily part of ordinary text, so its capital letters have to match
            found.append((r"%s\b%s\b" % ("" if len(name) == 3 else "(?i)", re.escape(name)), what))
    return found


def check_private(path, text, names):
    for pattern, what in PRIVATE:
        for match in re.finditer(pattern, text):
            problem(path, "%s: %s" % (what, match.group()))
    for address in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]*\w", text):
        if address != MAIL:
            problem(path, "an e-mail address other than the author's: %s" % address)
    for pattern, what in names:
        if re.search(pattern, text):
            problem(path, what)


# ------------------------------------------------------------------- 5 PDF

def pdf_text(tool):
    """What pdftotext or pdfinfo says about the PDF."""
    if not os.path.exists(build.PDF):
        problem(build.PDF, "does not exist; run build_guide.py")
        return ""
    try:
        return subprocess.run([tool, build.PDF] + ["-"] * (tool == "pdftotext"), capture_output=True, text=True,
                              check=True, timeout=60).stdout
    except FileNotFoundError:
        print("%s is not installed: that part of the PDF was not checked" % tool)
        return ""


def check_pdf(text, guide):
    squeezed = re.sub(r"\s+", "", text)
    for title in headings(build.CONTENTS.sub("", guide)):
        if re.sub(r"[\s`*]+", "", title) not in squeezed:
            problem(build.PDF, "the heading '%s' is missing; run build_guide.py" % title)


def main():
    arguments = sys.argv[1:]
    program = os.path.join(ROOT, "pc98run", "bin", "pc98run")
    if len(arguments) == 2 and arguments[0] == "--pc98run":
        program = os.path.abspath(arguments[1])
    elif arguments:
        sys.exit(__doc__.strip())
    guide = read(GUIDE)
    for path in (GUIDE, README):
        check_links(path)
        check_tables(path)
    check_contents(guide)
    print("glossary: %d words" % check_glossary(guide))
    if not os.path.exists(program):
        sys.exit("%s does not exist" % program)
    print("pc98run: %d commands checked" % check_command(guide, program, "pc98run", "pc98run/bin", 6))
    launcher = os.path.join(ROOT, "alpha", "launcher", "bin", "axp98")
    print("axp98: %d commands checked" % check_command(guide, launcher, "axp98", "$FOLDER/launcher/bin", 7))
    names, images = private_names(), os.path.join(HERE, "images")
    paths = [GUIDE, README, CREDITS, CHANGELOG] + [
        os.path.join(folder, name) for folder in (HERE, images) for name in sorted(os.listdir(folder))
        if name.endswith((".svg", ".py"))]
    for path in paths:
        check_private(path, read(path), names)
    pdf = pdf_text("pdftotext")
    if pdf:
        check_private(build.PDF, pdf + pdf_text("pdfinfo"), names)
        check_pdf(pdf, guide)
    for text in problems:
        print(text)
    print("%d problems" % len(problems) if problems else "no problems")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
