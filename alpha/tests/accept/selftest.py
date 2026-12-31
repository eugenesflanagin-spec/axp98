#!/usr/bin/env python3
"""selftest.py [MILESTONE...] - tests the milestone scripts: a planted fault must be reported, a missing program skipped.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

Needs what the milestones need (README.md). For every planted fault the script has to end with 1, and exactly the named
checks have to fail. Without the user's programs it has to end with 77, or with 1 where our own part fails. All runs are
trials: the stored results and their pictures stay as they are. AXP98_CLICK_MINUTES=0.2 makes it shorter.
"""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LINES = {'m07.winmine.start.lines', 'm07.winmine.level2.lines', 'm07.winmine.level1-again.lines'}
# milestone, planted fault, checks that must fail (no others may), what was planted
PLANTS = (
    ('m00', 'engine', {'m00.cat1', 'm00.cat2'}, 'axprun gets another program than cat'),
    ('m03', 'exit-code', {'m03.nt1'}, 'one instruction of the program changed: exit code 43'),
    ('m04', 'program', {'m04.cat', 'm04.cat-stdin'}, 'Wine gets another program than cat'),
    ('m05', 'answer', {'m05.alpha.answer', 'm05.i386.answer'}, 'the button No is pressed'),
    ('m04', 'base', {'m04.base'}, 'a program whose header asks for an address that it cannot have'),
    ('m07', 'wrong-machine', {'m07.winver.machine', 'm07.winmine.machine', *LINES}, 'the i386 programs run in place of the Alpha programs'),
    ('m07', 'wrong-reference', {'m07.winver.machine-i386', 'm07.winmine.machine-i386', *LINES}, 'the Alpha programs are compared with themselves'),
    ('m07', 'strip', LINES, 'one wrong pixel beside the smiley'),
    ('m07', 'picture', {'m07.winver.start.equal', 'm07.winmine.start.equal', 'm07.winmine.level2.equal', 'm07.winmine.level1-again.equal'}, '100 pixels of each picture changed'),
    ('m09', 'threads', {'m09.thr.alpha'}, 'one thread forgets one step'),
)
bad = 0


def report(ok, text):
    global bad
    bad += not ok
    print('%s %s' % ('PASS' if ok else 'FAIL', text), flush=True)


def run(m, *args, **env):
    with tempfile.TemporaryDirectory(prefix='selftest-') as t:
        p = subprocess.run([HERE + '/%s.sh' % m, '--out', t, *args], capture_output=True, text=True, env=dict(os.environ, **env))
        try:
            with open('%s/%s.json' % (t, m)) as f:
                return p.returncode, json.load(f)
        except OSError:
            print(p.stdout[-2000:], p.stderr[-2000:])
            return p.returncode, {'checks': [], 'result': None}


wanted = sys.argv[1:]
known = {}
for m, plant, expected, what in PLANTS:
    if wanted and m not in wanted:
        continue
    # which checks fail without a planted fault? They do not count here.
    if m not in known:
        code, r = run(m)
        known[m] = {c['id'] for c in r['checks'] if c['result'] == 'failed'}
        print('     %s without a planted fault -> exit %d, %s%s' % (
            m, code, r.get('counts'), ', failed: ' + ', '.join(sorted(known[m])) if known[m] else ''), flush=True)
    code, r = run(m, '--plant', plant)
    failed = {c['id'] for c in r['checks'] if c['result'] == 'failed'} - known[m]
    report(code == 1 and r['result'] == 'failed' and failed == expected, '%s, planted: %s -> exit %d, failed: %s%s' % (
        m, what, code, ', '.join(sorted(failed)) or 'nothing', '' if failed == expected else '; expected: ' + ', '.join(sorted(expected))))
if not wanted or 'm04' in wanted:
    with tempfile.TemporaryDirectory(prefix='selftest-') as empty:
        code, r = run('m04', AXP98_PROGRAMS=empty)
        state = {c['id']: c['result'] for c in r['checks']}
        report(code == 77 and all(state.get(k) == 'skipped' for k in ('m04.cat', 'm04.wc', 'm04.sleep', 'm04.wait', 'm04.builder')),
               'm04 without original programs -> exit %d, %s' % (code, r.get('counts')))
if not wanted or 'script' in wanted:
    # a script that breaks off is a failure, also when all checks up to there passed
    code, r = run('m03', '--plant', 'break-off')
    report(code == 1 and any(c['id'] == 'm03.script' for c in r['checks']), 'm03 that breaks off -> exit %d' % code)
print('selftest: %s' % ('all right' if not bad else '%d wrong' % bad))
sys.exit(bad > 0)
