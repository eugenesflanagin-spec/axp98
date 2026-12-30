#!/usr/bin/env python3
# axp98 - compiled C on the engine: test.c for Alpha and for the host must print the same
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
"""run.py --engine PE_RUN --work DIR [--long] [--seed N] [--seeds N]

Needs a clang and lld with the Alpha target for Windows (for example the ones of nt31toolchain); no ordinary
distribution has them. The environment variable ALPHA_TOOLS says how to reach them: it is put in front of every
command, and {dir} in it becomes the work folder, which must be the current folder of the command:
    ALPHA_TOOLS='/opt/nt31toolchain/run.sh {dir}'
Without it, clang and lld-link from PATH are tried. Without a compiler for Alpha the test is skipped (exit code 0).
"""
import argparse
import os
import random
import shlex
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, 'test.c')
MAGIC = b'axp98-control-1\0'
FLAGS = '-fno-stack-protector -ffp-contract=off -fno-strict-aliasing -fwrapv -fno-math-errno'.split()
IEEE, SQRT = 1, 2
FEATURES = {'ev4': [], 'ev56': ['bwx'], 'ev6': ['bwx', 'fix', 'cix']}
QUICK = [('O0', 'ev4', 0), ('O2', 'ev4', 1), ('O1', 'ev56', 0), ('O2', 'ev6', 1)]
LONG = [(o, cpu, ieee) for o in ('O0', 'O1', 'O2', 'Os') for cpu in FEATURES for ieee in (0, 1)]
TIMEOUT = 300


class Tools:
    def __init__(self, work):
        self.work = work
        self.prefix = [work if p == '{dir}' else p for p in shlex.split(os.environ.get('ALPHA_TOOLS', ''))]

    def run(self, *command):
        try:
            r = subprocess.run(self.prefix + list(command), cwd=self.work, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=TIMEOUT)
        except OSError as e:
            return str(e)
        except subprocess.TimeoutExpired:
            return '%s: no end after %d seconds' % (command[0], TIMEOUT)
        return '' if r.returncode == 0 else r.stdout or 'exit code %d' % r.returncode

    def compile(self, source, out, *flags):
        return self.run('clang', '--target=alpha-windows-msvc', '-ffreestanding', *FLAGS, *flags, '-c', source, '-o', out)


def write(path, data):
    with open(path, 'wb') as f:
        f.write(data)


def build(tools, opt, cpu, ieee):
    """The finished program, and '' or what went wrong"""
    name = 'c-%s-%s%s' % (opt, cpu, '-ieee' if ieee else '')
    flags = ['-' + opt]
    for feature in FEATURES[cpu] + ['ieee'] * ieee:
        flags += ['-Xclang', '-target-feature', '-Xclang', '+' + feature]
    if 'fix' in FEATURES[cpu]:
        flags.append('-DSQRT')
    error = tools.compile('test.c', name + '.o', *flags) or \
        tools.run('lld-link', '/subsystem:console', '/entry:start', '/nodefaultlib', '/out:' + name + '.exe',
                  name + '.o', 'host.lib')
    return name, error


def patched(program, out, seed, modes, detail):
    """A copy of the program with other contents of `control`"""
    with open(program, 'rb') as f:
        data = f.read()
    at = data.find(MAGIC)
    if at < 0 or data.find(MAGIC, at + 1) >= 0:
        raise SystemExit('compiled: no single control block in ' + program)
    at += len(MAGIC)
    write(out, data[:at] + struct.pack('<QQQ', seed, modes, detail) + data[at + 24:])
    os.chmod(out, 0o755)
    return out


def output(command):
    try:
        r = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return ['no end after %d seconds' % TIMEOUT]
    lines = r.stdout.decode('latin-1').splitlines()
    if r.returncode or r.stderr:
        lines.append('exit code %d %s' % (r.returncode, r.stderr.decode('latin-1').strip()[:300]))
    return lines


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--engine', required=True, help='the program pe_run')
    p.add_argument('--work', required=True)
    p.add_argument('--long', action='store_true', help='all optimisation levels and processors, more seeds')
    p.add_argument('--seed', type=int)
    p.add_argument('--seeds', type=int)
    args = p.parse_args()
    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(1 << 31)
    seeds = args.seeds or (6 if args.long else 1)
    work = os.path.join(os.path.abspath(args.work), 'compiled')
    os.makedirs(work, exist_ok=True)
    engine = os.path.abspath(args.engine)
    tools = Tools(work)

    write(os.path.join(work, 'probe.c'), b'double probe(double a, long long b) { return a * b; }\n')
    error = tools.compile('probe.c', 'probe.o')
    if error:
        if tools.prefix:                        # asked for, so it has to work
            print(error[:2000])
            print('compiled: the compiler named in ALPHA_TOOLS does not work')
            return 1
        print('compiled: SKIPPED, no clang with an Alpha target found (see ALPHA_TOOLS in compiled/run.py)')
        return 0

    with open(SOURCE, 'rb') as f:
        write(os.path.join(work, 'test.c'), f.read())
    write(os.path.join(work, 'host.def'), b'LIBRARY host.dll\nEXPORTS\nGetStdHandle\nWriteFile\nExitProcess\nqsort\n')
    error = tools.run('llvm-dlltool', '-m', 'alpha', '-d', 'host.def', '-l', 'host.lib')
    if error:
        print(error[:2000])
        print('compiled: no import library')
        return 1
    host = os.path.join(work, 'c-host')
    subprocess.run([os.environ.get('CC', 'gcc'), '-DHOST', '-O1', '-w', *FLAGS, '-o', host, SOURCE, '-lm'], check=True)

    print('compiled: first seed %d' % seed)
    builds = runs = failed = 0
    want = {}
    for opt, cpu, ieee in LONG if args.long else QUICK:
        name, error = build(tools, opt, cpu, ieee)
        if error:
            failed += 1
            print('FAILED to build %s:\n%s' % (name, error[:2000]))
            continue
        builds += 1
        modes = IEEE * ieee + SQRT * (ieee and 'fix' in FEATURES[cpu])
        for s in range(seed, seed + seeds):
            def results(detail):
                def host_result():
                    return output([patched(host, host + '-run', s, modes, detail)])
                if detail:
                    reference = host_result()
                else:
                    if (s, modes) not in want:
                        want[s, modes] = host_result()
                    reference = want[s, modes]
                exe = patched(os.path.join(work, name + '.exe'), os.path.join(work, name + '-run.exe'), s, modes, detail)
                return reference, output([engine, '--cpu', cpu] + ['--relocate'] * (s & 1) + [exe])
            reference, got = results(0)
            runs += 1
            if reference == got and reference[-1] == 'end':
                continue
            failed += 1
            at = next((i for i, (a, b) in enumerate(zip(reference, got)) if a != b), min(len(reference), len(got)))
            print('FAILED %s seed %d: host "%s", Alpha "%s"' % (name, s, ' '.join(reference[at:at + 1]),
                                                              ' '.join(got[at:at + 1])))
            reference, got = results(at + 1)            # the first value of this group that differs
            for a, b in zip(reference, got):
                if a != b:
                    print('    first difference (line and count in hex): host "%s", Alpha "%s"' % (a, b))
                    break
    print('compiled: %d builds, %d runs, %d failed' % (builds, runs, failed))
    return failed != 0


if __name__ == '__main__':
    sys.exit(main())
