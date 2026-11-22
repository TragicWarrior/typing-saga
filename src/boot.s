; BASIC stub. Copies the resident loader to LOADER and jumps there.
; The loader image is linked for $C000 and stored here without its
; two-byte load address, so a later module can call it after MAIN
; is running.

.setcpu "6502"

.include "constants.inc"

.segment "LOADADDR"
        .word $0801

.segment "BASIC"
basic_line:
        .word basic_end
        .word 10
        .byte $9e, "2061", 0
basic_end:
        .word 0

.segment "CODE"

; Copy loader_bin up to LOADER, one page at a time, then enter it.
copy:
        lda #>loader_bin
        sta @src+2
        lda #>LOADER
        sta @dst+2
        ldx #>(loader_end - loader_bin - 1)
        inx
        ldy #0
@src:   lda loader_bin,y
@dst:   sta LOADER,y
        iny
        bne @src
        inc @src+2
        inc @dst+2
        dex
        bne @src
        jmp LOADER

loader_bin:
        .incbin "build/loader.bin"
loader_end:
