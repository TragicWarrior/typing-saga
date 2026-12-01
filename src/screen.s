; Screen setup and the text area. Included from main.s.

.segment "CODE"

; setup_vic: bank 2, our font and screen, multicolor characters.
; The display stays off until the copies finish.
setup_vic:
        lda #D011_OFF
        sta $d011
        lda $dd00
        and #$fc
        ora #VIC_BANK_BITS      ; 1, bank 2
        sta $dd00
        lda #D018_VALUE
        sta $d018
        lda #D016_MODE          ; (1 << 4) | (1 << 3) = 24
        sta $d016
        lda #BORDER
        sta $d020
        lda #BG
        sta $d021
        lda #MC1
        sta $d022
        lda #MC2
        sta $d023
        lda #0
        sta $d015
        rts

; screen_off: blank the picture while a screen is rebuilt.
; Bit 7 stays clear, so the raster compare remains line 250.
; Sprites are not visible until screen_on.
screen_off:
        lda #D011_OFF
        sta $d011
        rts

screen_on:
        lda #D011_ON
        sta $d011
        rts

; copy_font: eight pages from the image to FONT.
copy_font:
        lda #<font_bin
        sta ptr
        lda #>font_bin
        sta ptr+1
        lda #<FONT
        sta cptr
        lda #>FONT
        sta cptr+1
        ldx #8
        jmp copy_pages

; copy_screen / copy_color: 1000 bytes. Both destinations are page aligned.
copy_screen:
        lda #<screen_bin
        sta ptr
        lda #>screen_bin
        sta ptr+1
        lda #>SCREEN
        jmp copy_1000

copy_color:
        lda #<color_rle
        sta ptr
        lda #>color_rle
        sta ptr+1
        lda #0
        sta cptr
        lda #>COLORRAM
        sta cptr+1
        ldy #0
@loop:  lda (ptr),y
        beq @done
        inc ptr
        bne @nc1
        inc ptr+1
@nc1:   sta tmp
        lda (ptr),y
        inc ptr
        bne @nc2
        inc ptr+1
@nc2:
@write: sta (cptr),y
        inc cptr
        bne @ok
        inc cptr+1
@ok:    dec tmp
        bne @write
        jmp @loop
@done:  rts

copy_pages:
@pg:    ldy #0
@b:     lda (ptr),y
        sta (cptr),y
        iny
        bne @b
        inc ptr+1
        inc cptr+1
        dex
        bne @pg
        rts

; copy_1000: A is the destination high byte. 3 pages + 232 bytes.
copy_1000:
        sta cptr+1
        lda #0
        sta cptr
        ldx #3
        jsr copy_pages
        ldy #0
@t:     lda (ptr),y
        sta (cptr),y
        iny
        cpy #232                ; 1000 - 768
        bne @t
        rts

; cell_ptr: ptr points at the cursor cell.
cell_ptr:
        ldx cur_r
        lda text_lo,x
        clc
        adc cur_c
        sta ptr
        lda text_hi,x
        adc #0
        sta ptr+1
        rts

; paint_text_color: A is the colour. ptr is a screen address.
paint_text_color:
        pha
        lda ptr
        sta cptr
        lda ptr+1
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr+1
        pla
        ldy #0
        sta (cptr),y
        rts

draw_cursor:
        jsr cell_ptr
        lda #CURSOR_CH
        ldy #0
        sta (ptr),y
        lda #COL_CURSOR
        jmp paint_text_color

erase_cursor:
        jsr cell_ptr
        lda #0
        ldy #0
        sta (ptr),y
        lda #COL_TEXT
        jmp paint_text_color

; put_char: A is the screen code that replaces the cursor.
put_char:
        pha
        jsr erase_cursor
        jsr cell_ptr
        pla
        ldy #0
        sta (ptr),y
        lda #COL_TEXT
        jsr paint_text_color
        jsr advance
        jmp draw_cursor

advance:
        inc cur_c
        lda cur_c
        cmp #TEXT_W
        bcc @ok
        lda #0
        sta cur_c
        inc cur_r
        lda cur_r
        cmp #TEXT_H
        bcc @ok
        jsr scroll_text
        lda #TEXT_H - 1
        sta cur_r
@ok:    rts

do_del:
        jsr erase_cursor
        lda cur_c
        bne @back
        lda cur_r
        beq @stay
        dec cur_r
        lda #TEXT_W - 1
        sta cur_c
        jmp @wipe
@back:  dec cur_c
@wipe:  jsr cell_ptr
        lda #0
        ldy #0
        sta (ptr),y
        lda #COL_TEXT
        jsr paint_text_color
@stay:  jmp draw_cursor

do_return:
        jsr erase_cursor
        lda #0
        sta cur_c
        inc cur_r
        lda cur_r
        cmp #TEXT_H
        bcc @ok
        jsr scroll_text
        lda #TEXT_H - 1
        sta cur_r
@ok:    jmp draw_cursor

; scroll_text: move each text row up one, and clear the last row.
scroll_text:
        ldx #0
@row:   lda text_lo,x
        sta ptr
        lda text_hi,x
        sta ptr+1
        lda text_lo + 1,x
        sta cptr
        lda text_hi + 1,x
        sta cptr+1
        ldy #0
@b:     lda (cptr),y
        sta (ptr),y
        iny
        cpy #TEXT_W
        bne @b
        inx
        cpx #TEXT_H - 1
        bne @row
        lda text_lo,x
        sta ptr
        lda text_hi,x
        sta ptr+1
        ldy #0
        lda #0
@c:     sta (ptr),y
        iny
        cpy #TEXT_W
        bne @c
        rts

draw_status:
        ldx #0
@s:     lda layout_mode
        bne @c64
        lda pc_status,x
        jmp @st
@c64:   lda c64_status,x
@st:    sta STATUS_ADDR,x
        inx
        cpx #STATUS_LEN
        bne @s
        rts

draw_legends:
        lda legend_n
        sta tmp
        lda #<legend_tab
        sta ptr
        lda #>legend_tab
        sta ptr+1
@l:     lda tmp
        beq @done
        ldy #0
        lda (ptr),y
        sta cptr
        iny
        lda (ptr),y
        clc
        adc #>SCREEN
        sta cptr+1
        lda layout_mode
        beq @pc
        ldy #3
        bne @got
@pc:    ldy #2
@got:   lda (ptr),y
        ora #(1 << 7)           ; 128, resting legend is the reverse glyph
        ldy #0
        sta (cptr),y
        clc
        lda ptr
        adc #4
        sta ptr
        bcc @nc
        inc ptr+1
@nc:    dec tmp
        jmp @l
@done:  rts

text_lo:
        .byte <(SCREEN + (TEXT_ROW + 0) * 40 + TEXT_COL)
        .byte <(SCREEN + (TEXT_ROW + 1) * 40 + TEXT_COL)
        .byte <(SCREEN + (TEXT_ROW + 2) * 40 + TEXT_COL)
        .byte <(SCREEN + (TEXT_ROW + 3) * 40 + TEXT_COL)
        .byte <(SCREEN + (TEXT_ROW + 4) * 40 + TEXT_COL)
text_hi:
        .byte >(SCREEN + (TEXT_ROW + 0) * 40 + TEXT_COL)
        .byte >(SCREEN + (TEXT_ROW + 1) * 40 + TEXT_COL)
        .byte >(SCREEN + (TEXT_ROW + 2) * 40 + TEXT_COL)
        .byte >(SCREEN + (TEXT_ROW + 3) * 40 + TEXT_COL)
        .byte >(SCREEN + (TEXT_ROW + 4) * 40 + TEXT_COL)
