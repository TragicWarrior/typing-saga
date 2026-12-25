; Resident loader at $C000.
;
; The BASIC stub copies this here so KERNAL LOAD can place a packed
; module over $0801 without covering the loader. load_module is the
; call later stages use: X is a module id, the file is exomizer mem
; format, and decrunch unpacks it in place. Stage 1 has one module,
; MAIN. Lesson, game and report append a row to the name tables and
; a file on the disk; they do not need a new loader.
;
; A raster IRQ fills a bar on the KERNAL screen while LOAD runs.
; The bar watches the KERNAL store pointer at $AE. Decrunch reuses
; that zero page, so the IRQ is stopped before decrunch.

.setcpu "6502"

.include "constants.inc"

.import decrunch
.export get_crunched_byte

.segment "LOADADDR"
        .word LOADER

.segment "CODE"

SETMSG  = $FF90
SETNAM  = $FFBD
SETLFS  = $FFBA
LOAD    = $FFD5
STATUS  = $90
STKEY   = $91
CINV    = $0314
COLOR   = $0286
CLRSCR  = $E544
IRQ_RTI = $EA81

MSG_AT  = $0400 + MSG_ROW * 40 + MSG_COL
BAR_AT  = $0400 + BAR_ROW * 40 + BAR_COL

; The jump at $C003 is LOAD_MODULE. MAIN calls it. The target can
; move; the slot at the start of the loader does not.
loader:
        jmp loader_body
        jmp load_module
        jmp map_bars
        jmp map_keys
        jmp map_sync

loader_body:
        sei
        cld
        ldx #$ff
        txs
        lda #$36                ; KERNAL and I/O, BASIC out
        sta $01
        lda #$7f                ; KERNAL keyscan is this CIA IRQ
        sta $dc0d
        sta $dd0d
        lda $dc0d
        lda $dd0d
        lda #0
        sta $d020
        sta $d021
        sta $d01a
        lda #1
        sta COLOR
        jsr CLRSCR
        jsr draw_msg
        jsr draw_bar_empty
        jsr bar_irq_on
        lda #0                  ; boot has the bar, not the floppy
        sta FLOP_FLAG
        sta FLOP_COUNT
        cli
        ldx #MOD_MAIN
        jsr load_module
        sei
        jsr bar_irq_off
        jmp MAIN_ENTRY

; load_module: X = module id. Loads that packed file and unpacks it
; where the file was linked. Returns with the image in place.
; Carry is clear. A load error does not return.
load_module:
        lda mod_len,x
        sta name_len
        lda mod_lo,x
        sta name_ptr
        lda mod_hi,x
        sta name_ptr+1
        lda name_len
        ldx name_ptr
        ldy name_ptr+1
        jsr SETNAM
        lda #0
        jsr SETMSG              ; no SEARCHING / LOADING text
        lda #$ff                ; RUN/STOP is not scanned, so ignore it
        sta STKEY
        lda #1
        ldx $ba
        bne @dev
        ldx #8
@dev:   ldy #1                  ; load at the address in the file
        jsr SETLFS
        lda #1
        sta loading
        lda #0
        jsr LOAD
        bcc @loaded
        jmp load_err
@loaded:
        stx load_end
        sty load_end+1
        lda STATUS
        and #$bf                ; bit 6 is EOI, which a good load sets
        bne load_err
        lda #0
        sta loading
        sei                     ; decrunch uses $AE, the bar must not
        jsr do_decrunch
        cli
        rts

; do_decrunch: the packed bytes end at load_end. exodecrunch reads
; them backwards, and writes the image backwards onto itself.
do_decrunch:
        lda load_end
        sta crunch_at
        lda load_end+1
        sta crunch_at+1
        jsr decrunch
        rts

; get_crunched_byte: one packed byte, last byte first. X, Y, carry
; and overflow stay as they were. dec leaves carry alone.
; When the main program has shown the floppy, every 32nd byte flips
; sprite 2. Boot leaves FLOP_FLAG clear, so the bar is unchanged.
get_crunched_byte:
        lda FLOP_FLAG
        beq @byte
        ; Bank 2 stays put. Bits 0-1 are the bank; serial bits stay.
        lda $dd00
        and #$fc
        ora #VIC_BANK_BITS      ; 1, bank 2
        sta $dd00
        inc FLOP_COUNT
        lda FLOP_COUNT
        and #FLOP_MASK          ; 31, a toggle every 32 bytes
        bne @byte
        lda $d015
        eor #(1 << 2)           ; 4, sprite 2
        sta $d015
@byte:  lda crunch_at
        bne @lo
        dec crunch_at+1
@lo:    dec crunch_at
crunch_at = * + 1
        lda $ffff
        rts

load_err:
        sei
        ldx #0
@m:     lda err_msg,x
        beq @hang
        cmp #32
        beq @sp
        sec
        sbc #64                 ; PETSCII letter to a screen code
@sp:    sta $0400,x
        inx
        bne @m
@hang:  jmp @hang

err_msg:
        .byte "LOAD ERROR", 0

draw_msg:
        ldx #0
@m:     lda msg,x
        beq @done
        cmp #32
        beq @sp
        sec
        sbc #64
@sp:    sta MSG_AT,x
        inx
        bne @m
@done:  rts

msg:
        .byte "LOADING TYPING SAGA", 0

draw_bar_empty:
        ldx #0
        lda #$2e
@c:     sta BAR_AT,x
        inx
        cpx #BAR_W
        bne @c
        rts

; Fill cells whose threshold the KERNAL pointer has reached.
; Stop at the first cell still waiting, so the bar grows from the left.
bar_fill:
        ldx #0
@c:     lda $af
        cmp thr_hi,x
        bcc @stop
        bne @yes
        lda $ae
        cmp thr_lo,x
        bcc @stop
@yes:   lda #$a0
        sta BAR_AT,x
        inx
        cpx #BAR_W
        bne @c
@stop:  rts

bar_irq_on:
        lda #<bar_irq
        sta CINV
        lda #>bar_irq
        sta CINV+1
        lda #RASTER_LINE
        sta $d012
        lda $d011
        and #$7f
        sta $d011
        lda #$ff
        sta $d019
        lda #1
        sta $d01a
        rts

bar_irq_off:
        lda #0
        sta $d01a
        lda #$ff
        sta $d019
        rts

bar_irq:
        lda #$ff
        sta $d019
        lda loading
        beq @done
        jsr bar_fill
@done:  jmp IRQ_RTI

; map_bars: entered from the main IRQ with A = map_phase. The title
; and the status line are hires white, so $D021 has to be black on
; those rows and the zone colour everywhere else. Phase 1 runs on the
; title's last scanline and switches to the zone colour. Phase 2 runs
; on the blank row above the status line. A phase-2 IRQ that arrives
; early (the keyboard scan used to let the match latch and fire again
; on the same edge) must not paint the floor black.
map_bars:
        cmp #1
        beq @phase1
        lda SCREEN_ID
        cmp #SCR_MAP
        bne @black
        lda $d012
        cmp #MAP_BAR_LINE
        bcs @black
        cmp #MAP_SPLIT_LINE
        bcs @keep
@black: lda #0
        sta $d021
        sta MAP_PHASE
        lda #RASTER_LINE
        sta $d012
@keep:  jmp IRQ_RTI
@phase1:
        lda SCREEN_ID
        cmp #SCR_MAP
        bne @black
        lda $d012
        cmp #MAP_BAR_LINE
        bcs @black
        cmp #MAP_ROW1_LINE
        beq @delay
        bcs @floor
@wait:  lda $d012
        cmp #MAP_ROW1_LINE
        bcc @wait
@delay: ldx #8
@burn:  dex
        bne @burn
@floor: lda MAP_BASE + 1
        sta $d021
        lda #2
        sta MAP_PHASE
        lda #MAP_BAR_LINE
        sta $d012
        jmp IRQ_RTI

; map_keys: the keyboard IRQ calls this before the long scan. On a map,
; arm the bar first and clear the interrupt mask so the bar can nest
; inside the scan. Other screens leave the mask set.
map_keys:
        lda SCREEN_ID
        cmp #SCR_MAP
        bne @out
        lda $d012
        cmp #MAP_ROW1_LINE
        bcc @arm
        cmp #MAP_BAR_LINE
        bcs @arm
        lda MAP_BASE + 1
        sta $d021
        lda #2
        sta MAP_PHASE
        lda #MAP_BAR_LINE
        bne @set
@arm:   lda #0
        sta $d021
        lda #1
        sta MAP_PHASE
        lda #MAP_SPLIT_LINE
@set:   sta $d012
        cli
@out:   rts

; map_sync: the main loop calls this many times a frame. The bar IRQ
; owns the black rows. This only puts the zone colour back while the
; raster is on the picture, so a late keyboard scan cannot leave the
; floor black. The sample and the store stay inside sei: the line-235
; IRQ used to turn the bar black, then this store painted the zone
; colour over the status text.
map_sync:
        lda SCREEN_ID
        cmp #SCR_MAP
        bne @out
        php
        sei
        lda $d012
        cmp #MAP_ROW1_LINE
        bcc @on
        cmp #MAP_BAR_LINE
        bcs @on
        lda MAP_BASE + 1
        sta $d021
        sta MAP_BG_LATCH
@on:    plp
@out:   rts

; Names are PETSCII, which matches the bytes c1541 writes for an
; uppercase disk name. One row per module.
mod_len:
        .byte 4, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5
mod_lo:
        .byte <name_main, <name_zone1, <name_zone2, <name_chr1, <name_chr2
        .byte <name_teach, <name_sprite, <name_zone3, <name_chr3
        .byte <name_zone4, <name_chr4, <name_zone5, <name_chr5
mod_hi:
        .byte >name_main, >name_zone1, >name_zone2, >name_chr1, >name_chr2
        .byte >name_teach, >name_sprite, >name_zone3, >name_chr3
        .byte >name_zone4, >name_chr4, >name_zone5, >name_chr5

name_main:
        .byte "MAIN"
name_zone1:
        .byte "ZONE1"
name_zone2:
        .byte "ZONE2"
name_chr1:
        .byte "Z1CHR"
name_chr2:
        .byte "Z2CHR"
name_teach:
        .byte "TEACH"
name_sprite:
        .byte "SPRIT"
name_zone3:
        .byte "ZONE3"
name_chr3:
        .byte "Z3CHR"
name_zone4:
        .byte "ZONE4"
name_chr4:
        .byte "Z4CHR"
name_zone5:
        .byte "ZONE5"
name_chr5:
        .byte "Z5CHR"

name_len:
        .byte 0
name_ptr:
        .word 0
load_end:
        .word 0
loading:
        .byte 0

; Thresholds live after the entry point. Including them first would
; put the bytes at $C000, and the CPU would execute the table.
.include "gen/pack.inc"
