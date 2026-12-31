#!/usr/bin/env python3
"""separation.py - shows that a run of axp98 did not touch the user's own Wine, Proton and file types.

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

  separation.py run [OPTIONS] -- COMMAND...    list before, command, list after, comparison
  separation.py list FILE                      only write the list
  separation.py compare BEFORE AFTER           only compare two lists

  --json FILE       the result, without any name of a file
  --details FILE    the differences with names (private: they can name your games); default: only on the screen
  --programs DIR    folder of axp98's own Wine: afterwards no process may still run from there (may be repeated)
  --read-only       the command sees these folders read only (needs bubblewrap)
  --watch DIR       one more folder

The list has path, kind, size, times (changed, status changed), rights and target of links. The status time cannot be set
by a program, so a file that was changed and got its old time back is found too. A folder that is itself a link, as ~/.wine
often is, is followed; links inside are not. No file is opened, except the small settings files for file types, and the settings of
Steam, CrossOver, Heroic, Lutris and Bottles that say on which disk their Windows folders are.

Programs of yours that run at the same time (Steam, a game) change their own files. Close them, or look at the details.
Exit code: 0 equal, 1 changed or the command failed, 2 wrong use, 77 equal, but not everything was checked: the command
itself ended with 77 (it skipped parts, as the milestone scripts do), or a folder could not be watched.
"""
import argparse, collections, datetime, glob, hashlib, json, os, re, stat, subprocess, sys, tempfile, time


def named_in(pattern, form):
    """folders that settings files name; ${NAME}, $NAME and ~ are filled in"""
    out = []
    for name in sorted(glob.glob(pattern)):
        try:
            with open(name, encoding='utf-8', errors='replace') as f:
                text = f.read()
        except OSError:
            continue
        for value in re.findall(form, text, re.M):
            value = os.path.expanduser(os.path.expandvars(value.strip().strip('"\'')))
            if value.startswith('/'):
                out.append(value)
    return out


def places(extra=()):
    """(name of the place, folder or file, read the content)"""
    home = os.path.expanduser('~')
    data = os.environ.get('XDG_DATA_HOME') or home + '/.local/share'
    conf = os.environ.get('XDG_CONFIG_HOME') or home + '/.config'
    out = [('Wine', home + '/.wine', False)]
    if os.environ.get('WINEPREFIX'):
        out.append(('Wine', os.environ['WINEPREFIX'], False))
    steam = {os.path.realpath(p) for p in (data + '/Steam', home + '/.steam/steam', home + '/.steam/root', home + '/.var/app/com.valvesoftware.Steam/data/Steam')}
    libraries = set(steam)
    for s in steam:
        try:
            with open(s + '/steamapps/libraryfolders.vdf', encoding='utf-8', errors='replace') as f:
                libraries |= {os.path.realpath(p.replace('\\\\', '\\')) for p in re.findall(r'"path"\s+"([^"]+)"', f.read())}
        except OSError:
            pass
    for s in sorted(libraries):
        out += [('Steam and Proton', s + '/steamapps/compatdata', False), ('Steam and Proton', s + '/compatibilitytools.d', False)]
    out += [('Lutris', data + '/lutris', False), ('Lutris', conf + '/lutris', False),
            ('Bottles', data + '/bottles', False), ('Bottles', home + '/.var/app/com.usebottles.bottles', False),
            ('Heroic', conf + '/heroic', False), ('Heroic', home + '/Games/Heroic', False), ('Heroic', home + '/.var/app/com.heroicgameslauncher.hgl', False),
            ('CrossOver', home + '/.cxoffice', False), ('CrossOver', home + '/.cxgames', False)]
    # the Windows folders of these programs can be on any disk; their settings say where
    flat = home + '/.var/app/'
    bottles = (os.environ.get('CX_BOTTLE_PATH') or '').split(':') + (os.environ.get('CX_MANAGED_BOTTLE_PATH') or '').split(':')
    for name in (home + '/.cxoffice/*.conf', '/opt/cxoffice/etc/*.conf'):
        for value in named_in(name, r'^\s*"BottlePath"\s*=\s*"([^"]+)"'):
            bottles += value.split(':')
    out += [('CrossOver', p, False) for p in bottles if p]
    for base in (conf + '/heroic', flat + 'com.heroicgameslauncher.hgl/config/heroic'):
        for name in ('/config.json', '/GamesConfig/*.json'):
            out += [('Heroic', p, False) for p in named_in(base + name, r'"(?:defaultWinePrefixDir|defaultWinePrefix|winePrefix)"\s*:\s*"([^"]+)"')]
    for base in (data + '/lutris', conf + '/lutris', flat + 'net.lutris.Lutris/data/lutris', flat + 'net.lutris.Lutris/config/lutris'):
        out += [('Lutris', p, False) for p in [base] + named_in(base + '/games/*.yml', r'^\s*prefix:\s*(\S.*)$')]
    for base in (data + '/bottles', flat + 'com.usebottles.bottles/data/bottles'):
        out += [('Bottles', p, False) for p in named_in(base + '/data.yml', r'^custom_bottles_path:\s*(\S.*)$')]
    out += [('file types and menu', p, True) for p in (conf + '/mimeapps.list', data + '/applications', data + '/mime', conf + '/menus', data + '/desktop-directories',
            '/etc/binfmt.d', '/usr/lib/binfmt.d', '/proc/sys/fs/binfmt_misc', '/usr/share/mime/packages')]
    return list(dict.fromkeys(out + [('named folder', w, False) for w in extra]))


def split_places(all_places):
    """(places to list, number of places that are left out: / or a folder with the home folder in it would never end)"""
    home = os.path.realpath(os.path.expanduser('~')) + '/'
    good = [p for p in all_places if not home.startswith(os.path.realpath(p[1]).rstrip('/') + '/')]
    return good, len(all_places) - len(good)


def entry(path, content):
    s = os.lstat(path)
    kind = stat.S_IFMT(s.st_mode)
    extra = ''
    if kind == stat.S_IFLNK:
        extra = os.readlink(path)
    elif content and kind == stat.S_IFREG and s.st_size < 1 << 20:
        try:
            with open(path, 'rb') as f:
                extra = hashlib.sha256(f.read()).hexdigest()
        except OSError:
            pass
    times = (0, 0) if path.startswith('/proc/') else (s.st_mtime_ns, s.st_ctime_ns)
    return '%o %d %d %d %s' % (s.st_mode, s.st_size, *times, extra)


def write_list(path, spots):
    """one line for each entry: place, path, state; sorted, so that two lists can be compared without much memory"""
    count = collections.Counter()
    seen = set()
    fd, raw = tempfile.mkstemp(prefix='separation-', dir=os.path.dirname(os.path.abspath(path)))
    with os.fdopen(fd, 'w', encoding='utf-8', errors='surrogateescape') as f:
        def line(place, p, content):
            try:
                state = entry(p, content)
            except OSError as e:
                state = 'not readable: %s' % type(e).__name__
            f.write('%s\t%s\t%s\n' % (place, p.replace('\\', '\\\\').replace('\n', '\\n').replace('\t', '\\t'), state.replace('\n', '\\n').replace('\t', '\\t')))
            count[place] += 1
        for place, top, content in spots:
            if not os.path.lexists(top):
                f.write('%s\t%s\tdoes not exist\n' % (place, top))
                continue
            real = os.path.realpath(top)
            if any((real + '/').startswith(s + '/') for s in seen):
                continue
            seen.add(real)
            if os.path.islink(top):
                line(place, top, content)
            line(place, real, content)
            if os.path.isdir(real):
                for base, dirs, files in os.walk(real):
                    for n in dirs + files:
                        line(place, os.path.join(base, n), content)
    env = dict(os.environ, LC_ALL='C')
    subprocess.run(['sort', '-S', '200M', '-o', path, raw], check=True, env=env)
    os.remove(raw)
    return count


def compare(before, after):
    """{place: {changed, new, gone}}, and lines that name the files"""
    p = subprocess.Popen(['comm', '-3', before, after], stdout=subprocess.PIPE, env=dict(os.environ, LC_ALL='C'))
    old, new = {}, {}
    for raw in p.stdout:
        text = raw.decode('utf-8', 'surrogateescape').rstrip('\n')
        side = new if text.startswith('\t') else old
        place, path, state = text.lstrip('\t').split('\t', 2)
        side[place, path] = state
    if p.wait():
        raise SystemExit('separation: the two lists cannot be compared')
    result, details = collections.defaultdict(collections.Counter), []
    for k in sorted(set(old) | set(new)):
        missing = 'does not exist'
        what = 'new' if k not in old or old[k] == missing else 'gone' if k not in new or new[k] == missing else 'changed'
        result[k[0]][what] += 1
        details.append('%-8s %s: %s\n           before %s\n           after  %s' % (what, *k, old.get(k), new.get(k)))
    return result, details


def running_from(folders):
    """processes whose program lies in one of the folders"""
    folders = [os.path.realpath(f) + '/' for f in folders]
    n = 0
    for pid in filter(str.isdigit, os.listdir('/proc')):
        try:
            exe = os.readlink('/proc/%s/exe' % pid)
            with open('/proc/%s/stat' % pid) as f:
                state = f.read().rsplit(')', 1)[1].split()[0]
        except OSError:
            continue
        n += state != 'Z' and any(exe.startswith(f) for f in folders)
    return n


def main():
    argv, command = sys.argv[1:], []
    if '--' in argv:
        argv, command = argv[:argv.index('--')], argv[argv.index('--') + 1:]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', choices=('run', 'list', 'compare'))
    ap.add_argument('files', nargs='*')
    ap.add_argument('--json')
    ap.add_argument('--details')
    ap.add_argument('--programs', action='append', default=[])
    ap.add_argument('--read-only', action='store_true')
    ap.add_argument('--watch', action='append', default=[])
    a = ap.parse_intermixed_args(argv)
    if {'run': 0, 'list': 1, 'compare': 2}[a.what] != len(a.files) or (a.what == 'run') != bool(command):
        ap.error('wrong number of files, or no command after --')
    # asked once: a command that changes a setting must not change what is compared
    spots, unwatched = split_places(places(a.watch))
    if unwatched:
        print('separation: %d folders are not watched: they have the home folder in them' % unwatched, file=sys.stderr)
    if a.what == 'list':
        print('%d entries' % sum(write_list(a.files[0], spots).values()))
        return 0
    data = {'check': 'separation', 'started': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
    left = 0
    if a.what == 'compare':
        count, code = {}, 0
        diff, details = compare(*a.files)
    else:
        with tempfile.TemporaryDirectory(prefix='separation-') as t:
            start = time.monotonic()
            count = write_list(t + '/before', spots)
            data['seconds_for_one_list'] = round(time.monotonic() - start, 1)
            if a.read_only:
                box = ['bwrap', '--dev-bind', '/', '/']
                for _, p, _ in spots:
                    if os.path.exists(p) and not p.startswith('/proc/'):
                        box += ['--ro-bind', os.path.realpath(p), os.path.realpath(p)]
                command = box + command
            code = subprocess.call(command)
            left = running_from(a.programs) if a.programs else 0
            write_list(t + '/after', spots)
            diff, details = compare(t + '/before', t + '/after')
        data.update(command_exit=code, read_only=a.read_only, left_over_processes=left, places_not_watched=unwatched)
    names = list(dict.fromkeys([p for p, _, _ in spots] + list(diff)))
    data['places'] = [{'place': p, 'entries': count.get(p, 0), **{k: diff.get(p, {}).get(k, 0) for k in ('changed', 'new', 'gone')}} for p in names]
    bad = bool(details) or code not in (0, 77) or left
    data['result'] = 'failed' if bad else 'skipped' if code == 77 or a.what == 'run' and unwatched else 'passed'
    if a.details:
        with open(a.details, 'w', encoding='utf-8', errors='surrogateescape') as f:
            f.write('\n'.join(details) + '\n')
    elif details:
        print('\n'.join(details[:40]).encode('utf-8', 'replace').decode())
    if a.json:
        with open(a.json, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=1)
            f.write('\n')
    print('%s: %s; command %s%s; %d processes left' % ('CHANGED' if details else 'EQUAL', ', '.join('%s %d entries, %d differ' % (
        x['place'], x['entries'], x['changed'] + x['new'] + x['gone']) for x in data['places'] if x['entries'] or x['changed'] + x['new'] + x['gone']), code, ' (parts skipped)' if code == 77 else '', left))
    return {'failed': 1, 'skipped': 77, 'passed': 0}[data['result']]


if __name__ == '__main__':
    sys.exit(main())
