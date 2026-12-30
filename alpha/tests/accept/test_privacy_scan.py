#!/usr/bin/env python3
"""Tests of the privacy scan: one planted example of every kind must be found, and look-alikes must not be.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

The planted texts are put together while the test runs, so that this file itself passes the scan.
"""
import gzip, io, json, os, shutil, struct, subprocess, sys, tempfile, unittest, zipfile, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SCAN = os.path.join(HERE, 'privacy_scan.py')
ME = ('Eugene Flanagin', 'eflanagin' + '@pm.me')
HOME = '/ho' + 'me/'


def j(*parts):
    return ''.join(parts)


class Repo:
    def __init__(self, folder):
        self.dir = folder
        os.makedirs(folder)
        self.git('init', '-q', '-b', 'main')

    def git(self, *args, who=ME, data=None):
        env = dict(os.environ, GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_SYSTEM='/dev/null', GIT_AUTHOR_NAME=who[0],
                   GIT_AUTHOR_EMAIL=who[1], GIT_COMMITTER_NAME=who[0], GIT_COMMITTER_EMAIL=who[1])
        return subprocess.run(['git', '-C', self.dir, *args], env=env, check=True, input=data, capture_output=True).stdout

    def put(self, name, data, message='change', who=ME):
        path = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(data if isinstance(data, bytes) else data.encode())
        self.git('add', '-A')
        self.git('commit', '-q', '-m', message, who=who)


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='privacy-')
        self.addCleanup(shutil.rmtree, self.tmp)
        self.repo = Repo(self.tmp + '/repo')
        self.repo.put('README.md', 'A clean file.\n', 'first')
        self.words = self.tmp + '/words'
        with open(self.words, 'w') as f:
            f.write('# private words\nx7e\nzanzibar-disk\nre:serial ?no\\.? ?\\d{6}\n')

    def scan(self, *args, words=True, expect=None):
        out = self.tmp + '/result.json'
        cmd = [sys.executable, SCAN, '--repo', self.repo.dir, '--json', out, '--no-this-pc']
        if words:
            cmd += ['--words', self.words]
        p = subprocess.run(cmd + list(args), capture_output=True, text=True)
        self.assertIn(p.returncode, (0, 1, 77), p.stdout + p.stderr)
        with open(out) as f:
            r = json.load(f)
        self.text = p.stdout + p.stderr + json.dumps(r)
        if expect is not None:
            self.assertEqual(p.returncode, expect, p.stdout + p.stderr)
        return sorted({x['rule'] for x in r['findings']})

    def found(self, rule, data, name='file.txt', **kw):
        self.repo.put(name, data)
        self.scan(expect=1, **kw)
        with open(self.tmp + '/result.json') as f:
            hits = [x['rule'] for x in json.load(f)['findings'] if x['path'] == name or '[...]' in x['path']]
        self.assertIn(rule, hits, self.text)          # in this file, not only in one from before

    def clean(self, data, name='file.txt'):
        self.repo.put(name, data)
        self.assertEqual(self.scan(expect=0), [], self.text)

    # --- nothing to find
    def test_clean(self):
        self.assertEqual(self.scan(expect=0), [])

    def test_hexadecimal_numbers_are_not_the_computer_name(self):
        self.clean('mov 0x7e, r1; 0X7E70A3D7; 0x7eull 0x7e_00_u32 0x7eL\n'
                   's = "\\x7e\\x7E\\x7eabc"; &#x7e;\n')

    def test_placeholders_are_allowed(self):
        self.clean(j('cd ', HOME, 'axp98/x; cd ', HOME, 'YOU/x; $HOME ~/x; mail someone', '@example.com\n'))
        self.clean(j('a pattern: ', HOME, '(?!you)[a-z]+ and ', HOME, '*/x\n'))

    # --- text
    def test_home_folder(self):
        self.found('home-folder', j('cd ', HOME, 'alice/src\n'))

    def test_home_folder_of_other_systems(self):
        for n, t in enumerate((j('/Us', 'ers/alice/x'), j('C:\\Us', 'ers\\alice\\x'), j('/run/me', 'dia/alice/DISK/x'))):
            self.found('home-folder', t, 'f%d' % n)

    def test_media_inside_a_longer_path_is_no_drive(self):
        self.clean(j('/titles/example/me', 'dia/Disk 01.d88 ') + j('%s/me', 'dia/Disk\n'))
        self.found('home-folder', j('"/me', 'dia/alice/DISK"'), 'b')
        self.found('home-folder', j('/mnt/old/ho', 'me/alice/x'), 'c')       # a copy of a home folder is one, too

    def test_nobody_is_called_me(self):
        self.clean(j('/ho', 'me/me/programs\n'))
        self.found('home-folder', j('/ho', 'me/melanie/programs\n'), 'b')

    def test_computer_name(self):
        for n, t in enumerate(('host X7E\n', 'me@x7e:~$ ls\n', 'log_x7e_2.txt\n', '<x7e.local>\n')):
            self.found('word', t, 'f%d' % n)

    def test_computer_name_in_a_longer_word_is_shown(self):
        self.found('word-part', 'my4400x7ebox\n')

    def test_word_with_hyphen_and_pattern(self):
        self.found('word', 'mount ZANZIBAR-disk\n')
        self.found('word', 'Serial No. 123456\n', 'b')

    def test_mail(self):
        self.found('mail', j('write to alice', '@somewhere.net\n'))

    def test_own_public_mail_is_allowed(self):
        self.clean(j(ME[1], '\n'))

    def test_secret(self):
        self.found('secret', j('-----BEGIN OPENSSH PRI', 'VATE KEY-----\n'))
        self.found('secret', j('gh', 'p_', 'a1B2' * 9, '\n'), 'b')

    def test_network_address(self):
        self.found('network', j('192.', '168.7.21\n'))
        self.found('network', j('a4:5e:', '60:01:02:03\n'), 'b')

    def test_ai_mention(self):
        self.found('ai', j('made by Cla', 'ude\n'))

    def test_other_makers(self):
        self.found('maker', j('Copyright (C) 1996 Micro', 'soft Corporation\n'))
        self.found('maker', j('Copyright (C) 1983 by N', 'EC Corporation\n'), 'b')
        self.found('maker', j('// FM sound, Copyright (C) cis', 'c 1998\n'), 'c')

    def test_utf16_and_shift_jis(self):
        self.found('home-folder', j('x ', HOME, 'alice\n').encode('utf-16'), 'a')
        self.found('word', 'ｘ 漢字 x7e 漢字\n'.encode('cp932'), 'b')

    # --- git
    def test_removed_later_is_still_found(self):
        self.repo.put('a', j(HOME, 'alice/x\n'))
        self.repo.put('a', 'clean\n')
        self.assertEqual(self.scan(expect=1), ['home-folder'])
        self.assertIn('"in_last_version": false', self.text)

    def test_file_name(self):
        self.found('word', 'x\n', 'dir/X7E.log')
        self.assertNotIn('x7e', self.text.lower())

    def test_commit_message(self):
        self.repo.put('a', 'x\n', j('seen on x7e\n\nCo-Auth', 'ored-By: Some Tool <a', '@example.com>'))
        self.assertEqual(self.scan(expect=1), ['trailer', 'word'])

    def test_identity(self):
        self.repo.put('a', 'x\n', who=('alice', 'alice' + '@example.com'))
        self.assertEqual(self.scan(expect=1), ['identity'])

    def test_only_new_commits(self):
        self.repo.put('a', j(HOME, 'alice/x\n'))
        self.repo.git('update-ref', 'refs/remotes/origin/main', 'HEAD')
        self.repo.put('b', 'x\n')
        self.assertEqual(self.scan(expect=0), [])
        self.assertEqual(self.scan('--all', expect=1), ['home-folder'])

    def test_base_of_a_foreign_project(self):
        self.repo.put('a', j('old: ', HOME, 'alice/x\n'))
        self.repo.git('branch', 'base')
        self.repo.put('a', j('old: ', HOME, 'alice/x\nnew line\n'))
        self.assertEqual(self.scan('--base', 'base', 'main', expect=0), [])
        self.repo.put('a', j('old: ', HOME, 'alice/x\nnew ', HOME, 'bob/y\n'))
        self.assertEqual(self.scan('--base', 'base', 'main', expect=1), ['home-folder'])

    def test_merge_and_tag(self):
        self.repo.git('checkout', '-q', '-b', 'side')
        self.repo.put('s', j(HOME, 'alice/x\n'))
        self.repo.git('checkout', '-q', 'main')
        self.repo.put('m', 'x\n')
        self.repo.git('merge', '-q', '--no-ff', '-m', 'merge', 'side')
        self.assertEqual(self.scan('main', expect=1), ['home-folder'])
        self.repo.git('tag', '-a', 'v1', '-m', 'built on x7e')
        self.assertEqual(self.scan('main', expect=1), ['home-folder', 'word'])

    # --- things that are not text
    def test_program_and_disk(self):
        self.found('program', b'MZ' + bytes(58) + struct.pack('<I', 64) + b'PE\0\0\x84\x01' + bytes(100), 'a.bin')
        self.found('program', bytes(0x1a) + b'\0\x20' + struct.pack('<I', 0x2b0 + 1024) + bytes(0x2b0 - 0x20 + 1024), 'b.dat')
        self.found('program', b'\0\1\0\0\0\x0c\0\x80\0\3\0\x40' + bytes(200), 'c.ttf')

    def test_known_original_by_checksum(self):
        import hashlib
        data = b'pretend that this is a firmware file' * 9
        with open(self.tmp + '/sums', 'w') as f:
            f.write(hashlib.sha1(data).hexdigest() + '  name\n')
        self.repo.put('x.txt', data)
        self.assertEqual(self.scan('--originals', self.tmp + '/sums', expect=1), ['original'])

    def test_byte_table(self):
        self.found('byte-table', 'x = {' + ', '.join('0x%02x' % (i * 7 & 255) for i in range(3000)) + '}\n', 'a.c')

    def test_archives(self):
        z = io.BytesIO()
        with zipfile.ZipFile(z, 'w', zipfile.ZIP_DEFLATED) as f:
            f.writestr('inner.txt', j(HOME, 'alice\n'))
        self.found('home-folder', z.getvalue(), 'a.zip')
        self.found('home-folder', gzip.compress(j(HOME, 'alice\n').encode()), 'b.gz')

    def test_strings_in_binary_data(self):
        self.found('home-folder', bytes(range(256)) + j(HOME, 'alice/build').encode() + bytes(20), 'a.dat')

    def png(self, text=None, note=None):
        from PIL import Image, ImageDraw, ImageFont, PngImagePlugin
        im = Image.new('RGB', (420, 60), 'white')
        if text:
            ImageDraw.Draw(im).text((10, 15), text, fill='black', font=ImageFont.load_default(24))
        info = PngImagePlugin.PngInfo()
        if note:
            info.add_text('Comment', note)
        b = io.BytesIO()
        im.save(b, 'PNG', pnginfo=info)
        return b.getvalue()

    def test_every_picture_is_shown(self):
        self.found('picture', self.png(), 'a.png')

    def test_picture_note(self):
        self.found('home-folder', self.png(note=j(HOME, 'alice/x')), 'a.png')

    @unittest.skipUnless(shutil.which('tesseract'), 'tesseract is missing')
    def test_picture_text(self):
        self.found('word', self.png('axp98  host X7E  ready'), 'a.png')

    def test_pdf(self):
        text = zlib.compress(b'BT /F1 12 Tf 20 100 Td (' + j(HOME, 'alice/x').encode() + b') Tj ET')
        body, offs = b'%PDF-1.4\n', []
        for i, o in enumerate((b'<</Type/Catalog/Pages 2 0 R>>', b'<</Type/Pages/Kids[3 0 R]/Count 1>>',
                               b'<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>',
                               b'<</Length %d/Filter/FlateDecode>>stream\n' % len(text) + text + b'\nendstream',
                               b'<</Type/Font/Subtype/Type1/BaseFont/Courier>>')):
            offs.append(len(body))
            body += b'%d 0 obj' % (i + 1) + o + b'endobj\n'
        x = len(body)
        body += b'xref\n0 6\n0000000000 65535 f \n' + b''.join(b'%010d 00000 n \n' % o for o in offs)
        body += b'trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n' % x
        self.found('home-folder', body, 'a.pdf')

    # --- titles
    def test_titles(self):
        with open(self.tmp + '/titles', 'w') as f:
            f.write('Moon Garden Saga\nPurple Submarine Story\nGo\n')
        with open(self.tmp + '/allowed', 'w') as f:
            f.write('| Purple Submarine Story | works |\n')
        self.repo.put('a', 'We tried purple submarine story. Go on.\n')
        t = ('--titles', self.tmp + '/titles', '--titles-allowed', self.tmp + '/allowed')
        self.assertEqual(self.scan(*t, expect=0), [])
        self.repo.put('b', 'We tried Moon  Garden Saga.\n')
        self.assertEqual(self.scan(*t, expect=1), ['title'])

    # --- how it reports
    def test_values_are_not_shown(self):
        self.repo.put('a', j('host x7e ', HOME, 'alice/x\n'))
        self.scan(expect=1)
        self.assertNotIn('alice', self.text)
        self.assertNotIn('x7e', self.text.lower())

    def test_allow_list(self):
        self.repo.put('a.png', self.png())
        self.scan(expect=1)
        with open(self.tmp + '/result.json') as f:
            key = json.load(f)['findings'][0]['key']
        with open(self.tmp + '/allow', 'w') as f:
            f.write('picture | a.png | %s | drawn by the test\n' % key)
        self.assertEqual(self.scan('--allow', self.tmp + '/allow', expect=0), [])

    def test_a_private_word_cannot_be_allowed(self):
        with open(self.tmp + '/allow', 'w') as f:
            f.write('word | * | * | no\n')
        p = subprocess.run([sys.executable, SCAN, '--repo', self.repo.dir, '--allow', self.tmp + '/allow'], capture_output=True)
        self.assertEqual(p.returncode, 2)

    def test_what_cannot_be_read_is_not_a_pass(self):
        self.repo.put('a.7z', b'7z\xbc\xaf\x27\x1c' + bytes(40))
        self.scan(expect=77)

    def test_folder(self):
        os.makedirs(self.tmp + '/pack')
        with open(self.tmp + '/pack/x', 'w') as f:
            f.write(j(HOME, 'alice\n'))
        self.assertEqual(self.scan('--folder', self.tmp + '/pack', expect=1), ['home-folder'])


if __name__ == '__main__':
    unittest.main()
