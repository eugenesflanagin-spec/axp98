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

--allow FILE names findings that a person has looked at: RULE | PATH PATTERN | KEY | REASON. Default: privacy-allow.txt
beside this script. Private words, titles, secrets, checksums and home folders cannot be allowed there.

The report never shows what was found, only where. --show shows it (do not publish that output).
Exit code: 0 nothing found, 1 something found, 2 wrong use, 77 nothing found, but not everything could be read.
"""
import argparse, bz2, collections, fnmatch, gzip, hashlib, io, json, lzma, os, re, shutil, socket, stat, struct
import subprocess, sys, tarfile, tempfile, zipfile, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
IDENTITY = ('Eugene Flanagin', 'eflanagin' + '@pm.me')
SIZE_LIMIT = 64 << 20
DEPTH = 3
# names that say nothing about a person: these are looked for only where they form a path or an address
EVERYDAY = {'user', 'root', 'admin', 'guest', 'linux', 'localhost', 'home', 'test', 'me', 'pc', 'desktop', 'laptop', 'computer'}
PLACEHOLDER = r'(?:axp98|YOU|NAME|USER|USERNAME|you|me|yourname|\.\.\.|\$\w+|\$\{\w+\}|<\w+>)(?![\w.-])'
NEVER_ALLOWED = {'word', 'title', 'secret', 'original', 'home-folder'}

RULES = [(name, re.compile(pattern, flags)) for name, pattern, flags in (
    ('home-folder', r'/(?:var/)?home/(?!' + PLACEHOLDER + r')[\w.-][^\s/"\'`<>|:;,)\]}*$\\]*', 0),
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


def look_alike_hex(text, start, end):
    """Is text[start:end] only a piece of a hexadecimal number (0x7e...) or of a character code (\\x7e, &#x7e;)?"""
    a, b = start, end
    while a > 0 and (text[a - 1].isalnum() and text[a - 1].isascii() or text[a - 1] == '_'):
        a -= 1
    while b < len(text) and (text[b].isalnum() and text[b].isascii() or text[b] == '_'):
        b += 1
    token = text[a:b]
    if HEX_NUMBER.fullmatch(token):
        return True, token
    if a == start and re.match(r'x[0-9a-f]{2}', token, re.I) and (text[max(0, a - 1):a] == '\\' or text[max(0, a - 2):a] == '&#'):
        return True, token
    return False, token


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
                number, token = look_alike_hex(text, m.start(), m.end())
                if hexlike and number:
                    continue
                if len(word) >= 6 or token.lower() == word or word in token.lower().split('_') or not token:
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
    """Names too common to be looked for alone: me@pc is still a finding."""
    host, user = socket.gethostname().split('.')[0], os.environ.get('USER', '')
    if host and user:
        return re.compile(r'\b%s@%s\b' % (re.escape(user), re.escape(host)), re.I)
    return None


class Titles:
    def __init__(self, path, allowed):
        self.titles = {}
        self.longest = 1
        ok = ''
        for name in allowed:
            with open(name, encoding='utf-8', errors='replace') as f:
                ok += ' ' + ' '.join(self.split(f.read())) + ' '
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                w = self.split(line)
                # one short or everyday word is no title that could be recognised
                if not w or (len(w) == 1 and len(w[0]) < (4 if not w[0].isascii() else 8)) or sum(map(len, w)) < 6 and w[0].isascii():
                    continue
                if ' ' + ' '.join(w) + ' ' in ok:
                    continue
                self.titles.setdefault(w[0], []).append(w)
        for v in self.titles.values():
            v.sort(key=len, reverse=True)

    @staticmethod
    def split(text):
        return re.findall(r'[^\W_]+', text.lower())

    def find(self, text):
        words = [(m.group().lower(), m.start()) for m in re.finditer(r'[^\W_]+', text)]
        for i, (w, pos) in enumerate(words):
            for title in self.titles.get(w, ()):
                if len(title) <= len(words) - i and all(words[i + k][0] == t for k, t in enumerate(title)):
                    yield 'title', pos, ' '.join(title)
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
        for name, p in RULES:
            for m in p.finditer(text):
                s = m.group()
                if name == 'mail' and (s.lower() == IDENTITY[1] or EXAMPLE_MAIL.search(s) or s.lower().startswith('git@')):
                    continue
                if name == 'network' and binary:
                    continue
                yield name, m.start(), s
        if self.words:
            yield from self.words.find(text, binary)
            if self.together:
                for m in self.together.finditer(text):
                    yield 'word', m.start(), m.group()
        if self.titles and not binary:
            yield from self.titles.find(text)
        if not binary:
            for m in BYTE_TABLE.finditer(text):
                yield 'byte-table', m.start(), hashlib.sha256(m.group().encode()).hexdigest()

    def lines(self, text, binary=False, where=''):
        for rule, pos, value in self.text(text, binary):
            yield rule, where + ('line %d' % (text.count('\n', 0, pos) + 1) if not binary else 'text in the data'), value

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
                    inner = [(i.filename, z.read(i)) for i in z.infolist() if not i.is_dir() and i.file_size <= SIZE_LIMIT]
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
                        inner = [(m.name, t.extractfile(m).read()) for m in t if m.isreg() and m.size <= SIZE_LIMIT]
        except Exception as e:
            self.unread.append((name, 'archive cannot be read (%s)' % type(e).__name__))
            return
        if inner is not None:
            if depth >= DEPTH:
                self.unread.append((name, 'archives inside archives, too deep'))
                return
            for inner_name, inner_data in inner:
                for rule, where, value in self.lines(inner_name, where='file name in the archive, '):
                    yield rule, where, value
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
            for who in re.findall(r'^(author|committer) (.*) <(.*?)> \d+ [+-]\d+$', head, re.M):
                if (who[1], who[2].lower()) != IDENTITY:
                    add('identity', 'commit', oid[:10], who[0], '%s <%s>' % who[1:], True)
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
                for rule, where, value in scan.lines(name):
                    add(rule, name, c[:10], 'file name', value, name in heads.values())
    # tags on these commits, and the names of the branches
    for line in git(repo, 'for-each-ref', '--format=%(refname:short)%00%(objecttype)%00%(objectname)%00%(*objectname)', 'refs/tags').decode().splitlines():
        name, kind, oid, target = line.split('\0')
        if (target or oid) in new or everything:
            text = name + '\n' + (objects.get(oid)[1].decode('utf-8', 'replace').partition('\n\n')[2] if kind == 'tag' else '')
            for rule, where, value in scan.lines(text):
                add(rule, 'tag ' + (name if where != 'line 1' else ''), oid[:10], 'tag', value, True)
    for b in branches:
        for rule, where, value in scan.lines(b):
            add(rule, 'branch name', '', where, value, True)
    objects.close()


def scan_folder(scan, folder, add):
    for base, dirs, files in os.walk(folder):
        dirs.sort()
        for n in sorted(dirs + files):
            path = os.path.join(base, n)
            name = os.path.relpath(path, folder)
            for rule, where, value in scan.lines(n):
                add(rule, name, '', 'file name', value, True)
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
    if not path or builtin and not os.path.exists(path):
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
    ap.add_argument('--allow', default=None)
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
    allowed = read_allowed(a.allow or os.path.join(HERE, 'privacy-allow.txt'), a.allow is None)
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
        for _, _, v in list(scan.lines(path)):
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
    print('%s: %d commits, %d files, %d pictures (%d read by OCR), %d PDF; %d findings%s; %d allowed; %d not read' % (
        {0: 'CLEAN', 1: 'FOUND', 77: 'NOT COMPLETE'}[result], c['commits'], c['files'], c['pictures'], c['pictures read by OCR'], c['pdf'],
        len(findings), ' (' + ', '.join('%s %d' % x for x in rules.most_common()) + ')' if findings else '', c['allowed'], len(unread)))
    if a.json:
        with open(a.json, 'w', encoding='utf-8') as f:
            json.dump({'result': {0: 'passed', 1: 'failed', 77: 'skipped'}[result], 'exit': result, 'counts': dict(c), 'rules': dict(rules),
                       'findings': findings, 'not_read': unread,
                       'looked_for': {'private words': len(words.words) + len(words.patterns), 'titles': sum(map(len, titles.titles.values())) if titles else 0,
                                      'checksums of originals': len(originals)}}, f, indent=1, ensure_ascii=False)
            f.write('\n')
    return result


if __name__ == '__main__':
    try:
        sys.exit(main())
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
            sys.exit(2)
        raise
