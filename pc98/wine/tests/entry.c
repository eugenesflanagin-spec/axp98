/* entry.c: which of the two ways into Wine does this 32-bit program use? The patch W6 has one of its own.
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Prints "own" for the way of W6, which begins with the instruction "mov edx, [address]" (8b 15), and "usual" for Wine's.
 * The crash that W6 prevents is random. This program shows without luck whether the patch is on. */
#include <windows.h>
#include <stdio.h>

int main(void)
{
    BYTE *jump, *target;

    __asm__("movl %%fs:0xc0,%0" : "=r"(jump));      /* the place that 32-bit programs call: ff 2d ADDRESS */
    if (!jump || jump[0] != 0xff || jump[1] != 0x2d) { printf("unknown\n"); return 1; }
    target = *(BYTE **)*(BYTE **)(jump + 2);
    printf("%s\n", target[0] == 0x8b && target[1] == 0x15 ? "own" : "usual");
    return 0;
}
