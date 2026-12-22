; Map music. Included from main.s. It plays only while the map is up,
; on SID voices 1 and 2; voice 3 stays free for the key sounds in
; sound.s. The tune is original, in C major: a triangle melody on
; voice 1 over a triangle bass on voice 2, one note every NOTE_FRAMES
; frames, sixteen steps per pass. The melody table holds the notes an
; octave down and music_tick doubles the frequency word, so the flute
; sounds in its bright register; the bass stays under it. Nothing here
; reads a pot or writes $DC00, and no voice 3 register is touched.
; The frequency is the hardware one, f = F * f_cpu / 2^24, so
; A4 = 440 Hz is $1C32.
; The envelope bytes are provisional; only the gate, the voice
; choice and the note timing are firm.

.segment "BSS"

music_on:       .res 1          ; 1 while the tune runs; 0 elsewhere
music_at:       .res 1          ; low byte of frames at the last note
music_step:     .res 1          ; 0..15, the step just played

.segment "RODATA"

; One entry per step. E5 G5 E5 C5 / D5 E5 D5 C5 / E5 G5 A5 G5 /
; E5 D5 C5 rest. The $00 step rests the voice: the gate byte goes
; to 0 and the release fades what is left. music_tick doubles the
; frequency word, so these sound an octave up, E6 to A6.
mel_lo:
        .byte $3e,$3c,$3e,$87,$a2,$3e,$a2,$87
        .byte $3e,$3c,$63,$3c,$3e,$a2,$87,$00
mel_hi:
        .byte $2a,$32,$2a,$21,$25,$2a,$25,$21
        .byte $2a,$32,$38,$32,$2a,$25,$21,$00
mel_gate:
        .byte $11,$11,$11,$11,$11,$11,$11,$11
        .byte $11,$11,$11,$11,$11,$11,$11,$00
; One chord per four steps: C3 G2 A2 C3, low bytes then high
; bytes, indexed by step / 4. The bass is written only when a new
; chord starts, so its gate holds across the four steps.
bas_lo:
        .byte $62,$48,$0c,$62
bas_hi:
        .byte $08,$06,$07,$08

.segment "CODE"

; music_start: menu Start, a tunnel exit, a zone pass. It is
; idempotent: the tune is already up after a hop or a zone switch,
; so it must not restart. sound_on off keeps the map silent. No
; $D415 write: that register is the filter's voice select, and the
; game leaves every voice direct, as sound.s assumes. Routing the
; tune through the filter with the cutoff unset would muffle it.
music_start:
        lda music_on
        bne @out
        lda sound_on
        beq @out
        lda #1
        sta music_on
        lda #$09                ; V1: attack 0, decay 9
        sta $d405
        lda #$08                ; V1: sustain 0, release 8
        sta $d406
        lda #$06                ; V2: attack 0, decay 6
        sta $d40c
        lda #$a5                ; V2: sustain 10, release 5
        sta $d40d
        lda frames
        sec
        sbc #NOTE_FRAMES        ; the first note falls due at once
        sta music_at
        lda #0
        sta music_step
@out:   rts

; music_stop: BACK, Q, or any screen the catch-all in flush_queue
; sees. The gates go off and the releases fade the voices down.
music_stop:
        lda #0
        sta music_on
        lda #0                  ; gate off, V1 then V2
        sta $d404
        sta $d40b
        rts

; music_tick: one note every NOTE_FRAMES frames, timed off the
; raster frames the same way poll_walk times a step. The main loop
; calls it every pass; it returns at once when the tune is not
; running. The melody is re-gated on every step; the bass is
; re-gated only when its chord changes. Each gate write follows a
; gate-off write, so the envelope re-triggers on the rising edge
; however the gate bit is read. The settings screen is the only
; place sound_on moves, and it is off the map, so the hush is a
; guard, not a path the tune usually takes.
music_tick:
        lda music_on
        beq @out
        lda sound_on
        beq @hush
        lda frames
        sec
        sbc music_at
        cmp #NOTE_FRAMES
        bcc @out
        lda frames
        sta music_at
        lda music_step
        tax                     ; the step about to play
        inc music_step
        lda music_step
        and #$0f
        sta music_step
        lda #$00                ; gate off, then the frequency,
        sta $d404               ; then the gate on: a rising edge
        lda mel_lo,x
        asl                     ; double F: the melody sounds an
        sta $d400               ; octave above the table, in the
        lda mel_hi,x            ; flute register. A5 x 2 is $70c6,
        rol                     ; so the word cannot overflow.
        sta $d401
        lda mel_gate,x          ; $11 a note, $00 a rest
        sta $d404
        txa
        and #$03
        bne @out                ; not a chord change: done
        txa
        lsr
        lsr                     ; step / 4, the chord index
        tax
        lda #$00                ; gate off for the bass too
        sta $d40b
        lda bas_lo,x
        sta $d407
        lda bas_hi,x
        sta $d408
        lda #$11                ; triangle, gate on
        sta $d40b
@out:   rts
@hush:  jmp music_stop