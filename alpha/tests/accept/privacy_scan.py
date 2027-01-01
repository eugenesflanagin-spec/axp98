#!/usr/bin/env python3
"""privacy_scan.py - looks for things that must not become public, in commits, folders and packages.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

It is made for both halves of axp98 (Alpha and PC-98). It reads every version of every file in the commits that are not
on the server yet, not only the last one, and the messages, names and tags. It looks into pictures (notes, and text by
OCR), PDF files and archives.

  privacy_scan.py [--repo DIR] [BRANCH...]     new commits of these branches (default: of all local branches)
  privacy_scan.py --all [BRANCH...]            also the commits that are already public
  privacy_scan.py --base COMMIT BRANCH         commits after COMMIT, for changes to a foreign project (Wine). What the
                                               file already had in COMMIT is not reported.
  privacy_scan.py --folder DIR                 a folder, for example an unpacked package (may be repeated)

Private things to look for come from outside the repository:
  --words FILE            one word on each line, or re:PATTERN. Default: $AXP98_PRIVATE_WORDS
  this PC                 names of the computer and the user, serial numbers, network addresses are read from the
                          system and never written anywhere (--no-this-pc switches it off)
  --titles FILE           titles of a private collection, one on each line; --titles-allowed FILE: a text whose titles
                          may be named (for the PC-98 half: pc98run/README.md)
  --originals FILE        checksums (SHA-256, SHA-1, MD5 or CRC-32) of firmware, programs and disks

--allow FILE names findings that a person has looked at: RULE | PATH PATTERN | KEY | REASON (may be repeated). The file
privacy-allow.txt beside this script is always read, too. Private words, titles, secrets, checksums and home folders
cannot be allowed. word-part and title-word can, but only in a private file: the key of a short word can be guessed.

word-part: a private word as a piece of a longer word, or where it can also be a character code (\\x7e).
title-word: a title of one short word. It can also be an ordinary word, so a person has to look.

The report never shows what was found, only where. --show shows it (do not publish that output).
Exit code: 0 nothing found, 1 something found, 2 wrong use or the scan broke off, 77 nothing found, but not everything
could be read, or there was no new commit to read.
"""
import argparse, bz2, collections, fnmatch, gzip, hashlib, io, json, lzma, os, re, shutil, socket, stat, struct
import subprocess, sys, tarfile, tempfile, traceback, unicodedata, zipfile, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
IDENTITY = ('Eugene Flanagin', 'eflanagin' + '@pm.me')
SIZE_LIMIT = 64 << 20
DEPTH = 3
# names that say nothing about a person: these are looked for only where they form a path or an address
EVERYDAY = {'user', 'root', 'admin', 'guest', 'linux', 'localhost', 'home', 'test', 'me', 'pc', 'desktop', 'laptop', 'computer'}
# Files that our own tests lay straight into a made-up home folder, where the name of a person would stand. Only exact names.
MADE_UP = r'secret-home|probe\.exe'
PLACEHOLDER = r'(?:axp98|YOU|NAME|USER|USERNAME|you|me|yourname|' + MADE_UP + r'|\.\.\.|\$\w+|\$\{\w+\}|<\w+>)(?![\w.-])'
NEVER_ALLOWED = {'word', 'title', 'secret', 'original', 'home-folder'}
PRIVATE_ONLY = {'word-part', 'title-word'}
SEP = r'(?:\\*/|\\+)'                                # between folders: / or, as Wine shows it, \ or \\, in JSON also \/

RULES = [(name, re.compile(pattern, flags)) for name, pattern, flags in (
    ('home-folder', SEP + r'(?:var' + SEP + r')?(?:home|HOME)' + SEP + r'(?!' + PLACEHOLDER + r')[\w.-][^\s/"\'`<>|:;,)\]}*$\\]*', 0),
    ('home-folder', r'(?<![\w./\\~$}%-])home/(?!' + PLACEHOLDER + r')[\w.-]+/(?=[\w.])', 0),
    ('home-folder', r'(?<![\w/\\.~)\]}=!-])~(?!' + PLACEHOLDER + r')[A-Za-z_][\w.-]*/(?=[A-Za-z_.])|(?<==)~(?!' + PLACEHOLDER + r')[A-Za-z_][\w.-]+/(?=[A-Za-z_.])', 0),
    ('home-folder', r'(?<![\w.])/Users/(?!' + PLACEHOLDER + r')[\w.-][^\s/"\'`<>|:;,)\]}*$\\]*', 0),
    ('home-folder', r'\b[A-Za-z]:(?:\\{1,2}|/)(?:Users|Documents and Settings)(?:\\{1,2}|/)(?!' + PLACEHOLDER + r'|Public|All Users|Default)[^\s/"\'`<>|:;,)\]}*$\\]+', re.I),
    ('home-folder', r'(?<![\w%.)}-])/(?:run/media|media)/(?!' + PLACEHOLDER + r')[\w.-]+', 0),
    ('mail', r'\b[A-Za-z0-9][\w.+-]*@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}\b', 0),
    ('secret', r'-----BEGIN [A-Z ]*PRIVATE KEY', 0),
    ('secret', r'\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|glpat-[\w-]{20,}|xox[baprs]-[\w-]{10,}|AKIA[A-Z0-9]{16}|sk-[A-Za-z0-9_-]{30,})', 0),
    ('network', r'(?<![\d.])(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}(?![\d.])', 0),
    ('network', r'(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:])', 0),
    ('ai', r'\b(?:cla' r'ude|anth' r'ropic|chat' r'gpt|open' r'ai|copi' r'lot)\b|\bgenerated (?:with|by) (?:an? )?(?:ai|llm)\b', re.I),
    ('trailer', r'^(?:co-auth' r'ored-by|generated-with|assisted-by)\s*:', re.I | re.M),
    ('maker', r'(?:copyright|\(c\)|©)[^\n]{0,40}\b(?:micro' r'soft|n' r'ec)\b[^\n]{0,14}\b(?:corp|co\.|home)', re.I),
    ('maker', r'\bfm' r'gen\b[^\n]{0,30}(?:copyright|\(c\))|(?:copyright|\(c\))[^\n]{0,30}\bcis' r'c\b', re.I),
)]
EXAMPLE_MAIL = re.compile(r'@(?:[\w-]+\.)*(?:example\.(?:com|org|net)|invalid|localhost)$', re.I)
BYTE_TABLE = re.compile(r'(?:(?:0x[0-9a-fA-F]{2}|\$[0-9a-fA-F]{2}|\b[0-9a-fA-F]{2}h|\b\d{1,3})[uU]?\s*[,\s]\s*){2048,}')
HEX_NUMBER = re.compile(r'0x[0-9a-f_]+?(?:_?[iu](?:8|16|32|64|128|size)|[ul]+)?', re.I)
PROGRAM_NAMES = ('.exe .dll .sys .com .scr .cpl .ocx .drv .386 .vxd .obj .lib .pdb .dbg .d88 .d98 .88d .98d .fdi .fdd .hdi .nhd .hdm '
                 '.hdd .thd .nfd .hdb .dcp .dcu .dim .xdf .vhd .vmdk .qcow2 .iso .img .ima .bin .cue .rom .fnt .fon .ttf .otf .ttc .bdf .pcf '
                 '.woff .woff2 .mdf .ccd').split()


ESCAPE = re.compile(r'\\(?:x[0-9a-fA-F]{2}|[0-7]{1,3}(?![0-9A-Za-z_])|u[0-9a-fA-F]{4}|[abefnrtvsSdDwWB](?![0-9A-Za-z_])|[^\w.]|$)')


def name_or_number(text, start, end):
    """What text[start:end] is, when it looks hexadecimal: ('number', 'name' or 'unsure', the whole word around it).
    number: a piece of 0x7e..., or a character code (\\x7e, &#x7e;). A backslash is also what stands before a name in
    \\\\NAME\\share and C:\\NAME, so a character code is only taken for one where no path can be meant."""
    a, b = start, end
    while a > 0 and (text[a - 1].isalnum() and text[a - 1].isascii() or text[a - 1] == '_'):
        a -= 1
    while b < len(text) and (text[b].isalnum() and text[b].isascii() or text[b] == '_'):
        b += 1
    token = text[a:b]
    if HEX_NUMBER.fullmatch(token):
        return 'number', token
    if a != start or not re.match(r'x[0-9a-f]{2}', token, re.I):
        return 'name', token
    if text[max(0, a - 2):a] == '&#':
        return ('number' if text[b:b + 1] == ';' else 'unsure'), token
    slashes = a - len(text[max(0, a - 400):a].rstrip('\\')) - max(0, a - 400)
    if not slashes:
        return 'name', token
    before = re.search(r'[^\s"\'`<>|*?()\[\]{},;=]*$', text[max(0, a - slashes - 400):a - slashes]).group()
    after = text[b:b + 8]
    if re.search(r'(?<![A-Za-z0-9])[A-Za-z]:(?:$|[\\/])', before) or slashes >= 4 or slashes > 1 and not before and after[:1] in ('\\', '/'):
        return 'name', token
    if slashes % 2 == 0 or before and not re.search(ESCAPE.pattern.replace('|$)', ')$'), before):
        return 'unsure', token
    if token[3:4] == '_' or after[:1] == '\\' and not ESCAPE.match(after):
        return 'unsure', token
    return 'number', token


class Words:
    """Private words. Short ones count only when they stand alone; as a piece of a longer word they are shown separately."""
    def __init__(self, lines=()):
        self.words, self.patterns = [], []
        for line in lines:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if line.startswith('re:'):
                self.patterns.append(re.compile(line[3:], re.I))
            else:
                self.add(line)

    def add(self, word):
        word = word.strip()
        if len(word) < 3 or word.lower() in EVERYDAY:
            return
        pattern = re.compile(r'\s+'.join(re.escape(p) for p in word.split()), re.I)
        self.words.append((word.lower(), pattern, bool(re.fullmatch(r'[0-9a-fx]+', word, re.I))))

    def find(self, text, binary=False):
        for p in self.patterns:
            for m in p.finditer(text):
                yield 'word', m.start(), m.group()
        for word, p, hexlike in self.words:
            for m in p.finditer(text):
                kind, token = name_or_number(text, m.start(), m.end())
                if hexlike and kind == 'number':
                    continue
                if hexlike and kind == 'unsure':
                    yield 'word-part', m.start(), token
                elif len(word) >= 6 or token.lower() == word or word in token.lower().split('_') or not token:
                    yield 'word', m.start(), m.group()
                elif not binary:
                    yield 'word-part', m.start(), token


def this_pc():
    """Names, serial numbers and addresses of this PC. They stay in memory."""
    words, paths = set(), set()
    words.add(socket.gethostname().split('.')[0])
    for v in ('USER', 'LOGNAME', 'SUDO_USER'):
        if os.environ.get(v):
            words.add(os.environ[v])
    def read(path):
        try:
            with open(path) as f:
                return f.read().strip()
        except (OSError, UnicodeDecodeError):
            return ''
    words.add(read('/etc/machine-id'))
    try:
        for name in os.listdir('/dev/disk/by-id'):
            m = re.match(r'(?:ata|nvme|usb|scsi)-.*_([A-Za-z0-9-]{8,})(?:-0:\d)?(?:-part\d+)?$', name)
            if m:
                words.add(re.sub(r'-0$', '', m.group(1)))
        for name in os.listdir('/dev/disk/by-uuid'):
            words.add(name)
    except OSError:
        pass
    try:
        for net in os.listdir('/sys/class/net'):
            mac = read('/sys/class/net/%s/address' % net)
            if mac and set(mac) - set('0:'):
                words.add(mac)
    except OSError:
        pass
    return [w for w in words if w and len(w) >= 3]


def everyday_names():
    """Names too common to be looked for alone: me@pc, ~me and home/me are still findings. (rule, pattern)"""
    host, out = socket.gethostname().split('.')[0], []
    for user in {os.environ.get(v, '') for v in ('USER', 'LOGNAME', 'SUDO_USER')} | {os.path.basename(os.path.expanduser('~'))}:
        if not user or user == 'root' or re.fullmatch(PLACEHOLDER, user):
            continue
        if host:
            out.append(('word', re.compile(r'\b%s@%s\b' % (re.escape(user), re.escape(host)), re.I)))
        out.append(('home-folder', re.compile(r'(?<!\w)~%s(?![\w-])' % re.escape(user))))
        out.append(('home-folder', re.compile(r'(?<![\w.])home%s%s(?![\w-])' % (SEP, re.escape(user)), re.I)))
    return out


# pieces of a word: DragonHunt3 is Dragon Hunt 3, and Japanese changes between kanji, hiragana and katakana
PIECE = re.compile(r'[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+|[\u3041-\u309f]+|[\u30a0-\u30ff]+|[\u3005-\u3007\u3400-\u9fff\uf900-\ufaff]+|[^\W\d_a-zA-Z\u3005-\u3007\u3041-\u30ff\u3400-\u9fff\uf900-\ufaff]+')


class Titles:
    """Titles of a private collection. Spaces, signs, capital letters and wide or narrow letters make no difference: a title
    is found as words, written together, with _ or -, and inside a Japanese sentence."""
    def __init__(self, path, allowed):
        self.titles, self.single, self.ordinary, self.number, self.too_short = {}, set(), set(), 0, 0
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                t, starts, _, _ = self.flat(line)
                if not t:
                    continue
                wide = ord(t[0]) >= 0x3000
                words = len(re.findall(r'[^\W_]+', line))
                if len(t) < (2 if wide else 3):
                    self.too_short += 1
                    continue
                sure = len(t) >= 4 or words > 1 and len(t) >= 3 if wide else len(t) >= (6 if words > 1 else 8)
                bucket = self.titles.setdefault(t[:2], {})
                bucket[t] = bucket.get(t, False) or sure
                if words == 1 and not wide and len(t) < 8:
                    self.single.add(t)
        for name in allowed:
            with open(name, encoding='utf-8', errors='replace') as f:
                for rule, _, t in list(self.find(f.read(), every=True)):
                    if rule == 'title':
                        self.titles[t[:2]].pop(t, None)
                    else:                             # "beyond" may be written, "Be Yond" is still a title
                        self.ordinary.add(t)
        for k, bucket in self.titles.items():
            self.titles[k] = sorted(bucket.items(), key=lambda x: -len(x[0]))
            self.number += len(bucket)

    @staticmethod
    def flat(text):
        """(only letters and digits in small letters, {places where a title can begin: position in the text}, {places where
        it can end: position in the text}, the text that the positions belong to)"""
        if not text.isascii():
            text = unicodedata.normalize('NFKC', text)
        out, starts, ends, n = [], {}, {}, 0
        for m in PIECE.finditer(text):
            w = m.group().lower()
            starts[n] = m.start()
            if w[0] >= '\u3000':                      # no spaces in Japanese: a title can begin at each character
                for k in range(1, len(w)):
                    starts[n + k] = -m.start() - k    # but not a short one: marked by the sign
            n += len(w)
            ends[n] = m.end()
            out.append(w)
        return ''.join(out), starts, ends, text

    def find(self, text, every=False):
        """(rule, position, title); every: also the shorter titles that begin at the same place"""
        flat, starts, ends, seen = self.flat(text)
        lines = None
        for i, pos in starts.items():
            bucket = self.titles.get(flat[i:i + 2])
            if not bucket:
                continue
            for t, sure in list(bucket.items() if isinstance(bucket, dict) else bucket):
                end = ends.get(i + len(t))
                if not flat.startswith(t, i) or not (end or sure and t[-1] >= '\u3000') or not (sure or pos >= 0):
                    continue
                if len(t) < 8 and t[0] < '\u3000':
                    apart = re.search(r'[\W_]', seen[abs(pos):end])
                    if t in self.single and apart:    # "f.oo" is not the word "foo"
                        continue
                    # "Be Yond" is a title, "beyond" is a word that a person has to look at
                    sure = sure and bool(apart) and not re.search(r"[^\w\s.'-]", seen[abs(pos):end])
                elif t[0] < '\u3000' and re.search(r'["=<>{}|\\$%*+]', seen[abs(pos):end]):
                    sure = False                      # two values beside each other, not a name: {"Moon", "garden": 1}
                if not sure and t in self.ordinary:
                    continue
                if seen is not text and seen != text:                # the letters were changed: give a place in the same line
                    lines = lines or [0] + [m.end() for m in re.finditer('\n', text)]
                    pos = lines[seen.count('\n', 0, abs(pos))]
                yield 'title' if sure else 'title-word', abs(pos), t
                if not every:
                    break


def is_program(data, name):
    """Kind of a program, disk image, font or firmware file, or None."""
    if data[:2] == b'MZ' and len(data) >= 64:
        return 'program for DOS or Windows'
    if data[:4] in (b'\x7fELF', b'\xca\xfe\xba\xbe', b'\xcf\xfa\xed\xfe'):
        return 'program'
    if data[:4] in (b'\0\1\0\0', b'OTTO', b'ttcf', b'wOFF', b'wOF2', b'true') and b'\0' in data[:12] or data[:4] == b'\1fcp' or data[:9] == b'STARTFONT':
        return 'font'
    if data[:8] == b'!<arch>\n' or data[:8] == b'Microsof' and b'C/C++' in data[:40] or data[:2] == b'DI' and len(data) > 48:
        return 'library or symbol file'
    if len(data) > 0x2b0 and data[0x1a] in (0, 0x10) and data[0x1b] in (0, 0x10, 0x20, 0x30, 0x40) and struct.unpack_from('<I', data, 0x1c)[0] == len(data):
        return 'disk image'
    if data[0x8001:0x8006] == b'CD001':
        return 'disc image'
    ext = os.path.splitext(name.lower())[1]
    if ext in PROGRAM_NAMES and b'\0' in data[:4096]:
        return 'file named ' + ext
    if len(data) >= 8192 and len(data) & (len(data) - 1) == 0 and b'\0' in data and not data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'file with the size of a firmware chip'
    return None


def decode(data):
    """(text, is binary)"""
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return data.decode('utf-16', 'replace'), False
    if b'\0' not in data:
        for code in ('utf-8', 'cp932'):
            try:
                return data.decode(code), False
            except UnicodeDecodeError:
                pass
    parts = [m.group().decode('ascii') for m in re.finditer(rb'[\x20-\x7e\t]{5,}', data)]
    parts += [m.group().decode('utf-16-le') for m in re.finditer(rb'(?:[\x20-\x7e]\0){5,}', data)]
    return '\n'.join(parts), True


class Scan:
    def __init__(self, words, titles, originals, ocr=True):
        self.words, self.titles, self.originals, self.ocr = words, titles, originals, ocr
        self.together = everyday_names()
        self.count = collections.Counter()
        self.unread = []

    def text(self, text, binary=False):
        homes = []
        for name, p in RULES:
            for m in p.finditer(text):
                s = m.group()
                if name == 'home-folder':
                    homes.append(m.span())
                if name == 'mail' and (s.lower() == IDENTITY[1] or EXAMPLE_MAIL.search(s) or s.lower().startswith('git@')):
                    continue
                if name == 'network' and binary:
                    continue
                yield name, m.start(), s
        for name, p in self.together:
            for m in p.finditer(text):
                if not any(a < m.end() and m.start() < b for a, b in homes):          # said already
                    yield name, m.start(), m.group()
        yield from self.words.find(text, binary)
        if self.titles and not binary:
            yield from self.titles.find(text)
        if not binary:
            for m in BYTE_TABLE.finditer(text):
                yield 'byte-table', m.start(), hashlib.sha256(m.group().encode()).hexdigest()

    def lines(self, text, binary=False, where=''):
        for rule, pos, value in self.text(text, binary):
            yield rule, where + ('line %d' % (text.count('\n', 0, pos) + 1) if not binary else 'text in the data'), value

    def name(self, path, where):
        """a file name with its folders; a path without its first slash (package, archive) has a home folder, too"""
        for rule, _, value in self.lines(path):
            if rule != 'home-folder':
                yield rule, where, value
        for rule, _, value in self.lines('/' + path):
            if rule == 'home-folder':
                yield rule, where, value

    def picture(self, data, name):
        """notes and readable text of a picture"""
        self.count['pictures'] += 1
        try:
            from PIL import Image
        except ImportError:
            self.unread.append((name, 'pictures need the Python package Pillow'))
            return
        try:
            im = Image.open(io.BytesIO(data))
            im.load()
        except Exception as e:                       # damaged, or a kind that Pillow does not know
            self.unread.append((name, 'picture cannot be opened (%s)' % type(e).__name__))
            return
        notes = [str(v) for v in im.info.values() if isinstance(v, (str, bytes))]
        try:
            notes += [str(v) for v in im.getexif().values()]
        except Exception:
            pass
        for note in notes:
            yield from self.lines(note, where='note in the picture, ')
        if not self.ocr or not shutil.which('tesseract'):
            self.unread.append((name, 'text in the picture not read (tesseract)'))
            return
        with tempfile.TemporaryDirectory(prefix='scan-') as t:
            g = im.convert('RGBA')
            back = Image.new('RGBA', g.size, 'white')
            back.alpha_composite(g)
            g = back.convert('L')
            if max(g.size) < 2600:
                g = g.resize((g.width * 2, g.height * 2), Image.LANCZOS)
            text = ''
            for k, version in enumerate((g, g.point(lambda v: 255 - v))):       # also light text on dark ground
                version.save('%s/%d.png' % (t, k))
                p = subprocess.run(['tesseract', '%s/%d.png' % (t, k), '-', '--psm', '11'], capture_output=True, text=True,
                                   env=dict(os.environ, OMP_THREAD_LIMIT='1'))
                if p.returncode:
                    self.unread.append((name, 'tesseract failed'))
                    return
                text += p.stdout + '\n'
        self.count['pictures read by OCR'] += 1
        for rule, where, value in self.lines(text, where='text in the picture, '):
            if rule != 'network':
                yield rule, where, value

    def pdf(self, data, name):
        self.count['pdf'] += 1
        if not shutil.which('pdftotext') or not shutil.which('pdfimages'):
            self.unread.append((name, 'PDF needs poppler'))
            return
        with tempfile.TemporaryDirectory(prefix='scan-') as t:
            with open(t + '/a.pdf', 'wb') as f:
                f.write(data)
            for tool in (['pdftotext', '-layout', t + '/a.pdf', '-'], ['pdfinfo', t + '/a.pdf']):
                p = subprocess.run(tool, capture_output=True)
                if p.returncode:
                    self.unread.append((name, tool[0] + ' failed'))
                    return
                yield from self.lines(p.stdout.decode('utf-8', 'replace'), where='PDF, ')
            subprocess.run(['pdfimages', '-png', t + '/a.pdf', t + '/i'], capture_output=True)
            for i in sorted(os.listdir(t)):
                if i.endswith('.png'):
                    with open(t + '/' + i, 'rb') as f:
                        for rule, where, value in self.picture(f.read(), name):
                            yield rule, 'PDF, ' + where, value

    def data(self, data, name, depth=0):
        """All findings (rule, where, value) in one file."""
        self.count['files'] += 1
        if self.originals:
            for h in (hashlib.sha256(data), hashlib.sha1(data), hashlib.md5(data)):
                if h.hexdigest() in self.originals:
                    yield 'original', 'whole file', h.hexdigest()
                    break
            else:
                if len(data) >= 1024 and '%08x' % (zlib.crc32(data) & 0xffffffff) in self.originals:
                    yield 'original', 'whole file', hashlib.sha256(data).hexdigest()
        kind = is_program(data, name)
        if kind:
            yield 'program', kind, hashlib.sha256(data).hexdigest()
        if data[:8] == b'\x89PNG\r\n\x1a\n' or data[:3] == b'\xff\xd8\xff' or data[:6] in (b'GIF87a', b'GIF89a') or \
                data[:4] == b'RIFF' and data[8:12] == b'WEBP' or data[:2] == b'BM' and data[6:10] == b'\0\0\0\0' or data[:4] in (b'II*\0', b'MM\0*'):
            yield 'picture', 'whole file', hashlib.sha256(data).hexdigest()
            yield from self.picture(data, name)
            return
        if data[:5] == b'%PDF-':
            yield from self.pdf(data, name)
            return
        inner = None
        try:
            if data[:4] == b'PK\3\4':
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    inner = [(i.filename, None if i.is_dir() else z.read(i)) for i in z.infolist() if i.file_size <= SIZE_LIMIT]
                    for i in z.infolist():
                        if i.file_size > SIZE_LIMIT:
                            self.unread.append((name + ' > ' + i.filename, 'too large'))
            else:
                for magic, opener in ((b'\x1f\x8b', gzip.open), (b'BZh', bz2.open), (b'\xfd7zXZ\0', lzma.open)):
                    if data[:len(magic)] == magic:
                        with opener(io.BytesIO(data)) as f:
                            inner = [('content', f.read(SIZE_LIMIT + 1))]
                        if len(inner[0][1]) > SIZE_LIMIT:
                            self.unread.append((name, 'too large when unpacked'))
                            inner = []
                if data[257:262] == b'ustar':
                    with tarfile.open(fileobj=io.BytesIO(data)) as t:
                        inner = []
                        for m in t:
                            if m.size > SIZE_LIMIT:
                                self.unread.append((name + ' > ' + m.name, 'too large'))
                                continue
                            inner.append((m.name, t.extractfile(m).read() if m.isreg() else None))
                            if m.issym() or m.islnk():
                                inner.append((m.linkname, None))
        except Exception as e:
            self.unread.append((name, 'archive cannot be read (%s)' % type(e).__name__))
            return
        if inner is not None:
            if depth >= DEPTH:
                self.unread.append((name, 'archives inside archives, too deep'))
                return
            for inner_name, inner_data in inner:
                yield from self.name(inner_name, 'file name in the archive')
                if inner_data is None:                # a folder or a link
                    continue
                for rule, where, value in self.data(inner_data, inner_name, depth + 1):
                    yield rule, 'in the archive, ' + where, value
            return
        if data[:6] == b'7z\xbc\xaf\x27\x1c' or data[:4] in (b'Rar!', b'\x28\xb5\x2f\xfd', b'MSCF') or data[:6] == b'070701':
            self.unread.append((name, 'this kind of archive is not read; unpack it and use --folder'))
            return
        text, binary = decode(data)
        yield from self.lines(text, binary)


def git(repo, *args, data=None):
    p = subprocess.run(['git', '-C', repo, *args], input=data, capture_output=True)
    if p.returncode:
        raise SystemExit('privacy_scan: git %s: %s' % (args[0], p.stderr.decode(errors='replace').strip()))
    return p.stdout


class Objects:
    """git cat-file --batch, one object at a time"""
    def __init__(self, repo):
        self.p = subprocess.Popen(['git', '-C', repo, 'cat-file', '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def get(self, oid):
        self.p.stdin.write(oid.encode() + b'\n')
        self.p.stdin.flush()
        head = self.p.stdout.readline().split()
        if len(head) != 3:
            raise SystemExit('privacy_scan: object %s is missing' % oid)
        kind, size = head[1].decode(), int(head[2])
        if size > SIZE_LIMIT:
            left = size
            while left:
                left -= len(self.p.stdout.read(min(left, 1 << 20)))
            self.p.stdout.read(1)
            return kind, None
        data = self.p.stdout.read(size)
        self.p.stdout.read(1)
        return kind, data

    def close(self):
        self.p.stdin.close()
        self.p.wait()


def people(head, *keys):
    """who made a commit or a tag: (author, committer or tagger; name <mail>), only those that are not the public identity"""
    for line in head.splitlines():
        key, _, rest = line.partition(' ')
        if key in keys:
            m = re.fullmatch(r'(.*?) ?<(.*?)>(?: -?\d+ [+-]\d+)?', rest)
            if not m or (m.group(1), m.group(2).lower()) != IDENTITY:
                yield key, rest if not m else '%s <%s>' % m.groups()


def scan_repo(scan, repo, branches, everything, base, add):
    branches = branches or git(repo, 'for-each-ref', '--format=%(refname:short)', 'refs/heads').decode().split()
    old = [] if everything else ['--not', base] if base else ['--not', '--remotes']
    in_base = {}
    if base:
        for line in git(repo, 'ls-tree', '-r', '-z', base).decode('utf-8', 'surrogateescape').split('\0'):
            if line:
                in_base[line.split('\t', 1)[1]] = line.split()[2]
    commits = git(repo, 'rev-list', *branches, *old, '--').decode().split()
    scan.count['commits'] = len(commits)
    if not commits:
        scan.unread.append((', '.join(branches), 'no new commits, so no file was read; --all also reads those that are public'))
    new = set(commits)
    heads = {}
    for b in branches:
        for line in git(repo, 'ls-tree', '-r', '-z', b).decode('utf-8', 'surrogateescape').split('\0'):
            if line:
                heads.setdefault(line.split()[2], line.split('\t', 1)[1])
    objects = Objects(repo)
    names = set()
    def first_commit(oid):
        out = git(repo, 'log', '--format=%h', '--find-object=' + oid, *branches, *old, '--').decode().split()
        return out[-1] if out else ''
    for line in git(repo, 'rev-list', '--objects', *branches, *old, '--').decode('utf-8', 'surrogateescape').splitlines():
        oid, _, path = line.partition(' ')
        kind, data = objects.get(oid)
        if kind == 'commit':
            head, _, message = data.decode('utf-8', 'replace').partition('\n\n')
            for key, who in people(head, 'author', 'committer'):
                add('identity', 'commit', oid[:10], key, who, True)
            for rule, where, value in scan.lines(message):
                add(rule, 'commit message', oid[:10], where, value, True)
        elif kind == 'blob':
            if data is None:
                scan.unread.append((path, 'too large'))
                continue
            found = list(scan.data(data, path))
            if found and path in in_base:
                # what the foreign project itself has in this file is not ours to report
                before = {(rule, value.lower()) for rule, _, value in scan.data(objects.get(in_base[path])[1] or b'', path)}
                scan.count['already in the base'] += sum((rule, value.lower()) in before for rule, _, value in found)
                found = [f for f in found if (f[0], f[2].lower()) not in before]
            if found:
                commit = first_commit(oid)
                for rule, where, value in found:
                    add(rule, path, commit, where, value, oid in heads)
    # every file name that the commits touch, also of files that were only renamed
    for c in commits:
        for name in git(repo, 'show', '-m', '--name-only', '--format=', '-z', c).decode('utf-8', 'surrogateescape').split('\0'):
            name = name.strip('\n')
            if name and name not in names:
                names.add(name)
                for rule, where, value in scan.name(name, 'file name'):
                    add(rule, name, c[:10], where, value, name in heads.values())
    # Tags on these branches, and the names of the branches. git does not know which tags are public, and a release gets its
    # tag after its commits were pushed: so every tag of our own is read. With --base only those on the new commits.
    ours = new if base else None
    for line in git(repo, 'for-each-ref', '--format=%(refname:short)%00%(objecttype)%00%(objectname)%00%(*objectname)', 'refs/tags').decode().splitlines():
        name, kind, oid, target = line.split('\0')
        if ours is None:
            ours = set(git(repo, 'rev-list', *branches, '--').decode().split())
        if objects.get(target or oid)[0] == 'commit' and (target or oid) not in ours and not everything:
            continue
        for rule, _, value in scan.lines(name):
            add(rule, 'tag', oid[:10], 'name of the tag', value, True)
        while kind == 'tag':                          # a tag can point to a tag
            head, _, message = objects.get(oid)[1].decode('utf-8', 'replace').partition('\n\n')
            for key, who in people(head, 'tagger'):
                add('identity', 'tag ' + name, oid[:10], key, who, True)
            for rule, where, value in scan.lines(message):
                add(rule, 'tag ' + name, oid[:10], 'message of the tag, ' + where, value, True)
            m = re.match(r'object (\w+)\ntype (\w+)', head)
            oid, kind = m.groups() if m else ('', '')
    for b in branches:
        for rule, where, value in scan.lines(b):
            add(rule, 'branch name', '', where, value, True)
    objects.close()


def scan_folder(scan, folder, add):
    known = {}                                        # home folders in the path of a folder: said once, not for each file in it
    for base, dirs, files in os.walk(folder):
        dirs.sort()
        for n in sorted(dirs + files):
            path = os.path.join(base, n)
            name = os.path.relpath(path, folder)
            for rule, where, value in scan.lines(n):
                add(rule, name, '', 'file name', value, True)
            here = {v for rule, _, v in scan.name(name, '') if rule == 'home-folder'}
            for value in here - known.get(base, set()):
                add('home-folder', name, '', 'file name', value, True)
            if n in dirs:
                known[path] = here
            if os.path.islink(path):
                for rule, where, value in scan.lines(os.readlink(path)):
                    add(rule, name, '', 'target of the link', value, True)
            elif os.path.isfile(path):
                if os.path.getsize(path) > SIZE_LIMIT:
                    scan.unread.append((name, 'too large'))
                    continue
                with open(path, 'rb') as f:
                    data = f.read()
                for rule, where, value in scan.data(data, name):
                    add(rule, name, '', where, value, True)


def read_allowed(path, builtin):
    allowed = []
    if builtin and not os.path.exists(path):
        return allowed
    with open(path, encoding='utf-8') as f:
        for n, line in enumerate(f, 1):
            if line.strip() and not line.startswith('#'):
                part = [p.strip() for p in line.split('|', 3)]
                if len(part) != 4 or not part[3]:
                    raise SystemExit('privacy_scan: %s, line %d: RULE | PATH | KEY | REASON expected' % (os.path.basename(path), n))
                if part[0] in NEVER_ALLOWED:
                    print('privacy_scan: %s, line %d: the rule %s cannot be allowed' % (os.path.basename(path), n, part[0]), file=sys.stderr)
                    raise SystemExit(2)
                if builtin and part[0] in PRIVATE_ONLY:
                    raise SystemExit('privacy_scan: %s, line %d: the key of a short word can be guessed, so %s belongs in a private file (--allow)' % (
                        os.path.basename(path), n, part[0]))
                allowed.append(part)
    return allowed


def key_of(rule, value):
    """names a finding without showing it"""
    return hashlib.sha256((rule + '\0' + value.lower()).encode('utf-8', 'surrogateescape')).hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('branches', nargs='*')
    ap.add_argument('--repo', default=None)
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--base')
    ap.add_argument('--folder', action='append', default=[])
    ap.add_argument('--words', default=os.environ.get('AXP98_PRIVATE_WORDS'))
    ap.add_argument('--no-this-pc', action='store_true')
    ap.add_argument('--titles')
    ap.add_argument('--titles-allowed', action='append', default=[])
    ap.add_argument('--originals')
    ap.add_argument('--allow', action='append', default=[])
    ap.add_argument('--no-ocr', action='store_true')
    ap.add_argument('--json')
    ap.add_argument('--show', action='store_true')
    a = ap.parse_intermixed_args()

    words = Words()
    if a.words:
        with open(a.words, encoding='utf-8') as f:
            words = Words(f)
    if not a.no_this_pc:
        for w in this_pc():
            words.add(w)
    titles = Titles(a.titles, a.titles_allowed) if a.titles else None
    originals = set()
    if a.originals:
        with open(a.originals, encoding='utf-8', errors='replace') as f:
            originals = {m.lower() for m in re.findall(r'\b(?:[0-9a-fA-F]{64}|[0-9a-fA-F]{40}|[0-9a-fA-F]{32}|[0-9a-fA-F]{8})\b', f.read())}
    allowed = read_allowed(os.path.join(HERE, 'privacy-allow.txt'), True)
    for name in a.allow:
        allowed += read_allowed(name, False)
    scan = Scan(words, titles, originals, not a.no_ocr)

    findings, used, seen = [], set(), set()
    def add(rule, path, commit, where, value, last):
        key = key_of(rule, value)
        for n, (r, p, k, _) in enumerate(allowed):
            if r == rule and fnmatch.fnmatch(path, p) and k in ('*', key):
                used.add(n)
                scan.count['allowed'] += 1
                return
        same = (rule, path, commit, key)
        if same in seen:
            return
        seen.add(same)
        # a path can itself be the private thing
        shown = path
        for _, _, v in list(scan.name(path, '')):
            v = v[1:] if v[:1] == '/' and v.lower() not in path.lower() else v           # found with a slash before the path
            shown = re.sub(re.escape(v), '[...]', shown, flags=re.I)
        f = {'rule': rule, 'path': shown, 'commit': commit, 'where': where, 'key': key, 'in_last_version': last}
        findings.append(f)
        print('%-11s %s%s, %s%s%s' % (rule, commit + ' ' if commit else '', shown, where, '' if last else ' (only in an older version)',
                                      '   >> ' + value[:100] if a.show else ''))

    if a.folder:
        for folder in a.folder:
            if not os.path.isdir(folder):
                raise SystemExit('privacy_scan: there is no folder %s' % folder)
            scan_folder(scan, folder, add)
    if a.repo or a.branches or not a.folder:
        scan_repo(scan, a.repo or HERE, a.branches, a.all, a.base, add)

    unread = [{'path': p, 'reason': r} for p, r in dict.fromkeys(scan.unread)]
    for u in unread:
        print('NOT READ    %s: %s' % (u['path'], u['reason']))
    result = 1 if findings else 77 if unread else 0
    c = scan.count
    rules = collections.Counter(f['rule'] for f in findings)
    if titles and titles.too_short:
        print('NOTE        %d titles are too short to be looked for' % titles.too_short)
    print('%s: %d commits, %d files, %d pictures (%d read by OCR), %d PDF; %d findings%s; %d allowed; %d not read' % (
        {0: 'CLEAN', 1: 'FOUND', 77: 'NOT COMPLETE'}[result], c['commits'], c['files'], c['pictures'], c['pictures read by OCR'], c['pdf'],
        len(findings), ' (' + ', '.join('%s %d' % x for x in rules.most_common()) + ')' if findings else '', c['allowed'], len(unread)))
    if a.json:
        with open(a.json, 'w', encoding='utf-8') as f:
            json.dump({'result': {0: 'passed', 1: 'failed', 77: 'skipped'}[result], 'exit': result, 'counts': dict(c), 'rules': dict(rules),
                       'findings': findings, 'not_read': unread,
                       'looked_for': {'private words': len(words.words) + len(words.patterns), 'titles': titles.number if titles else 0,
                                      'titles too short': titles.too_short if titles else 0,
                                      'checksums of originals': len(originals)}}, f, indent=1, ensure_ascii=False)
            f.write('\n')
    return result


if __name__ == '__main__':
    # 1 is only for findings: whatever stops the scan before its end is a 2
    try:
        sys.exit(main())
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
            sys.exit(2)
        raise
    except OSError as e:
        print('privacy_scan: %s: %s' % (e.filename or 'error', e.strerror or e), file=sys.stderr)
        sys.exit(2)
    except Exception:
        traceback.print_exc()
        print('privacy_scan: the scan broke off, there is no result', file=sys.stderr)
        sys.exit(2)
