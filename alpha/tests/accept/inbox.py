#!/usr/bin/env python3
"""inbox.py MILESTONE: the part of a milestone script that runs in the closed box (see accept.py).

axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

/work is the judge's folder, /accept this folder, /orig the user's own Alpha programs. Each check is one JSON line in
/work/out/MILESTONE/checks.jsonl. Pictures stay in that folder; they show programs of others and are not published.
"""
import hashlib, json, os, random, re, shutil, struct, subprocess, sys, time

M = sys.argv[1]
OUT = '/work/out/' + M
PLANT = os.environ.get('AXP98_PLANT', '')          # name of a planted fault, only for selftest.py
BUILD = '/work/build-wine'
WINE, SERVER = BUILD + '/wine', BUILD + '/server/wineserver'
ORIG, CORE = '/work/originals/alpha', '/work/originals/alpha-core'
REF, OWN = '/work/originals/i386', '/work/own'
KIT = '/orig/resource-kit/ALPHA'
AXPRUN = '/work/engine/axprun'
os.makedirs(OUT, exist_ok=True)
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
    o = struct.unpack_from('<I', d, 60)[0] if d[:2] == b'MZ' else 0
    return d, o if d[o:o + 4] == b'PE\0\0' else 0


def machine(path):
    d, o = pe(path)
    return struct.unpack_from('<H', d, o + 4)[0] if o else 0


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
    def __init__(self, prefix='/work/prefix', screen=True):
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('WINE')}
        self.env.update(WINEPREFIX=prefix, WINEDEBUG='-all,err+all', WINEDLLOVERRIDES='winemenubuilder.exe=d;mscoree=;mshtml=',
                        XDG_RUNTIME_DIR='/tmp/run')
        os.makedirs('/tmp/run', mode=0o700, exist_ok=True)
        self.procs = []
        if screen:
            os.makedirs('/tmp/.X11-unix', mode=0o1777, exist_ok=True)
            self.procs.append(subprocess.Popen(['Xvfb', ':7', '-screen', '0', '1024x768x24', '-nolisten', 'tcp'],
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
        try:
            p = subprocess.run([WINE, *args], env=dict(self.env, **(env or {})), capture_output=True, timeout=timeout, cwd=cwd, stdin=stdin)
        except subprocess.TimeoutExpired as e:
            return None, (e.stdout or b''), ms_since(t)
        self.err = p.stderr.decode(errors='replace')
        return p.returncode, p.stdout, ms_since(t)

    def stop(self):
        subprocess.run([SERVER, '-k'], env=self.env, stderr=subprocess.DEVNULL)
        subprocess.run([SERVER, '-w'], env=self.env, stderr=subprocess.DEVNULL)

    def close(self):
        self.stop()
        for p in reversed(self.procs):
            p.terminate()
            p.wait()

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
        subprocess.run(['import', '-window', self.win, path], env=self.w.env, stderr=subprocess.DEVNULL)
        if not os.path.exists(path):
            return None
        return Image.open(path).convert('RGB')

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


def is_alpha(prog):
    """does this process run Alpha code? The file says 0x184, and our CPU module and the Alpha ntdll are in its memory"""
    names = {re.sub(r'.*/((?:sysalpha|syswow64|system32|[^/]*-windows)/[^/]*)$', r'\1', m) for m in prog.modules()}
    cpu = [n for n in names if n.endswith('/wow64axp.dll')]
    nt = [n for n in names if n in ('sysalpha/ntdll.dll', 'alpha-windows/ntdll.dll')]
    other = [n for n in names if n.endswith('/wow64cpu.dll')]
    return bool(cpu and nt and not other), ', '.join(sorted(cpu + nt + other)) or 'neither the CPU module nor the Alpha ntdll'


def differ(a, b, masks=()):
    """(number of different pixels, box around them, size equal)"""
    import numpy
    if a is None or b is None:
        return -1, None, False
    if a.size != b.size:
        return -1, None, False
    d = (numpy.asarray(a).astype(int) != numpy.asarray(b).astype(int)).any(axis=2)
    for x0, y0, x1, y1 in masks:
        d[y0:y1, x0:x1] = False
    if not d.any():
        return 0, None, True
    y, x = d.any(axis=1).nonzero()[0], d.any(axis=0).nonzero()[0]
    return int(d.sum()), (int(x[0]), int(y[0]), int(x[-1]) + 1, int(y[-1]) + 1), True


def colours(im):
    return len(im.getcolors(1 << 24) or ()) if im else 0


def compare(name, text, alpha, i386, masks=(), limit=0):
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
    env = dict(os.environ, AXP_DLL_DIR=CORE)
    p = subprocess.run(['make', '-C', '/work/axp98/alpha', 'B=/work/engine', 'test'], env=env, capture_output=True, text=True)
    with open(OUT + '/unit.log', 'w') as f:
        f.write(p.stdout + p.stderr)
    check('m00.unit', "the engine's unit tests, with the address limit", p.returncode == 0 and 'skipped' not in p.stdout,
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
            p = subprocess.run([AXPRUN, *a], capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            return None, b'', 120000
        return p.returncode, p.stdout, ms_since(t)
    for n in '12':
        with open('/work/out/t%s.txt' % n, 'rb') as f:
            want = f.read()
        if have('m00.cat' + n, 'original cat in axprun, file %s' % n, cat, AXPRUN):
            rc, out, ms = run(cat, '/work/out/t%s.txt' % n)
            check('m00.cat' + n, 'original cat in axprun, file %s' % n, rc == 0 and out.replace(b'\r\n', b'\n') == want, 'exit code %s, %d bytes' % (rc, len(out)), ms)
    if have('m00.wc', 'original wc in axprun', wc, AXPRUN):
        rc, out, ms = run(wc, '/work/out/t1.txt', '/work/out/t2.txt')
        want = subprocess.run(['wc', '/work/out/t1.txt', '/work/out/t2.txt'], capture_output=True, text=True).stdout
        got = [l.split()[:3] for l in out.decode(errors='replace').splitlines() if l.strip()][:2]
        check('m00.wc', 'original wc in axprun counts like the wc of the PC', rc == 0 and got == [l.split()[:3] for l in want.splitlines()][:2], got, ms)
    if have('m00.sleep', 'original sleep in axprun', sleep, AXPRUN):
        rc, out, ms = run(sleep, '2')
        check('m00.sleep', 'original sleep 2 in axprun ends with 0 after 2 seconds', rc == 0 and 2000 <= ms < 5000, 'exit code %s, %d ms' % (rc, ms), ms)
    if os.path.exists('/work/axp98/alpha/include/axp_abi.h'):
        skip('m00.abi', 'the four tables of offsets are equal', 'axp_abi.h exists now, but this script has no check for it yet')
    else:
        skip('m00.abi', 'axp_abi.h compiles for four targets with equal offsets', 'axp_abi.h is not in the judged commit (package WP3)')


def m03():
    """the real Alpha DLLs start a program"""
    w = Wine(screen=False)
    rc, ms = w.new_prefix()
    n = {d: len(os.listdir('/work/prefix/drive_c/windows/' + d)) if os.path.isdir('/work/prefix/drive_c/windows/' + d) else 0
         for d in ('system32', 'syswow64', 'sysalpha')}
    check('m03.prefix', 'a fresh prefix is made without an error', rc == 0 and n['sysalpha'] > 400, 'exit code %s, files: %s' % (rc, n), ms)
    nt1 = '/work/tests/wine/bin/nt1.exe'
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
    skip('m03.registers', 'gp, FPCR, Psr, stack limits and TEB fields as fixed in I2', 'needs axp_abi.h and the program of package WP3')
    base = OWN + '/alpha/base.exe'
    if have('m03.moved', 'a DLL works at a changed address', base):
        used(base)
        rc, out, ms = w.run(base, cwd=OWN + '/alpha')
        check('m03.moved', 'two DLLs for the same address: one is moved, both work', rc == 0, out.decode(errors='replace').replace('\r', '').replace('\n', '; '), ms)
        ref = OWN + '/i386/base.exe'
        rc, out, ms = w.run(ref, cwd=OWN + '/i386')
        check('m03.moved-i386', 'the same with the i386 build (reference)', rc == 0, out.decode(errors='replace').replace('\r', '').replace('\n', '; '), ms)
    w.close()


def m04():
    """original console programs"""
    w = Wine(screen=False)
    text_files()
    cat, wc, sleep = KIT + '/FILEBAT/CAT.EXE', KIT + '/FILEBAT/WC.EXE', KIT + '/FILEBAT/SLEEP.EXE'
    wait = KIT + '/COMPDIAG/WAIT.EXE'
    t1, t2 = '/work/out/t1.txt', '/work/out/t2.txt'
    if not os.path.isdir('/work/prefix'):
        w.new_prefix()

    # 1. the script of the builder, unchanged, from the judged commit
    if have('m04.builder', "the builder's script m2.sh, 10 checks", cat, wc, sleep, '/work/tests/wine/bin/hello.exe'):
        os.makedirs('/work/run', exist_ok=True)
        shutil.copy(t1, '/work/run/t1.txt')
        shutil.copy(t2, '/work/run/t2.txt')
        p = subprocess.run(['bash', '/work/tests/wine/m2.sh'], env=dict(w.env, WINE=WINE, WINESERVER=SERVER), capture_output=True, text=True, cwd='/work/run')
        with open(OUT + '/m2.log', 'w') as f:
            f.write(p.stdout + p.stderr)
        good, bad = len(re.findall('^PASS', p.stdout, re.M)), re.findall('^FAIL (.*)', p.stdout, re.M)
        check('m04.builder', "the builder's script m2.sh", good == 10 and not bad and p.returncode == 0, '%d passed, failed: %s' % (good, bad))

    # 2. the same programs beside our test tool, byte for byte
    def both(name, text, exe, *args, stdin=None):
        if not have('m04.' + name, text, exe, AXPRUN):
            return
        used(exe)
        shown = exe
        if PLANT == 'program' and exe == cat:
            shown = wc
        def data():
            return open(stdin, 'rb') if stdin else subprocess.DEVNULL
        rc, out, ms = w.run(shown, *args, stdin=data())
        q = subprocess.run([AXPRUN, exe, *args], capture_output=True, stdin=data())
        ok = rc == q.returncode and out == q.stdout
        check('m04.' + name, text + ': same bytes and exit code as in axprun', ok and out + b'x' != b'x' or ok and exe in (sleep, wait),
              'exit codes %s and %s, %d and %d bytes' % (rc, q.returncode, len(out), len(q.stdout)), ms)
        return out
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
            rc2, out2, ms2 = w.run(own + '/wait.exe', '1', env=env, cwd=own)
            check('m04.wait-own', "original wait 1 with the user's msvcrt gives the same", rc2 == rc and out2 == out and 1000 <= ms2 < 8000,
                  'exit code %s, output %r, %s' % (rc2, out2, w.err.strip()[:200]), ms2)
            # is it really that file?
            p = subprocess.Popen([WINE, 'wait.exe', '3'], cwd=own, env=dict(w.env, **env), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(2)
            with open('/proc/%d/maps' % p.pid) as f:
                maps = f.read()
            p.wait()
            check('m04.wait-own-file', "the user's msvcrt was really in use", '/tmp/wait/msvcrt.dll' in maps and 'sysalpha/msvcrt.dll' not in maps)

    # 4. a program that cannot be moved is at its own address
    fixed = None
    for exe in (sleep, cat, wc, wait):
        if os.path.exists(exe):
            d, o = pe(exe)
            if struct.unpack_from('<H', d, o + 22)[0] & 1:
                fixed = exe
                break
    if fixed is None:
        skip('m04.base', 'a program without relocations is at its own address', 'none of the four programs is without relocations')
    else:
        d, o = pe(fixed)
        base = struct.unpack_from('<I', d, o + 52)[0]
        p = subprocess.Popen([WINE, fixed, *(['3'] if fixed in (sleep, wait) else ['-'])], env=w.env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        with open('/proc/%d/maps' % p.pid) as f:
            at = [l for l in f if l.startswith('%08x-' % base) and l.rstrip().lower().endswith(os.path.basename(fixed).lower())]
        p.stdin.close()
        p.wait()
        check('m04.base', 'a program without relocations is at its own address', bool(at), '%s wants 0x%x: %s' % (os.path.basename(fixed), base, at[0].split()[0] if at else 'not there'))

    # 5. what GetSystemInfo says
    hello = '/work/tests/wine/bin/hello.exe'
    if have('m04.sysinfo', 'GetSystemInfo', hello):
        rc, out, _ = w.run(hello)
        m = re.search(rb'architecture (\d+) level (\d+) processors (\d+) page size (\d+)', out)
        got = tuple(map(int, m.groups())) if m else None
        check('m04.sysinfo', 'GetSystemInfo: Alpha (2), level 21164, all processors of the PC, pages of 8 KB or 4 KB', bool(got) and got[:3] == (2, 21164, os.cpu_count()) and got[3] in (4096, 8192), got)
        skip('m04.cputype', 'dwProcessorType is 21064 (design 7.5)', 'the program of the builder does not print it')
    skip('m04.msvcrt', "Wine's msvcrt tests at -O0, -O2 and for i386 agree", 'the build has no tests of Wine (packages WP4 and WP7)')

    # 6. times
    if os.path.exists(hello):
        times = sorted(w.run(hello)[2] for _ in range(5))
        value('start and end of a small program', times[2], 'ms')
    speed = OWN + '/alpha/speed.exe'
    if have('m04.speed', 'a loop with a known number of instructions', speed):
        rc, out, _ = w.run(speed, '20000000', timeout=120)
        m = re.search(rb'(\d+) instructions (\d+) ms', out)
        if check('m04.speed', 'a loop with a known number of instructions ends', rc == 0 and bool(m), out.decode(errors='replace').strip()):
            value('speed of the interpreter', round(int(m.group(1)) / max(1, int(m.group(2))) / 1000, 1), 'million instructions per second')
    w.close()


def m05():
    """our own window; today only the message box of the builder"""
    w = Wine()
    if not os.path.isdir('/work/prefix'):
        w.new_prefix()
    pics = {}
    for arch, exe in (('alpha', '/work/tests/wine/bin/msgbox.exe'), ('i386', OWN + '/i386/msgbox.exe')):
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
        p.key('Right' if PLANT == 'answer' else 'Left')
        p.key('Return')
        rc = p.end()
        check('m05.%s.answer' % arch, 'Return on the button Yes ends it with 6, %s' % arch, rc == 6, 'exit code %s' % rc)
    if len(pics) == 2:
        # the text names the processor, so the first line differs
        n, box, same = differ(pics['alpha'], pics['i386'])
        value('pixels that differ between Alpha and i386', n)
        check('m05.picture', 'size equal to that of the i386 build, only the line with the processor differs',
              same and (n == 0 or box[3] - box[1] <= 16), 'different: %s pixels in %s' % (n, box))
    for part, why in (('own window with title, class and icon, both sessions', 'program of package WP8'),
                      ('colour at five points, timer, key, mouse, resize, clipboard', 'program of package WP8'),
                      ('German and Japanese keyboard layout', 'program of package WP8'),
                      ('Wayland session', 'this build has no Wayland driver (package WP7)'),
                      ("Wine's ntdll, kernel32 and user32 tests (gate G3)", 'this build has no tests of Wine')):
        skip('m05.' + re.sub(r'\W+', '-', part.lower())[:24], part, why)
    w.close()


FREEZE = {'LD_PRELOAD': '/usr/lib/faketime/libfaketime.so.1', 'FAKETIME': '2026-01-02 10:11:12', 'FAKETIME_DONT_FAKE_MONOTONIC': '1', 'DONT_FAKE_MONOTONIC': '1'}


def open_both(w, name, steps, title, masks=(), args=(), limit=0, m='m08', env=None, ends=0, close=None):
    """Starts the Alpha program and its i386 build, does the same steps in both and compares every picture.
    steps(prog, shot) gets the program and a function that takes a picture under a name."""
    a, i = ORIG + '/%s.exe' % name, REF + '/%s.exe' % name
    pics = {}
    for arch, exe in (('i386', i), ('alpha', a)):
        if not have('%s.%s.%s' % (m, name, arch), 'original %s, %s' % (name, arch), exe):
            continue
        if PLANT == 'wrong-machine' and arch == 'alpha':
            exe = i
        used(exe)
        w.stop()                                      # each program begins with a server of its own and no program before it
        p = Program(w, exe, '%s-%s' % (name, arch), env=env)
        ok = check('%s.%s.%s.window' % (m, name, arch), 'original %s, %s: its window appears' % (name, arch),
                   bool(p.win) and re.search(title, p.title()) is not None, p.title() if p.win else 'no window, exit code %s' % p.p.poll(), p.ms)
        if not ok:
            p.kill()
            continue
        time.sleep(1.5)
        if arch == 'alpha':
            check('%s.%s.machine' % (m, name), 'original %s: the process runs Alpha code' % name, machine(exe) == 0x184 and is_alpha(p)[0],
                  'machine 0x%x, %s' % (machine(exe), is_alpha(p)[1]))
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
    if len(pics) == 2:
        for what in pics['i386']:
            im = pics['alpha'].get(what)
            check('%s.%s.%s.drawn' % (m, name, what), 'original %s, picture "%s": something is drawn' % (name, what), colours(im) >= 3, '%d colours' % colours(im))
            compare('%s.%s.%s.equal' % (m, name, what), 'original %s, picture "%s": equal to the i386 build' % (name, what), im, pics['i386'][what],
                    masks.get(what, ()) if isinstance(masks, dict) else masks, limit)
    return pics


def reg_delete(w, key):
    w.run('reg', 'delete', key, '/f')


def m07():
    """first original windows"""
    w = Wine()
    if not os.path.isdir('/work/prefix'):
        w.new_prefix()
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

    for arch in ('i386', 'alpha'):
        reg_delete(w, 'HKCU\\Software\\Microsoft\\winmine')
    pics = open_both(w, 'winmine', winmine, r'^Minesweeper', m='m07')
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
        check('m07.winmine.clicks', 'winmine: %g minutes of random clicks without a stop' % minutes, bool(p.win) and p.p.poll() is None, '%d clicks, %d games' % (clicks, faces))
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
    skip('m07.wayland', 'the same in a Wayland session', 'this build has no Wayland driver (package WP7)')
    skip('m07.x11', 'the same in an X11 session of a desktop', 'only a private screen (Xvfb) with the window manager metacity')
    w.close()


def w2k_winver(w):
    exe = '/orig/disc3/ALPHA/winver.exe'
    if not have('m07.w2k-winver', 'winver of Windows 2000', exe):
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
    if not os.path.isdir('/work/prefix'):
        w.new_prefix()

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
    reg_delete(w, 'HKCU\\Software\\Microsoft\\Calc')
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
    open_both(w, 'sol', sol, r'^Solitaire', env=FREEZE)
    open_both(w, 'clock', lambda p, shot, arch: None, r'^Clock', env=FREEZE)
    for name, why in (('charmap', 'reported by the builder as without a window'), ('cmd /c with a script', 'no check yet')):
        skip('m08.' + name.split()[0], name, why)
    for part, why in (('double-click, launcher, messages', 'packages WP9 and WP10'), ('printing, 200 % scaling, second monitor, sound, Japanese input', 'package WP7'),
                      ("two Alpha programs at once, one beside the user's own Wine, update of a prefix", 'no check yet'),
                      ("separation in the user's session", 'separation.py exists; the launcher that it has to watch does not (package WP9)')):
        skip('m08.' + re.sub(r'\W+', '-', part.lower())[:20], part, why)
    w.close()


def m09():
    """threads; today the 15 tests of the builder"""
    w = Wine(screen=False)
    if not os.path.isdir('/work/prefix'):
        w.new_prefix()
    runs = {}
    for arch, exe in (('alpha', '/work/tests/wine/bin/thr.exe'), ('i386', OWN + '/i386/thr.exe')):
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
        check('m09.thr.%s' % arch, '15 thread tests, %d rounds, %s' % (len(counts), arch), all(c == (0, 15, []) for c in counts), counts, ms)
    for arch, r in runs.items():
        one, many, together = sorted(r, key=lambda x: x[2])[len(r) // 2]
        value('%s: one thread' % arch, one, 'ms')
        value('%s: %d threads with the same work each' % (arch, many), together, 'ms')
    if len(runs) == 2:
        # the i386 loop is so short that its time says little: measured, not judged
        gain = {a: max(x[0] * x[1] / max(1, x[2]) for x in r) for a, r in runs.items()}
        value('speed-up by 8 threads, Alpha', round(gain['alpha'], 1))
        value('speed-up by 8 threads, i386', round(gain['i386'], 1))
        skip('m09.cores', 'one thread per core reaches 80 % of the speed-up of i386', 'the program uses at most 8 threads; a longer test is needed (package WP3)')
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
    T = '/work/tests/wine/bin/'
    counted('fault', "memory faults, the builder's 38 tests", T + 'fault.exe', 38)
    counted('cxxeh', "C++ exceptions with our msvcrt, the builder's 46 tests", T + 'cxxeh.exe', 46)
    own = '/tmp/own'
    if have('m09.cxxeh-own', "C++ exceptions with the user's msvcrt", T + 'cxxeh.exe', CORE + '/msvcrt.dll'):
        os.makedirs(own, exist_ok=True)
        shutil.copy(T + 'cxxeh.exe', own)
        shutil.copy(used(CORE + '/msvcrt.dll'), own)
        counted('cxxeh-own', "C++ exceptions with the user's msvcrt, the builder's 46 tests", own + '/cxxeh.exe', 46, env={'WINEDLLOVERRIDES': 'mscoree=;mshtml=;msvcrt=n'}, cwd=own)
        shutil.copy(CORE + '/msvcrt.dll', '/tmp/origcrt.dll')
        counted('crtcmp', "C runtime functions against the user's msvcrt, the builder's 2593 comparisons", T + 'crtcmp.exe', 2593, 'Z:\\tmp\\origcrt.dll')
    skip('m09.rest', 'T3, T4, T7, T8, T10, T12, an original C++ program, T1 and T2 over all files, AXP98_CPUS', 'packages WP2, WP3 and WP5')
    w.close()


if __name__ == '__main__':
    {'m00': m00, 'm03': m03, 'm04': m04, 'm05': m05, 'm07': m07, 'm08': m08, 'm09': m09}[M]()
    put(end=True)
