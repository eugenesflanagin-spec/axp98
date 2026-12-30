# axp98 - small Alpha assembler for the tests
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
"""A two-pass Alpha assembler, written from the Alpha Architecture Reference Manual (appendix C).

    asm = Assembler(source_text)
    obj = asm.link({'text': 0x10000000, 'data': 0x10010000})
    obj.sections['text'], obj.symbols['start'], obj.relocs

One instruction without labels:   encode('addq r1, #5, r3')

Syntax
    label:  mnemonic operands      ; or // starts a comment
    r0-r31, $0-$31 or the NT names (v0, t0-t12, s0-s5, fp, a0-a5, ra, at, gp, sp, zero); f0-f31 or $f0-$f31
    an 8-bit literal in the Rb place is written #n or n
    hi(expr) and lo(expr) are the two halves used by an ldah/lda pair
Directives
    .text .rdata .data             section
    .byte .word .long .quad .s_floating .t_floating .ascii .asciz .space n[,fill] .align power .insn word
    name = expr                    constant
    .proc name / .prologue / .endp function limits for .pdata
    .import "DLL", Name            makes the symbol __imp_Name, the address of the import table slot
Macros
    nop unop fnop mov clr not negl negq fmov la li (a constant of any size) and ret, jsr, jmp, br, bsr short forms
"""
import re
import struct

M64 = (1 << 64) - 1


class AsmError(Exception):
    pass


# ---------------------------------------------------------------- opcode tables

MEM = {'lda': 0x08, 'ldah': 0x09, 'ldbu': 0x0A, 'ldq_u': 0x0B, 'ldwu': 0x0C, 'stw': 0x0D, 'stb': 0x0E,
       'stq_u': 0x0F, 'ldl': 0x28, 'ldq': 0x29, 'ldl_l': 0x2A, 'ldq_l': 0x2B, 'stl': 0x2C, 'stq': 0x2D,
       'stl_c': 0x2E, 'stq_c': 0x2F}
FMEM = {'ldf': 0x20, 'ldg': 0x21, 'lds': 0x22, 'ldt': 0x23, 'stf': 0x24, 'stg': 0x25, 'sts': 0x26, 'stt': 0x27}
PREFETCH = {'prefetch': 0x28, 'prefetch_en': 0x29, 'prefetch_m': 0x22, 'prefetch_men': 0x23}
BRANCH = {'br': 0x30, 'bsr': 0x34, 'blbc': 0x38, 'beq': 0x39, 'blt': 0x3A, 'ble': 0x3B, 'blbs': 0x3C,
          'bne': 0x3D, 'bge': 0x3E, 'bgt': 0x3F}
FBRANCH = {'fbeq': 0x31, 'fblt': 0x32, 'fble': 0x33, 'fbne': 0x35, 'fbge': 0x36, 'fbgt': 0x37}
JUMP = {'jmp': 0, 'jsr': 1, 'ret': 2, 'jsr_coroutine': 3}
MISC = {'trapb': 0x0000, 'excb': 0x0400, 'mb': 0x4000, 'wmb': 0x4400, 'fetch': 0x8000, 'fetch_m': 0xA000,
        'rpcc': 0xC000, 'rc': 0xE000, 'ecb': 0xE800, 'rs': 0xF000, 'wh64': 0xF800, 'wh64en': 0xFC00}

# integer operates: name -> (opcode, function)
OPR = {
    'addl': (0x10, 0x00), 's4addl': (0x10, 0x02), 'subl': (0x10, 0x09), 's4subl': (0x10, 0x0B),
    'cmpbge': (0x10, 0x0F), 's8addl': (0x10, 0x12), 's8subl': (0x10, 0x1B), 'cmpult': (0x10, 0x1D),
    'addq': (0x10, 0x20), 's4addq': (0x10, 0x22), 'subq': (0x10, 0x29), 's4subq': (0x10, 0x2B),
    'cmpeq': (0x10, 0x2D), 's8addq': (0x10, 0x32), 's8subq': (0x10, 0x3B), 'cmpule': (0x10, 0x3D),
    'addl/v': (0x10, 0x40), 'subl/v': (0x10, 0x49), 'cmplt': (0x10, 0x4D), 'addq/v': (0x10, 0x60),
    'subq/v': (0x10, 0x69), 'cmple': (0x10, 0x6D),
    'and': (0x11, 0x00), 'bic': (0x11, 0x08), 'cmovlbs': (0x11, 0x14), 'cmovlbc': (0x11, 0x16),
    'bis': (0x11, 0x20), 'cmoveq': (0x11, 0x24), 'cmovne': (0x11, 0x26), 'ornot': (0x11, 0x28),
    'xor': (0x11, 0x40), 'cmovlt': (0x11, 0x44), 'cmovge': (0x11, 0x46), 'eqv': (0x11, 0x48),
    'cmovle': (0x11, 0x64), 'cmovgt': (0x11, 0x66),
    'mskbl': (0x12, 0x02), 'extbl': (0x12, 0x06), 'insbl': (0x12, 0x0B), 'mskwl': (0x12, 0x12),
    'extwl': (0x12, 0x16), 'inswl': (0x12, 0x1B), 'mskll': (0x12, 0x22), 'extll': (0x12, 0x26),
    'insll': (0x12, 0x2B), 'zap': (0x12, 0x30), 'zapnot': (0x12, 0x31), 'mskql': (0x12, 0x32),
    'srl': (0x12, 0x34), 'extql': (0x12, 0x36), 'sll': (0x12, 0x39), 'insql': (0x12, 0x3B),
    'sra': (0x12, 0x3C), 'mskwh': (0x12, 0x52), 'inswh': (0x12, 0x57), 'extwh': (0x12, 0x5A),
    'msklh': (0x12, 0x62), 'inslh': (0x12, 0x67), 'extlh': (0x12, 0x6A), 'mskqh': (0x12, 0x72),
    'insqh': (0x12, 0x77), 'extqh': (0x12, 0x7A),
    'mull': (0x13, 0x00), 'mulq': (0x13, 0x20), 'umulh': (0x13, 0x30), 'mull/v': (0x13, 0x40),
    'mulq/v': (0x13, 0x60),
    'perr': (0x1C, 0x31), 'minsb8': (0x1C, 0x38), 'minsw4': (0x1C, 0x39), 'minub8': (0x1C, 0x3A),
    'minuw4': (0x1C, 0x3B), 'maxub8': (0x1C, 0x3C), 'maxuw4': (0x1C, 0x3D), 'maxsb8': (0x1C, 0x3E),
    'maxsw4': (0x1C, 0x3F),
}
# one source operand, Ra is r31
OPR1 = {'amask': (0x11, 0x61), 'sextb': (0x1C, 0x00), 'sextw': (0x1C, 0x01), 'ctpop': (0x1C, 0x30),
        'ctlz': (0x1C, 0x32), 'cttz': (0x1C, 0x33), 'unpkbw': (0x1C, 0x34), 'unpkbl': (0x1C, 0x35),
        'pkwb': (0x1C, 0x36), 'pklb': (0x1C, 0x37)}
# these have no literal form in the manual, although the encoding has room for one
NO_LITERAL = {'perr', 'ctpop', 'ctlz', 'cttz', 'unpkbw', 'unpkbl', 'pkwb', 'pklb'}
FTOI = {'ftoit': 0x70, 'ftois': 0x78}
ITOF = {'itofs': 0x004, 'itoff': 0x014, 'itoft': 0x024}

# floating operates: name -> (opcode, function, operands, allowed trap qualifiers, allowed rounding qualifiers)
_IEEE = ('', 'u', 'su', 'sui')
_VAX = ('', 'u', 's', 'su')
_CMDN = ('', 'c', 'm', 'd')
FOPR = {}


def _build_fopr():
    for letter, src in (('s', 0x00), ('t', 0x20)):
        for i, name in enumerate(('add', 'sub', 'mul', 'div')):
            FOPR[name + letter] = (0x16, 0x80 + src + i, 3, _IEEE, _CMDN)
        FOPR['sqrt' + letter] = (0x14, 0x8B + src, 2, _IEEE, _CMDN)
        FOPR['cvtq' + letter] = (0x16, 0xBC if letter == 's' else 0xBE, 2, ('', 'sui'), _CMDN)
    for i, name in enumerate(('cmptun', 'cmpteq', 'cmptlt', 'cmptle')):
        FOPR[name] = (0x16, 0xA4 + i, 3, ('', 'su'), ('',))
    FOPR['cvtts'] = (0x16, 0xAC, 2, _IEEE, _CMDN)
    FOPR['cvttq'] = (0x16, 0xAF, 2, ('', 'v', 'sv', 'svi'), _CMDN)
    FOPR['cvtst'] = (0x16, 0x2AC, 2, ('', 's'), ('',))
    for letter, src in (('f', 0x00), ('g', 0x20)):
        for i, name in enumerate(('add', 'sub', 'mul', 'div')):
            FOPR[name + letter] = (0x15, 0x80 + src + i, 3, _VAX, ('', 'c'))
        FOPR['sqrt' + letter] = (0x14, 0x8A + src, 2, _VAX, ('', 'c'))
        FOPR['cvtq' + letter] = (0x15, 0xBC if letter == 'f' else 0xBE, 2, ('',), ('', 'c'))
    for i, name in enumerate(('cmpgeq', 'cmpglt', 'cmpgle')):
        FOPR[name] = (0x15, 0xA5 + i, 3, ('', 's'), ('',))
    FOPR['cvtdg'] = (0x15, 0x9E, 2, _VAX, ('', 'c'))
    FOPR['cvtgf'] = (0x15, 0xAC, 2, _VAX, ('', 'c'))
    FOPR['cvtgd'] = (0x15, 0xAD, 2, _VAX, ('', 'c'))
    FOPR['cvtgq'] = (0x15, 0xAF, 2, ('', 'v', 's', 'sv'), ('', 'c'))
    for name, fnc in (('cpys', 0x20), ('cpysn', 0x21), ('cpyse', 0x22), ('fcmoveq', 0x2A), ('fcmovne', 0x2B),
                      ('fcmovlt', 0x2C), ('fcmovge', 0x2D), ('fcmovle', 0x2E), ('fcmovgt', 0x2F)):
        FOPR[name] = (0x17, fnc, 3, ('',), ('',))
    FOPR['mt_fpcr'] = (0x17, 0x24, 1, ('',), ('',))
    FOPR['mf_fpcr'] = (0x17, 0x25, 1, ('',), ('',))
    FOPR['cvtlq'] = (0x17, 0x10, 2, ('',), ('',))
    FOPR['cvtql'] = (0x17, 0x30, 2, ('', 'v', 'sv'), ('',))


_build_fopr()

# CALL_PAL names. Unprivileged codes, the NT names, and the two privileged ones every PALcode has.
PAL = {'halt': 0x00, 'draina': 0x02, 'bpt': 0x80, 'bugchk': 0x81, 'callsys': 0x83, 'imb': 0x86,
       'rdunique': 0x9E, 'wrunique': 0x9F, 'gentrap': 0xAA, 'rdteb': 0xAB, 'kbpt': 0xAC, 'callkd': 0xAD}

REG = {'r%d' % i: i for i in range(32)}
REG.update({'$%d' % i: i for i in range(32)})
REG.update({'v0': 0, 'fp': 15, 'ra': 26, 't12': 27, 'at': 28, 'gp': 29, 'sp': 30, 'zero': 31})
REG.update({'t%d' % i: i + 1 for i in range(8)})
REG.update({'t%d' % i: i + 14 for i in range(8, 12)})
REG.update({'s%d' % i: i + 9 for i in range(6)})
REG.update({'a%d' % i: i + 16 for i in range(6)})
FREG = {'f%d' % i: i for i in range(32)}
FREG.update({'$f%d' % i: i for i in range(32)})

_RND = {'c': 0x000, 'm': 0x040, '': 0x080, 'd': 0x0C0}


def fp_function(name):
    """'adds/suic' -> (opcode, function, operand count)"""
    base, _, qual = name.partition('/')
    if base not in FOPR:
        raise AsmError('unknown instruction ' + name)
    op, fnc, nops, traps, rnds = FOPR[base]
    trap = qual.rstrip('cmd')
    rnd = qual[len(trap):]
    if trap not in traps or rnd not in rnds:
        raise AsmError('qualifier not allowed: ' + name)
    if len(rnds) > 1:
        fnc = (fnc & ~0xC0) | _RND[rnd]
    fnc |= (0x100 if 'u' in trap or 'v' in trap else 0) | (0x400 if 's' in trap else 0) \
        | (0x200 if 'i' in trap else 0)
    return op, fnc, nops


def fp_mnemonics():
    """Every valid floating operate mnemonic, with all qualifiers."""
    for base, (_, _, _, traps, rnds) in FOPR.items():
        for t in traps:
            for r in rnds:
                yield base + ('/' + t + r if t + r else '')


# ---------------------------------------------------------------- field packing

def _bits(value, width, what):
    if not 0 <= value < (1 << width):
        raise AsmError('%s out of range: %d' % (what, value))
    return value


def _sbits(value, width, what):
    if not -(1 << (width - 1)) <= value < (1 << (width - 1)):
        raise AsmError('%s out of range: %d' % (what, value))
    return value & ((1 << width) - 1)


def enc_mem(op, ra, rb, disp):
    return op << 26 | ra << 21 | rb << 16 | _sbits(disp, 16, 'displacement')


def enc_branch(op, ra, words):
    return op << 26 | ra << 21 | _sbits(words, 21, 'branch distance')


def enc_opr(op, fnc, ra, rb, rc, literal=False):
    if literal:
        return op << 26 | ra << 21 | _bits(rb, 8, 'literal') << 13 | 1 << 12 | fnc << 5 | rc
    return op << 26 | ra << 21 | rb << 16 | fnc << 5 | rc


def enc_fp(op, fnc, fa, fb, fc):
    return op << 26 | fa << 21 | fb << 16 | fnc << 5 | fc


def enc_pal(code):
    return _bits(code, 26, 'PAL code')


# ---------------------------------------------------------------- expressions

_TOKEN = re.compile(r"\s*(0[xX][0-9a-fA-F]+|0[bB][01]+|\d+|'(?:\\.|[^'])'|[A-Za-z_.$][\w.$]*|<<|>>|[-+*/%&|^~()])")
_ESC = {'n': '\n', 'r': '\r', 't': '\t', '0': '\0', '\\': '\\', '"': '"', "'": "'"}


class Value:
    """A number plus how many times the load address is contained in it (0 or 1)."""
    __slots__ = ('v', 'rel')

    def __init__(self, v, rel=0):
        self.v = v
        self.rel = rel


class Expr:
    PREC = [('|',), ('^',), ('&',), ('<<', '>>'), ('+', '-'), ('*', '/', '%')]

    def __init__(self, text, lookup):
        self.toks = []
        pos = 0
        text = text.strip()
        while pos < len(text):
            m = _TOKEN.match(text, pos)
            if not m:
                raise AsmError('bad expression: ' + text)
            self.toks.append(m.group(1))
            pos = m.end()
        self.text = text
        self.pos = 0
        self.lookup = lookup

    def value(self):
        v = self._binary(0)
        if self.pos != len(self.toks):
            raise AsmError('bad expression: ' + self.text)
        return v

    def _peek(self):
        return self.toks[self.pos] if self.pos < len(self.toks) else None

    def _binary(self, level):
        if level == len(self.PREC):
            return self._unary()
        left = self._binary(level + 1)
        while self._peek() in self.PREC[level]:
            op = self.toks[self.pos]
            self.pos += 1
            right = self._binary(level + 1)
            if op == '+':
                left = Value(left.v + right.v, left.rel + right.rel)
            elif op == '-':
                left = Value(left.v - right.v, left.rel - right.rel)
            else:
                if left.rel or right.rel:
                    raise AsmError('an address cannot be used with ' + op)
                a, b = left.v, right.v
                left = Value({'|': lambda: a | b, '^': lambda: a ^ b, '&': lambda: a & b, '<<': lambda: a << b,
                              '>>': lambda: a >> b, '*': lambda: a * b, '/': lambda: a // b,
                              '%': lambda: a % b}[op]())
        return left

    def _unary(self):
        tok = self._peek()
        if tok is None:
            raise AsmError('bad expression: ' + self.text)
        self.pos += 1
        if tok == '-':
            v = self._unary()
            return Value(-v.v, -v.rel)
        if tok == '~':
            v = self._unary()
            if v.rel:
                raise AsmError('an address cannot be used with ~')
            return Value(~v.v)
        if tok == '(':
            v = self._binary(0)
            if self._peek() != ')':
                raise AsmError('missing ) in ' + self.text)
            self.pos += 1
            return v
        if tok[0].isdigit():
            return Value(int(tok, 0))
        if tok[0] == "'":
            body = tok[1:-1]
            return Value(ord(_ESC[body[1]] if body[0] == '\\' else body))
        return self.lookup(tok)


def split_hi_lo(value):
    """The two signed 16-bit halves for ldah/lda. The pair gives value, sign-extended from 32 bits."""
    lo = ((value & 0xFFFF) ^ 0x8000) - 0x8000
    hi = ((((value - lo) >> 16) & 0xFFFF) ^ 0x8000) - 0x8000
    return hi, lo


def li_sequence(rc, value):
    """Instruction words that load any 64-bit constant without a scratch register."""
    value &= M64
    signed = value - (1 << 64) if value >> 63 else value
    if -0x8000 <= signed < 0x8000:
        return [enc_mem(MEM['lda'], rc, 31, signed)]
    hi, lo = split_hi_lo(signed)
    if signed == (hi << 16) + lo:
        out = [enc_mem(MEM['ldah'], rc, 31, hi)]
    elif 0x7FFF8000 <= signed <= 0x7FFFFFFF:        # the pair would come out negative: add 0x4000 twice
        out = [enc_mem(MEM['ldah'], rc, 31, 0x4000), enc_mem(MEM['ldah'], rc, rc, 0x4000)]
    else:
        out = li_sequence(rc, (signed - (hi << 16) - lo) >> 32)
        out.append(enc_opr(*OPR['sll'], rc, 32, rc, literal=True))
        if hi:
            out.append(enc_mem(MEM['ldah'], rc, rc, hi))
    if lo:
        out.append(enc_mem(MEM['lda'], rc, rc, lo))
    return out


# ---------------------------------------------------------------- the assembler

class Obj:
    """Result of link(): section bytes, symbols and the places that hold addresses."""

    def __init__(self):
        self.sections = {}
        self.bases = {}
        self.symbols = {}
        self.relocs = []     # (kind, address, target); kind is long, quad, hi or lo
        self.procs = []      # (begin, end, prologue end)
        self.imports = []    # (dll, name)


class _Item:
    __slots__ = ('line', 'section', 'offset', 'size', 'kind', 'args')

    def __init__(self, line, section, offset, size, kind, args):
        self.line, self.section, self.offset = line, section, offset
        self.size, self.kind, self.args = size, kind, args


def _split_args(text):
    out, depth, quote, cur, i = [], 0, '', '', 0
    while i < len(text):
        c = text[i]
        if quote:
            cur += c
            if c == '\\':
                i += 1
                cur += text[i]
            elif c == quote:
                quote = ''
        elif c in '"\'':
            quote = c
            cur += c
        elif c == ',' and depth == 0:
            out.append(cur.strip())
            cur = ''
        else:
            depth += (c == '(') - (c == ')')
            cur += c
        i += 1
    if cur.strip() or out:
        out.append(cur.strip())
    return out


def _strip_comment(line):
    quote = ''
    i = 0
    while i < len(line):
        c = line[i]
        if quote:
            if c == '\\':
                i += 1
            elif c == quote:
                quote = ''
        elif c in '"\'':
            quote = c
        elif c == ';' or line.startswith('//', i):
            return line[:i]
        i += 1
    return line


def _string(text):
    if len(text) < 2 or text[0] != '"' or text[-1] != '"':
        raise AsmError('string expected: ' + text)
    out, i = '', 1
    while i < len(text) - 1:
        if text[i] == '\\':
            i += 1
            out += _ESC[text[i]]
        else:
            out += text[i]
        i += 1
    return out.encode('latin-1')


class Assembler:
    SECTIONS = ('text', 'rdata', 'data')

    def __init__(self, source='', name='<asm>'):
        self.name = name
        self.items = []
        self.sizes = {s: 0 for s in self.SECTIONS}
        self.labels = {}          # name -> (section, offset)
        self.consts = {}
        self.imports = []
        self.procs = []
        self._cur = 'text'
        self._proc = None
        if source:
            self.add(source)

    # -- first pass
    def add(self, source):
        for number, raw in enumerate(source.split('\n'), 1):
            where = '%s:%d' % (self.name, number)
            try:
                self._line(_strip_comment(raw).strip(), where)
            except AsmError as e:
                raise AsmError('%s: %s' % (where, e)) from None
            except (KeyError, IndexError, ValueError) as e:
                raise AsmError('%s: cannot parse "%s" (%s)' % (where, raw.strip(), e)) from None

    def _line(self, text, where):
        while True:
            m = re.match(r'([A-Za-z_.$][\w.$]*):\s*', text)
            if not m:
                break
            self._define(m.group(1))
            text = text[m.end():]
        if not text:
            return
        m = re.match(r'([A-Za-z_][\w.$]*)\s*=\s*(.+)$', text)
        if m:
            self.consts[m.group(1)] = self._const(m.group(2))
            return
        word, _, rest = text.partition(' ')
        if '\t' in word:
            word, _, more = word.partition('\t')
            rest = more + ' ' + rest
        word = word.lower()
        args = _split_args(rest.strip())
        if word.startswith('.'):
            self._directive(word, args, where)
        else:
            if word == 'li':
                try:
                    self._const(args[1])
                except AsmError:            # a label difference: known later, always two instructions
                    word = 'li32'
            self._emit(4 * self._count(word, args), 'insn', (word, args), where)

    def _define(self, name):
        if name in self.labels:
            raise AsmError('label defined twice: ' + name)
        self.labels[name] = (self._cur, self.sizes[self._cur])

    def _emit(self, size, kind, args, where):
        self.items.append(_Item(where, self._cur, self.sizes[self._cur], size, kind, args))
        self.sizes[self._cur] += size

    def _const(self, text):
        def look(name):
            if name in self.consts:
                return Value(self.consts[name])
            raise AsmError('constant not known yet: ' + name)
        return Expr(text, look).value().v

    def _count(self, word, args):
        if word in ('la', 'li32'):
            return 2
        if word == 'li':
            return len(li_sequence(0, self._const(args[1])))
        return 1

    def _directive(self, word, args, where):
        if word[1:] in self.SECTIONS:
            self._cur = word[1:]
        elif word in ('.byte', '.word', '.long', '.quad'):
            size = {'.byte': 1, '.word': 2, '.long': 4, '.quad': 8}[word]
            for a in args:
                self._emit(size, 'data', a, where)
        elif word == '.insn':
            for a in args:
                self._emit(4, 'data', a, where)
        elif word == '.s_floating':
            for a in args:
                self._emit(4, 'raw', struct.pack('<f', float(a)), where)
        elif word == '.t_floating':
            for a in args:
                self._emit(8, 'raw', struct.pack('<d', float(a)), where)
        elif word in ('.ascii', '.asciz'):
            data = b''.join(_string(a) for a in args) + (b'\0' if word == '.asciz' else b'')
            self._emit(len(data), 'raw', data, where)
        elif word == '.space':
            fill = self._const(args[1]) & 255 if len(args) > 1 else 0
            n = self._const(args[0])
            self._emit(n, 'raw', bytes([fill]) * n, where)
        elif word == '.align':
            step = 1 << self._const(args[0])
            pad = -self.sizes[self._cur] % step
            nop = struct.pack('<I', encode('nop'))
            data = nop * (pad // 4) if self._cur == 'text' and pad % 4 == 0 else bytes(pad)
            self._emit(pad, 'raw', data, where)
        elif word == '.import':
            entry = (_string(args[0]).decode(), args[1])
            if entry not in self.imports:
                self.imports.append(entry)
        elif word == '.proc':
            self._define(args[0])
            self._proc = [self.sizes['text'], None, self.sizes['text']]
        elif word == '.prologue':
            self._proc[2] = self.sizes['text']
        elif word == '.endp':
            self._proc[1] = self.sizes['text']
            self.procs.append(tuple(self._proc))
            self._proc = None
        elif word in ('.globl', '.global', '.set'):
            pass
        else:
            raise AsmError('unknown directive ' + word)

    # -- second pass
    def link(self, bases, externs=None):
        """bases: section -> address. externs: absolute symbols that move with the image (import slots)."""
        externs = externs or {}
        obj = Obj()
        obj.bases = dict(bases)
        obj.imports = list(self.imports)
        obj.sections = {s: bytearray(n) for s, n in self.sizes.items()}
        for name, (sec, off) in self.labels.items():
            if sec in bases:
                obj.symbols[name] = bases[sec] + off
        obj.symbols.update(externs)

        def look(name):
            if name in self.consts:
                return Value(self.consts[name])
            if name in obj.symbols:
                return Value(obj.symbols[name], 1)
            raise AsmError('unknown symbol ' + name)

        for it in self.items:
            pc = bases[it.section] + it.offset
            try:
                if it.kind == 'raw':
                    data = it.args
                elif it.kind == 'data':
                    v = Expr(it.args, look).value()
                    if v.rel:
                        if v.rel != 1 or it.size not in (4, 8):
                            raise AsmError('address does not fit here: ' + it.args)
                        obj.relocs.append(('long' if it.size == 4 else 'quad', pc, v.v))
                    if not -(1 << (8 * it.size - 1)) <= v.v < (1 << (8 * it.size)):
                        raise AsmError('value too large: ' + it.args)
                    data = (v.v & ((1 << (8 * it.size)) - 1)).to_bytes(it.size, 'little')
                else:
                    words = _encode_line(it.args[0], it.args[1], pc, look, obj.relocs)
                    if 4 * len(words) != it.size:
                        raise AsmError('internal error: size changed')
                    data = struct.pack('<%dI' % len(words), *words)
            except AsmError as e:
                raise AsmError('%s: %s' % (it.line, e)) from None
            except (KeyError, IndexError) as e:
                raise AsmError('%s: bad operands for %s (%s)' % (it.line, it.args[0], e)) from None
            obj.sections[it.section][it.offset:it.offset + it.size] = data
        text = bases.get('text', 0)
        obj.procs = [(text + a, text + b, text + c) for a, b, c in self.procs]
        return obj


def _reg(text):
    r = REG.get(text.lower())
    if r is None:
        raise AsmError('integer register expected: ' + text)
    return r


def _freg(text):
    r = FREG.get(text.lower())
    if r is None:
        raise AsmError('floating register expected: ' + text)
    return r


def _need(args, *counts):
    if len(args) not in counts:
        raise AsmError('wrong number of operands')


def _encode_line(word, args, pc, look, relocs):
    def number(text):
        v = Expr(text, look).value()
        if v.rel:
            raise AsmError('a number is needed, not an address: ' + text)
        return v.v

    def rb_or_lit(text):
        if text.lower() in REG:
            return REG[text.lower()], False
        return number(text.lstrip('#')), True

    def memory(text):
        """disp(rb), (rb), or disp alone with rb = r31"""
        m = re.match(r'(.*?)\(\s*(\$?\w+)\s*\)$', text)
        if m and m.group(2).lower() in REG:
            disp, rb = m.group(1).strip(), REG[m.group(2).lower()]
        else:
            disp, rb = text, 31
        h = re.match(r'(hi|lo)\((.*)\)$', disp)
        if h:
            v = Expr(h.group(2), look).value()
            if v.rel:
                relocs.append((h.group(1), pc, v.v))
            return split_hi_lo(v.v)[h.group(1) == 'lo'], rb
        return (number(disp) if disp else 0), rb

    def target(text):
        v = Expr(text, look).value().v
        if (v - pc) & 3:
            raise AsmError('branch target is not aligned')
        return (v - pc - 4) >> 2

    # macros
    if word == 'nop':
        return [enc_opr(*OPR['bis'], 31, 31, 31)]
    if word == 'unop':
        return [enc_mem(MEM['ldq_u'], 31, 30, 0)]
    if word == 'fnop':
        return [enc_fp(0x17, 0x20, 31, 31, 31)]
    if word == 'mov':
        _need(args, 2)
        rb, lit = rb_or_lit(args[0])
        return [enc_opr(*OPR['bis'], 31, rb, _reg(args[1]), lit)]
    if word == 'clr':
        return [enc_opr(*OPR['bis'], 31, 31, _reg(args[0]))]
    if word in ('not', 'negl', 'negq'):
        _need(args, 2)
        rb, lit = rb_or_lit(args[0])
        return [enc_opr(*OPR[{'not': 'ornot', 'negl': 'subl', 'negq': 'subq'}[word]], 31, rb, _reg(args[1]), lit)]
    if word == 'fmov':
        _need(args, 2)
        fa = _freg(args[0])
        return [enc_fp(0x17, 0x20, fa, fa, _freg(args[1]))]
    if word == 'li':
        _need(args, 2)
        return li_sequence(_reg(args[0]), number(args[1]))
    if word in ('la', 'li32'):
        _need(args, 2)
        rc = _reg(args[0])
        v = Expr(args[1], look).value()
        if word == 'li32' and v.rel:
            raise AsmError('use la for an address')
        hi, lo = split_hi_lo(v.v)
        if v.rel:
            relocs.append(('hi', pc, v.v))
            relocs.append(('lo', pc + 4, v.v))
        return [enc_mem(MEM['ldah'], rc, 31, hi), enc_mem(MEM['lda'], rc, rc, lo)]

    if word in MEM or word in FMEM:
        _need(args, 2)
        ra = _reg(args[0]) if word in MEM else _freg(args[0])
        disp, rb = memory(args[1])
        return [enc_mem(MEM.get(word) or FMEM[word], ra, rb, disp)]
    if word in PREFETCH:
        _need(args, 1)
        disp, rb = memory(args[0])
        return [enc_mem(PREFETCH[word], 31, rb, disp)]
    if word in OPR:
        _need(args, 3)
        rb, lit = rb_or_lit(args[1])
        if lit and word in NO_LITERAL:
            raise AsmError(word + ' has no literal form')
        return [enc_opr(*OPR[word], _reg(args[0]), rb, _reg(args[2]), lit)]
    if word in OPR1:
        _need(args, 2)
        rb, lit = rb_or_lit(args[0])
        if lit and word in NO_LITERAL:
            raise AsmError(word + ' has no literal form')
        return [enc_opr(*OPR1[word], 31, rb, _reg(args[1]), lit)]
    if word == 'implver':
        _need(args, 1)
        return [enc_opr(0x11, 0x6C, 31, 1, _reg(args[0]), literal=True)]
    if word in FTOI:
        _need(args, 2)
        return [enc_opr(0x1C, FTOI[word], _freg(args[0]), 31, _reg(args[1]))]
    if word in ITOF:
        _need(args, 2)
        return [enc_fp(0x14, ITOF[word], _reg(args[0]), 31, _freg(args[1]))]
    if word in BRANCH or word in FBRANCH:
        if word in ('br', 'bsr') and len(args) == 1:
            args = ['ra' if word == 'bsr' else 'r31'] + args
        _need(args, 2)
        ra = _reg(args[0]) if word in BRANCH else _freg(args[0])
        return [enc_branch(BRANCH.get(word) or FBRANCH[word], ra, target(args[1]))]
    if word in JUMP:
        hint = 0
        if word == 'ret' and not args:
            ra, rb, hint = 31, 26, 1
        else:
            if len(args) == 1:
                args = ['ra' if word == 'jsr' else 'r31'] + args
            _need(args, 2, 3)
            ra = _reg(args[0])
            rb = _reg(args[1].strip('() '))
            if len(args) == 3:
                hint = number(args[2])
            elif word == 'ret':
                hint = 1
        return [0x1A << 26 | ra << 21 | rb << 16 | JUMP[word] << 14 | _bits(hint, 14, 'hint')]
    if word in MISC:
        ra = rb = 31
        if word in ('rpcc', 'rc', 'rs'):
            _need(args, 1)
            ra = _reg(args[0])
        elif word in ('fetch', 'fetch_m', 'ecb', 'wh64', 'wh64en'):
            _need(args, 1)
            disp, rb = memory(args[0])
            if disp:
                raise AsmError('no displacement allowed')
        else:
            _need(args, 0)
        if word in ('trapb', 'excb', 'mb', 'wmb'):      # assemblers leave these register fields at zero
            ra = rb = 0
        return [0x18 << 26 | ra << 21 | rb << 16 | MISC[word]]
    if word == 'call_pal':
        _need(args, 1)
        return [enc_pal(PAL[args[0].lower()] if args[0].lower() in PAL else number(args[0]))]
    if word in PAL:
        _need(args, 0)
        return [enc_pal(PAL[word])]
    op, fnc, nops = fp_function(word)
    _need(args, nops)
    f = [_freg(a) for a in args]
    if nops == 1:
        return [enc_fp(op, fnc, f[0], f[0], f[0])]
    if nops == 2:
        return [enc_fp(op, fnc, 31, f[0], f[1])]
    return [enc_fp(op, fnc, *f)]


def encode(line, pc=0, symbols=None):
    """Assemble one line and return the instruction word (the first one for a macro)."""
    def look(name):
        if symbols and name in symbols:
            return Value(symbols[name], 1)
        raise AsmError('unknown symbol ' + name)
    word, _, rest = _strip_comment(line).strip().partition(' ')
    return _encode_line(word.lower(), _split_args(rest.strip()), pc, look, [])[0]
