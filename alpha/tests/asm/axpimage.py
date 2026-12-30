# axp98 - program images for the tests: ELF, raw blob and PE
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
"""One assembled source, three outputs.

    image = build(source, {'text': 0x10000000, 'data': 0x10100000}, entry='start')
    write_elf(image, path)     static Alpha Linux program for qemu-alpha
    write_blob(image, path)    for our own runners, see below
    write_pe(source, path)     32-bit PE for Windows NT on Alpha (machine 0x184)

Blob format, little-endian:
    char magic[8] = "AXPBLOB1"; u32 segment count; u32 zero; u64 entry
    per segment: u64 address, u64 memory size, u64 file size, u64 file offset, u64 protection (1 x, 2 w, 4 r)
"""
import os
import struct

from axpasm import Assembler

X, W, R = 1, 2, 4
PAGE = 0x2000


class Segment:
    def __init__(self, addr, data, memsize=None, prot=R | W):
        self.addr, self.data, self.prot = addr, bytes(data), prot
        self.memsize = max(memsize or 0, len(self.data))


class Image:
    def __init__(self, segments, entry, symbols=None):
        self.segments = [s for s in segments if s.memsize]
        self.entry = entry
        self.symbols = symbols or {}
        spans = sorted((s.addr, s.addr + s.memsize) for s in self.segments)
        for (_, end), (start, _) in zip(spans, spans[1:]):
            if end > start:
                raise ValueError('segments overlap at %#x' % start)


def build(source, bases, entry='start', name='<asm>'):
    asm = source if isinstance(source, Assembler) else Assembler(source, name)
    obj = asm.link(bases)
    prot = {'text': R | X, 'rdata': R, 'data': R | W}
    segs = [Segment(bases[s], obj.sections[s], prot=prot[s]) for s in asm.SECTIONS if asm.sizes[s]]
    return Image(segs, obj.symbols[entry], obj.symbols)


# ---------------------------------------------------------------- ELF

EM_ALPHA = 0x9026


def elf_bytes(image):
    n = len(image.segments)
    out = bytearray(b'\x7fELF\x02\x01\x01' + bytes(9))
    out += struct.pack('<HHIQQQIHHHHHH', 2, EM_ALPHA, 1, image.entry, 64, 0, 0, 64, 56, n, 64, 0, 0)
    offset = 64 + 56 * n
    body = bytearray()
    for s in image.segments:
        pos = offset + len(body)
        pad = (s.addr - pos) % PAGE               # file offset and address agree modulo the page size
        body += bytes(pad)
        pos += pad
        out += struct.pack('<IIQQQQQQ', 1, s.prot, pos, s.addr, s.addr, len(s.data), s.memsize, PAGE)
        body += s.data
    return bytes(out + body)


def write_elf(image, path):
    with open(path, 'wb') as f:
        f.write(elf_bytes(image))
    os.chmod(path, 0o755)


# ---------------------------------------------------------------- blob

def blob_bytes(image):
    head = b'AXPBLOB1' + struct.pack('<IIQ', len(image.segments), 0, image.entry)
    offset = len(head) + 40 * len(image.segments)
    body = b''
    for s in image.segments:
        head += struct.pack('<5Q', s.addr, s.memsize, len(s.data), offset + len(body), s.prot)
        body += s.data
    return head + body


def write_blob(image, path):
    with open(path, 'wb') as f:
        f.write(blob_bytes(image))


# ---------------------------------------------------------------- PE writer

MACHINE_ALPHA = 0x184
SECTION_ALIGN = 0x2000
FILE_ALIGN = 0x200
REL_HIGH, REL_LOW, REL_HIGHLOW, REL_HIGHADJ = 1, 2, 3, 4


def _up(n, a):
    return (n + a - 1) & -a


def _import_section(imports, rva):
    """Bytes of .idata, slot address of every import (as an RVA) and the range of the address table."""
    dlls = {}
    for dll, name in imports:
        dlls.setdefault(dll, []).append(name)
    desc_size = 20 * (len(dlls) + 1)
    tables = sum(4 * (len(v) + 1) for v in dlls.values())
    ilt, iat, text = desc_size, desc_size + tables, desc_size + 2 * tables
    strings = b''
    desc = lookup = b''
    slots = {}
    for dll, names in dlls.items():
        first_ilt, first_iat = rva + ilt + len(lookup), rva + iat + len(lookup)
        for name in names:
            slots['__imp_' + name] = rva + iat + len(lookup)
            lookup += struct.pack('<I', rva + text + len(strings))
            item = struct.pack('<H', 0) + name.encode() + b'\0'
            strings += item + bytes(len(item) & 1)
        lookup += bytes(4)
        desc += struct.pack('<IIIII', first_ilt, 0, 0, rva + text + len(strings), first_iat)
        item = dll.encode() + b'\0'
        strings += item + bytes(len(item) & 1)
    data = desc + bytes(20) + lookup + lookup + strings
    return data, slots, (rva + iat, tables)


def _reloc_section(relocs, base):
    pages = {}
    for kind, addr, target in sorted(relocs, key=lambda r: r[1]):
        rva = addr - base
        entries = pages.setdefault(rva & ~0xFFF, [])
        off = rva & 0xFFF
        if kind == 'long':
            entries.append(REL_HIGHLOW << 12 | off)
        elif kind == 'hi':                         # takes the low half of the target as a second entry
            entries += [REL_HIGHADJ << 12 | off, target & 0xFFFF]
        elif kind == 'lo':
            entries.append(REL_LOW << 12 | off)
        else:
            raise ValueError('a .quad cannot hold an address in a 32-bit PE')
    out = b''
    for page, entries in sorted(pages.items()):
        if len(entries) & 1:
            entries.append(0)
        out += struct.pack('<II', page, 8 + 2 * len(entries)) + struct.pack('<%dH' % len(entries), *entries)
    return out


def pe_bytes(source, entry='start', base=0x00400000, name='<asm>', subsystem=3):
    asm = source if isinstance(source, Assembler) else Assembler(source, name)
    rva = SECTION_ALIGN
    bases = {}
    order = [s for s in asm.SECTIONS if asm.sizes[s]]
    for s in order:
        bases[s] = base + rva
        rva += _up(asm.sizes[s], SECTION_ALIGN)
    dirs = [(0, 0)] * 16
    sections = []
    idata, slots = b'', {}
    if asm.imports:
        idata, slots, dirs[12] = _import_section(asm.imports, rva)
        dirs[1] = (rva, 20 * (len({d for d, _ in asm.imports}) + 1))
        idata_rva = rva
        rva += _up(len(idata), SECTION_ALIGN)
    obj = asm.link(bases, {n: base + r for n, r in slots.items()})
    flags = {'text': 0x60000020, 'rdata': 0x40000040, 'data': 0xC0000040}
    for s in order:
        sections.append(('.' + s, bases[s] - base, bytes(obj.sections[s]), flags[s]))
    if idata:
        sections.append(('.idata', idata_rva, idata, 0xC0000040))
    relocs = list(obj.relocs)
    if obj.procs:
        pdata = b''
        for i, (begin, end, prologue) in enumerate(sorted(obj.procs)):
            pdata += struct.pack('<5I', begin, end, 0, 0, prologue)
            relocs += [('long', base + rva + 20 * i + k, 0) for k in (0, 4, 16)]
        dirs[3] = (rva, len(pdata))
        sections.append(('.pdata', rva, pdata, 0x40000040))
        rva += _up(len(pdata), SECTION_ALIGN)
    rel = _reloc_section(relocs, base)
    if rel:
        dirs[5] = (rva, len(rel))
        sections.append(('.reloc', rva, rel, 0x42000040))
        rva += _up(len(rel), SECTION_ALIGN)

    head_size = _up(0x80 + 4 + 20 + 224 + 40 * len(sections), FILE_ALIGN)
    out = bytearray(b'MZ' + bytes(58) + struct.pack('<I', 0x80)).ljust(0x80, b'\0')
    chars = 0x0102 | (0 if rel else 1)             # executable, 32-bit; relocations stripped if there are none
    out += b'PE\0\0' + struct.pack('<HHIIIHH', MACHINE_ALPHA, len(sections), 0, 0, 0, 224, chars)
    code = _up(asm.sizes['text'], FILE_ALIGN)
    init = sum(_up(len(d), FILE_ALIGN) for n, _, d, _ in sections if n != '.text')
    out += struct.pack('<HBBIIIIII', 0x10B, 1, 0, code, init, 0, obj.symbols[entry] - base,
                       bases['text'] - base, sections[1][1] if len(sections) > 1 else 0)
    out += struct.pack('<IIIHHHHHHIIIIHHIIIIII', base, SECTION_ALIGN, FILE_ALIGN, 4, 0, 0, 0, 4, 0, 0, rva,
                       head_size, 0, subsystem, 0, 0x100000, 0x2000, 0x100000, 0x2000, 0, 16)
    for d in dirs:
        out += struct.pack('<II', *d)
    pos = head_size
    body = b''
    for n, r, d, f in sections:
        raw = d.ljust(_up(len(d), FILE_ALIGN), b'\0')
        out += struct.pack('<8sIIIIIIHHI', n.encode(), len(d), r, len(raw), pos + len(body), 0, 0, 0, 0, f)
        body += raw
    return bytes(out).ljust(head_size, b'\0') + body


def write_pe(source, path, **kw):
    with open(path, 'wb') as f:
        f.write(pe_bytes(source, **kw))


# ---------------------------------------------------------------- PE reader (to run our PE files under qemu-alpha)

def load_pe(data, new_base=None):
    """Returns (Image, imports, pdata). imports: list of (dll, name, slot address). Applies the relocations
    when new_base differs from the preferred base."""
    pe = struct.unpack_from('<I', data, 0x3C)[0]
    if data[pe:pe + 4] != b'PE\0\0' or struct.unpack_from('<H', data, pe + 4)[0] != MACHINE_ALPHA:
        raise ValueError('not an Alpha PE file')
    nsec, opt_size = struct.unpack_from('<H', data, pe + 6)[0], struct.unpack_from('<H', data, pe + 20)[0]
    opt = pe + 24
    entry, = struct.unpack_from('<I', data, opt + 16)
    base, = struct.unpack_from('<I', data, opt + 28)
    size, = struct.unpack_from('<I', data, opt + 56)
    dirs = [struct.unpack_from('<II', data, opt + 96 + 8 * i) for i in range(16)]
    mem = bytearray(size)
    for i in range(nsec):
        vsize, rva, rsize, pos = struct.unpack_from('<IIII', data, opt + opt_size + 40 * i + 8)
        part = data[pos:pos + min(rsize, vsize)]
        mem[rva:rva + len(part)] = part
    new_base = base if new_base is None else new_base
    delta = new_base - base

    def u32(a):
        return struct.unpack_from('<I', mem, a)[0]

    def cstr(a):
        return mem[a:mem.index(0, a)].decode()

    if delta:
        pos, end = dirs[5][0], sum(dirs[5])
        if pos == end:
            raise ValueError('no relocations')
        while pos < end:
            page, block = struct.unpack_from('<II', mem, pos)
            entries = struct.unpack_from('<%dH' % ((block - 8) // 2), mem, pos + 8)
            i = 0
            while i < len(entries):
                kind, at = entries[i] >> 12, page + (entries[i] & 0xFFF)
                half, = struct.unpack_from('<H', mem, at)
                if kind == REL_HIGHLOW:
                    struct.pack_into('<I', mem, at, (u32(at) + delta) & 0xFFFFFFFF)
                elif kind == REL_HIGH:
                    struct.pack_into('<H', mem, at, ((half << 16) + delta >> 16) & 0xFFFF)
                elif kind == REL_LOW:
                    struct.pack_into('<H', mem, at, (half + delta) & 0xFFFF)
                elif kind == REL_HIGHADJ:
                    i += 1
                    low = (entries[i] ^ 0x8000) - 0x8000
                    struct.pack_into('<H', mem, at, ((half << 16) + low + delta + 0x8000 >> 16) & 0xFFFF)
                elif kind:
                    raise ValueError('relocation type %d' % kind)
                i += 1
            pos += block
    imports = []
    pos = dirs[1][0]
    while pos and u32(pos + 12):
        dll, names, slot = cstr(u32(pos + 12)), u32(pos) or u32(pos + 16), u32(pos + 16)
        while u32(names):
            imports.append((dll, cstr(u32(names) + 2), new_base + slot))
            names += 4
            slot += 4
        pos += 20
    pdata = [struct.unpack_from('<5I', mem, a) for a in range(dirs[3][0], sum(dirs[3]), 20)]
    return Image([Segment(new_base, mem, prot=R | W | X)], new_base + entry), imports, pdata
