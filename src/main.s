; Typing Saga stage 1. Unpacked at MAIN_ENTRY by the resident loader.
; Sets up the bank-2 screen, then a raster IRQ scans the keyboard.

.setcpu "6502"

.include "constants.inc"

.segment "LOADADDR"
        .word MAIN_ENTRY

.segment "ZEROPAGE"
iptr:   .res 2
icptr:  .res 2
idown:  .res 1
icount: .res 1
index:  .res 1
isave:  .res 1
iface:  .res 1          ; resting colour of the cell being painted
ptr:    .res 2
cptr:   .res 2
tmp:    .res 1

.segment "BSS"
matrix_now:     .res 8
matrix_prev:    .res 8
matrix_held:    .res 8
matrix_old:     .res 8
matrix_edge:    .res 8          ; bits that changed this frame
q_buf:          .res 16
q_w:            .res 1
q_r:            .res 1
cur_r:          .res 1
cur_c:          .res 1
layout_mode:    .res 1          ; 0 = mimic PC, 1 = C64
ready:          .res 1
frames:         .res 2
dbg_row:        .res 1          ; $FF, or a matrix row to force down
dbg_col:        .res 1
dbg_shift:      .res 1

.segment "CODE"

; main: screen off, copy the pictures, then the IRQ, then the echo loop.
main:
        sei
        cld
        ldx #$ff
        txs
        lda #$36
        sta $01
        jsr clear_bss
        lda #DBG_IDLE
        sta dbg_row
        jsr setup_vic
        jsr copy_font
        jsr copy_screen
        jsr copy_color
        jsr draw_cursor
        jsr screen_on
        jsr install_irq
        cli
        lda #1
        sta ready

; Drain the IRQ queue. The IRQ only records events; the screen write
; happens here so the two never share a pointer.
main_loop:
        lda q_r
        cmp q_w
        beq main_loop
        tay
        lda q_buf,y
        iny
        pha
        tya
        and #Q_MASK
        sta q_r
        pla
        jsr handle_event
        jmp main_loop

; handle_event: A is a screen code, or one of the EV_* actions.
handle_event:
        cmp #EV_DEL
        bne @not_del
        jmp do_del
@not_del:
        cmp #EV_RET
        bne @not_ret
        jmp do_return
@not_ret:
        cmp #EV_LAY
        bne @char
        jmp do_toggle
@char:  jmp put_char

clear_bss:
        ldx #0
        lda #0
@c:     sta $0400,x
        inx
        bne @c
        rts

.include "screen.s"
.include "keyboard.s"

.segment "RODATA"

font_bin:
        .incbin "src/gen/font.bin"
screen_bin:
        .incbin "src/gen/screen.bin"
color_bin:
        .incbin "src/gen/color.bin"

.include "gen/keys.inc"
