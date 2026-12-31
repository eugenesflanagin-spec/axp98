#!/usr/bin/env python3
"""Tests of accept.py and inbox.py that need no Wine and no original program: settings, places of the results, the search
for programs on the user's discs, and the comparison of pictures. The programs in here are made up.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""
import fcntl, json, os, shutil, struct, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ALPHA, I386, ALPHA64 = 0x184, 0x14c, 0x284


def program(machine, version=None, flags=0x103, subsystem=3):
    """the header of a Windows program, with a version when one is given"""
    d = bytearray(1024)
    d[:2] = b'MZ'
    struct.pack_into('<I', d, 60, 64)
    d[64:68] = b'PE\0\0'
    struct.pack_into('<H', d, 68, machine)
    struct.pack_into('<H', d, 64 + 22, flags)
    struct.pack_into('<H', d, 64 + 92, subsystem)
    if version:
        struct.pack_into('<IIII', d, 512, 0xfeef04bd, 0x10000, version[0] << 16 | version[1], version[2] << 16 | version[3])
    return bytes(d)


@unittest.skipUnless(shutil.which('bwrap'), 'bubblewrap is missing')
class AcceptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='accept-')
        self.addCleanup(shutil.rmtree, self.tmp)
        self.judge, self.orig = self.tmp + '/judge', self.tmp + '/orig'
        os.makedirs(self.judge)
        os.makedirs(self.orig)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('AXP98_')}
        self.env.update(AXP98_JUDGE=self.judge, AXP98_PROGRAMS=self.orig)

    def accept(self, *args, here=HERE, **env):
        return subprocess.run([sys.executable, '-B', here + '/accept.py', *args], env=dict(self.env, **env), capture_output=True, text=True)

    def inbox(self, code, m='m07'):
        """runs CODE in the box with inbox.py as "i"; gives what it prints as JSON"""
        start = "import sys, json; sys.argv = ['inbox.py', %r]; sys.path.insert(0, '/accept'); import inbox as i\n" % m
        p = subprocess.run([HERE + '/../box/box.sh', '--work', self.judge, '--ro', HERE + ':/accept', 'python3', '-B', '-c', start + code],
                           env=self.env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout

    def disc(self, name, data):
        path = self.orig + '/' + name
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(data)

    # --- settings
    def test_settings_without_sense(self):
        for name, values in (('AXP98_CLICK_MINUTES', ('0', '-1', 'x', 'nan', 'inf', '0.0')), ('AXP98_THREAD_ROUNDS', ('0', '-3', '2.5', 'x'))):
            for v in values:
                p = self.accept('m07', '--out', self.tmp + '/out', **{name: v})
                self.assertEqual(p.returncode, 2, (name, v, p.stdout, p.stderr))
                self.assertIn(name, p.stderr)
                self.assertNotIn('Traceback', p.stderr)
                self.assertFalse(os.path.exists(self.tmp + '/out/m07.json'))

    def test_settings_with_sense(self):
        # the script fails, because there is no Wine here; but it was started
        p = self.accept('m03', '--out', self.tmp + '/out', AXP98_CLICK_MINUTES='0.5', AXP98_THREAD_ROUNDS='1')
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)

    def test_waits_for_the_lock(self):
        lock, result = self.tmp + '/lock', self.tmp + '/out/m03.json'
        command = [sys.executable, '-B', HERE + '/accept.py', 'm03', '--out', self.tmp + '/out']
        with open(lock, 'w') as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            p = subprocess.Popen(command, env=dict(self.env, AXP98_LOCK=lock), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.addCleanup(p.kill)
            with self.assertRaises(subprocess.TimeoutExpired, msg='it did not wait'):
                p.wait(5)                             # without a lock it ends in about a second here
            self.assertFalse(os.path.exists(result))
        self.assertEqual(p.wait(60), 1)               # started, and failed without Wine
        self.assertTrue(os.path.exists(result))
        with open(lock, 'w') as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)      # given back

    # --- places
    def test_a_trial_leaves_the_real_results_alone(self):
        os.makedirs(self.judge + '/out/m03')
        with open(self.judge + '/out/m03/checks.jsonl', 'w') as f:
            f.write('old\n')
        self.accept('m03', '--out', self.tmp + '/out')
        self.assertTrue(os.path.exists(self.judge + '/out/trial/m03/checks.jsonl'))
        with open(self.judge + '/out/m03/checks.jsonl') as f:
            self.assertEqual(f.read(), 'old\n')

    def test_only_committed_scripts_make_a_stored_result(self):
        repo = self.tmp + '/repo'
        shutil.copytree(HERE, repo + '/accept', ignore=shutil.ignore_patterns('__pycache__', 'out'))
        shutil.copytree(HERE + '/../box', repo + '/box')
        env = dict(GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_SYSTEM='/dev/null', GIT_AUTHOR_NAME='x', GIT_AUTHOR_EMAIL='x@example.com',
                   GIT_COMMITTER_NAME='x', GIT_COMMITTER_EMAIL='x@example.com', PATH=os.environ['PATH'])
        for args in (('init', '-q'), ('add', '-A'), ('commit', '-q', '-m', 'x')):
            subprocess.run(['git', '-C', repo, *args], env=env, check=True, capture_output=True)
        def stored(*args):
            p = self.accept('m03', *args, here=repo + '/accept')
            return p.returncode, p.stderr
        self.assertEqual(stored()[0], 1)              # started, and failed without Wine
        with open(self.judge + '/results/m03.json') as f:
            self.assertRegex(json.load(f)['versions']['judge_commit'], '^[0-9a-f]{40}$')
        for name in ('accept/inbox.py', 'box/box.sh'):
            with open(repo + '/' + name, 'a') as f:
                f.write('# changed\n')
            code, text = stored()
            self.assertEqual(code, 2, text)
            self.assertIn('not committed', text)
            self.assertEqual(stored('--out', self.tmp + '/out')[0], 1)
            with open(self.tmp + '/out/m03.json') as f:
                self.assertIn('with changes', json.load(f)['versions']['judge_commit'])
            subprocess.run(['git', '-C', repo, 'checkout', '-q', '--', '.'], env=env, check=True)

    # --- prepare.sh: Wine from its own history, with the patches of the judged commit
    def test_patches_are_applied_to_the_unchanged_wine(self):
        env = dict(GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_SYSTEM='/dev/null', GIT_AUTHOR_NAME='x', GIT_AUTHOR_EMAIL='x@example.com',
                   GIT_COMMITTER_NAME='x', GIT_COMMITTER_EMAIL='x@example.com', PATH=os.environ['PATH'])
        wine, axp98, patches = self.tmp + '/wine', self.tmp + '/axp98', 'alpha/wine/patches/'

        def write(repo, name, text):
            os.makedirs(os.path.dirname(repo + '/' + name), exist_ok=True)
            with open(repo + '/' + name, 'w') as f:
                f.write(text)

        def git(repo, *args):
            return subprocess.run(['git', '-C', repo, *args], env=env, check=True, capture_output=True, text=True).stdout.strip()

        def commit(repo):
            git(repo, 'add', '-A')
            git(repo, 'commit', '-q', '-m', 'x')
            return git(repo, 'rev-parse', 'HEAD')

        def prepare(**more):
            p = subprocess.run(['bash', HERE + '/prepare.sh', 'export'], capture_output=True, text=True,
                               env=dict(self.env, AXP98_WINE_GIT=wine, AXP98_GIT=axp98, AXP98_TOOLCHAIN=self.tmp, **more))
            return p.returncode, p.stdout + p.stderr

        def source():
            with open(self.judge + '/src/file') as f:
                return f.read()

        for name, text in (('VERSION', 'Wine version 1.0-rc1\n'), ('file', 'a\n'), ('configure.ac', 'AC_INIT([x], [1])\nAC_OUTPUT\n'),
                           ('tools/make_requests', '1;\n')):
            write(wine, name, text)
        os.makedirs(axp98)
        for repo in (wine, axp98):
            git(repo, 'init', '-q')
        first = commit(wine)
        write(wine, 'file', 'b\n')                    # what the user did to his copy since then does not matter
        changed = commit(wine)
        shutil.copytree(HERE + '/../../wine', axp98 + '/alpha/wine', ignore=shutil.ignore_patterns('patches', '__pycache__'))
        write(axp98, 'alpha/wine/WINE_VERSION', 'wine-1.0-rc1 %s\n' % first)
        write(axp98, 'alpha/wine/series', 'one.patch\n')
        write(axp98, patches + 'one.patch', '--- a/file\n+++ b/file\n@@ -1 +1 @@\n-a\n+patched\n')
        commit(axp98)
        code, text = prepare()
        self.assertEqual(code, 0, text)
        self.assertEqual(source(), 'patched\n')
        self.assertTrue(os.path.exists(self.judge + '/src/configure'))
        # an old build is kept only as long as the patches are the same
        os.makedirs(self.judge + '/build-wine')
        self.assertEqual(prepare()[0], 0)
        self.assertTrue(os.path.exists(self.judge + '/build-wine'))
        write(axp98, patches + 'one.patch', '--- a/file\n+++ b/file\n@@ -1 +1 @@\n-a\n+better\n')
        commit(axp98)
        self.assertEqual(prepare()[0], 0)
        self.assertEqual(source(), 'better\n')
        self.assertFalse(os.path.exists(self.judge + '/build-wine'))
        # a commit of a developer's own tree is taken as it is
        self.assertEqual(prepare(AXP98_WINE_REF=changed)[0], 0)
        self.assertEqual(source(), 'b\n')
        # a patch that does not fit, and a Wine without this version
        write(axp98, patches + 'one.patch', '--- a/file\n+++ b/file\n@@ -1 +1 @@\n-c\n+d\n')
        commit(axp98)
        code, text = prepare()
        self.assertEqual(code, 1)
        self.assertIn('log-patches', text)
        self.assertFalse(os.path.exists(self.judge + '/WINE_COMMIT'))
        write(axp98, 'alpha/wine/WINE_VERSION', 'wine-1.0-rc1 %s\n' % ('0' * 40))
        commit(axp98)
        code, text = prepare()
        self.assertEqual(code, 1)
        self.assertIn('does not have wine-1.0-rc1', text)

    # --- the user's discs: folders with any name
    def test_resource_kit_in_any_folder(self):
        self.disc('my discs/one/alpha/filebat/cat.exe', program(ALPHA))
        self.disc('my discs/one/i386/filebat/wc.exe', program(I386))
        self.disc('b/ALPHA/FILEBAT/WC.EXE', program(ALPHA))
        self.disc('b/ALPHA/OTHER/SLEEP.EXE', program(ALPHA))
        self.disc('b/ALPHA/COMPDIAG/WAIT.EXE', program(ALPHA64))
        r = json.loads(self.inbox("i.resource_kit(); import os\nprint(json.dumps({n: os.path.exists(i.KIT + n) and i.machine(i.KIT + n) for n in "
                                  "('/FILEBAT/CAT.EXE', '/FILEBAT/WC.EXE', '/FILEBAT/SLEEP.EXE', '/COMPDIAG/WAIT.EXE')}))"))
        self.assertEqual(r, {'/FILEBAT/CAT.EXE': ALPHA, '/FILEBAT/WC.EXE': ALPHA, '/FILEBAT/SLEEP.EXE': False, '/COMPDIAG/WAIT.EXE': False})

    def test_winver_of_windows_2000_is_known_by_its_version(self):
        self.assertEqual(json.loads(self.inbox('print(json.dumps(i.winver_2000()))')), None)
        self.disc('a/winver.exe', program(ALPHA, (4, 0, 1381, 1)))
        self.disc('b/winver.exe', program(I386, (5, 0, 2195, 1)))
        self.assertEqual(json.loads(self.inbox('print(json.dumps(i.winver_2000()))')), None)
        self.disc('c/x/WinVer.exe', program(ALPHA, (5, 0, 2000, 1)))
        self.disc('d/unpacked/winver.exe', program(ALPHA, (5, 0, 2100, 1)))
        self.assertEqual(json.loads(self.inbox('print(json.dumps(i.winver_2000()))')), '/orig/d/unpacked/winver.exe')

    def test_programs_without_relocations_on_every_disc(self):
        self.disc('a/one.exe', program(ALPHA))
        self.disc('z/deep/er/two.EXE', program(ALPHA, subsystem=2))
        self.disc('z/movable.exe', program(ALPHA, flags=0x102))
        self.disc('z/driver.exe', program(ALPHA, subsystem=1))
        self.disc('z/other.exe', program(I386))
        self.disc('z/short.exe', b'MZ')
        self.disc('z/text.exe', b'no program')
        self.assertEqual(json.loads(self.inbox('print(json.dumps(i.fixed_programs()))')), ['/orig/a/one.exe', '/orig/z/deep/er/two.EXE'])

    def test_no_folder_name_of_a_disc_is_in_the_scripts(self):
        with open(HERE + '/inbox.py') as f:
            text = f.read()
        self.assertNotRegex(text, r"/orig/\w|'(?:extracted|expanded)/")

    # --- pictures
    def test_frames_of_winmine(self):
        code = """
from PIL import Image
grey, light, white = (128,) * 3, (192,) * 3, (255,) * 3
base = Image.new('RGB', (148, 210), light)
good = i.winmine_frames(base, 'level1')
# as measured in the pictures of both programs: colour of the Alpha program where the i386 one has another
for level, width, points in (('level1', 148, {(88, 34): 128, (147, 34): 128, (88, 40): 192, (133, 35): 192, (133, 57): 192, (88, 58): 192, (118, 58): 128, (134, 58): 255, (147, 58): 255, (89, 59): 128, (118, 59): 128}),
                             ('level2', 276, {(152, 34): 128, (275, 34): 128, (152, 40): 192, (261, 35): 192, (261, 57): 192, (246, 58): 128, (262, 58): 255, (275, 58): 255, (153, 59): 128, (246, 59): 128})):
    im = i.winmine_frames(Image.new('RGB', (width, 210), (7, 7, 7)), level)
    assert all(im.getpixel(p) == (c,) * 3 for p, c in points.items()), level
    assert im.getpixel((points and min(points)[0], 59)) == (7, 7, 7) and im.getpixel((5, 5)) == (7, 7, 7), level
out = [i.differ(good, base)[:2], i.frames_right(good, base, 'level1')[0], i.frames_right(base, base, 'level1')[0], i.frames_right(None, base, 'level1')[0]]
for x, y in ((90, 40), (147, 34), (5, 5), (100, 100)):
    bad = good.copy(); bad.putpixel((x, y), (1, 2, 3)); out.append(i.frames_right(bad, base, 'level1')[0])
moved = good.copy(); moved.putpixel((147, 34), light); moved.putpixel((120, 40), grey); out.append(i.frames_right(moved, base, 'level1')[0])
out.append(i.frames_right(good, good, 'level1')[0])
print(json.dumps(out))"""
        r = json.loads(self.inbox(code))
        self.assertEqual(r[1:4], [True, False, False])
        self.assertEqual(r[4:], [False] * 6, 'one wrong pixel anywhere, the same number of pixels at another place, or the Alpha picture beside itself')
        self.assertGreater(r[0][0], 90)


if __name__ == '__main__':
    unittest.main()
