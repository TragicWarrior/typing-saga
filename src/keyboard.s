; Matrix scan and the raster IRQ. Included from main.s.
;
; CIA1 port A ($DC00) selects a row by pulling one bit low. Port B
; ($DC01) reads the columns, low when pressed. The KERNAL scan is not
; called: the IRQ returns through $EA81, not $EA31.

.segment "CODE"

install_irq:
        lda #$7f
        sta $dc0d               ; CIA1 timer IRQ off (KERNAL keyscan)
        sta $dd0d
        lda $dc0d
        lda $dd0d
        lda #<irq
        sta $0314
        lda #>irq
        sta $0315
        lda #RASTER_LINE
        sta $d012
        lda $d011
        and #$7f                ; raster line is 250, not 506
        sta $d011
        lda #$ff
        sta $d019
        lda #1                  ; (1 << 0), raster IRQ
        sta $d01a
        rts

; irq: the keyboard scan can run past the map split, and the mask
; would block the bar until RTI. MAP_KEYS arms the bar and clears the
; mask on a map. scan_busy keeps a nested bar from starting a second
; scan. frames still advances once, on the outer pass.
irq:
        lda #$ff
        sta $d019
        lda map_phase
        beq @keys
        jmp MAP_BARS
@keys:  lda scan_busy
        bne @done
        lda #1
        sta scan_busy
        jsr MAP_KEYS
        jsr keyboard_irq
        sei
        lda #0
        sta scan_busy
        inc frames
        bne @done
        inc frames+1
@done:  jmp $ea81

; keyboard_irq: pots first (the mux is still the previous frame's
; port-1 select), then the idle port-1 read, then the scan, then the
; mouse slot. The slot leaves $DC00 on the pot mux again.
keyboard_irq:
        jsr read_pots
        jsr read_buttons
        jsr matrix_scan
        jsr mouse_slot
        jsr debounce
        jsr edges_and_paint
        rts

; matrix_scan: eight rows into matrix_now. A second read settles the
; CIA. Debug keys are OR-ed in so a test can press a key without the
; KERNAL buffer.
matrix_scan:
        lda #$ff                ; port A outputs, the row select
        sta $dc02
        lda #0                  ; port B inputs, the columns
        sta $dc03
        ldx #0
@row:   lda row_mask,x
        sta $dc00
        lda $dc01
        cmp $dc01
        beq @got
        lda $dc01
@got:   ora mouse_hold          ; columns the mouse is holding
        eor #$ff                ; 1 means pressed
        sta matrix_now,x
        inx
        cpx #8
        bne @row
        jmp debug_or

debug_or:
        lda dbg_row
        cmp #DBG_IDLE
        beq @out
        ldx dbg_row
        ldy dbg_col
        lda matrix_now,x
        ora bit_tab,y
        sta matrix_now,x
        lda dbg_shift
        beq @out
        lda matrix_now + 1
        ora #(1 << 7)           ; 128, left shift
        sta matrix_now + 1
@out:   rts

; debounce: a row is trusted only when two frames agree.
debounce:
        ldx #0
@d:     lda matrix_now,x
        cmp matrix_prev,x
        bne @keep
        sta matrix_held,x
@keep:  lda matrix_now,x
        sta matrix_prev,x
        inx
        cpx #8
        bne @d
        rts

; edges_and_paint: new presses become events. A key is repainted
; only when it goes down or up. Painting every cell every frame costs
; more than one NTSC frame, the next raster IRQ is already waiting,
; and the main loop then never runs.
edges_and_paint:
        ldx #7
@edge:  lda matrix_held,x
        eor matrix_old,x        ; bits that changed
        sta matrix_edge,x
        lda matrix_held,x
        sta matrix_old,x
        dex
        bpl @edge
        ldx #0
@key:   stx index
        txa
        lsr
        lsr
        lsr
        sta irow
        txa
        and #7
        sta icol
        ldx irow
        lda matrix_edge,x
        ldy icol
        and bit_tab,y
        beq @skip
        lda matrix_held,x
        and bit_tab,y
        beq @up
        jsr on_press
        lda #1
        bne @set
@up:    lda #0
@set:   sta idown
        lda screen_id
        cmp #SCR_TYPE
        beq @paint
        cmp #SCR_LESSON
        bne @skip               ; the keyboard picture is not on this screen
        ; Releasing the prompted key must leave it lit. The prompt owns
        ; that cell until the cursor moves to a different character.
        lda idown
        bne @paint
        ldx index
        cpx flash_key
        beq @hold
        ; READY keeps the home-row bumps lit after a tap.
        lda les_on
        bne @paint
        cpx #KEY_F
        beq @hold
        cpx #KEY_J
        bne @paint
@hold:  lda #1
        sta idown
@paint: jsr paint_one
@skip:  lda index
        and #$0f                ; 16 keys between floor-colour checks
        bne @nopol
        jsr MAP_SYNC
@nopol: ldx index
        inx
        cpx #64
        bne @key
        rts

irow:   .byte 0
icol:   .byte 0

; on_press: index selects the key. Navigation keys become events.
; Other keys queue a glyph. Layout is chosen on the settings screen.
on_press:
        ldx index
        lda key_act,x
        and #ACT_DEL
        beq @not_del
        lda #EV_DEL
        jmp queue_ev
@not_del:
        lda key_act,x
        and #ACT_RET
        beq @not_ret
        lda #EV_OK
        jmp queue_ev
@not_ret:
        lda key_act,x
        and #ACT_STOP
        beq @not_stop
        lda #EV_BACK
        jmp queue_ev
@not_stop:
        lda key_act,x
        and #ACT_CUD
        beq @not_cud
        jsr shifted
        beq @down
        lda #EV_UP
        jmp queue_ev
@down:  lda #EV_DOWN
        jmp queue_ev
@not_cud:
        lda key_act,x
        and #ACT_CLR
        beq @not_clr
        jsr shifted
        beq @right
        lda #EV_LEFT
        jmp queue_ev
@right: lda #EV_RIGHT
        jmp queue_ev
@not_clr:
        ; Plain B is BACK wherever letters are not being typed; on a
        ; typing screen it types a B. SHIFT+B is BACK on every screen
        ; except a zone 4 lesson or Meteor game: Snow Field words are
        ; all capitals, so there SHIFT+B gives way to the typed B,
        ; which needs the shift. The matrix index is the same key in
        ; both layouts. Q quits only on the map.
        lda index
        cmp #KEY_B
        bne @not_b
        jsr shifted
        beq @b_plain
        lda screen_id
        cmp #SCR_LESSON
        beq @b_zone
        cmp #SCR_GAME
        bne @b_back
@b_zone:
        lda sess_zone
        cmp #4
        bne @b_back
        jmp @char
@b_plain:
        jsr typing_screen
        beq @char
@b_back:
        lda #EV_BACK
        jmp queue_ev
@not_b: lda index
        cmp #KEY_Q
        bne @char
        lda screen_id
        cmp #SCR_MAP
        bne @char
        lda #EV_QUIT
        jmp queue_ev
@char:  lda matrix_held + 1
        and #(1 << 7)           ; 128, left shift
        bne @shifted
        lda matrix_held + 6
        and #(1 << 4)           ; 16, right shift
        beq @plain
@shifted:
        lda layout_mode
        bne @c64s
        lda pc_shift,x
        jmp @have
@c64s:  lda c64_shift,x
        jmp @have
@plain: lda layout_mode
        bne @c64
        lda pc_plain,x
        jmp @have
@c64:   lda c64_plain,x
@have:  beq @out
        jmp queue_ev
@out:   rts

; typing_screen: Z is set on name entry, the password, a drill, the
; gate, and Meteor. Those screens type a B. Every other screen treats
; B as BACK. The gate shares the lesson screen. The stage-1 picture
; does not.
typing_screen:
        lda screen_id
        cmp #SCR_NAME
        beq @yes
        cmp #SCR_LESSON
        beq @yes
        cmp #SCR_PW
        beq @yes
        cmp #SCR_GAME
@yes:   rts

; shifted: Z is clear when either shift key is held.
shifted:
        lda matrix_held + 1
        and #(1 << 7)           ; 128, left shift
        bne @yes
        lda matrix_held + 6
        and #(1 << 4)           ; 16, right shift
@yes:   rts

; queue_ev: A is the event. Drop it if the ring is full.
queue_ev:
        ldx q_w
        sta q_buf,x
        inx
        txa
        and #Q_MASK
        cmp q_r
        beq @full
        sta q_w
@full:  rts

; paint_one: one key, on the frame it changes.
; idown = 0 restores the resting picture. idown = 1 inverts it.
; A hires legend keeps its finger ink. Held, bit 7 of the screen code
; clears, which is the normal glyph: the letter in that ink on black.
; At rest bit 7 is set, the reverse glyph, so the letter is black and
; the cell is the ink. A multicolor cell keeps its tile. Held, the ink
; becomes LIT_FACE (black) and the grey bevel stays, which reads as
; pressed. Release writes the record's colour back.
paint_one:
        ldx index
        lda lit_lo,x
        sta iptr
        lda lit_hi,x
        sta iptr+1
        ldy #0
        lda (iptr),y
        beq @none
        sta icount
@cell:  iny
        lda (iptr),y            ; offset low
        sta icptr
        iny
        lda (iptr),y            ; offset high
        clc
        adc #>COLORRAM
        sta icptr+1
        iny
        lda (iptr),y            ; resting colour
        sta iface
        lda idown
        beq @rest
        lda iface
        and #(1 << 3)           ; 8, skip hires legends
        beq @rest
        lda #(1 << 3)           ; 8, multicolor bit
        ora #LIT_FACE           ; 0, black face
        jmp @store
@rest:  lda iface
@store: sty isave
        ldy #0
        sta (icptr),y
        lda iface
        and #(1 << 3)           ; 8
        bne @next               ; plastic keeps its tile
        lda icptr+1
        sec
        sbc #>(COLORRAM - SCREEN)
        sta icptr+1             ; same cell on the screen
        lda (icptr),y
        ldx idown
        bne @plain
        ora #(1 << 7)           ; 128, reverse legend
        jmp @glyph
@plain: and #$7f                ; normal letter in the finger ink
@glyph: sta (icptr),y
@next:  ldy isave
        dec icount
        bne @cell
@none:  rts

row_mask:
        .byte $fe, $fd, $fb, $f7, $ef, $df, $bf, $7f
bit_tab:
        .byte $01, $02, $04, $08, $10, $20, $40, $80

.include "mouse.s"
