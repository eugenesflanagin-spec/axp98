# regs.S: do the segment registers DS and ES survive INT 21h? A changed Wine 11.0 did not keep them, Wine 12.0-rc3 does.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
#
# C:\REGS.BIN gets two words: DS and ES after the call minus their values before it (0 = unchanged).
#include "ne.inc"
        BEGIN
        push    cs
        pop     es
        push    cs
        pop     ds              # DS and ES are the code segment now, SS is still the data segment
        mov     ax, 0x3000      # version of DOS: needs neither DS nor ES
        int     0x21
        mov     ax, ds
        mov     bx, es
        push    ss
        pop     ds
        mov     cx, cs
        sub     ax, cx
        sub     bx, cx
        mov     [D(result)], ax
        mov     [D(result) + 2], bx
        SAVE_AND_END file, result, 4
        DATA
file:   .asciz  "C:\\REGS.BIN"
        .balign 2, 0
result: .word   0xffff, 0xffff
        IMPORTS
        FINISH
