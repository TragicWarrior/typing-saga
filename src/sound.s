; Key sounds. Included from main.s. SID voice 3 only: voices 1 and 2
; stay free for the map music. The pot sampling at $DC00 bits 7-6 is
; untouched; the voice 3 registers live at $D40E-$D414. The mouse
; never reads those, and nothing here writes $DC00.

.segment "BSS"

dbg_snd:        .res 1          ; 0 quiet, 1 clack, 2 gong; test hook

.segment "CODE"

; sfx_clack: one noise burst for a correct key. The frequency word is
; high ($8000, about 2 kHz): at the old $000A the noise crawled at
; well under a tick a second and the burst died before it moved.
; Attack 0, decay 2, sustain 0, release 0: a click with no tail. The
; envelope bytes are provisional; only the gate and the voice choice
; are firm.
sfx_clack:
        lda sound_on
        beq @out
        lda #1
        sta dbg_snd
        lda #$80                ; noise, gate off
        sta $d412
        lda #$00                ; frequency $8000, about 2 kHz
        sta $d40e
        lda #$80
        sta $d40f
        lda #$02                ; attack 0, decay 2
        sta $d413
        lda #$00                ; sustain 0, release 0
        sta $d414
        lda #$81                ; noise, gate on
        sta $d412
@out:    rts

; sfx_gong: a triangle swell with a tail for a wrong key. Attack 2,
; decay 12, sustain 0, release 15. The envelope bytes are provisional;
; only the gate and the voice choice are firm.
sfx_gong:
        lda sound_on
        beq @out
        lda #2
        sta dbg_snd
        lda #$80                ; triangle, gate off
        sta $d412
        lda #$00                ; frequency $0100, about 250 Hz
        sta $d40e
        lda #$01
        sta $d40f
        lda #$2c                ; attack 2, decay 12
        sta $d413
        lda #$0f                ; sustain 0, release 15
        sta $d414
        lda #$81                ; gate on
        sta $d412
@out:    rts