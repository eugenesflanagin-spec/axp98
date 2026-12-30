#!/usr/bin/env python3
"""accept.py MILESTONE [--out DIR] [--plant NAME] - runs one milestone in the closed box and writes MILESTONE.json.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

Usually started as m03.sh, m04.sh, ... See README.md for the settings, the format and the meaning of the exit code:
0 passed, 1 failed, 77 skipped (nothing failed, but the milestone is not shown completely).
"""
import argparse, datetime, json, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
TITLES = {'m00': 'Interfaces are frozen, the engine is tested', 'm03': 'The real Alpha DLLs start a program', 'm04': 'Original console programs in Wine',
          'm05': 'Our own window', 'm07': 'First original windows', 'm08': 'Everyday programs', 'm09': 'Exceptions, threads, all cores'}


def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('milestone', choices=sorted(TITLES))
    ap.add_argument('--out', help='folder for MILESTONE.json (default: $AXP98_JUDGE/results)')
    ap.add_argument('--plant', default='', help='a planted fault, for selftest.py')
    a = ap.parse_args()
    judge = os.environ.get('AXP98_JUDGE')
    if not judge or not os.path.isdir(judge):
        print('accept: AXP98_JUDGE must name the folder that prepare.sh has filled', file=sys.stderr)
        return 2
    out = a.out or judge + '/results'
    os.makedirs(out, exist_ok=True)
    m = a.milestone
    log = '%s/out/%s/checks.jsonl' % (judge, m)
    if os.path.exists(log):
        os.remove(log)                               # an old result must never be taken for a new one
    target = '%s/%s.json' % (out, m)
    if os.path.exists(target):
        os.remove(target)

    box = [HERE + '/../box/box.sh', '--work', judge, '--ro', HERE + ':/accept']
    for name in ('AXP98_CLICK_MINUTES', 'AXP98_THREAD_ROUNDS'):
        if os.environ.get(name):
            box += ['--env', '%s=%s' % (name, os.environ[name])]
    if a.plant:
        box += ['--env', 'AXP98_PLANT=' + a.plant]
    started = datetime.datetime.now(datetime.timezone.utc)
    t = time.monotonic()
    code = subprocess.call(box + ['python3', '-B', '/accept/inbox.py', m], stdin=subprocess.DEVNULL)
    seconds = round(time.monotonic() - t, 1)

    checks, values, inputs, complete = [], {}, [], False
    for line in (read(log) or '').splitlines():
        r = json.loads(line)
        if 'result' in r:
            checks.append({k: v for k, v in r.items() if v not in (None, '')})
        elif 'value' in r:
            values[r['value']] = {'number': r['number'], 'unit': r['unit']} if r['unit'] else {'number': r['number']}
        elif 'input' in r:
            inputs.append({'name': r['input'], 'sha256': r['sha256'], 'size': r['size'], 'machine': r['machine']})
        elif r.get('end'):
            complete = True
    if not complete:
        checks.append({'id': m + '.script', 'text': 'the script came to its end', 'result': 'failed', 'detail': 'it ended early with code %d' % code})
    n = {k: sum(c['result'] == k for c in checks) for k in ('passed', 'failed', 'skipped')}
    result = 'failed' if n['failed'] or not n['passed'] and not n['skipped'] else 'skipped' if n['skipped'] else 'passed'
    data = {
        'milestone': m.upper().replace('M0', 'M'), 'title': TITLES[m], 'result': result,
        'exit': {'passed': 0, 'failed': 1, 'skipped': 77}[result], 'counts': n,
        'started': started.strftime('%Y-%m-%dT%H:%M:%SZ'), 'seconds': seconds,
        'versions': {'wine_commit': read(judge + '/WINE_COMMIT'), 'axp98_commit': read(judge + '/AXP_COMMIT'),
                     'judge_commit': git('rev-parse', 'HEAD') + ('' if not git('status', '--porcelain', '--', HERE) else ' with changes'),
                     'wine_version': version(judge + '/src/VERSION'), 'kernel': re.sub(r'^(\d+\.\d+).*', r'\1', os.uname().release),
                     'processors': os.cpu_count()},
        'place': 'closed box; private screen Xvfb with metacity where a window is needed; drawn in software',
        'values': values, 'inputs': inputs, 'checks': checks}
    if a.plant:
        data['planted_fault'] = a.plant
    with open(target, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write('\n')
    print('%s: %s, %d passed, %d failed, %d skipped, %.0f s -> %s' % (data['milestone'], result.upper(), n['passed'], n['failed'], n['skipped'], seconds, os.path.basename(target)))
    return data['exit']


def git(*args):
    p = subprocess.run(['git', '-C', HERE, *args], capture_output=True, text=True)
    return p.stdout.strip()


def version(path):
    return (read(path) or '').replace('Wine version ', '') or None


if __name__ == '__main__':
    sys.exit(main())
