#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Build docs/axp98-Guide.pdf from docs/GUIDE.md.

usage: python3 docs/build_guide.py [--html FILE]

Needs pandoc (Markdown to HTML) and WeasyPrint (HTML to PDF). The PDF gets a cover, a clickable list of contents
with page numbers, bookmarks for every heading, and links from the words in bold to the glossary.
--html also keeps the page that WeasyPrint turns into the PDF.
"""
import html
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "GUIDE.md")
PDF = os.path.join(HERE, "axp98-Guide.pdf")
CONTENTS = re.compile(r"<!-- contents: start.*?<!-- contents: end -->\n", re.DOTALL)
SHORT_TABLE = 11                                 # a table with so few lines is not divided between two pages
SHORT_TEXT = 1000                                # unless it has more letters than this
LONG_WORD = 36                                   # a longer file name or option may be divided at the end of a line
LABEL = "not available yet"                      # bold, but a label and not a glossary term

CSS = """
@page { size: A4; margin: 17mm 17mm 16mm 17mm; font-family: "DejaVu Sans", sans-serif;
  @top-right { content: string(chapter, start); font-size: 8pt; color: #666; }
  @bottom-center { content: "axp98 guide  \\00b7  page " counter(page) " of " counter(pages); font-size: 8pt;
                   color: #555; } }
@page :first { @top-right { content: none; } }
body { margin: 0; font-family: "DejaVu Sans", "Noto Sans", sans-serif; font-size: 10pt; line-height: 1.38;
       color: #1a1a1a; }
.cover { padding-top: 45mm; break-after: page; }
.cover h1 { font-size: 34pt; color: #1d4e89; text-align: center; margin: 0 0 4mm; bookmark-level: none; }
.cover .subtitle { font-size: 13pt; text-align: center; color: #444; margin: 0 12mm 14mm; }
.cover > p { text-align: center; color: #444; }
.cover blockquote { margin-top: 14mm; }
.toc { break-after: page; }
.toc h2 { margin-top: 0; bookmark-level: none; string-set: none; }
.toc ul { list-style: none; margin: 0; padding: 0; }
.toc li { font-size: 8.4pt; line-height: 1.2; margin: 0.1mm 0 0.1mm 6mm; }
.toc li.chapter { font-size: 9.3pt; font-weight: bold; margin: 1mm 0 0.2mm; }
.toc a { color: #1a1a1a; }
.toc a::after { content: leader(".") target-counter(attr(href), page); color: #555; font-weight: normal; }
h2 { font-size: 17.3pt; color: #1d4e89; border-bottom: 2px solid #1d4e89; padding-bottom: 2px; margin: 11mm 0 3mm;
     bookmark-level: 1; string-set: chapter content(); }
h3 { font-size: 13pt; color: #1d4e89; margin: 4.5mm 0 1.5mm; bookmark-level: 2; }
h2, h3 { break-after: avoid; }
p, li { orphans: 3; widows: 3; }
p { margin: 2mm 0; }
ul, ol { margin: 2mm 0; }
.lead { break-after: avoid; }
.toc + h2 { margin-top: 0; }
th.state { width: 16%; }
th.try { white-space: nowrap; }
a { color: #1d4e89; text-decoration: none; }
a.term { color: inherit; border-bottom: 0.6px dotted #1d4e89; white-space: nowrap; }
code, pre { font-family: "DejaVu Sans Mono", monospace; background: #f1f4f8; }
code { font-size: 8.7pt; padding: 0 2px; overflow-wrap: break-word; }
th code, code.whole { white-space: nowrap; }
pre { font-size: 8pt; line-height: 1.4; border-left: 3px solid #1d4e89; padding: 6px 8px; white-space: pre-wrap;
      overflow-wrap: anywhere; break-inside: avoid; }
pre code { font-size: inherit; background: none; padding: 0; }
table { border-collapse: collapse; width: 100%; font-size: 9pt; line-height: 1.35; margin: 2mm 0 3mm; }
thead { display: table-header-group; }
tr, table.short { break-inside: avoid; }
th, td { border: 1px solid #c5cdd8; padding: 3px 5px; vertical-align: top; text-align: left; }
th { background: #e3edf8; }
td.yes { background: #eaf4e4; }
td.no { background: #fdf3dc; }
blockquote { border-left: 4px solid #b98900; background: #fdf6e6; margin: 3mm 0; padding: 1px 10px;
             break-inside: avoid; }
img { max-width: 100%; margin: 1mm 0; }
p.figure { break-after: avoid; margin-bottom: 0; }
p.caption { text-align: center; font-size: 9pt; color: #444; margin: 0 0 4mm; }
"""


def plain(markup):
    """The text of a piece of HTML."""
    return html.unescape(re.sub(r"<[^>]+>", "", markup)).strip()


def is_term(text):
    """Is this bold text a word for the glossary? Small headings and remarks end with a punctuation mark."""
    return text[-1:] not in ":?.!" and text.lower() != LABEL


def glossary(rows):
    """Map every word that the glossary explains, in small letters, to the anchor of its row.
    `rows` holds the first column, such as "EV4, EV5, EV6"."""
    words = {}
    for row in rows:
        anchor = "term-" + re.sub(r"[^a-z0-9]+", "-", row.lower()).strip("-")
        for word in row.split(","):
            words[word.strip().lower()] = anchor
    return words


def find_term(text, words):
    """The anchor for a word in bold, singular or plural, or None."""
    text = text.lower()
    for form in (text, text.removesuffix("s"), text.removesuffix("es")):
        if form in words:
            return words[form]
    return None


def link_terms(body):
    start = re.search(r'<h2 id="[^"]*glossary[^"]*">', body).start()
    end = body.find("<h2", start + 1)
    before, table, after = body[:start], body[start:end], body[end:]
    row = re.compile(r"<td([^>]*)><strong>(.*?)</strong></td>")
    words = glossary([plain(match.group(2)) for match in row.finditer(table)])

    def anchor(match):
        return '<td%s id="%s"><strong>%s</strong></td>' % (
            match.group(1), glossary([plain(match.group(2))]).popitem()[1], match.group(2))

    def link(match):
        text = plain(match.group(1))
        target = find_term(text, words) if is_term(text) else None
        return '<a class="term" href="#%s">%s</a>' % (target, match.group(0)) if target else match.group(0)

    bold = re.compile(r"<strong>(.*?)</strong>", re.DOTALL)
    return bold.sub(link, before) + row.sub(anchor, table) + bold.sub(link, after)


def colour_states(body):
    body = re.sub(r"<td([^>]*)>(?=Works(?: in some cases| as a part)?</td>)", r'<td\1 class="yes">', body)
    return re.sub(r"<td([^>]*)>(?=Not available yet ?(?:\(|</td>))", r'<td\1 class="no">', body)


def keep_whole(body):
    """A file name or an option must not be divided at the end of a line: nobody could tell whether a space or a
    hyphen belongs there."""
    return re.sub(r"<code>(?=([^<\s]+)</code>)", lambda code: '<code class="whole">' if len(
        html.unescape(code.group(1))) <= LONG_WORD else code.group(), body)


def keep_short_tables(body):
    """Mark the tables that are not divided between two pages."""
    def table(match):
        text = match.group()
        short = text.count("<tr") <= SHORT_TABLE and len(plain(text)) <= SHORT_TEXT
        return text.replace("<table>", '<table class="short">', 1) if short else text
    return re.sub(r"<table>.*?</table>", table, body, flags=re.DOTALL)


def contents(body):
    lines = []
    for level, anchor, text in re.findall(r'<h([23]) id="([^"]+)">(.*?)</h\1>', body, re.DOTALL):
        lines.append('<li%s><a href="#%s">%s</a></li>' % (
            ' class="chapter"' if level == "2" else "", anchor, text))
    return '<section class="toc"><h2>Contents</h2><ul>%s</ul></section>' % "\n".join(lines)


def page():
    with open(SOURCE, encoding="utf-8") as handle:
        text = CONTENTS.sub("", handle.read())
    body = subprocess.run(["pandoc", "-f", "gfm", "-t", "html5", "--wrap=none"], input=text, check=True,
                          capture_output=True, encoding="utf-8").stdout
    body = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL)
    body = body.replace("<p><img", '<p class="figure"><img').replace("<p><em>Drawing", '<p class="caption"><em>Drawing')
    body = body.replace("<th>State</th>", '<th class="state">State</th>').replace("<th>Try it", '<th class="try">Try it')
    # WeasyPrint does not use the number with which a list goes on after an example
    body = re.sub(r'<ol start="(\d+)"', lambda match: '<ol style="counter-reset: list-item %d"' % (
        int(match.group(1)) - 1), body)
    # The text just before a table, a list or an example stays on the same page as its beginning
    body = re.sub(r"<p>(?=(?:(?!</p>).)*</p>\s*<(?:table|div|pre|ul|ol))", '<p class="lead">', body, flags=re.DOTALL)
    # Links to other files of the project cannot work inside a PDF, so they lead to the project page
    body = re.sub(r'href="\.\./([^"]+)"', r'href="https://github.com/eugenesflanagin-spec/axp98/blob/main/\1"', body)
    body = keep_whole(colour_states(link_terms(keep_short_tables(body))))
    first = body.index("<h2")
    cover = body[:first].replace("</h1>", '</h1><p class="subtitle">Windows programs for DEC Alpha and programs '
                                 "for the NEC PC-98 on an ordinary Linux PC</p>", 1)
    return """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>axp98 guide</title>
<meta name="author" content="Eugene Flanagin"><style>%s</style></head><body>
<section class="cover">%s</section>
%s
%s
</body></html>
""" % (CSS, cover, contents(body[first:]), body[first:])


def main():
    arguments = sys.argv[1:]
    if arguments and (len(arguments) != 2 or arguments[0] != "--html"):
        sys.exit(__doc__.strip())
    text = page()
    if arguments:
        with open(arguments[1], "w", encoding="utf-8") as out:
            out.write(text)
    with tempfile.TemporaryDirectory() as folder:
        source = os.path.join(folder, "guide.html")
        with open(source, "w", encoding="utf-8") as out:
            out.write(text)
        subprocess.run(["weasyprint", "--quiet", "--base-url", HERE + os.sep, source, PDF], check=True)
    print("docs/axp98-Guide.pdf, %d KB" % (os.path.getsize(PDF) // 1024))


if __name__ == "__main__":
    main()
