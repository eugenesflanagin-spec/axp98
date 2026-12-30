#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Check docs/GUIDE.md, README.md and docs/axp98-Guide.pdf.

usage: [PRIVATE_WORDS="WORD,WORD"] python3 docs/check_guide.py [--pc98run PATH]

1. Every link inside the project leads somewhere, a chapter number in a link text is that of its target, and the
   list of contents matches the headings.
2. Every glossary word in bold is in the glossary, which is in alphabetical order and has no unused words.
3. Every command and option shown for pc98run is accepted by its --help, and every option of --help is in the
   guide. This runs `pc98run --help` and nothing else. It is left out while pc98run/bin/pc98run is not in the tree;
   --pc98run names a copy in another place.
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


# --------------------------------------------------------------- 3 pc98run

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


def commands(text):
    """Every pc98run command in the text, as a list of words."""
    lines = [line for block in FENCE.findall(text) for line in block.splitlines()[1:-1]]
    lines += re.findall(r"`([^`\n]+)`", FENCE.sub("", text))
    for line in lines:
        match = re.match(r"(?:\$ )?(?:python3 )?(?:pc98run/bin/)?pc98run (.+)$", line)
        if match:
            try:
                words = shlex.split(match.group(1))
            except ValueError:
                problem(GUIDE, "cannot read the command '%s'" % line)
                continue
            if words[0].startswith("-") or line.startswith(("$ ", "pc98run/bin/")):
                yield line, words


def check_pc98run(text, program):
    known, count = options_of(program), 0
    for line, words in commands(text):
        count += 1
        for position, word in enumerate(words):
            if not word.startswith("-"):
                continue
            name, equals, value = word.partition("=")
            if name not in known:
                problem(GUIDE, "pc98run has no option %s: %s" % (name, line))
            elif known[name]:
                value = value if equals else (words[position + 1:] or [""])[0]
                if not value or (known[name] is not True and value not in known[name]):
                    problem(GUIDE, "pc98run %s does not take '%s': %s" % (name, value, line))
    # Chapter 6 describes only pc98run, so every option there has to be one of its options, with its choices
    chapter = text[text.index("\n## 6. "):text.index("\n## 7. ")]
    shown = set(re.findall(r"(?<![\w-])--[a-z][\w-]*", chapter))
    for name in sorted(shown - set(known)):
        problem(GUIDE, "chapter 6 shows %s, which pc98run does not have" % name)
    for name in sorted(option for option in known if option.startswith("--") and option not in shown):
        problem(GUIDE, "chapter 6 does not explain the option %s of pc98run" % name)
    for name, choices in known.items():
        row = re.search(r"^\| `%s`.*$" % re.escape(name), chapter, re.MULTILINE)
        if isinstance(choices, list) and row:
            for choice in choices:
                if "`%s`" % choice not in row.group():
                    problem(GUIDE, "chapter 6 does not name the choice '%s' of %s" % (choice, name))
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
    check_contents(guide)
    print("glossary: %d words" % check_glossary(guide))
    if os.path.exists(program):
        print("pc98run: %d commands checked" % check_pc98run(guide, program))
    elif arguments:
        sys.exit("%s does not exist" % program)
    else:
        print("pc98run is not in the tree: its commands were not checked")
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
