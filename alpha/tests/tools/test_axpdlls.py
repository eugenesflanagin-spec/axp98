#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin.
"""Test of alpha/tools/axpdlls with made-up libraries: folder, disc image, compressed files, wrong processors, names of
Wine's own libraries, damaged files. Needs bsdtar; the cabinet part needs gcab or lcab and is skipped without."""
import os, shutil, struct, subprocess, sys, tempfile

TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'tools', 'axpdlls')
bad = count = 0


def image(machine=0x184, magic=0x10b, flags=0x2102, imports=(), version=(1, 0)):
    """A small library: headers, one section with the import table and the head of a version resource"""
    data, names = bytearray(20 * (len(imports) + 1)), []
    for n, name in enumerate(imports):
        struct.pack_into('<IIIII', data, 20 * n, 0, 0, 0, 0x1000 + len(data), 0x1000)
        data += name.encode() + b'\0'
    data += bytes(-len(data) % 4) + struct.pack('<IIII', 0xfeef04bd, 0x10000, version[0] << 16 | version[1], 0)
    head = b'MZ' + bytes(58) + struct.pack('<I', 64) + b'PE\0\0' + struct.pack('<HHIIIHH', machine, 1, 0, 0, 0, 224, flags)
    optional = bytearray(224)
    struct.pack_into('<H', optional, 0, magic)
    struct.pack_into('<I', optional, 92, 16)
    if imports:
        struct.pack_into('<II', optional, 104, 0x1000, 20 * (len(imports) + 1))
    section = struct.pack('<8sIIII', b'.rdata', len(data), 0x1000, len(data), 0x200) + bytes(16)
    head += bytes(optional) + section
    return head + bytes(0x200 - len(head)) + bytes(data)


def szdd(data):
    """The simplest valid form: only literal bytes"""
    out = b'SZDD\x88\xf0\x27\x33A\0' + struct.pack('<I', len(data))
    for i in range(0, len(data), 8):
        out += b'\xff' + data[i:i + 8]
    return out


def check(name, good):
    global bad, count
    count += 1
    bad += not good
    print(('PASS ' if good else 'FAIL ') + name)


with tempfile.TemporaryDirectory(prefix='test-axpdlls-') as top:
    prefix, disc = os.path.join(top, 'prefix'), os.path.join(top, 'disc')
    system, target = (os.path.join(prefix, 'drive_c/windows', name) for name in ('sysalpha', 'alphadlls'))
    os.makedirs(system)
    os.makedirs(os.path.join(disc, 'ALPHA'))

    def put(name, data, folder=os.path.join(disc, 'ALPHA')):
        with open(os.path.join(folder, name), 'wb') as file:
            file.write(data)

    def tool(*args):
        return subprocess.run([sys.executable, TOOL, '--prefix', prefix, *args], capture_output=True, text=True)

    def copied(name):
        try:
            with open(os.path.join(target, name), 'rb') as file:
                return file.read()
        except FileNotFoundError:
            return None

    result = tool(disc, 'one.dll')
    check('a folder that is no prefix for Alpha is refused', result.returncode == 2 and 'not a Wine prefix' in result.stderr)
    put('ntdll.dll', image(), system)
    put('msvcrt.dll', image(), system)
    put('ONE.DLL', image(imports=['TWO.dll', 'MSVCRT.dll', 'one.dll']))
    put('TWO.DL_', szdd(image(imports=['three.dll'])))
    put('MSVCRT.DLL', image())
    put('INTEL.DLL', image(machine=0x14c))
    put('AXP64.DLL', image(machine=0x284, magic=0x20b))
    put('PROG.DLL', image(flags=0x102))
    put('HURT.DLL', image()[:100])
    put('HURT2.DL_', szdd(image())[:-40])
    put('TEXT.DLL', b'only text')
    os.mkdir(os.path.join(disc, 'OLD'))
    put('VER.DLL', image(version=(4, 0)), os.path.join(disc, 'OLD'))
    put('VER.DLL', image(version=(4, 2)))

    result = tool(disc, 'ONE', 'msvcrt', 'ver.dll')
    check('a library that is needed and missing gives exit code 1', result.returncode == 1 and 'three.dll' in result.stdout)
    check('copied from the folder', copied('one.dll') == image(imports=['TWO.dll', 'MSVCRT.dll', 'one.dll']))
    check('library needed by it, unpacked', copied('two.dll') == image(imports=['three.dll']))
    check("Wine's own library is not copied", copied('msvcrt.dll') is None and 'Wine has this library itself' in result.stdout)
    check('newest version', copied('ver.dll') == image(version=(4, 2)))
    for name, text in (('intel', 'Intel'), ('axp64', '64-bit'), ('prog', 'a program'), ('hurt', 'damaged'),
                       ('hurt2', 'damaged'), ('text', 'not a Windows'), ('nothing', 'not on this disc')):
        result = tool(disc, name)
        check(f'refused: {name}', result.returncode == 1 and text in result.stdout and copied(name + '.dll') is None)
    for name in ('../ntdll.dll', '/etc/passwd', '..', 'a/b.dll', '.dll'):
        check(f'bad name {name}', tool(disc, name).returncode == 2)

    program = os.path.join(top, 'program')
    os.mkdir(program)
    put('test.exe', image(flags=0x102, imports=['beside.dll', 'msvcrt.dll', 'four.dll']), program)
    put('BESIDE.DLL', image(imports=['five.dll']), program)
    put('FOUR.DLL', image())
    put('FIVE.DLL', image())
    result = tool('--check', os.path.join(program, 'test.exe'))
    check('check names what is missing, also for libraries beside the program',
          result.returncode == 1 and 'missing: four.dll, five.dll' in result.stdout and copied('four.dll') is None)
    iso = os.path.join(top, 'disc.iso')
    subprocess.run(['bsdtar', '-cf', iso, '--format', 'iso9660', '-C', disc, '.'], check=True)
    result = tool(iso, '--for', os.path.join(program, 'test.exe'))
    check('for a program, from a disc image', result.returncode == 0 and copied('four.dll') == image() == copied('five.dll'))
    check('then nothing is missing', tool('--check', os.path.join(program, 'test.exe')).returncode == 0)
    # names out of a program file: no sign that steers the terminal is shown, and no path or pattern is looked for
    put('strange.exe', image(imports=['a\x1b[31m\nb.dll', 'alpha/four.dll', '..\\\\four.dll', '*.dll', '..'], flags=0x102), program)
    for args in (['--check', os.path.join(program, 'strange.exe')], [disc, '--for', os.path.join(program, 'strange.exe')]):
        result = tool(*args)
        text = result.stdout + result.stderr
        check(f'strange names are shown as plain text: {args[0] == "--check"}',
              result.returncode == 1 and '\x1b' not in text and '[31m' in text and 'Traceback' not in text)
    check('strange names are never looked for', result.stdout.count('no library can have this name') == 5 and
          len(result.stdout.splitlines()) == 5)
    check('no temporary files stay', not [name for name in os.listdir(target) if name.startswith('.')])

    # without --prefix: WINEPREFIX, or else the Windows folder of the launcher
    def bare(**variables):
        return subprocess.run([sys.executable, TOOL, '--check', os.path.join(program, 'test.exe')], capture_output=True, text=True,
                              env={'PATH': os.environ['PATH'], 'HOME': top, **variables})
    result = bare()
    check('no prefix at all: says how to make one', result.returncode == 2 and 'axp98 --prepare' in result.stderr)
    data = os.path.join(top, '.local', 'share')
    os.makedirs(os.path.join(data, 'axp98', 'alpha'))
    os.symlink(prefix, os.path.join(data, 'axp98', 'alpha', 'prefix'))
    check('the Windows folder of the launcher is found', bare().returncode == 0)
    check('also at another place', bare(HOME='/nonexistent', XDG_DATA_HOME=data).returncode == 0)
    check('WINEPREFIX counts more', 'not a Wine prefix' in bare(WINEPREFIX=disc).stderr)

    maker = shutil.which('gcab') or shutil.which('lcab')
    if maker and shutil.which('cabextract'):
        put('CABBED.DLL', image(version=(7, 0)), top)
        cabinet = os.path.join(disc, 'MORE.CAB')
        subprocess.run([maker] + (['-c', cabinet, 'CABBED.DLL'] if 'gcab' in maker else ['CABBED.DLL', cabinet]), cwd=top,
                       check=True, stdout=subprocess.DEVNULL)
        check('library in a cabinet', tool(disc, 'cabbed').returncode == 0 and copied('cabbed.dll') == image(version=(7, 0)))
    else:
        print('SKIP cabinets: gcab or lcab, and cabextract are needed')

print(f'{count - bad} of {count} passed')
sys.exit(bad != 0)
