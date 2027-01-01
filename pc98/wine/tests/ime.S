# ime.S: SendIMEMessage and SendIMEMessageEx of WINNLS when no input method for Windows 3.1 is there
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
#
# C:\IME.BIN gets six words: for each of the two functions the result (two words) and wParam of the request.
# IME_RS_NOIME = 2 is the error that Microsoft's text names for "no input method". Unchanged Wine ends the program instead.
#include "ne.inc"
        BEGIN
        START
        push    0x0042          # memory that can move, filled with 0
        push    0
        push    24
        win     GlobalAlloc
        mov     [D(handle)], ax

        push    0
        push    0
        push    word ptr [D(handle)]
        win     SendIMEMessage
        push    ss
        pop     ds
        mov     di, D(result)
        call    keep

        push    0
        push    0
        push    word ptr [D(handle)]
        win     SendIMEMessageEx
        push    ss
        pop     ds
        mov     di, D(result) + 6
        call    keep
        SAVE_AND_END file, result, 12

keep:   mov     [di], ax
        mov     [di + 2], dx
        push    di
        push    word ptr [D(handle)]
        win     GlobalLock
        pop     di
        mov     bx, ax
        mov     es, dx
        mov     ax, es:[bx + 2]
        mov     word ptr es:[bx + 2], 0
        mov     [di + 4], ax
        push    word ptr [D(handle)]
        win     GlobalUnlock
        ret
        DATA
        START_DATA
GlobalAlloc: .long 0
GlobalLock: .long 0
GlobalUnlock: .long 0
SendIMEMessage: .long 0
SendIMEMessageEx: .long 0
handle: .word   0
result: .fill   6, 2, 0xffff
file:   .asciz  "C:\\IME.BIN"
        IMPORTS
        START_IMPORTS
        import  GlobalAlloc, "KERNEL", 15
        import  GlobalLock, "KERNEL", 18
        import  GlobalUnlock, "KERNEL", 19
        import  SendIMEMessage, "WINNLS", 6
        import  SendIMEMessageEx, "WINNLS", 7
        FINISH
