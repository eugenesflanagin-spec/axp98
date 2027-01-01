# label.S: INT 21h function 4Eh looks for the name of a disk, with and without a drive in the search name.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
#
# The current drive must be A:. C:\LABEL.BIN gets three records of 16 bytes, for "*.*", "\*.*" and "A:\*.*":
# word error (0 = found), 13 bytes name, one byte 0.
#include "ne.inc"
        BEGIN
        mov     ah, 0x0e
        mov     dl, 0
        int     0x21            # current drive = A:
        mov     ah, 0x1a
        mov     dx, D(found)
        int     0x21            # place for the answers
        mov     si, D(names)
        mov     di, D(result)
        mov     cx, 3
next:   push    cx
        push    si
        push    di
        mov     dx, [si]
        mov     byte ptr [D(found) + 30], 0
        mov     cx, 8           # only the name of the disk
        mov     ah, 0x4e
        int     0x21
        jc      1f
        xor     ax, ax
1:      push    ss
        pop     ds
        push    ss
        pop     es
        pop     di
        push    di
        mov     [di], ax
        add     di, 2
        mov     si, D(found) + 30
        mov     cx, 13
        cld
        rep     movsb
        pop     di
        pop     si
        pop     cx
        add     si, 2
        add     di, 16
        loop    next
        SAVE_AND_END file, result, 48
        DATA
file:   .asciz  "C:\\LABEL.BIN"
one:    .asciz  "*.*"
two:    .asciz  "\\*.*"
three:  .asciz  "A:\\*.*"
        .balign 2, 0
names:  .word   D(one), D(two), D(three)
result: .fill   48, 1, 0
found:  .fill   64, 1, 0
        IMPORTS
        FINISH
