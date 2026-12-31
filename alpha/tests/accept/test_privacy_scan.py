#!/usr/bin/env python3
"""Tests of the privacy scan: one planted example of every kind must be found, and look-alikes must not be.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

The planted texts are put together while the test runs, so that this file itself passes the scan.
"""
import gzip, io, json, os, shutil, struct, subprocess, sys, tarfile, tempfile, unittest, zipfile, zlib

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

    def scan(self, *args, words=True, expect=None, user=None):
        out = self.tmp + '/result.json'
        cmd = [sys.executable, SCAN, '--repo', self.repo.dir, '--json', out]
        env = dict(os.environ)
        if user:                                      # as if the user of this PC had this name
            env.update(USER=user, LOGNAME=user, HOME='/nowhere/' + user)
        else:
            cmd.append('--no-this-pc')
        if words:
            cmd += ['--words', self.words]
        p = subprocess.run(cmd + list(args), capture_output=True, text=True, env=env)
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

    def test_files_of_our_own_tests_in_a_made_up_home_folder(self):
        self.clean(j('write(tmp + "', HOME, 'secret-home", "x"); write(tmp + "', HOME, 'probe.exe", X); ', HOME, 'probe.exe/x\n'))
        for n, name in enumerate(('secret-homer', 'secret-home.bak', 'secret', 'probe', 'probe.exe2', 'probe-exe', 'my-probe.exe', 'probexexe')):
            self.found('home-folder', j('cd ', HOME, name, '/src\n'), 'f%d' % n)
            self.repo.git('reset', '-q', '--hard', 'HEAD~1')

    # --- text
    def test_home_folder(self):
        self.found('home-folder', j('cd ', HOME, 'alice/src\n'))

    def test_home_folder_of_other_systems(self):
        for n, t in enumerate((j('/Us', 'ers/alice/x'), j('C:\\Us', 'ers\\alice\\x'), j('/run/me', 'dia/alice/DISK/x'))):
            self.found('home-folder', t, 'f%d' % n)

    def test_home_folder_as_wine_shows_it(self):
        for n, t in enumerate((j('Z:\\ho', 'me\\alice\\x.exe'), j('"Z:\\\\ho', 'me\\\\alice\\\\x.exe"'), j('z:\\HO', 'ME\\ALICE\\X.EXE'), j('Z:/ho', 'me/alice/x.exe'),
                               j('{"path": "\\/ho', 'me\\/alice"}'), j('\\\\?\\unix\\ho', 'me\\alice\\x'))):
            self.found('home-folder', t, 'f%d' % n)

    def test_home_folder_without_the_first_slash(self):
        for n, t in enumerate((j('tar: ho', 'me/alice/src/a.c'), j('cd ~al', 'ice/src'), j('PATH=~al', 'ice/bin:/bin'))):
            self.found('home-folder', t, 'f%d' % n)

    def test_what_only_looks_like_a_home_folder(self):
        self.clean(j('Z:\\ho', 'me\\axp98\\x; Z:\\\\ho', 'me\\\\YOU\\\\x; ho', 'me/axp98/x\n'))
        self.clean('keys: Home/End/PgUp, the home/end keys; y = ~mask/2; $0 =~s/a/b/; 1.0~rc1/x; HEAD~2/x; https://example.org/~smith/alpha.html\n', 'b')

    def test_the_users_own_everyday_name(self):
        # a name such as "guest" is not looked for alone, but it is in "~guest" and in a path
        for n, t in enumerate((j('cd ~gue', 'st'), j('see ho', 'me/guest'), j('http://pc/~gue', 'st/'), j('ho', 'me\\guest'))):
            self.found('home-folder', t, 'f%d' % n, user='guest')

    def test_the_users_own_everyday_name_alone_is_no_finding(self):
        self.repo.put('a', 'the guest ~ guest; home guest; ~guests\n')
        self.assertEqual(self.scan(user='guest', expect=0), [])

    def test_home_folder_in_a_package(self):
        os.makedirs(self.tmp + j('/pack/ho', 'me/alice/bin'))
        for n in 'abc':
            with open(self.tmp + j('/pack/ho', 'me/alice/bin/') + n, 'w') as f:
                f.write('x\n')
        self.assertEqual(self.scan('--folder', self.tmp + '/pack', expect=1), ['home-folder'])
        self.assertEqual(self.text.count('"rule"'), 1, 'one finding for the folder, not one for each file')
        self.assertNotIn('alice', self.text)

    def test_home_folder_in_an_archive_or_repository(self):
        t = io.BytesIO()
        with tarfile.open(fileobj=t, mode='w:gz') as f:
            i = tarfile.TarInfo(j('ho', 'me/alice'))
            i.type = tarfile.DIRTYPE
            f.addfile(i)
        self.found('home-folder', t.getvalue(), 'a.tgz')
        self.found('home-folder', 'x\n', j('ho', 'me/alice/x'))

    def test_link_in_an_archive(self):
        t = io.BytesIO()
        with tarfile.open(fileobj=t, mode='w') as f:
            i = tarfile.TarInfo('link')
            i.type, i.linkname = tarfile.SYMTYPE, j(HOME, 'alice/x')
            f.addfile(i)
        self.found('home-folder', t.getvalue(), 'b.tar')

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

    def test_computer_name_in_a_network_or_windows_path(self):
        # a backslash before the name makes it look like the character code \\x7e
        for n, t in enumerate(('net use \\\\x7e\\share\n', 'net use \\\\X7E\\share\n', 'C:\\x7e\\file.txt\n', 'C:\\\\x7e\\\\file.txt\n', 'C:\\x7e_files\\a\n',
                               'smb "\\\\\\\\x7e"\n', 'D:\\data\\old\\x7e\\a\n')):
            self.found('word', t, 'f%d' % n)

    def test_name_or_character_code_is_shown_to_a_person(self):
        for n, t in enumerate(('backup\\x7e\\notes\n', 'see \\x7e\\share\n', 'view \\\\x7e now\n', '&#x7e.local\n', 'old\\x7e_files\n', '(\\x7e_files)\n')):
            self.found('word-part', t, 'f%d' % n)

    def test_character_codes_stay_clean(self):
        self.clean('a = "\\x7e"; b = \'\\x7e\\x41\'; c = "\\x41\\x7e\\n"; d = [\\x7e\\s]; e = "\\x7e\\0"; f = r"\\x7e\\["; g = "\\x7eabc"; &#x7e;\n')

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

    def test_who_made_a_tag(self):
        self.repo.git('tag', '-a', 'v1', '-m', 'release')
        self.assertEqual(self.scan('main', expect=0), [])
        self.repo.git('tag', '-a', 'v2', '-m', 'release', who=('Private Person', 'private' + '@example.com'))
        self.assertEqual(self.scan('main', expect=1), ['identity'])
        self.assertNotIn('Private Person', self.text)
        self.repo.git('tag', '-d', 'v2')
        self.repo.git('tag', '-a', 'v3', '-m', 'release', who=(ME[0], 'alice' + '@example.com'))
        self.assertEqual(self.scan('main', expect=1), ['identity'])

    def test_a_new_tag_on_a_public_commit(self):
        # the usual order: the commits are pushed first, and the release gets its tag afterwards
        self.repo.git('update-ref', 'refs/remotes/origin/main', 'HEAD')
        self.repo.git('tag', '-a', 'v1', '-m', 'release', who=('Private Person', 'private' + '@example.com'))
        self.assertEqual(self.scan('main', expect=1), ['identity'])

    def test_a_tag_on_a_tag(self):
        self.repo.git('tag', '-a', 'v1', '-m', 'release', who=('Private Person', 'private' + '@example.com'))
        self.repo.git('tag', '-a', 'v2', '-m', 'again', 'v1')
        self.repo.git('tag', '-d', 'v1')
        self.assertEqual(self.scan('main', expect=1), ['identity'])

    def test_tags_of_a_foreign_project_are_not_ours(self):
        self.repo.git('tag', '-a', 'theirs', '-m', 'release', who=('Somebody', 'somebody' + '@example.com'))
        self.repo.put('a', 'x\n')
        self.assertEqual(self.scan('--base', 'theirs^{}', 'main', expect=0), [])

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

    def titles(self, text, expect, name='a', lines='Moon Garden Saga\nXarnut\nFoo\nCrystalline\nStar Boat 7\n\u6708\u306e\u5ead\u7269\u8a9e\n\u6708\u5ead\u8a18\nGo\n', allowed='', **kw):
        with open(self.tmp + '/titles', 'w', encoding='utf-8') as f:
            f.write(lines)
        with open(self.tmp + '/allowed', 'w', encoding='utf-8') as f:
            f.write(allowed)
        self.repo.put(name, text)
        rules = self.scan('--titles', self.tmp + '/titles', '--titles-allowed', self.tmp + '/allowed', expect=1 if expect else 0)
        self.assertEqual(rules, expect, (text, self.text))

    def test_title_written_together(self):
        for n, t in enumerate(('MoonGardenSaga.d88', 'moongardensaga', 'MOON_GARDEN_SAGA2.hdi', 'StarBoat7', 'star-boat-7', 'the CrystallineDisk', 'Moon\nGarden Saga')):
            self.titles(t + '\n', ['title'], 'f%d' % n)
            self.repo.git('reset', '-q', '--hard', 'HEAD~1')

    def test_title_in_a_file_name(self):
        self.titles('x\n', ['title'], 'tests/MoonGardenSaga.txt')

    def test_japanese_title_in_a_sentence(self):
        for n, t in enumerate(('\u4eca\u65e5\u306f\u6708\u306e\u5ead\u7269\u8a9e\u3092\u8d77\u52d5\u3057\u305f', '\u300c\u6708\u306e\u5ead\u7269\u8a9e\u300d', '\u6708\u306e \u5ead\u7269\u8a9e')):
            self.titles(t + '\n', ['title'], 'f%d' % n)
            self.repo.git('reset', '-q', '--hard', 'HEAD~1')

    def test_japanese_title_in_narrow_letters(self):
        # half-width and full-width katakana are the same title, also with a voiced sound mark
        self.titles('x \uff76\uff9e\uff70\uff83\uff9e\uff9d\uff8b\uff70\uff9b\uff70 y\n', ['title'], lines='\u30ac\u30fc\u30c7\u30f3\u30d2\u30fc\u30ed\u30fc\n')

    def test_short_title_is_shown_to_a_person(self):
        for n, t in enumerate(('we tested Xarnut today', 'XARNUT.D88', '\u6708\u5ead\u8a18\u3092\u8d77\u52d5')):
            self.titles(t + '\n', ['title-word'], 'f%d' % n)
            self.repo.git('reset', '-q', '--hard', 'HEAD~1')
        self.assertIn('"titles too short": 1', self.text)            # "Go": said openly, not left out in silence
        self.assertIn('1 titles are too short', self.text)

    def test_short_title_of_two_words_written_together(self):
        lines = 'Be Gone\n'
        self.titles('Be gone, he said\n', ['title'], lines=lines)
        self.repo.git('reset', '-q', '--hard', 'HEAD~1')
        self.titles('begone; be[gone]\n', ['title-word'], lines=lines)
        self.titles('begone\n', [], lines=lines, allowed='begone')
        self.titles('Be Gone, begone\n', ['title'], lines=lines, allowed='begone')

    def test_title_over_two_values(self):
        self.titles('{"Moon", "Garden": "saga"}\n', ['title-word'])

    def test_a_longer_title_does_not_hide_an_allowed_one(self):
        lines = 'Moon Garden\nMoon Garden 2\n'
        self.titles('Moon Garden 2, Moon Garden\n', [], lines=lines, allowed='Moon Garden 2')

    def test_what_is_no_title(self):
        self.titles('f.oo, fo o, xar nut, Go on. Xarnuts, a star boat 70, \u6b63\u6708\u5ead\u8a18\u9332, moon garden\n', [])

    def test_allowed_titles_in_any_spelling(self):
        self.titles('MoonGardenSaga and Xarnut\n', [], allowed='| Moon Garden Saga | works |\n| Xarnut | works |\n')

    def test_line_of_a_title_after_narrow_letters(self):
        # one letter becomes four, two letters become one: the place must still be that of the text in the file
        self.titles('\n' + '\u337f' * 20 + '\nMoon Garden Saga\n' + '\n' * 90, ['title'], 'a')
        self.assertIn('line 3', self.text)
        self.repo.git('reset', '-q', '--hard', 'HEAD~1')
        self.titles('\uff76\uff9e' * 60 + '\n' * 40 + 'Moon Garden Saga\n', ['title'], 'b')
        self.assertIn('line 41', self.text)

    # --- how it reports
    def test_values_are_not_shown(self):
        self.repo.put('a', j('host x7e ', HOME, 'alice/x\n'))
        self.scan(expect=1)
        self.assertNotIn('alice', self.text)
        self.assertNotIn('x7e', self.text.lower())

    def test_no_new_commit_is_not_a_pass(self):
        # "privacy_scan.py main" after main was pushed: nothing is read, so nothing can be said
        public = self.tmp + '/public'
        self.repo.put('a', j('cd ', HOME, 'alice/src\n'))
        self.repo.git('clone', '-q', '--bare', '.', public)
        self.repo.git('remote', 'add', 'origin', public)
        self.repo.git('fetch', '-q', 'origin')
        for args in (['main'], [], ['--base', 'HEAD', 'main']):
            self.assertEqual(self.scan(*args, expect=77), [])
            self.assertIn('no new commits', self.text)
            self.assertNotIn('CLEAN', self.text)
        self.assertEqual(self.scan('--all', 'main', expect=1), ['home-folder'])
        self.repo.put('b', 'more\n')
        self.assertEqual(self.scan('main', expect=0), [])

    def test_public_list_of_allowed_findings(self):
        # every line has a reason, and the file that it names is there
        with open(os.path.join(HERE, 'privacy-allow.txt')) as f:
            lines = [x.split('|') for x in f if x.strip() and not x.startswith('#')]
        self.assertTrue(lines)
        for line in lines:
            self.assertEqual(len(line), 4, line)
            self.assertTrue(line[3].strip(), line)
            self.assertTrue(os.path.isfile(os.path.join(HERE, '../../..', line[1].strip())), line)

    def test_allow_list(self):
        self.repo.put('a.png', self.png())
        self.scan(expect=1)
        with open(self.tmp + '/result.json') as f:
            key = json.load(f)['findings'][0]['key']
        with open(self.tmp + '/allow', 'w') as f:
            f.write('picture | a.png | %s | drawn by the test\n' % key)
        self.assertEqual(self.scan('--allow', self.tmp + '/allow', expect=0), [])

    def test_unsure_words_are_allowed_in_a_private_file_only(self):
        self.repo.put('a', 'backup\\x7e\\notes\n')
        self.assertEqual(self.scan(expect=1), ['word-part'])
        with open(self.tmp + '/result.json') as f:
            key = json.load(f)['findings'][0]['key']
        line = 'word-part | a | %s | a character code\n' % key
        with open(self.tmp + '/allow', 'w') as f:
            f.write(line)
        self.assertEqual(self.scan('--allow', self.tmp + '/allow', expect=0), [])
        # the key of a short word can be guessed, so it must not stand in the public file beside the script
        copy = self.tmp + '/copy'
        os.makedirs(copy)
        shutil.copy(SCAN, copy)
        with open(copy + '/privacy-allow.txt', 'w') as f:
            f.write(line)
        p = subprocess.run([sys.executable, copy + '/privacy_scan.py', '--repo', self.repo.dir], capture_output=True, text=True)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)

    def test_wrong_use_is_not_a_finding(self):
        gone = self.tmp + '/not-there'
        for args in (('--words', gone), ('--titles', gone), ('--titles', self.words, '--titles-allowed', gone), ('--originals', gone), ('--allow', gone),
                     ('--folder', gone), ('--words', self.tmp), ('--json', gone + '/x'), ('no-such-branch',), ('--repo', gone)):
            p = subprocess.run([sys.executable, SCAN, '--repo', self.repo.dir, '--no-this-pc', *args], capture_output=True, text=True)
            self.assertEqual(p.returncode, 2, (args, p.stdout, p.stderr))
            self.assertNotIn('Traceback', p.stderr, args)
            self.assertIn('privacy_scan: ', p.stderr, args)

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
