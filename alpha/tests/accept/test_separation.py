#!/usr/bin/env python3
"""Tests of the separation check: every planted change must be found.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""
import json, os, shutil, subprocess, sys, tempfile, unittest

CHECK = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'separation.py')


class SeparationTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix='separation-')
        self.addCleanup(shutil.rmtree, self.home)
        # like on many PCs: ~/.wine is a link to another disk
        os.makedirs(self.home + '/disk/wine/drive_c/windows')
        os.symlink(self.home + '/disk/wine', self.home + '/.wine')
        os.symlink('/', self.home + '/disk/wine/z:')
        self.put('.wine/system.reg', 'one')
        self.put('.wine/drive_c/windows/win.ini', 'two')
        self.put('.config/mimeapps.list', '[Default Applications]\n')
        self.put('.local/share/Steam/steamapps/compatdata/1/pfx/user.reg', 'x')
        self.put('elsewhere', 'not watched')

    def put(self, name, text):
        path = os.path.join(self.home, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            f.write(text)

    def run_check(self, command, expect, *options):
        out = self.home + '/result.json'
        env = {k: v for k, v in os.environ.items() if not k.startswith(('XDG_', 'WINE'))}
        p = subprocess.run([sys.executable, CHECK, 'run', '--json', out, *options, '--', 'sh', '-c', command],
                           env=dict(env, HOME=self.home), capture_output=True, text=True)
        self.assertEqual(p.returncode, expect, p.stdout + p.stderr)
        with open(out) as f:
            self.text = f.read()
        return json.loads(self.text)

    def changed(self, command, place):
        r = self.run_check(command, 1)
        self.assertEqual(r['result'], 'failed')
        self.assertIn(place, [x['place'] for x in r['places'] if x['changed'] + x['new'] + x['gone']], self.text)
        return r

    def test_nothing_changed(self):
        r = self.run_check('echo x > "$HOME/elsewhere"; cat "$HOME/.wine/system.reg"', 0)
        self.assertEqual(r['result'], 'passed')
        self.assertGreater(sum(x['entries'] for x in r['places']), 6)

    def test_new_file_behind_the_link(self):
        self.changed('echo x > "$HOME/.wine/drive_c/new.txt"', 'Wine')

    def test_changed_file(self):
        self.changed('echo longer >> "$HOME/.wine/system.reg"', 'Wine')

    def test_changed_with_the_old_size_and_time(self):
        self.changed('cd "$HOME/.wine"; touch -r system.reg ../t; printf ONE > system.reg; touch -r ../t system.reg', 'Wine')

    def test_deleted_file(self):
        self.changed('rm "$HOME/.local/share/Steam/steamapps/compatdata/1/pfx/user.reg"', 'Steam and Proton')

    def test_file_types(self):
        self.changed('mkdir -p "$HOME/.local/share/applications"; echo x > "$HOME/.local/share/applications/axp98.desktop"', 'file types and menu')

    def test_rights_and_link(self):
        self.changed('chmod 600 "$HOME/.config/mimeapps.list"', 'file types and menu')
        self.changed('ln -sfn /tmp "$HOME/.wine/z:"', 'Wine')

    def test_the_result_names_no_file(self):
        self.changed('echo x > "$HOME/.wine/secret-title.txt"', 'Wine')
        self.assertNotIn('secret-title', self.text)
        self.assertNotIn(self.home, self.text)

    def test_exit_code_of_the_command(self):
        r = self.run_check('exit 5', 1)
        self.assertEqual(r['command_exit'], 5)

    def test_left_over_process(self):
        marker = self.home + '/bin/wineserver'
        os.makedirs(self.home + '/bin')
        shutil.copy('/usr/bin/sleep', marker)
        r = self.run_check('"%s" 30 >/dev/null 2>&1 & echo $! > "$HOME/pid"' % marker, 1, '--programs', self.home + '/bin')
        self.assertEqual(r['left_over_processes'], 1)
        with open(self.home + '/pid') as f:
            os.kill(int(f.read()), 15)

    @unittest.skipUnless(shutil.which('bwrap'), 'bubblewrap is missing')
    def test_read_only(self):
        r = self.run_check('echo x 2>/dev/null > "$HOME/.wine/new" && exit 9; echo x > "$HOME/elsewhere"', 0, '--read-only')
        self.assertTrue(r['read_only'])


if __name__ == '__main__':
    unittest.main()
