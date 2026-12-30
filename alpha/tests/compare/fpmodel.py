# axp98 - exact model of the Alpha IEEE operates, to judge differences
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
"""evaluate(name, fa, fb, fpcr) computes with exact rational numbers, straight from the manual (sections 4.7.7 to
4.7.10), and gives the result register or says that a trap is due. It returns None where the manual leaves the
answer open. It models the FPCR with all trap disable bits set, as compare.py uses it. Exception flags are not
modelled."""
import math
from fractions import Fraction

SIGN = 1 << 63
QNAN = 0xFFF8000000000000
QUIET = 1 << 51
INF = 0x7FF0000000000000
FRAC = (1 << 52) - 1


class Outcome:
    __slots__ = ('value', 'trap')

    def __init__(self, value=0, trap=False):
        self.value, self.trap = value, trap


TRAP = Outcome(trap=True)


def kind(x):
    exp, frac = x >> 52 & 0x7FF, x & FRAC
    if exp == 0x7FF:
        return 'nan' if frac else 'inf'
    if exp == 0:
        return 'denormal' if frac else 'zero'
    return 'normal'


def number(x, single=False):
    exp, frac = x >> 52 & 0x7FF, x & FRAC
    if single and not exp:                     # an S denormal keeps exponent 0 in the register (table 2-2)
        v = Fraction(frac >> 29, 1 << 149)
        return -v if x & SIGN else v
    v = Fraction(frac | (1 << 52 if exp else 0)) * Fraction(2) ** ((exp or 1) - 1075)
    return -v if x & SIGN else v


def round_int(v, mode):
    """Exact fraction to integer"""
    low = v.numerator // v.denominator
    rest = v - low
    if not rest:
        return low
    if mode == 'chop':
        return low + (v < 0)
    if mode == 'minus':
        return low
    if mode == 'plus':
        return low + 1
    if rest == Fraction(1, 2):
        return low + (low & 1)
    return low + (rest > Fraction(1, 2))


def _exponent(m):
    """floor(log2(m)) for m > 0"""
    e = m.numerator.bit_length() - m.denominator.bit_length()
    return e if m >= Fraction(2) ** e else e - 1


def pack(v, negative, single, mode, qual):
    """Round the exact value v to S or T and return an Outcome"""
    software = 's' in qual
    bits, emin, emax = (24, -126, 127) if single else (53, -1022, 1023)
    sign = SIGN if negative else 0
    if not v:
        return Outcome(sign)
    e = _exponent(abs(v))

    def rounded(quantum):
        return abs(round_int(v / Fraction(2) ** quantum, mode)) * Fraction(2) ** quantum
    m = rounded(max(e, emin) - bits + 1)       # 4.7.5: tiny means below MIN after rounding to the denormal grid
    if m >= Fraction(2) ** (emax + 1):
        if not software:
            return TRAP
        to_inf = mode == 'near' or mode == ('minus' if negative else 'plus')
        largest = (0x47EFFFFFE0000000 if single else 0x7FEFFFFFFFFFFFFF)
        return Outcome(sign | (INF if to_inf else largest))
    if m < Fraction(2) ** emin:
        if not software:
            return TRAP if 'u' in qual else Outcome(0)      # true zero, whatever the sign
        if single and m < Fraction(2) ** emin:
            return Outcome(sign | int(m * (1 << 149)) << 29)
        if not m:
            return Outcome(sign)
    e = _exponent(m)
    if e < -1022:
        return Outcome(sign | int(m * Fraction(2) ** 1074))
    return Outcome(sign | (e + 1022 << 52) + int(m * Fraction(2) ** (52 - e)))


def _sqrt(v):
    """A fraction that rounds like the square root of v: exact, or with a sticky part added"""
    scale = 0
    num, den = v.numerator, v.denominator
    while num.bit_length() - den.bit_length() < 140:
        num <<= 2
        scale += 1
    q, r = divmod(num, den)
    root = math.isqrt(q)
    exact = not r and root * root == q
    return (Fraction(root) + (0 if exact else Fraction(1, 2))) / (Fraction(2) ** scale)


def _cvtql(b, qual):
    v = b - (1 << 64) if b & SIGN else b
    if 'v' in qual and 's' not in qual and not -(1 << 31) <= v < (1 << 31):
        return TRAP
    return Outcome((b & 0xC0000000) << 32 | (b & 0x3FFFFFFF) << 29)


def evaluate(name, a, b, fpcr):
    base, _, qual = name.partition('/')
    software = 's' in qual
    if base == 'cvtlq':
        v = (b >> 32 & 0xC0000000) | (b >> 29 & 0x3FFFFFFF)
        return Outcome(v | (0xFFFFFFFF00000000 if v >> 31 else 0))
    if base == 'cvtql':
        return _cvtql(b, qual)
    mode = {'c': 'chop', 'm': 'minus', 'd': ('chop', 'minus', 'near', 'plus')[fpcr >> 58 & 3]}.get(
        qual[-1:], 'near')
    if base in ('cvtqs', 'cvtqt'):
        v = b - (1 << 64) if b & SIGN else b
        return pack(Fraction(v), v < 0, base == 'cvtqs', mode, qual)

    two = base[:3] in ('add', 'sub', 'mul', 'div', 'cmp')
    operands = [a, b] if two else [b]
    kinds = [kind(x) for x in operands]
    single = base in ('adds', 'subs', 'muls', 'divs', 'sqrts', 'cvtts')      # format of the result
    s_in = single and base != 'cvtts' or base == 'cvtst'                     # format of the operands
    if not software and set(kinds) & {'nan', 'inf', 'denormal'}:
        if base == 'cvtst':
            return None
        if not base.startswith('cmp') or set(kinds) & {'nan', 'denormal'}:       # 4.7.7.4: CMPTxy allows infinity
            return TRAP
    # software completion from here on when an operand is not an ordinary number
    if base.startswith('cmp'):
        if 'nan' in kinds:
            return Outcome(0x4000000000000000 if base == 'cmptun' else 0)

        def order(x, k):
            return (Fraction(2) ** 2000 * (-1 if x & SIGN else 1)) if k == 'inf' else number(x, s_in)
        x, y = order(a, kinds[0]), order(b, kinds[1])
        true = {'cmptun': False, 'cmpteq': x == y, 'cmptlt': x < y, 'cmptle': x <= y}[base]
        return Outcome(0x4000000000000000 if true else 0)
    if 'nan' in kinds:
        if base == 'cvttq':
            return Outcome(0)
        x = b if kinds[-1] == 'nan' else a             # Fb goes first
        if base == 'cvtts':
            x &= ~0x1FFFFFFF
        return Outcome(x | QUIET)
    sa, sb = a & SIGN, b & SIGN
    op = base[:3]
    if op == 'sub':
        op, sb, b = 'add', sb ^ SIGN, b ^ SIGN
    if base == 'cvtst':
        return Outcome(b) if kinds[0] == 'inf' else pack(number(b, True), bool(sb), False, mode, qual)
    if base == 'cvttq':
        if kinds[0] == 'inf':
            return Outcome(0)
        v = round_int(number(b), mode)
        if 'v' in qual and not software and not -(1 << 63) <= v < (1 << 63):
            return TRAP
        return Outcome(v & ((1 << 64) - 1))
    if base == 'cvtts':
        return Outcome(b) if kinds[0] == 'inf' else pack(number(b), bool(sb), True, mode, qual)
    if op == 'sqr':
        if kinds[0] == 'zero':
            return Outcome(b)
        if sb:
            return Outcome(QNAN) if software else TRAP
        return Outcome(b) if kinds[0] == 'inf' else pack(_sqrt(number(b, s_in)), False, single, mode, qual)
    if op == 'add':
        if 'inf' in kinds:
            if kinds == ['inf', 'inf'] and sa != sb:
                return Outcome(QNAN)
            return Outcome(a if kinds[0] == 'inf' else b)
        v = number(a, s_in) + number(b, s_in)
        negative = v < 0 or (not v and (bool(sa) if sa == sb else mode == 'minus'))
        if not v and kinds != ['zero', 'zero'] and sa == sb:
            negative = bool(sa)
        return pack(v, negative, single, mode, qual)
    sign = sa ^ sb
    if op == 'mul':
        if 'inf' in kinds:
            return Outcome(QNAN if 'zero' in kinds else sign | INF)
        return pack(number(a, s_in) * number(b, s_in), bool(sign), single, mode, qual)
    if kinds[0] == kinds[1] and kinds[0] in ('inf', 'zero'):
        return Outcome(QNAN) if software else TRAP
    if kinds[0] == 'inf':
        return Outcome(sign | INF)
    if kinds[1] == 'inf':
        return Outcome(sign)
    if kinds[1] == 'zero':
        return Outcome(sign | INF) if software else TRAP
    return pack(number(a, s_in) / number(b, s_in), bool(sign), single, mode, qual)
