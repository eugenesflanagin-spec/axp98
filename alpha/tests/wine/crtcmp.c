/*
 * Compare runtime functions of our msvcrt with those of another msvcrt (the user's own original),
 * and check our functions against known results
 *
 * Copyright 2026 Eugene Flanagin
 *
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Lesser General Public
 * License as published by the Free Software Foundation; either
 * version 2.1 of the License, or (at your option) any later version.
 *
 * This library is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
 * Lesser General Public License for more details.
 *
 * You should have received a copy of the GNU Lesser General Public
 * License along with this library; if not, write to the Free Software
 * Foundation, Inc., 51 Franklin St, Fifth Floor, Boston, MA 02110-1301, USA
 */
#include <stdarg.h>
#include <stdio.h>
#include <math.h>
#include "windef.h"
#include "winbase.h"
#include "wine/asm.h"

#ifndef ARRAY_SIZE
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#endif

static int ran, bad;
#define ok(c, ...) do { ran++; if (!(c)) { bad++; printf( "FAIL line %d: ", __LINE__ ); printf( __VA_ARGS__ ); printf( "\n" ); } } while(0)

/* call a function with a double or two integers, and store v0, f0 and f1 */
struct result { LONGLONG v0; double f0, f1; };
extern void call_regs( void *func, LONGLONG a0, LONGLONG a1, double f16, struct result *res );
__ASM_GLOBAL_FUNC( call_regs,
                   "lda $30,-32($30)\n\t"
                   "stq $26,0($30)\n\t"
                   "stq $20,8($30)\n\t"
                   "bis $31,$16,$27\n\t"
                   "bis $31,$17,$16\n\t"
                   "bis $31,$18,$17\n\t"
                   "cpys $f19,$f19,$f16\n\t"
                   "jsr $26,($27),0\n\t"
                   "ldq $20,8($30)\n\t"
                   "stq $0,0($20)\n\t"
                   "stt $f0,8($20)\n\t"
                   "stt $f1,16($20)\n\t"
                   "ldq $26,0($30)\n\t"
                   "lda $30,32($30)\n\t"
                   "ret $31,($26),1" )

int main( int argc, char **argv )
{
    static const LONGLONG values[] = { 0, 1, -1, 2, -2, 3, -3, 7, -7, 10, -10, 13, 0x7fffffff, -0x7fffffff - 1, 0x100000000ll,
                                       -0x100000000ll, 0x7fffffffffffffffll, -0x7fffffffffffffffll - 1, 1000000007, -1000000007 };
    static const double angles[] = { 0.0, 0.5, 1.0, -1.0, 2.0, 3.0, 10.0, -100.25, 1e5, 1e-9 };
    HMODULE ours = GetModuleHandleA( "msvcrt.dll" ), orig = argc > 1 ? LoadLibraryA( argv[1] ) : NULL;
    static const char *mods[] = { "_OtsModulus32", "_OtsModulus64", "_OtsRemainder32", "_OtsRemainder64", "_OtsDivide32", "_OtsDivide64" };
    struct result a, b;
    unsigned int i, j, k;

    if (argc > 1) ok( orig != NULL, "can't load %s, error %lu", argv[1], GetLastError() );
    for (k = 0; k < ARRAY_SIZE(mods); k++)
    {
        void *f = GetProcAddress( ours, mods[k] ), *g = orig ? GetProcAddress( orig, mods[k] ) : NULL;

        ok( f != NULL, "%s missing", mods[k] );
        if (!f) continue;
        for (i = 0; i < ARRAY_SIZE(values); i++)
            for (j = 1; j < ARRAY_SIZE(values); j++)
            {
                LONGLONG x = values[i], y = values[j];
                if (!(k & 1)) { x = (int)x; y = (int)y; }
                if (!y || (y == -1 && (x == values[17] || x == values[13]))) continue;
                call_regs( f, x, y, 0, &a );
                if (k < 2)
                {
                    LONGLONG r = x % y;
                    if (r && (r ^ y) < 0) r += y;
                    ok( a.v0 == r, "%s %I64d %I64d: got %I64d expected %I64d", mods[k], x, y, a.v0, r );
                }
                /* the _OtsModulus64 of the msvcrt of NT 4 is wrong for small divisors (7 mod 3 = 7), in QEMU too */
                if (g && (k != 1 || y >= 512 || y <= -512))
                {
                    call_regs( g, x, y, 0, &b );
                    ok( a.v0 == b.v0, "%s %I64d %I64d: got %I64d original %I64d", mods[k], x, y, a.v0, b.v0 );
                }
            }
    }
    for (i = 0; i < ARRAY_SIZE(angles); i++)
    {
        call_regs( GetProcAddress( ours, "sincos" ), 0, 0, angles[i], &a );
        ok( fabs( a.f0 - sin( angles[i] )) < 1e-14 && fabs( a.f1 - cos( angles[i] )) < 1e-14,
            "sincos %g: %.17g %.17g", angles[i], a.f0, a.f1 );
        call_regs( GetProcAddress( ours, "__rsqrt" ), 0, 0, fabs( angles[i] ) + 1, &b );
        ok( fabs( b.f0 * sqrt( fabs( angles[i] ) + 1 ) - 1 ) < 1e-14, "__rsqrt %g: %.17g", angles[i], b.f0 );
        if (orig && GetProcAddress( orig, "sincos" ))
        {
            call_regs( GetProcAddress( orig, "sincos" ), 0, 0, angles[i], &b );
            ok( fabs( a.f0 - b.f0 ) < 1e-14 && fabs( a.f1 - b.f1 ) < 1e-14, "sincos %g: original %.17g %.17g", angles[i], b.f0, b.f1 );
            call_regs( GetProcAddress( ours, "__rsqrt" ), 0, 0, fabs( angles[i] ) + 1, &a );
            call_regs( GetProcAddress( orig, "__rsqrt" ), 0, 0, fabs( angles[i] ) + 1, &b );
            ok( fabs( a.f0 / b.f0 - 1 ) < 1e-14, "__rsqrt %g: %.17g original %.17g", angles[i], a.f0, b.f0 );
        }
    }
    printf( "%d of %d passed\n", ran - bad, ran );
    return bad != 0;
}
