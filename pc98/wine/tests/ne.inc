# ne.inc: frame for a small 16-bit Windows program (GNU as with the C preprocessor). makene.py makes the program file.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
#
#   BEGIN  instructions  DATA  data  IMPORTS  import NAME, "MODULE", NUMBER ...  FINISH
#
# At the start CS is the code segment, DS = SS the data segment. D(name) is the place of a name in the data segment.
# "import" fills four bytes of the data with the far address of a function of Windows; "win NAME" calls it.

#define D(name) (name - data_start)

        .code16
        .intel_syntax noprefix

        .macro BEGIN
        .word   data_start - code_start, data_end - data_start, (imports_end - data_end) / 12
code_start:
        .endm

        .macro DATA
        .balign 2, 0
data_start:
        .fill   16, 1, 0        # the first 16 bytes of the data segment belong to Windows
        .endm

        .macro IMPORTS
        .balign 2, 0
data_end:
        .endm

        .macro import name, module, number
        .word   D(\name), \number
1:      .ascii  "\module"
        .fill   8 - (. - 1b), 1, 0
        .endm

        .macro win name
        .att_syntax prefix
        lcallw  *D(\name)
        .intel_syntax noprefix
        .endm

        .macro FINISH
imports_end:
        .endm

# starts the program as Windows wants it: afterwards functions of USER can be called
        .macro START
        xor     bp, bp
        push    bp
        win     InitTask
        mov     [D(instance)], di
        push    0
        win     WaitEvent
        push    word ptr [D(instance)]
        win     InitApp
        .endm

        .macro START_DATA
instance: .word 0
InitTask: .long 0
WaitEvent: .long 0
InitApp: .long 0
        .endm

        .macro START_IMPORTS
        import  InitTask, "KERNEL", 91
        import  WaitEvent, "KERNEL", 30
        import  InitApp, "USER", 5
        .endm

# writes COUNT bytes from BUFFER into the file NAME and ends the program
        .macro SAVE_AND_END name, buffer, count
        push    ss
        pop     ds
        mov     ah, 0x3c
        xor     cx, cx
        mov     dx, D(\name)
        int     0x21
        push    ss
        pop     ds
        mov     bx, ax
        mov     ah, 0x40
        mov     cx, \count
        mov     dx, D(\buffer)
        int     0x21
        mov     ah, 0x3e
        int     0x21
        mov     ax, 0x4c00
        int     0x21
        .endm
