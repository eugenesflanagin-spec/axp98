# Credits

No code from other projects is included yet. Every project whose code or documentation is used will be listed here with its licence and a link.

## Alpha interpreter, disassembler and loader (`alpha/`)

The code is our own. It was written from these public sources:

- *Alpha Architecture Reference Manual*, 4th edition, and *Alpha Architecture Handbook*, version 4 (Compaq): instruction encodings and behaviour, load locked and store conditional.
- *Microsoft Portable Executable and Common Object File Format Specification*, revision 6.0 (Microsoft, 1999): file headers, relocations, imports, exports and `.pdata`.

Facts about Windows NT that no document gives, such as the place of the software floating point enables, were observed in the original programs. None of those programs is included.

## Alpha floating point (`alpha/src/fp.c`)

The code is our own. It was written from these public sources:

- *Alpha Architecture Reference Manual*, 4th edition (Compaq, 2002), and *Compiler Writer's Guide for the 21264/21364* (Compaq): the behaviour of every instruction, the FPCR and the traps.
- Descriptions of [QEMU](https://www.qemu.org/) commits `05dfa5efc8`, `c5a643809b`, `188001b290` and `4b2f134dbd` by Matt Turner: results measured on a real AlphaServer ES47, used to confirm how the manual is to be read on underflow, NaN choice and integer overflow. No QEMU code was used.

The test program can use [GNU MPFR](https://www.mpfr.org/) (LGPL-3.0-or-later) as a second opinion when it is installed. It is not included and not needed.
