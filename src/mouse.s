; 1351 mouse in control port 1. Included from keyboard.s, inside CODE.
;
; The SID samples POTX/POTY while $DC00 bits 7-6 select the port.
; mouse_slot runs after the matrix scan and leaves the mux on port 1,
; so the next frame can read settled pots before the scan touches $DC00.
; Bit 0 of a pot byte is noise. Bits 6-1 are a 6-bit count that wraps.
; The step is the signed difference, -32..31.

; read_pots: one sample. Absolute debug mode leaves the pots alone
; because the poke owns the pixel position.
read_pots:
        lda dbg_mouse
        cmp #DBG_MOUSE_ABS
        beq @out
        cmp #DBG_MOUSE_POT
        bne @hw
        lda dbg_psync
        beq @raw
        lda dbg_potx
        jsr store_count
        sta pot_x
        lda dbg_poty
        jsr store_count
        sta pot_y
        lda #0
        sta dbg_psync
@out:   rts
@raw:   lda dbg_potx
        jsr delta_x
        lda dbg_poty
        jmp delta_y
@hw:    lda mouse_skip
        beq @sample
        lda $d419
        jsr store_count
        sta pot_x
        lda $d41a
        jsr store_count
        sta pot_y
        lda #0
        sta mouse_skip
        rts
@sample:
        lda $d419
        jsr delta_x
        lda $d41a
        jmp delta_y

; store_count: A is a raw pot byte. Returns the 6-bit count.
store_count:
        lsr
        and #$3f                ; 63, drop the noise bit
        rts

; delta_x: A is a raw pot byte. Fold it into mouse_x and clamp.
delta_x:
        pha
        lda pot_x
        sta pot_old
        pla
        jsr pot_delta
        sta pot_x
        lda iface
        clc
        adc mouse_x
        sta mouse_x
        lda iface
        bmi @neg
        lda mouse_x + 1
        adc #0
        sta mouse_x + 1
        jmp clamp_x
@neg:   lda mouse_x + 1
        adc #$ff
        sta mouse_x + 1
        jmp clamp_x

; delta_y: A is a raw pot byte. A positive POTY step means the
; 1351 moved up, so the step is negated before it touches mouse_y.
delta_y:
        pha
        lda pot_y
        sta pot_old
        pla
        jsr pot_delta
        sta pot_y
        lda #0
        sec
        sbc iface
        sta iface
        lda mouse_y
        clc
        adc iface
        sta iptr
        lda #0
        sta iptr + 1
        lda iface
        bpl @hi
        lda iptr + 1
        adc #$ff
        sta iptr + 1
        jmp @clamp
@hi:    lda iptr + 1
        adc #0
        sta iptr + 1
@clamp: lda iptr + 1
        bpl @pos
        lda #0
        sta mouse_y
        rts
@pos:   lda iptr
        cmp #MOUSE_YMAX + 1
        bcc @keep
        lda #MOUSE_YMAX
@keep:  sta mouse_y
        rts

; pot_delta: A is a raw pot. pot_old is the previous 6-bit count.
; Returns the new count in A and the signed step in iface.
pot_delta:
        lsr
        and #$3f                ; 63, drop the noise bit
        sta isave               ; new count
        sec
        sbc pot_old
        and #$3f
        cmp #$20                ; 32, the negative half of the wrap
        bcc @pos
        ora #$c0                ; sign-extend -32..-1
@pos:   sta iface
        lda isave
        rts

; clamp_x: mouse_x in 0..MOUSE_XMAX.
clamp_x:
        lda mouse_x + 1
        bpl @hiok
        lda #0
        sta mouse_x
        sta mouse_x + 1
        rts
@hiok:  lda mouse_x
        cmp #<320               ; MOUSE_XMAX + 1
        lda mouse_x + 1
        sbc #>320
        bcc @ok
        lda #<MOUSE_XMAX
        sta mouse_x
        lda #>MOUSE_XMAX
        sta mouse_x + 1
@ok:    rts

; read_buttons: $DC00 is $FF, so a low column is the mouse, not a key.
; Those bits are masked out of the following matrix scan. Left button
; is port-1 fire (bit 4). Right button is port-1 up (bit 0). A press
; edge of the left button queues EV_CLICK. A press edge of the right
; button queues EV_BACK. Absolute debug mode takes the button from
; dbg_mbtn and does not mask the keyboard.
read_buttons:
        lda #$ff
        sta $dc00
        lda $dc01
        eor #$ff
        sta mouse_hold
        lda #0
        sta iface
        lda mouse_hold
        and #(1 << 4)           ; 16, left button
        beq @nol
        lda #(1 << 0)           ; 1
        sta iface
@nol:   lda mouse_hold
        and #(1 << 0)           ; 1, right button
        beq @nor
        lda iface
        ora #(1 << 1)           ; 2
        sta iface
@nor:   lda dbg_mouse
        cmp #DBG_MOUSE_ABS
        bne @edge
        lda dbg_mbtn
        and #((1 << 0) | (1 << 1)) ; 3, left and right
        sta iface
        lda #0
        sta mouse_hold
@edge:  lda iface
        and #(1 << 0)           ; 1, left
        beq @right
        lda mbtn
        and #(1 << 0)
        bne @right
        lda #EV_CLICK
        jsr queue_ev
@right: lda iface
        and #(1 << 1)           ; 2, right
        beq @store
        lda mbtn
        and #(1 << 1)
        bne @store
        lda #EV_BACK
        jsr queue_ev
@store: lda iface
        sta mbtn
        rts

; mouse_slot: apply a debug position, publish the cell, move sprite 0,
; then select port-1 pots for the next frame's sample.
mouse_slot:
        lda dbg_mouse
        cmp #DBG_MOUSE_ABS
        bne @cell
        lda dbg_mx
        sta mouse_x
        lda dbg_mx + 1
        sta mouse_x + 1
        lda dbg_my
        sta mouse_y
        jsr clamp_x
        lda mouse_y
        cmp #MOUSE_YMAX + 1
        bcc @cell
        lda #MOUSE_YMAX
        sta mouse_y
@cell:  jsr note_cell
        jsr place_sprite
        lda #POT_PORT1
        sta $dc00
        rts

; note_cell: queue EV_POINT when the pointer enters a new character cell.
note_cell:
        jsr cell_from_mouse
        cpx mouse_col
        bne @moved
        cmp mouse_row
        beq @out
@moved: stx mouse_col
        sta mouse_row
        lda #EV_POINT
        jsr queue_ev
@out:   rts

; cell_from_mouse: X = mouse_x / 8, A = mouse_y / 8.
cell_from_mouse:
        lda mouse_x
        sta iptr
        lda mouse_x + 1
        lsr
        ror iptr
        lsr
        ror iptr
        lsr
        ror iptr
        lda mouse_y
        lsr
        lsr
        lsr
        ldx iptr
        rts

; place_sprite: hotspot is the tip, at the text-screen origin plus
; the NTSC border offset. Sprite 4 is the black outline, one pixel
; up and left, so the tip is ringed without moving the hotspot.
; Bits 1-3 of $D010 belong to the traveller, the floppy, and the
; rabbit. This updates bits 0 and 4 only.
place_sprite:
        lda mouse_x
        clc
        adc #SPRITE_X0
        sta $d000
        lda mouse_x + 1
        adc #0
        beq @nox
        lda $d010
        ora #(1 << 0)           ; 1, sprite 0 X bit 8
        bne @stx
@nox:   lda $d010
        and #$fe                ; clear (1 << 0), sprite 0 X bit 8
@stx:   sta $d010
        lda $d000
        sec
        sbc #1
        sta $d008
        lda $d010
        and #(1 << 0)
        sbc #0                  ; carry still says whether the low byte borrowed
        beq @no4
        lda $d010
        ora #(1 << PTR_LINE_SPR)
        bne @st4
@no4:   lda $d010
        and #$ef                ; clear (1 << 4), sprite 4 X bit 8
@st4:   sta $d010
        lda mouse_y
        clc
        adc #SPRITE_Y0
        sta $d001
        sec
        sbc #1
        sta $d009
        rts



; rab_r2b: A in, A out. Swap the four 2-bit groups. Clobbers tmp, isave.
rab_r2b:
        sta tmp
        lda tmp
        and #$C0
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        sta isave
        lda tmp
        and #$30
        lsr a
        lsr a
        lsr a
        asl a
        ora isave
        sta isave
        lda tmp
        and #$0C
        asl a
        asl a
        ora isave
        sta isave
        lda tmp
        and #$03
        asl a
        asl a
        asl a
        asl a
        asl a
        asl a
        ora isave
        rts

; rab_rb8: A in, A out. Reverse all eight bits. Clobbers tmp, Y.
rab_rb8:
        sta tmp
        lda #0
        ldy #8
@rb:    lsr tmp
        rol a
        dey
        bne @rb
        rts

; rab_mirror: mirror RAB_DATA in place. The flip is its own inverse.
; Frames 0-3 (MC body): swap 2-bit groups per byte.
; Frames 4-7 (hires outline): reverse bits per byte.
; Byte order within each row group is reversed.
; The scratch stays at RAB_SCRATCH (one 64-byte hole under the screen).
; The visible body and outline are parked in the gap while the rewrite runs.
; Frame address = $8000 + pointer * 64.
rab_mirror:
        lda idown
        sta iptr
        lda icount
        sta icptr
        lda SCREEN + $03FB
        sta idown
        lda SCREEN + $03F9
        sta icount
        lda idown
        jsr @fraddr
        lda #<RAB_PARK_BODY
        sta cptr
        lda #>RAB_PARK_BODY
        sta cptr + 1
        ldy #0
@pbc:   lda (ptr),y
        sta (cptr),y
        iny
        cpy #64
        bne @pbc
        lda icount
        jsr @fraddr
        lda #<RAB_PARK_LINE
        sta cptr
        lda #>RAB_PARK_LINE
        sta cptr + 1
        ldy #0
@plc:   lda (ptr),y
        sta (cptr),y
        iny
        cpy #64
        bne @plc
        lda #RAB_PARK_BODY_C
        sta SCREEN + $03FB
        lda #RAB_PARK_LINE_C
        sta SCREEN + $03F9
        lda #<RAB_DATA
        sta ptr
        lda #>RAB_DATA
        sta ptr + 1
        lda #<RAB_SCRATCH
        sta cptr
        lda #>RAB_SCRATCH
        sta cptr + 1
        ldx #8
@rmfr:  ldy #0
@rmc:   lda (ptr),y
        sta (cptr),y
        iny
        cpy #64
        bne @rmc
        lda #0
        sta index
        lda #0
        sta iface
@rmlp:  lda index
        cmp #63
        beq @rm63
        tay
        lda (cptr),y
        pha
        txa
        cmp #5
        bcc @rmhr
        pla
        jsr rab_r2b
        jmp @rmdn
@rmhr:  pla
        jsr rab_rb8
@rmdn:  pha
        lda iface
        beq @rmw0
        cmp #1
        beq @rmw1
        lda index
        sec
        sbc #2
        tay
        pla
        sta (ptr),y
        jmp @rmad
@rmw0:  lda index
        clc
        adc #2
        tay
        pla
        sta (ptr),y
        jmp @rmad
@rmw1:  lda index
        tay
        pla
        sta (ptr),y
@rmad:  inc index
        inc iface
        lda iface
        cmp #3
        bne @rmlp
        lda #0
        sta iface
        jmp @rmlp
@rm63:  lda #63
        tay
        lda (cptr),y
        sta (ptr),y
        lda ptr
        clc
        adc #64
        sta ptr
        bcc @rmnp
        inc ptr + 1
@rmnp:  dex
        bne @rmfr
        lda idown
        sta SCREEN + $03FB
        lda icount
        sta SCREEN + $03F9
        lda iptr
        sta idown
        lda icptr
        sta icount
        rts
@fraddr:
        tax
        and #3
        asl a
        asl a
        asl a
        asl a
        asl a
        asl a
        sta ptr
        txa
        lsr a
        lsr a
        clc
        adc #$80
        sta ptr + 1
        rts

init_pointer:
        lda #<MOUSE_X0
        sta mouse_x
        lda #>MOUSE_X0
        sta mouse_x + 1
        lda #MOUSE_Y0
        sta mouse_y
        lda #1
        sta mouse_skip
        jsr cell_from_mouse
        stx mouse_col
        sta mouse_row
        lda #0
        sta $d01c               ; hires sprites
        lda #COL_POINTER
        sta $d027
        lda #COL_POINTER_LINE
        sta $d02b
        lda #SPRITE_SLOT
        sta SCREEN + $03F8
        lda #PTR_LINE_SLOT
        sta SCREEN + $03FC
        lda #TRAV_SLOT
        sta SCREEN + $03F9
        lda #COL_TRAV
        sta $d028
        lda #(1 << 0) | (1 << PTR_LINE_SPR) ; sprites 0 and 4
        sta $d015
        jmp place_sprite
