#!/usr/bin/env python3
"""inbox.py MILESTONE: the part of a milestone script that runs in the closed box (see accept.py).

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

/work is the judge's folder, /accept this folder, /orig the user's own Alpha programs: the files of the discs, unpacked
into folders with any name. Each check is one JSON line in /work/out/MILESTONE/checks.jsonl (a trial: /work/out/trial/...).
Pictures stay in that folder; they show programs of others and are not published.
"""
import hashlib, json, os, random, re, shutil, struct, subprocess, sys, tempfile, time

M = sys.argv[1]
OUT = '/work/out/' + ('trial/' if os.environ.get('AXP98_TRIAL') else '') + M
PLANT = os.environ.get('AXP98_PLANT', '')          # name of a planted fault, only for selftest.py
BUILD = '/work/build-wine'
WINE, SERVER = BUILD + '/wine', BUILD + '/server/wineserver'
ORIG, CORE = '/work/originals/alpha', '/work/originals/alpha-core'
REF, OWN = '/work/originals/i386', '/work/own'
KIT = '/tmp/kit'                                  # filled by resource_kit()
AXPRUN = '/work/engine/axprun'
BUILDER = '/work/axp98/alpha/tests/wine'         # the builder's test scripts and programs, from the judged commit
shutil.rmtree(OUT, ignore_errors=True)            # no picture of an older run may be taken for one of this run
os.makedirs(OUT)
LOG = open(OUT + '/checks.jsonl', 'w')
inputs = {}


def put(**kw):
    LOG.write(json.dumps(kw, ensure_ascii=False) + '\n')
    LOG.flush()


def check(name, text, ok, detail='', ms=None):
    put(id=name, text=text, result='passed' if ok else 'failed', detail=str(detail)[:600], ms=ms)
    print('%-7s %s%s' % ('PASS' if ok else 'FAIL', text, '' if ok and not detail else ' [%s]' % str(detail)[:300]), flush=True)
    return ok


def skip(name, text, reason):
    put(id=name, text=text, result='skipped', detail=reason, ms=None)
    print('%-7s %s [%s]' % ('SKIP', text, reason), flush=True)


def value(name, v, unit=''):
    put(value=name, number=v, unit=unit)
    print('%-7s %s = %s %s' % ('', name, v, unit), flush=True)


def used(path):
    """remember the checksum of a program that was used"""
    if path not in inputs and os.path.isfile(path):
        with open(path, 'rb') as f:
            data = f.read()
        inputs[path] = 1
        put(input=os.path.basename(path).lower(), sha256=hashlib.sha256(data).hexdigest(), size=len(data), machine='0x%x' % machine(path))
    return path


def pe(path):
    with open(path, 'rb') as f:
        d = f.read(4096)
    o = struct.unpack_from('<I', d, 60)[0] if d[:2] == b'MZ' and len(d) >= 64 else 0
    return d, o if d[o:o + 4] == b'PE\0\0' and len(d) >= o + 94 else 0


def machine(path):
    d, o = pe(path)
    return struct.unpack_from('<H', d, o + 4)[0] if o else 0


ALPHA, I386 = 0x184, 0x14c
files = {}


def discs(name=None):
    """files with this name, in any folder and any spelling, on all unpacked discs of the user; without a name: all files"""
    if not files:
        files[''] = []
        for folder, dirs, names in os.walk('/orig'):
            dirs.sort()
            for n in sorted(names):
                files[''].append(folder + '/' + n)
                files.setdefault(n.lower(), []).append(folder + '/' + n)
    return files.get(name or '', [])


def resource_kit():
    """Original console programs of the Resource Kit for Windows NT 4.0: they are known by the folder where that disc has
    them, and copied to where the tests look for them. A program that is not there is reported as skipped later."""
    for folder, names in (('FILEBAT', ('CAT.EXE', 'WC.EXE', 'SLEEP.EXE')), ('COMPDIAG', ('WAIT.EXE',))):
        for n in names:
            for path in discs(n.lower()):
                if os.path.basename(os.path.dirname(path)).upper() == folder and machine(path) == ALPHA:
                    os.makedirs(KIT + '/' + folder, exist_ok=True)
                    shutil.copy(path, KIT + '/' + folder + '/' + n)
                    break


def winver_2000():
    """winver of Windows 2000 for Alpha, the newest one, or None. The version in the file tells it from the one of NT 4.0."""
    found = []
    for path in discs('winver.exe'):
        if machine(path) == ALPHA:
            with open(path, 'rb') as f:
                d = f.read()
            k = d.find(b'\xbd\x04\xef\xfe')            # start of the version block
            if k >= 0 and k + 16 <= len(d) and struct.unpack_from('<H', d, k + 10)[0] == 5:
                found.append((struct.unpack_from('<II', d, k + 8), path))
    return max(found)[1] if found else None


def fixed_programs():
    """all Alpha programs without relocations, for the console or with windows"""
    out = []
    for path in discs():
        if path.lower().endswith(('.exe', '.com', '.scr')):
            d, o = pe(path)
            if o and struct.unpack_from('<H', d, o + 4)[0] == ALPHA and struct.unpack_from('<H', d, o + 22)[0] & 1 and struct.unpack_from('<H', d, o + 92)[0] in (2, 3):
                out.append(path)
    return out


def have(name, text, *paths):
    """True when all files exist; else the check is reported as skipped"""
    lost = [os.path.basename(p) for p in paths if not os.path.exists(p)]
    if lost:
        skip(name, text, 'not available: ' + ', '.join(lost))
    return not lost


def ms_since(t):
    return int((time.monotonic() - t) * 1000)


# --------------------------------------------------------------------------------------------- Wine

class Wine:
    def __init__(self, screen=True, fresh=False):
        prefix = '/work/prefix'
        if not fresh:                                 # a copy, so that no milestone sees what another one has left
            if not os.path.isdir(prefix):
                sys.exit('inbox: run m03.sh first, it makes the prefix')
            prefix = OUT + '/prefix'
            shutil.rmtree(prefix, ignore_errors=True)
            subprocess.run(['cp', '-a', '--reflink=auto', '/work/prefix', prefix], check=True)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('WINE')}
        self.env.update(WINEPREFIX=prefix, WINEDEBUG='-all,err+all', WINEDLLOVERRIDES='winemenubuilder.exe=d;mscoree=;mshtml=',
                        XDG_RUNTIME_DIR='/tmp/run')
        os.makedirs('/tmp/run', mode=0o700, exist_ok=True)
        self.procs = []
        if screen:
            os.makedirs('/tmp/.X11-unix', mode=0o1777, exist_ok=True)
            self.procs.append(subprocess.Popen(['Xvfb', ':7', '-screen', '0', '1600x1200x24', '-nolisten', 'tcp'],
                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            self.env['DISPLAY'] = ':7'
            for _ in range(100):
                if os.path.exists('/tmp/.X11-unix/X7'):
                    break
                time.sleep(0.1)
            self.procs.append(subprocess.Popen(['metacity', '--sm-disable', '--no-composite'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                               env=dict(self.env, GSETTINGS_BACKEND='memory', GDK_BACKEND='x11', NO_AT_BRIDGE='1')))
            for _ in range(100):
                if '#' in self.x('xprop', '-root', '_NET_SUPPORTING_WM_CHECK'):
                    break
                time.sleep(0.1)

    def x(self, *args, **kw):
        return subprocess.run(args, env=self.env, capture_output=True, text=True, **kw).stdout

    def run(self, *args, timeout=60, env=None, cwd=None, stdin=subprocess.DEVNULL):
        """(exit code or None, output, time in ms)"""
        t = time.monotonic()
        # files, not pipes: the services that the first program starts would keep a pipe open for seconds
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            p = subprocess.Popen([WINE, *args], env=dict(self.env, **(env or {})), stdout=out, stderr=err, cwd=cwd, stdin=stdin)
            try:
                rc = p.wait(timeout)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
                rc = None
            ms = ms_since(t)
            out.seek(0)
            err.seek(0)
            self.err = err.read().decode(errors='replace')
            return rc, out.read(), ms

    def stop(self):
        subprocess.run([SERVER, '-k'], env=self.env, stderr=subprocess.DEVNULL)
        subprocess.run([SERVER, '-w'], env=self.env, stderr=subprocess.DEVNULL)

    def close(self):
        self.stop()
        for p in reversed(self.procs):
            p.terminate()
            p.wait()
        if self.env['WINEPREFIX'] != '/work/prefix':
            shutil.rmtree(self.env['WINEPREFIX'], ignore_errors=True)

    def new_prefix(self):
        """a fresh prefix, made with the Wine that is judged"""
        shutil.rmtree(self.env['WINEPREFIX'], ignore_errors=True)
        t = time.monotonic()
        rc, _, ms = self.run('wineboot', '-i', timeout=300)
        subprocess.run([SERVER, '-w'], env=self.env)
        return rc, ms_since(t)


class Program:
    """one program with a window"""
    def __init__(self, wine, path, name, env=None, args=(), log=None, wait=45):
        self.w, self.name = wine, name
        self.log = open(OUT + '/%s.log' % (log or name), 'w')
        self.t = time.monotonic()
        self.p = subprocess.Popen([WINE, os.path.basename(path), *args], cwd=os.path.dirname(path), env=dict(wine.env, **(env or {})),
                                  stdout=self.log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        self.win = None
        while time.monotonic() - self.t < wait and self.p.poll() is None:
            w = self.windows()
            if w:
                self.win = w[-1][0]
                break
            time.sleep(0.1)
        self.ms = ms_since(self.t)

    def windows(self):
        """windows of this process that the window manager lists: (id, title)"""
        out = []
        m = re.search(r'# (.*)', self.w.x('xprop', '-root', '_NET_CLIENT_LIST'))
        for win in (m.group(1).split(', ') if m else []):
            if not win.startswith('0x'):
                continue
            info = self.w.x('xprop', '-id', win, '_NET_WM_PID', 'WM_NAME', '_NET_WM_NAME')
            pid = re.search(r'_NET_WM_PID.* = (\d+)', info)
            title = re.search(r'_NET_WM_NAME.* = "(.*)"', info) or re.search(r'WM_NAME.* = "(.*)"', info)
            if pid and int(pid.group(1)) == self.p.pid:
                out.append((win, title.group(1) if title else ''))
        return out

    def title(self):
        return dict(self.windows()).get(self.win, '')

    def geo(self):
        g = dict(re.findall(r'(\w+)=(\d+)', self.w.x('xdotool', 'getwindowgeometry', '--shell', self.win)))
        return tuple(int(g.get(k, 0)) for k in ('X', 'Y', 'WIDTH', 'HEIGHT'))

    def modules(self):
        try:
            with open('/proc/%d/maps' % self.p.pid) as f:
                return {line.split(None, 5)[5].strip() for line in f if line.count('/') and len(line.split(None, 5)) == 6}
        except OSError:
            return set()

    def shot(self, name=None):
        from PIL import Image
        path = OUT + '/%s.png' % (name or self.name)
        # the part of the screen where the window is: an open menu is a window of its own and would be black otherwise
        x, y, width, height = self.geo()
        whole = OUT + '/screen.png'
        subprocess.run(['import', '-window', 'root', whole], env=self.w.env, stderr=subprocess.DEVNULL)
        if not os.path.exists(whole) or not width:
            return None
        im = Image.open(whole).convert('RGB')
        os.remove(whole)
        if x < 0 or y < 0 or x + width > im.width or y + height > im.height:
            raise RuntimeError('the window is not completely on the screen: %s' % ((x, y, width, height),))
        im = im.crop((x, y, x + width, y + height))
        im.save(path)
        with open(path, 'rb') as f:                   # ties the picture in the folder to this result
            put(picture=os.path.basename(path), sha256=hashlib.sha256(f.read()).hexdigest())
        return im

    def key(self, *keys, pause=0.4):
        self.w.x('xdotool', 'key', *keys)
        time.sleep(pause)

    def type(self, text):
        self.w.x('xdotool', 'type', '--delay', '40', text)
        time.sleep(0.5)

    def click(self, x, y, button=1, pause=0.4):
        a, b, _, _ = self.geo()
        self.w.x('xdotool', 'mousemove', str(a + x), str(b + y))
        time.sleep(0.1)
        self.w.x('xdotool', 'click', str(button))
        time.sleep(pause)

    def close(self):
        """the close button of the title bar, as the window manager sends it"""
        self.w.x('xdotool', 'key', 'alt+F4')

    def end(self, timeout=20):
        try:
            rc = self.p.wait(timeout)
        except subprocess.TimeoutExpired:
            rc = None
        self.log.close()
        return rc

    def kill(self):
        if self.p.poll() is None:
            self.p.kill()
            self.p.wait()
        self.log.close()


def libraries(prog):
    """our CPU module, the Alpha ntdll, the module for i386 code: which of them are in the memory of this process"""
    names = {re.sub(r'.*/((?:sysalpha|syswow64|system32|[^/]*-windows)/[^/]*)$', r'\1', m) for m in prog.modules()}
    cpu = [n for n in names if n.endswith('/wow64axp.dll')]
    nt = [n for n in names if n in ('sysalpha/ntdll.dll', 'alpha-windows/ntdll.dll')]
    other = [n for n in names if n.endswith('/wow64cpu.dll')]
    return cpu, nt, other, ', '.join(sorted(cpu + nt + other)) or 'none of the CPU modules'


def is_alpha(prog):
    """does this process run Alpha code? Our CPU module and the Alpha ntdll are in its memory, and the module for i386 is not"""
    cpu, nt, other, text = libraries(prog)
    return bool(cpu and nt and not other), text


def is_i386(prog):
    """the same for the program that is the comparison: an Alpha program there would be equal to itself"""
    cpu, nt, other, text = libraries(prog)
    return bool(other and not cpu and not nt), text


def differ(a, b, masks=()):
    """(number of different pixels, box around them, size equal)"""
    from PIL import ImageChops, ImageDraw
    if a is None or b is None or a.size != b.size:
        return -1, None, False
    d = ImageChops.difference(a, b)
    draw = ImageDraw.Draw(d)
    for x0, y0, x1, y1 in masks:
        draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=(0, 0, 0))
    r, g, blue = (c.point(lambda v: 255 if v else 0) for c in d.split())
    one = ImageChops.lighter(ImageChops.lighter(r, g), blue)
    return one.histogram()[255], one.getbbox(), True


def colours(im):
    return len(im.getcolors(1 << 24) or ()) if im else 0


def compare(name, text, alpha, i386, masks=(), limit=0):
    if masks:
        text += ', except the strip %s that has a check of its own' % (tuple(masks),)
    n, box, same = differ(alpha, i386, masks)
    if PLANT == 'picture' and alpha:
        alpha = alpha.copy()
        alpha.paste((255, 0, 255), (10, 10, 20, 20))
        n, box, same = differ(alpha, i386, masks)
    if not same:
        return check(name, text, False, 'sizes %s and %s' % (alpha.size if alpha else None, i386.size if i386 else None))
    return check(name, text, n <= limit, 'equal' if n == 0 else '%d pixels differ, in the box %s' % (n, (box,)))


# --------------------------------------------------------------------------------------------- milestones

def text_files():
    """our own input for the text tools"""
    r = random.Random(98)
    with open('/work/out/t1.txt', 'w') as f:
        f.write('one line\nsecond line with  spaces\tand a tab\n\nlast line\n')
    with open('/work/out/t2.txt', 'w') as f:
        for i in range(5000):
            f.write('%d %s\n' % (i, ' '.join('abcdefghijklmnop'[:r.randint(1, 16)] for _ in range(r.randint(0, 9)))))


def m00():
    """the engine without Wine"""
    resource_kit()
    # only the two C libraries: with the original KERNEL32 and NTDLL beside them the test would start those as well
    crt = OUT + '/crt'
    os.makedirs(crt, exist_ok=True)
    for n in ('msvcrt.dll', 'crtdll.dll'):
        if have('m00.unit', "the engine's unit tests, with the address limit", CORE + '/' + n):
            shutil.copy(CORE + '/' + n, crt)
    env = dict(os.environ, AXP_DLL_DIR=crt)
    p = subprocess.run(['make', '-C', '/work/axp98/alpha', 'B=/work/engine', 'test'], env=env, capture_output=True, text=True)
    with open(OUT + '/unit.log', 'w') as f:
        f.write(p.stdout + p.stderr)
    check('m00.unit', "the engine's unit tests, with the address limit", p.returncode == 0 and 'skipped: AXP_DLL_DIR' not in p.stdout,
          ' | '.join(l for l in p.stdout.splitlines() if re.search(r'\d+ (?:checks|cases|tests|failures)|passed|skipped', l))[-500:])
    p = subprocess.run(['bash', '/work/axp98/alpha/tests/run-all.sh', 'quick', '20261230'], capture_output=True, text=True,
                       env=dict(os.environ, BUILD='/work/engine-tests', ALPHA_TOOLS=os.environ.get('ALPHA_TOOLS', '')))
    with open(OUT + '/run-all.log', 'w') as f:
        f.write(p.stdout + p.stderr)
    skipped = [l for l in p.stdout.splitlines() if 'skipped' in l or 'not found' in l or 'not tested' in l]
    check('m00.run-all', 'comparison with qemu-alpha and the other engine tests (run-all.sh quick)', p.returncode == 0, '; '.join(skipped)[:500])
    text_files()
    cat, wc, sleep = KIT + '/FILEBAT/CAT.EXE', KIT + '/FILEBAT/WC.EXE', KIT + '/FILEBAT/SLEEP.EXE'
    def run(*a):
        used(a[0])
        if PLANT == 'engine' and a[0] == cat:
            a = (wc,) + a[1:]
        t = time.monotonic()
        try:
            p = subprocess.run([AXPRUN, *a], capture_output=True, timeout=120, cwd='/work/out')
        except subprocess.TimeoutExpired:
            return None, b'', 120000
        return p.returncode, p.stdout, ms_since(t)
    for n in '12':
        with open('/work/out/t%s.txt' % n, 'rb') as f:
            want = f.read()
        if have('m00.cat' + n, 'original cat in axprun, file %s' % n, cat, AXPRUN):
            rc, out, ms = run(cat, 't%s.txt' % n)
            check('m00.cat' + n, 'original cat in axprun, file %s' % n, rc == 0 and out.replace(b'\r\n', b'\n') == want, 'exit code %s, %d bytes' % (rc, len(out)), ms)
    if have('m00.wc', 'original wc in axprun', wc, AXPRUN):
        rc, out, ms = run(wc, 't1.txt', 't2.txt')           # relative: a leading / would be an option
        want = subprocess.run(['wc', 't1.txt', 't2.txt'], capture_output=True, text=True, cwd='/work/out').stdout
        got = [l.split()[:3] for l in out.decode(errors='replace').splitlines() if l.strip()][:2]
        check('m00.wc', 'original wc in axprun counts like the wc of the PC', rc == 0 and got == [l.split()[:3] for l in want.splitlines()][:2], got, ms)
    if have('m00.sleep', 'original sleep in axprun', sleep, AXPRUN):
        rc, out, ms = run(sleep, '2')
        check('m00.sleep', 'original sleep 2 in axprun ends with 0 after 2 seconds', rc == 0 and 2000 <= ms < 5000, 'exit code %s, %d ms' % (rc, ms), ms)
    if os.path.exists('/work/axp98/alpha/include/axp_abi.h'):
        skip('m00.abi', 'the four tables of offsets are equal', 'axp_abi.h exists now, but this script has no check for it yet')
    else:
        skip('m00.abi', 'axp_abi.h compiles for four targets with equal offsets', 'axp_abi.h is not in the judged commit')


def m03():
    """the real Alpha DLLs start a program"""
    w = Wine(screen=False, fresh=True)
    rc, ms = w.new_prefix()
    n = {d: len(os.listdir('/work/prefix/drive_c/windows/' + d)) if os.path.isdir('/work/prefix/drive_c/windows/' + d) else 0
         for d in ('system32', 'syswow64', 'sysalpha')}
    check('m03.prefix', 'a fresh prefix is made without an error', rc == 0 and n['sysalpha'] > 400, 'exit code %s, files: %s' % (rc, n), ms)
    nt1 = '/work/run/bin/nt1.exe'
    if have('m03.nt1', 'program that imports only ntdll', nt1):
        if PLANT == 'exit-code':
            with open(nt1, 'rb') as f:
                d = f.read()
            # lda a1,42(zero) becomes lda a1,43(zero)
            k = d.index(struct.pack('<I', 0x223f002a))
            nt1 = '/tmp/nt1.exe'
            with open(nt1, 'wb') as f:
                f.write(d[:k] + struct.pack('<I', 0x223f002b) + d[k + 4:])
        used(nt1)
        imports = subprocess.run(['llvm-readobj', '--coff-imports', nt1], capture_output=True, text=True).stdout
        dlls = re.findall(r'Name: (\S+\.dll)', imports)
        rc, out, ms = w.run(nt1)
        check('m03.nt1', 'a program that imports only ntdll prints its line and ends with 42',
              rc == 42 and out.replace(b'\r', b'') == b'Alpha program: ntdll works\n' and dlls == ['ntdll.dll'] and machine(nt1) == 0x184,
              'exit code %s, output %r, imports %s, machine 0x%x' % (rc, out, dlls, machine(nt1)), ms)
    if PLANT == 'break-off':
        sys.exit(0)
    skip('m03.registers', 'registers, stack limits and TEB fields at the start of a program', 'needs axp_abi.h, which does not exist yet, and a program for it')
    base = OWN + '/alpha/base.exe'
    if have('m03.moved', 'a DLL works at a changed address', base):
        used(base)
        rc, out, ms = w.run(base, cwd=OWN + '/alpha')
        check('m03.moved', 'two DLLs for the same address: one is moved, both work', rc == 0 and machine(base) == ALPHA, out.decode(errors='replace').replace('\r', '').replace('\n', '; '), ms)
        ref = OWN + '/i386/base.exe'
        rc, out, ms = w.run(ref, cwd=OWN + '/i386')
        check('m03.moved-i386', 'the same with the i386 build (reference)', rc == 0 and machine(ref) == I386, out.decode(errors='replace').replace('\r', '').replace('\n', '; '), ms)
    w.close()


def m04():
    """original console programs"""
    w = Wine(screen=False)
    resource_kit()
    text_files()
    cat, wc, sleep = KIT + '/FILEBAT/CAT.EXE', KIT + '/FILEBAT/WC.EXE', KIT + '/FILEBAT/SLEEP.EXE'
    wait = KIT + '/COMPDIAG/WAIT.EXE'
    t1, t2 = 't1.txt', 't2.txt'                       # relative: wc takes a leading / for an option
    here = '/work/out'

    # 1. the scripts of the builder, unchanged, from the judged commit
    def builder(name, script, want, form, *args, **env):
        p = subprocess.run(['bash', BUILDER + '/' + script, *args], env=dict(w.env, WINE=WINE, WINESERVER=SERVER, **env), capture_output=True, text=True, cwd='/work/run/bin')
        with open(OUT + '/%s.log' % name, 'w') as f:
            f.write(p.stdout + p.stderr)
        m = re.findall(form, p.stdout)
        got = tuple(map(int, m[-1])) if m else None
        check('m04.' + name, "the builder's script %s, %d checks" % (script, want), p.returncode == 0 and got == (want, want),
              'exit code %d, %s of %s passed; %s' % (p.returncode, *(got or ('?', '?')), '; '.join(re.findall('^FAIL (.*)', p.stdout, re.M))))
    if have('m04.builder', "the builder's script console.sh, 10 checks", cat, wc, sleep, '/work/run/bin/hello.exe'):
        builder('builder', 'console.sh', 10, r'(\d+) of (\d+) passed', KIT + '/FILEBAT')
    if have('m04.system', "the builder's script system.sh, 15 checks", CORE + '/msvcrt.dll', '/work/run/bin/sysinfo.exe'):
        os.makedirs('/tmp/crt', exist_ok=True)        # a folder with this one library, not with KERNEL32 and the others
        shutil.copy(used(CORE + '/msvcrt.dll'), '/tmp/crt')
        w.stop()
        builder('system', 'system.sh', 15, r'system: (\d+) of (\d+) passed', OWN='/tmp/crt')
        w.stop()

    if have('m04.libs', "the builder's script libs.sh, 10 checks", '/work/run/bin/libs.exe'):
        builder('libs', 'libs.sh', 10, r'(\d+) of (\d+) passed')
        skip('m04.libs-video', "the video part of the builder's script libs.sh", 'no video is made here')
    if have('m04.stack', "the builder's stack walk", '/work/run/bin/stack.exe'):
        builder('stack', 'rules.sh', 5, r'(\d+) of (\d+) from the recursive function: passed', 'stack')

    # 2. the same programs beside our test tool, byte for byte
    def both(name, text, exe, *args, stdin=None):
        if not have('m04.' + name, text, exe, AXPRUN):
            return
        used(exe)
        shown = exe
        if PLANT == 'program' and exe == cat:
            shown = wc
        def data():
            return open(here + '/' + stdin, 'rb') if stdin else subprocess.DEVNULL
        rc, out, ms = w.run(shown, *args, stdin=data(), cwd=here)
        q = subprocess.run([AXPRUN, exe, *args], capture_output=True, stdin=data(), cwd=here)
        # equal errors are no success: except for sleep there must be some output, and the exit code must be 0
        check('m04.' + name, text + ': same bytes and exit code as in axprun', rc == q.returncode == 0 and out == q.stdout and (out or exe == sleep),
              'exit codes %s and %s, %d and %d bytes' % (rc, q.returncode, len(out), len(q.stdout)), ms)
    both('cat', 'original cat, 5000 lines', cat, t2)
    both('cat-stdin', 'original cat, standard input', cat, stdin=t2)
    both('wc', 'original wc', wc, t1, t2)
    both('sleep', 'original sleep 1', sleep, '1')

    # 3. wait with our C library and with the user's
    if have('m04.wait', 'original wait with our msvcrt', wait):
        used(wait)
        rc, out, ms = w.run(wait, '1')
        check('m04.wait', 'original wait 1 with our msvcrt', rc == 0 and 1000 <= ms < 8000, 'exit code %s, output %r, %s' % (rc, out, w.err.strip()[:200]), ms)
        own = '/tmp/wait'
        if have('m04.wait-own', "original wait with the user's msvcrt", CORE + '/msvcrt.dll'):
            os.makedirs(own, exist_ok=True)
            shutil.copy(wait, own + '/wait.exe')
            shutil.copy(used(CORE + '/msvcrt.dll'), own + '/msvcrt.dll')
            env = {'WINEDLLOVERRIDES': w.env['WINEDLLOVERRIDES'] + ';msvcrt=n'}
            # while the server runs, msvcrt is one of the "known DLLs", and Wine then takes no other, also not for i386
            rc2, _, _ = w.run('wait.exe', '1', env=env, cwd=own)
            value('exit code with msvcrt=n while the server runs (0 = works, 53 = not found)', rc2)
            w.stop()
            rc2, out2, ms2 = w.run(own + '/wait.exe', '1', env=env, cwd=own)
            check('m04.wait-own', "original wait 1 with the user's msvcrt gives the same", rc2 == rc and out2 == out and 1000 <= ms2 < 8000,
                  'exit code %s, output %r, %s' % (rc2, out2, w.err.strip()[:200]), ms2)
            # the way of the design: a folder of the user's own libraries, while the server runs
            w.run(wait, '1')
            os.makedirs('/tmp/crt', exist_ok=True)
            shutil.copy(CORE + '/msvcrt.dll', '/tmp/crt')
            rc3, out3, ms3 = w.run(wait, '1', env={'AXP98_OWN_DLLS': '/tmp/crt'})
            check('m04.wait-folder', "original wait 1 with AXP98_OWN_DLLS while the server runs gives the same", rc3 == rc and out3 == out and 1000 <= ms3 < 8000,
                  'exit code %s, output %r, %s' % (rc3, out3, w.err.strip()[:200]), ms3)
            # is it really that file?
            w.stop()
            p = subprocess.Popen([WINE, 'wait.exe', '3'], cwd=own, env=dict(w.env, **env), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            maps, end = '', time.monotonic() + 30
            while time.monotonic() < end and p.poll() is None and 'msvcrt.dll' not in maps:
                with open('/proc/%d/maps' % p.pid) as f:
                    maps = f.read()
                time.sleep(0.05)
            p.wait()
            w.stop()
            names = sorted({l.split()[-1] for l in maps.splitlines() if l.endswith('msvcrt.dll')})
            check('m04.wait-own-file', "the user's msvcrt was really in use", names == ['/tmp/wait/msvcrt.dll'], ', '.join(names))

    # 4. programs that cannot be moved are at their own address (test T9), on every disc that is there
    fixed = OWN + '/alpha/fixed.exe'
    if have('m04.base', 'programs without relocations are at their own address', fixed):
        names = fixed_programs()
        if not names:
            skip('m04.base', 'programs without relocations are at their own address', 'no such program found')
        else:
            if PLANT == 'base':                       # a copy whose header asks for another address than the file is made for
                d = bytearray(open(names[0], 'rb').read())
                o = struct.unpack_from('<I', d, 60)[0]
                struct.pack_into('<I', d, o + 52, 0x7fff0000)
                with open('/tmp/planted.exe', 'wb') as f:
                    f.write(d)
                names = ['/tmp/planted.exe'] + names[:3]
            with open('/tmp/list.txt', 'w') as f:
                f.write(''.join('Z:' + n.replace('/', '\\') + '\r\n' for n in names))
            rc, out, ms = w.run(fixed, 'Z:\\tmp\\list.txt', timeout=600)
            text = out.decode(errors='replace').replace('\r', '')
            with open(OUT + '/fixed.log', 'w') as f:
                f.write(text)
            m = re.search(r'right (\d+), wrong (\d+), not started (\d+)', text)
            check('m04.base', 'programs without relocations are at their own address', rc == 0 and bool(m) and int(m.group(1)) == len(names),
                  '%d programs: %s' % (len(names), m.group(0) if m else 'no result'), ms)

    # 5. what GetSystemInfo says
    hello = '/work/run/bin/hello.exe'
    if have('m04.sysinfo', 'GetSystemInfo', hello):
        rc, out, _ = w.run(hello)
        m = re.search(rb'architecture (\d+) level (\d+) processors (\d+) page size (\d+)', out)
        got = tuple(map(int, m.groups())) if m else None
        check('m04.sysinfo', 'GetSystemInfo: Alpha (2), level 21164, all processors of the PC, pages of 8 KB or 4 KB', bool(got) and got[:3] == (2, 21164, os.cpu_count()) and got[3] in (4096, 8192), got)
    skip('m04.msvcrt', "Wine's msvcrt tests at -O0, -O2 and for i386 agree", 'this build has no tests of Wine')

    # 6. times
    if os.path.exists(hello):
        w.run(hello)                                  # starts the server
        runs = [w.run(hello) for _ in range(5)]
        times = sorted(r[2] for r in runs)
        check('m04.starts', 'five starts of a small program, each to its end', all(r[0] == 7 and b'caught' in r[1] for r in runs), [(r[0], len(r[1])) for r in runs])
        value('start and end of a small program', times[2], 'ms')
    speed = OWN + '/alpha/speed.exe'
    if have('m04.speed', 'a loop with a known number of instructions', speed):
        rc, out, _ = w.run(speed, '20000000', timeout=120)
        m = re.search(rb'(\d+) instructions (\d+) ms', out)
        if check('m04.speed', 'a loop with a known number of instructions ends', rc == 0 and bool(m), out.decode(errors='replace').strip()):
            t = re.search(rb'processor type (\d+)', out)
            check('m04.cputype', 'GetSystemInfo: dwProcessorType is 21064 (design 7.5)', bool(t) and t.group(1) == b'21064', t.group(0).decode() if t else '')
            value('speed of the interpreter', round(int(m.group(1)) / max(1, int(m.group(2))) / 1000, 1), 'million instructions per second')
    w.close()


def m05():
    """our own window; today only the message box of the builder"""
    w = Wine()
    pics = {}
    for arch, exe in (('alpha', '/work/run/bin/msgbox.exe'), ('i386', OWN + '/i386/msgbox.exe')):
        if not have('m05.%s' % arch, 'message box, %s' % arch, exe):
            continue
        used(exe)
        p = Program(w, exe, 'msgbox-' + arch)
        if not check('m05.%s.window' % arch, 'the message box appears, %s' % arch, bool(p.win) and p.title() == 'axp98: first Alpha window', p.title(), p.ms):
            p.kill()
            continue
        time.sleep(1)
        pics[arch] = p.shot()
        if arch == 'alpha':
            check('m05.alpha.machine', 'the process runs Alpha code', *is_alpha(p))
        else:
            check('m05.i386.machine', 'the comparison program runs i386 code', *is_i386(p))
        if PLANT == 'answer':
            p.key('Right')
        p.key('Return')
        rc = p.end()
        check('m05.%s.answer' % arch, 'Return on the button Yes ends it with 6, %s' % arch, rc == 6, 'exit code %s' % rc)
    if len(pics) == 2:
        # the first line names the processor. It is longer on Alpha, and the box is as wide as that line. So: the same
        # height, and equal in the icon and the text below the first line; the buttons are in the middle
        a, i = pics['alpha'], pics['i386']
        value('width of the message box, Alpha', a.width)
        value('width of the message box, i386', i.width)
        left = (0, 28, 230, 70)
        compare('m05.picture', 'icon and text below the first line: equal to the i386 build', a.crop(left), i.crop(left))
        middle = lambda im: im.crop(((im.width - 132) // 2, 70, (im.width - 132) // 2 + 132, im.height))
        compare('m05.buttons', 'the buttons, in the middle of the window: equal to the i386 build', middle(a), middle(i), limit=0)
        check('m05.height', 'the same height as the i386 build', a.height == i.height, '%d and %d' % (a.height, i.height))
    for part, why in (('own window with title, class and icon, both sessions', 'the test program for it does not exist yet'),
                      ('colour at five points, timer, key, mouse, resize, clipboard', 'the test program for it does not exist yet'),
                      ('German and Japanese keyboard layout', 'the test program for it does not exist yet'),
                      ('Wayland session', 'this build has no Wayland driver; see alpha/tests/sessions'),
                      ("Wine's ntdll, kernel32 and user32 tests", 'this build has no tests of Wine')):
        skip('m05.' + re.sub(r'\W+', '-', part.lower())[:24], part, why)
    w.close()


def standing_clock(slow=10000):
    """the same date and time for each program, see src/fixedtime.c"""
    return {'LD_PRELOAD': OWN + '/fixedtime.so', 'FIXED_TIME': '1767348672', 'FIXED_START': str(int(time.monotonic())), 'FIXED_SLOW': str(slow)}


def open_both(w, name, steps, title, masks=(), args=(), limit=0, m='m08', clock=False, at=None, ends=0, close=None, wait=45):
    """Starts the Alpha program and its i386 build, does the same steps in both and compares every picture.
    clock: both get the same date and time. at: the time runs, and the first picture is taken so many seconds after the start.
    steps(prog, shot) gets the program and a function that takes a picture under a name."""
    a, i = ORIG + '/%s.exe' % name, REF + '/%s.exe' % name
    pics = {}
    w.stop()
    before = settings(w)
    for arch, exe in (('i386', i), ('alpha', a)):
        if not have('%s.%s.%s' % (m, name, arch), 'original %s, %s' % (name, arch), exe):
            continue
        if PLANT == 'wrong-machine' and arch == 'alpha':
            exe = i
        if PLANT == 'wrong-reference' and arch == 'i386':
            exe = a
        used(exe)
        w.stop()                                      # each program begins with a server of its own and with the same settings
        settings(w, before)
        other = None
        if clock:                                     # the desktop process of Wine has to start with the normal clock
            other = Program(w, OWN + '/i386/msgbox.exe', 'other')
            time.sleep(1)
        env = standing_clock(1 if at else 10000) if clock else None
        p = Program(w, exe, '%s-%s' % (name, arch), env=env, wait=wait)
        ok = check('%s.%s.%s.window' % (m, name, arch), 'original %s, %s: its window appears' % (name, arch),
                   bool(p.win) and re.search(title, p.title()) is not None, p.title() if p.win else 'no window, exit code %s' % p.p.poll(), p.ms)
        if not ok:
            p.kill()
            if other:
                other.kill()
            continue
        time.sleep(1.5 if not at else max(0, int(env['FIXED_START']) + at - time.monotonic()))
        if arch == 'alpha':
            check('%s.%s.machine' % (m, name), 'original %s: the process runs Alpha code' % name, machine(exe) == 0x184 and is_alpha(p)[0],
                  'machine 0x%x, %s' % (machine(exe), is_alpha(p)[1]))
        else:
            check('%s.%s.machine-i386' % (m, name), 'original %s: the comparison program runs i386 code' % name, machine(exe) == I386 and is_i386(p)[0],
                  'machine 0x%x, %s' % (machine(exe), is_i386(p)[1]))
        mine = pics.setdefault(arch, {})
        def shot(what, prog=p, mine=mine, arch=arch):
            mine[what] = prog.shot('%s-%s-%s' % (name, arch, what))
            return mine[what]
        shot('start')
        try:
            steps(p, shot, arch)
        except Exception as e:                        # the script itself failed: never a pass
            check('%s.%s.%s.steps' % (m, name, arch), 'original %s, %s: the steps of the test' % (name, arch), False, '%s: %s' % (type(e).__name__, e))
        if p.p.poll() is None:
            close(p) if close else p.close()
        rc = p.end()
        check('%s.%s.%s.end' % (m, name, arch), 'original %s, %s: ends by its own close command with %d' % (name, arch, ends), rc == ends, 'exit code %s' % rc)
        if rc is None:
            p.kill()
        if other:
            other.kill()
    if len(pics) == 2:
        for what in pics['i386']:
            im = pics['alpha'].get(what)
            check('%s.%s.%s.drawn' % (m, name, what), 'original %s, picture "%s": something is drawn' % (name, what), colours(im) >= 3, '%d colours' % colours(im))
            compare('%s.%s.%s.equal' % (m, name, what), 'original %s, picture "%s": equal to the i386 build' % (name, what), im, pics['i386'][what],
                    masks.get(what, ()) if isinstance(masks, dict) else masks, limit)
    return pics


def settings(w, saved=None):
    """the user's registry and the .ini files of the prefix: read them, or put them back (the server must be stopped)"""
    prefix = w.env['WINEPREFIX']
    windows = prefix + '/drive_c/windows/'
    if saved is None:
        names = [prefix + '/user.reg'] + [windows + n for n in os.listdir(windows) if n.lower().endswith('.ini')]
        return {n: open(n, 'rb').read() for n in names}
    for n in os.listdir(windows):
        if n.lower().endswith('.ini') and windows + n not in saved:
            os.remove(windows + n)
    for n, data in saved.items():
        with open(n, 'wb') as f:
            f.write(data)


# place of the frames beside the smiley of winmine: right edge of the smiley's frame, right edge of the clock's frame, and
# the end of the smiley's lower line in the Alpha program
FRAMES = {'level1': (88, 133, 118), 'level2': (152, 261, 246)}


def winmine_frames(i386, level):
    """The i386 picture, changed to what the Alpha program's own code asks for. At 33f6444 and 33f6478 it adds the width to
    the right edge of the frame before (registers 12 and 11, which get their new value only afterwards). A trace of LineTo
    agrees with it: 310 = 270 + 40 and 246 = 221 + 25, where the i386 program draws to 261 and 152. So the frames of the
    smiley and of the clock have lower and upper lines that are too long, and no right edge."""
    grey, light, white = (128,) * 3, (192,) * 3, (255,) * 3
    smiley, clock, end = FRAMES[level]
    im = i386.copy()
    im.paste(light, (smiley, 35, smiley + 1, 59))
    im.paste(light, (clock, 35, clock + 1, 58))
    im.paste(grey, (smiley, 34, im.width, 35))
    im.paste(grey, (end, 58, end + 1, 59))
    im.paste(white, (clock + 1, 58, im.width, 59))
    im.paste(grey, (smiley + 1, 59, end + 1, 60))
    return im


def frames_right(alpha, i386, level):
    """(is every pixel of the Alpha picture as winmine_frames says, detail)"""
    if not alpha or not i386 or alpha.size != i386.size:
        return False, 'no picture, or another size'
    n, box, _ = differ(alpha, winmine_frames(i386, level))
    changed = differ(alpha, i386)[0]
    if not changed:                                   # the i386 program draws right frames, so this cannot be its picture
        return False, 'no difference at all: is the comparison program really the i386 one?'
    return n == 0, 'as its code asks; %d pixels are not as in the i386 build' % changed if n == 0 else '%d wrong pixels in %s' % (n, box)


def m07():
    """first original windows"""
    w = Wine()
    def winver(p, shot, arch):
        p.key('Return')
    open_both(w, 'winver', winver, r'^About', m='m07')

    def mine_grid(p):
        return p.geo()[2:]

    def winmine(p, shot, arch):
        p.shot('winmine-%s-level1' % arch)
        size1 = mine_grid(p)
        p.key('alt+g'); p.key('i', pause=1)
        size2 = mine_grid(p)
        check('m07.winmine.%s.level' % arch, 'winmine, %s: another level changes the size of the window' % arch, size2[0] > size1[0] and size2[1] > size1[1], '%s -> %s' % (size1, size2))
        shot('level2')
        p.key('alt+g'); p.key('b', pause=1)
        shot('level1-again')
        before = p.shot('winmine-%s-before' % arch)
        p.click(20, 110)                              # a cell of the first column
        after = p.shot('winmine-%s-after' % arch)
        n, box, _ = differ(before, after)
        check('m07.winmine.%s.click' % arch, 'winmine, %s: a mouse click opens cells' % arch, n > 0, '%s pixels changed in %s' % (n, box))
        time.sleep(2.2)
        later = p.shot('winmine-%s-later' % arch)
        n, box, _ = differ(after, later)
        check('m07.winmine.%s.clock' % arch, 'winmine, %s: its clock runs' % arch, n > 0 and box[3] < 60, '%s pixels changed in %s' % (n, box))
        p.key('alt+g'); p.key('i', pause=1)           # the level that must be there after a new start

    # the Alpha program draws the frames of its smiley and its clock with a wrong right edge, see winmine_frames(). So this
    # strip is compared separately, in every picture, and must have just these lines
    small, large = ((88, 34, 148, 60),), ((152, 34, 276, 60),)
    pics = open_both(w, 'winmine', winmine, r'^Minesweeper', masks={'start': small, 'level2': large, 'level1-again': small}, m='m07')
    if len(pics) == 2:
        for what in pics['i386']:
            im = pics['alpha'].get(what)
            if PLANT == 'strip' and im:
                im = im.copy()
                im.putpixel((im.width - 20, 46), (255, 0, 255))
            check('m07.winmine.%s.lines' % what, 'original winmine, picture "%s": the frames of smiley and clock are as its own code asks (lines too long, no right edge), all else is equal' % what,
                  *frames_right(im, pics['i386'][what], 'level2' if what == 'level2' else 'level1'))
    exe = ORIG + '/winmine.exe'
    if os.path.exists(exe):
        w.stop()
        p = Program(w, exe, 'winmine-again')
        time.sleep(1)
        size = p.geo()[2:] if p.win else None
        want = pics.get('alpha', {}).get('level2')
        check('m07.winmine.settings', 'winmine: the chosen level is still there after a new start', bool(size and want) and tuple(size) == want.size, 'window %s, chosen level %s' % (size, want.size if want else None))
        minutes = float(os.environ.get('AXP98_CLICK_MINUTES', '1'))
        r = random.Random(21164)
        end, clicks, faces = time.monotonic() + minutes * 60, 0, 0
        while p.win and time.monotonic() < end and p.p.poll() is None:
            _, _, x, y = p.geo()
            for _ in range(20):
                p.click(r.randint(14, x - 14), r.randint(58, y - 12), r.choice((1, 1, 1, 3)), pause=0.05)
                clicks += 1
            p.click(x // 2, 27, pause=0.1)            # the face starts a new game
            faces += 1
        check('m07.winmine.clicks', 'winmine: %g minutes of random clicks without a stop' % minutes, bool(p.win) and p.p.poll() is None and clicks > 0, '%d clicks, %d games' % (clicks, faces))
        if minutes < 30:
            skip('m07.winmine.clicks-30', '30 minutes of random clicks', 'only %g minutes were run (AXP98_CLICK_MINUTES=30)' % minutes)
        p.close()
        check('m07.winmine.clicks-end', 'winmine: ends with 0 after that', p.end() == 0)
    # a folder with original core DLLs beside the program
    if have('m07.core', 'a program beside original core DLLs', exe, CORE + '/kernel32.dll', CORE + '/ntdll.dll', CORE + '/user32.dll', CORE + '/gdi32.dll'):
        folder = '/tmp/core'
        shutil.rmtree(folder, ignore_errors=True)
        shutil.copytree(CORE, folder)
        os.remove(folder + '/msvcrt.dll')
        shutil.copy(exe, folder)
        w.stop()
        p = Program(w, folder + '/winmine.exe', 'winmine-core')
        time.sleep(1)
        mods = p.modules() if p.win else set()
        wrong = [os.path.basename(x) for x in mods if x.startswith(folder) and not x.endswith('winmine.exe')]
        check('m07.core', "winmine starts from a folder with original core DLLs, and Wine's are used", bool(p.win) and not wrong, 'taken from the folder: %s' % (wrong or 'none') if p.win else 'no window')
        p.close()
        if p.end() is None:
            p.kill()
    w2k_winver(w)
    skip('m07.wayland', 'the same in a Wayland session', 'this build has no Wayland driver; see alpha/tests/sessions')
    skip('m07.x11', 'the same in an X11 session of a desktop', 'only a private screen (Xvfb) with the window manager metacity')
    w.close()


def w2k_winver(w):
    exe = winver_2000()
    if not exe:
        skip('m07.w2k-winver', 'winver of Windows 2000', 'not available: winver.exe for Alpha with version 5.0')
        return
    used(exe)
    w.stop()
    os.makedirs('/tmp/w2k', exist_ok=True)
    shutil.copy(exe, '/tmp/w2k/winver.exe')
    p = Program(w, '/tmp/w2k/winver.exe', 'winver-w2k')
    ok = check('m07.w2k-winver', 'winver of Windows 2000: its window appears in an Alpha process', bool(p.win) and is_alpha(p)[0], p.title() if p.win else 'no window', p.ms)
    if ok:
        time.sleep(1)
        p.shot()
        p.key('Return')
    rc = p.end()
    check('m07.w2k-winver-end', 'winver of Windows 2000: OK ends it with 0', rc == 0, 'exit code %s' % rc)
    if rc is None:
        p.kill()
    skip('m07.w2k-picture', 'winver of Windows 2000 beside its i386 build', 'the disc has only the Alpha build')


CALCULATIONS = (('1234*5678=', '7006652'), ('1/3=', '0.33333333333'), ('2-5=', '-3'), ('0.1+0.2=', '0.3'), ('99999*99999=', '9999800001'),
                ('144@', '12'), ('355/113=', '3.14159292035'), ('7/0=', None), ('1000000*1000000=', '1000000000000'), ('5r', '0.2'),
                ('50+3=', '53'), ('123456789-987654321=', '-864197532'))


def m08():
    """everyday programs; the picture of each beside its i386 build"""
    w = Wine()

    def field(p):
        """the number in the field of calc, through the clipboard"""
        subprocess.run(['xclip', '-selection', 'clipboard', '-i'], input=b'nothing', env=w.env)
        p.key('ctrl+c')
        return w.x('timeout', '5', 'xclip', '-o', '-selection', 'clipboard').strip()

    results = {}
    def calc(p, shot, arch):
        got = []
        for keys, want in CALCULATIONS:
            p.key('Escape', pause=0.2)
            p.type(keys)
            if want is None:
                shot('division-by-zero')
                continue
            got.append((keys, want, field(p)))
        results[arch] = got
        bad = [g for g in got if not (g[2].rstrip('.') == g[1] or len(g[1]) > 10 and '.' in g[1] and g[2].startswith(g[1]))]
        check('m08.calc.%s.results' % arch, 'calc, %s: %d calculations read from the field' % (arch, len(got)), not bad, 'wrong: %s' % bad if bad else ' '.join(g[0] + g[2] for g in got))
        shot('result')
    open_both(w, 'calc', calc, r'^Calculator')
    if len(results) == 2:
        check('m08.calc.same', 'calc: every result is the same text as in the i386 build', [g[2] for g in results['alpha']] == [g[2] for g in results['i386']])

    text = 'Alpha wrote this: 0123456789 (a+b)*c = "x"'
    def notepad(p, shot, arch):
        path = w.env['WINEPREFIX'] + '/drive_c/note-%s.txt' % arch
        if os.path.exists(path):
            os.remove(path)
        p.type(text)
        p.key('Return')
        p.type('second line')
        p.key('ctrl+Home')
        p.key('ctrl+End')
        shot('typed')
        p.key('alt+f'); shot('menu'); p.key('a', pause=1.5)
        p.key('Home'); p.key('shift+End')
        p.type('C:\\note-%s.txt' % arch)
        p.key('Return', pause=1.5)
        got = open(path, 'rb').read() if os.path.exists(path) else None
        check('m08.notepad.%s.saved' % arch, 'notepad, %s: the saved file has what was typed' % arch, got == (text + '\r\nsecond line').encode(), repr(got))
    open_both(w, 'notepad', notepad, r'Notepad')

    def freecell(p, shot, arch):
        p.key('F3', pause=1)
        p.type('617')
        p.key('Return', pause=2)
        shot('game-617')
    open_both(w, 'freecell', freecell, r'^FreeCell', close=lambda p: (p.key('alt+F4', pause=1), p.key('y')))

    def sol(p, shot, arch):
        before = p.shot('sol-%s-before' % arch)
        p.click(30, 40, pause=1)                      # the pile: turns cards over
        after = p.shot('sol-%s-turned' % arch)
        n, box, _ = differ(before, after)
        check('m08.sol.%s.turn' % arch, 'sol, %s: a click on the pile turns cards' % arch, n > 100, '%s pixels changed in %s' % (n, box))
        shot('turned')
    open_both(w, 'sol', sol, r'^Solitaire', clock=True)
    # clock waits for the next full second before it opens its window, so here the time runs; both pictures show the same second
    open_both(w, 'clock', lambda p, shot, arch: None, r'^Clock', clock=True, at=20.5)
    # at its start charmap goes through all fonts of the PC. The interpreter needs minutes for thousands of them
    value('font families on this PC', len(set(w.x('fc-list', ':', 'family').splitlines())))
    open_both(w, 'charmap', lambda p, shot, arch: value('charmap, %s: window after' % arch, p.ms, 'ms'), r'^Unicode Character Map', wait=400)
    # the original command interpreter with a script: calculation, loop, condition, redirection, exit code
    script = ('@echo off', 'set /a n=6*7', 'echo n is %n%', 'for %%i in (one two three) do echo item %%i', 'if "%n%"=="42" (echo right) else echo wrong',
              'echo to a file> made.txt', 'type made.txt', 'copy made.txt copy.txt > nul', 'if exist copy.txt echo copied', 'del made.txt copy.txt',
              'call :part hello', 'exit', ':part', 'echo part %1', 'goto :eof')
    got = {}
    for arch, exe in (('i386', REF + '/cmd.exe'), ('alpha', ORIG + '/cmd.exe')):
        if have('m08.cmd.%s' % arch, 'original cmd with a script, %s' % arch, exe):
            used(exe)
            folder = '/tmp/cmd-' + arch
            os.makedirs(folder, exist_ok=True)
            with open(folder + '/test.cmd', 'w', newline='') as f:
                f.write('\r\n'.join(script) + '\r\n')
            rc, out, ms = w.run(exe, '/c', 'test.cmd', cwd=folder)
            text = out.decode(errors='replace').replace('\r', '')
            got[arch] = (rc, text)
            check('m08.cmd.%s' % arch, 'original cmd with a script, %s: calculation, loop, condition, files, subroutine' % arch,
                  rc == 0 and text.split('\n') == ['n is 42', 'item one', 'item two', 'item three', 'right', 'to a file', 'copied', 'part hello', ''] and machine(exe) == (0x184 if arch == 'alpha' else 0x14c),
                  'exit code %s, output %r, %s' % (rc, text, w.err.strip()[:150]), ms)
    for part, why in (('double-click, launcher, messages', 'not in this build; alpha/launcher/tests/real.sh tests the launcher, and nothing sets up a double-click yet'), ('printing, 200 % scaling, second monitor, sound, Japanese input', 'not in this build; for a part of it see alpha/tests/sessions'),
                      ("two Alpha programs at once, one beside the user's own Wine, update of a prefix", 'no check yet'),
                      ("separation in the user's session", 'separation.py can watch it, but nobody has run it with the launcher in a real session')):
        skip('m08.' + re.sub(r'\W+', '-', part.lower())[:20], part, why)
    w.close()


def m09():
    """threads; today the 15 tests of the builder"""
    w = Wine(screen=False)
    runs = {}
    for arch, exe in (('alpha', '/work/run/bin/thr.exe'), ('i386', OWN + '/i386/thr.exe')):
        if PLANT == 'threads' and arch == 'alpha':
            exe = '/work/own/alpha/thr-planted.exe'
        if not have('m09.thr.%s' % arch, '15 thread tests, %s' % arch, exe):
            continue
        used(exe)
        counts = []
        for n in range(int(os.environ.get('AXP98_THREAD_ROUNDS', '3'))):
            rc, out, ms = w.run(exe, timeout=180)
            text = out.decode(errors='replace').replace('\r', '')
            with open(OUT + '/thr-%s-%d.log' % (arch, n), 'w') as f:
                f.write(text + w.err)
            counts.append((rc, len(re.findall('^PASS', text, re.M)), re.findall('^FAIL (.*)', text, re.M)))
            m = re.search(r'one thread (\d+) ms, (\d+) threads with the same work each (\d+) ms', text)
            if m:
                runs.setdefault(arch, []).append(tuple(map(int, m.groups())))
        check('m09.thr.%s' % arch, '15 thread tests, %d rounds, %s' % (len(counts), arch), bool(counts) and all(c == (0, 15, []) for c in counts)
              and machine(exe) == (ALPHA if arch == 'alpha' else I386), counts, ms if counts else None)
    for arch, r in runs.items():
        one, many, together = sorted(r, key=lambda x: x[2])[len(r) // 2]
        value('%s: one thread' % arch, one, 'ms')
        value('%s: %d threads with the same work each' % (arch, many), together, 'ms')
    if len(runs) == 2:
        # the i386 loop is so short that its time says little: measured, not judged
        gain = {a: max(x[0] * x[1] / max(1, x[2]) for x in r) for a, r in runs.items()}
        value('speed-up by 8 threads, Alpha', round(gain['alpha'], 1))
        value('speed-up by 8 threads, i386', round(gain['i386'], 1))
        skip('m09.cores', 'one thread per core reaches 80 % of the speed-up of i386', 'the program uses at most 8 threads; a longer test is needed')
    # the builder's tests for faults, C++ exceptions and the C runtime
    def counted(name, text, exe, want, *args, env=None, cwd=None):
        if not have('m09.' + name, text, exe):
            return
        used(exe)
        rc, out, ms = w.run(exe if cwd is None else os.path.basename(exe), *args, timeout=180, env=env, cwd=cwd)
        text_out = out.decode(errors='replace').replace('\r', '')
        with open(OUT + '/%s.log' % name, 'w') as f:
            f.write(text_out + w.err)
        m = re.findall(r'(\d+) of (\d+)(?: tests)? passed', text_out)
        got = tuple(map(int, m[-1])) if m else None
        check('m09.' + name, text, rc == 0 and got == (want, want), 'exit code %s, %s of %s passed' % (rc, *(got or ('?', '?'))), ms)
    T = '/work/run/bin/'
    counted('fault', "memory faults, the builder's 38 tests", T + 'fault.exe', 38)
    counted('rules', "unwinding, exception blocks, setjmp, registers, the builder's 364 tests", T + 'rules.exe', 364)
    counted('cxxeh', "C++ exceptions with our msvcrt, the builder's 46 tests", T + 'cxxeh.exe', 46)
    own = '/tmp/own'
    if have('m09.cxxeh-own', "C++ exceptions with the user's msvcrt", T + 'cxxeh.exe', CORE + '/msvcrt.dll'):
        os.makedirs(own, exist_ok=True)
        shutil.copy(T + 'cxxeh.exe', own)
        shutil.copy(used(CORE + '/msvcrt.dll'), own)
        w.stop()                                      # see m04: a running server knows only its own msvcrt
        # "goto": each catch block ends as compiled programs end it. The builder writes that the msvcrt of NT 4 fails
        # when a catch block returns instead; whether that is so on NT itself is not known here.
        counted('cxxeh-own', "C++ exceptions with the user's msvcrt, the builder's 46 tests", own + '/cxxeh.exe', 46, 'goto', env={'WINEDLLOVERRIDES': 'mscoree=;mshtml=;msvcrt=n'}, cwd=own)
        os.makedirs('/tmp/crt', exist_ok=True)
        shutil.copy(CORE + '/msvcrt.dll', '/tmp/crt')
        counted('cxxeh-folder', "the same with AXP98_OWN_DLLS", T + 'cxxeh.exe', 46, 'goto', env={'AXP98_OWN_DLLS': '/tmp/crt'})
        w.stop()
        shutil.copy(CORE + '/msvcrt.dll', '/tmp/origcrt.dll')
        counted('crtcmp', "C runtime functions against the user's msvcrt, the builder's 2593 comparisons", T + 'crtcmp.exe', 2593, 'Z:\\tmp\\origcrt.dll')
    skip('m09.rest', 'an original C++ program, and more kinds of faults and threads', 'the test programs for it do not exist yet')
    w.close()


if __name__ == '__main__':
    {'m00': m00, 'm03': m03, 'm04': m04, 'm05': m05, 'm07': m07, 'm08': m08, 'm09': m09}[M]()
    put(end=True)
