; Lesson engine. Included from main.s.
;
; The zone image holds both layouts. A drill counts a wrong key and
; waits. The gate counts it and moves on, and also stops at one minute.
; Grading uses truncating division: gross is (typed * 12) / seconds.

.segment "BSS"

les_on:         .res 1
les_kind:       .res 1
les_pos:        .res 1
les_len:        .res 1
les_ptr:        .res 2
les_typed:      .res 1
les_correct:    .res 1
les_errors:     .res 1
les_wrong:      .res 1
les_win:        .res 1
tod_on:         .res 1
flash_key:      .res 1
typed_ch:       .res 1
hud_sec:        .res 1
clock_s:        .res 2
clock_dig:      .res 1
clock_hi:       .res 1
mul_a:          .res 2
div_n:          .res 2
div_d:          .res 2
div_r:          .res 2
sess_gross:     .res 1
sess_net:       .res 1          ; not a score; kept so later BSS stays put
sess_acc:       .res 1
sess_stars:     .res 1
sess_stop:      .res 1
sess_zone:      .res 1
dbg_time:       .res 1
dbg_secs:       .res 2
key_now:        .res 64
key_all:        .res 64
sess_keys:      .res 64
sess_n:         .res 1
sess_log:       .res 40
sess_prior:     .res 8
les_mark:       .res 30
wch:            .res 3
wcnt:           .res 3
next_wpm:       .res 1
next_acc:       .res 1

.segment "CODE"

; lesson_open: the picture is already up. Title, targets, and the HUD.
; screen_id becomes the lesson so the keyboard can light the next key.
lesson_open:
        lda #SCR_LESSON
        sta screen_id
        lda #$ff
        sta flash_key
        lda #0
        sta les_on
        sta les_pos
        sta les_typed
        sta les_correct
        sta les_errors
        sta les_wrong
        sta tod_on
        sta hud_sec
        lda prog_zone
        sta sess_zone
        ; The picture's hint row reads SHIFT+B = BACK, but zone 4 words
        ; are capitals: both B forms type a B, so the row is overwritten
        ; with the hint that names RUN/STOP. Drill and gate share it.
        lda sess_zone
        cmp #4
        bne @noz4
        lda #HINT_ROW
        sta draw_row
        lda #HINT_COL
        sta draw_col
        jsr draw_z4_hint
@noz4:
        ldx map_node
        jsr node_addr
        ldy #NODE_TYPE
        lda (ptr),y
        cmp #NT_GATE
        beq @gate
        cmp #NT_LESSON
        bne @out
        ldy #NODE_NUM
        lda (ptr),y
        sta sess_stop
        clc
        adc #$30
        sta lesson_digit
        lda #DRILL_HOLD
        sta les_kind
        lda #<lesson_title
        sta ptr
        lda #>lesson_title
        sta ptr + 1
        jmp @title
@gate:  lda #0
        sta sess_stop
        lda #GATE_MOVE
        sta les_kind
        lda #<gate_title
        sta ptr
        lda #>gate_title
        sta ptr + 1
@title: lda #TITLE_ROW
        sta draw_row
        lda #TITLE_NAME_COL
        sta draw_col
        lda #LESSON_TITLE_LEN
        sta draw_len
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        jsr find_text
        bcc @out
        jsr clear_marks
        jsr clear_now
        lda #4
        sta draw_i
@blank: lda draw_i
        jsr blank_row
        inc draw_i
        lda draw_i
        cmp #14
        bne @blank
        lda #0
        sta les_on
        jsr redraw
        jsr flash_current
        jsr ready_home
        jmp ready_prompt
@out:   rts

; lesson_event: A is the event. BACK leaves without a result.
; Delete and Return are not part of a drill. In READY the first glyph
; leaves READY and is then typed and graded like any other: it is the
; first character of the drill, and lesson_type starts the clock on it.
lesson_event:
        cmp #EV_BACK
        bne @del
        jmp lesson_abort
@del:   cmp #EV_DEL
        beq @out
        cmp #EV_OK
        beq @out
        cmp #$80
        bcs @out
        ldx les_on
        bne @type
        pha                     ; keep the glyph across ready_go
        jsr ready_go
        pla
@type:  jmp lesson_type
@out:   rts

; ready_go: the first key leaves READY. The prompt goes, the HUD and
; the home-row bumps are redrawn; the caller types the key itself.
ready_go:
        lda #1
        sta les_on
        jsr ready_clear
        jmp hud_draw

; ready_home: the next key is already lit. Also light F and J.
ready_home:
        lda #1
        sta idown
        lda #KEY_F
        jsr paint_index
        lda #1
        sta idown
        lda #KEY_J
        jmp paint_index

; ready_clear: drop the home-row bumps. The prompted key stays lit.
ready_clear:
        lda #KEY_F
        cmp flash_key
        beq @j
        jsr paint_up
@j:     lda #KEY_J
        cmp flash_key
        beq @out
        jmp paint_up
@out:   rts

; ready_prompt: "START TYPING WHEN READY" on the HUD row.
ready_prompt:
        lda #<ready_msg
        sta ptr
        lda #>ready_msg
        sta ptr + 1
        lda #READY_COL
        sta draw_col
        lda #READY_LEN
        sta draw_len
        jmp ready_text

; met_ready_prompt: "PRESS ANY KEY TO START" for Meteor Shower, which
; has no text on screen to start typing before the first word falls.
met_ready_prompt:
        lda #<met_ready_msg
        sta ptr
        lda #>met_ready_msg
        sta ptr + 1
        lda #MET_READY_COL
        sta draw_col
        lda #MET_READY_LEN
        sta draw_len
        ; fall through

; ready_text: ptr, draw_col and draw_len are set. Clear the HUD row and
; draw the prompt there. blank_row keeps ptr and the draw_* cells.
ready_text:
        lda #HUD_ROW
        jsr blank_row
        lda #HUD_ROW
        sta draw_row
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jmp draw_text

; lesson_abort: the stop is not passed. The result screen is separate.
lesson_abort:
        lda #0
        sta les_on
        jsr flash_off
        jmp show_map

; lesson_type: A is the glyph. The first one starts the clock.
lesson_type:
        pha
        lda les_on
        bne @go
        pla
        rts
@go:    jsr tod_start
        pla
        sta typed_ch
        jsr cur_char
        cmp typed_ch
        beq @good
        jsr note_error
        jsr sfx_gong
        lda les_kind
        cmp #GATE_MOVE
        beq @move
        lda #1
        sta les_wrong
        jsr redraw
        jmp hud_draw
@move:  lda les_pos
        jsr err_on
        jmp @step
@good:  jsr note_good
        jsr sfx_clack
@step:  inc les_pos
        lda les_pos
        cmp les_len
        bcc @more
        jmp lesson_finish
@more:  jsr redraw
        jsr flash_current
        jmp hud_draw

; note_error / note_good: counts saturate at 255.
note_error:
        lda les_errors
        cmp #$ff
        beq @typed
        inc les_errors
@typed: lda les_typed
        cmp #$ff
        beq @key
        inc les_typed
@key:   ldx flash_key
        cpx #$ff
        beq @out
        lda key_now,x
        cmp #$ff
        beq @sess
        inc key_now,x
@sess:  lda sess_keys,x
        cmp #$ff
        beq @all
        inc sess_keys,x
@all:   lda key_all,x
        cmp #$ff
        beq @out
        inc key_all,x
@out:   rts

note_good:
        lda #0
        sta les_wrong
        lda les_correct
        cmp #$ff
        beq @typed
        inc les_correct
@typed: lda les_typed
        cmp #$ff
        beq @out
        inc les_typed
@out:   rts

; poll_lesson: the gate ends at GATE_SECS even if no key is waiting.
poll_lesson:
        lda les_on
        beq @out
        lda screen_id
        cmp #SCR_LESSON
        bne @out
        jsr clock_read
        lda les_kind
        cmp #GATE_MOVE
        bne @hud
        lda clock_s + 1
        bne @fin
        lda clock_s
        cmp #GATE_SECS
        bcc @hud
@fin:   jmp lesson_finish
@hud:   lda clock_s
        cmp hud_sec
        beq @out
        sta hud_sec
        jmp hud_draw
@out:   rts

; lesson_finish: grade, then the result screen. les_on drops first so
; the poll cannot finish the same attempt twice.
lesson_finish:
        lda les_on
        beq @out
        lda #0
        sta les_on
        jsr flash_off
        jsr grade
        jmp show_result
@out:   rts

; lesson_commit: Return or BACK from the results. Best stars are kept.
; A passing attempt on the next stop opens the following zone.
lesson_commit:
        lda stu_on
        beq @note
        jsr disk_show
@note:  jsr log_attempt
        jsr stu_note
        ldx map_node
        jsr node_addr
        ldy #NODE_PASS
        lda (ptr),y
        cmp #NODE_NONE
        beq @map
        sta draw_len
        lda sess_stars
        beq @maybe
        jsr star_ptr
        ldy #0
        lda (cptr),y
        cmp sess_stars
        bcs @maybe
        lda sess_stars
        sta (cptr),y
@maybe: lda sess_stars
        beq @map
        ldx prog_zone
        dex
        lda draw_len
        cmp prog_passed,x
        bne @map
        inc prog_passed,x
        lda prog_passed,x
        cmp MAP_BASE + 6
        bcc @map
        lda prog_zone
        cmp #ZONE_MAPS
        bcs @map
        tay
        lda bit_tab,y
        ora prog_open
        sta prog_open
        inc prog_zone
        lda #NODE_NONE
        sta prog_node
        jsr load_zone
@map:   jsr stu_save
        jsr show_map
        jmp disk_msg

; log_attempt: eight records of zone, stop, gross WPM, accuracy, stars.
; sess_prior keeps the file's previous best gross for that stop.
; stu_note fills it while the old best is still in best_wpm.
log_attempt:
        lda sess_n
        cmp #SESS_KEEP
        bcc @at
        ldx #0
@sh:    lda sess_log + SESS_SIZE,x
        sta sess_log,x
        inx
        cpx #(SESS_KEEP - 1) * SESS_SIZE
        bne @sh
        ldx #0
@sp:    lda sess_prior + 1,x
        sta sess_prior,x
        inx
        cpx #SESS_KEEP - 1
        bne @sp
        dec sess_n
@at:    lda sess_n
        asl
        asl
        clc
        adc sess_n
        tax
        lda sess_zone
        sta sess_log,x
        lda sess_stop
        sta sess_log + 1,x
        lda sess_gross
        sta sess_log + 2,x
        lda sess_acc
        sta sess_log + 3,x
        lda sess_stars
        sta sess_log + 4,x
        ldx sess_n
        lda #0
        sta sess_prior,x
        inc sess_n
        rts

; clear_sess: a new student does not inherit the previous session.
clear_sess:
        ldx #0
        lda #0
@k:     sta sess_keys,x
        inx
        cpx #KEY_ERR_N
        bne @k
        ldx #0
@p:     sta sess_prior,x
        inx
        cpx #SESS_KEEP
        bne @p
        rts

; find_text: carry set when les_ptr / les_len match this stop and layout.
find_text:
        lda MAP_BASE + MAP_LES
        clc
        adc #<MAP_BASE
        sta ptr
        lda MAP_BASE + MAP_LES + 1
        adc #>MAP_BASE
        sta ptr + 1
        ldy #0
        lda (ptr),y
        sta draw_len
        lda #1
        sta draw_i
@next:  lda draw_len
        beq @miss
        ldy draw_i
        lda (ptr),y
        sta clock_dig
        iny
        lda (ptr),y
        sta clock_hi
        lda les_kind
        cmp #GATE_MOVE
        bne @is_drill
        lda clock_hi
        and #LES_FLAG_GATE
        bne @hit
        jmp @adv
@is_drill:
        lda clock_hi
        and #LES_FLAG_GATE
        bne @adv
        lda clock_dig
        cmp sess_stop
        bne @adv
@hit:   lda draw_i
        clc
        adc #2
        ldx layout_mode
        beq @field
        clc
        adc #4
@field: tay
        lda (ptr),y
        clc
        adc #<MAP_BASE
        sta les_ptr
        iny
        lda (ptr),y
        adc #>MAP_BASE
        sta les_ptr + 1
        iny
        lda (ptr),y
        sta les_len
        sec
        rts
@adv:   lda draw_i
        clc
        adc #LES_REC
        sta draw_i
        dec draw_len
        jmp @next
@miss:  clc
        rts

; cur_char: A is the character under the cursor.
cur_char:
        lda les_ptr
        sta ptr
        lda les_ptr + 1
        sta ptr + 1
        ldy les_pos
        lda (ptr),y
        rts

; redraw: two lines of LES_W and the cursor under the current column.
redraw:
        lda les_pos
        and #$e0
        sta les_win
        lda #LES_ROW0
        jsr draw_line
        lda les_win
        clc
        adc #LES_W
        bcs @no2
        sta les_win
        lda #LES_ROW1
        jsr draw_line
        jmp @cursor
@no2:   lda #LES_ROW1
        jsr blank_row
@cursor:
        lda #LES_CUR_ROW
        jsr blank_row
        lda #LES_CUR_ROW
        jsr row_addr
        lda les_pos
        and #$1f
        clc
        adc #LES_COL
        tay
        lda #CURSOR_CH
        sta (cptr),y
        lda cptr + 1
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        lda #COL_CURSOR
        sta (cptr),y
        rts

; draw_line: A is the row. les_win is the first character index.
draw_line:
        jsr row_addr
        ldy #0
@col:   sty draw_col
        lda les_win
        clc
        adc draw_col
        sta clock_dig
        cmp les_len
        bcc @have
        lda #$20
        jmp @put
@have:  lda les_ptr
        sta ptr
        lda les_ptr + 1
        sta ptr + 1
        ldy clock_dig
        lda (ptr),y
@put:   ldy draw_col
        iny
        sta (cptr),y
        sta clock_hi
        jsr line_color
        ldy draw_col
        iny
        cpy #LES_W
        bne @col
        rts

; line_color: Y is the screen column. clock_dig is the text index.
; clock_hi is the glyph. err_test reuses Y as a bit index, so the
; column is saved. Only the cell under the cursor goes red on a
; wrong drill key. Cells after it stay the ahead colour.
line_color:
        lda clock_dig
        cmp les_len
        bcs @ahead
        cmp les_pos
        bcc @past
        bne @ahead
        lda les_wrong
        bne @bad
        jmp @ahead
@past:  tya
        pha
        lda clock_dig
        jsr err_test
        pla
        tay
        bcs @bad
        lda #LES_OK
        jmp @ink
@ahead: lda #LES_AHEAD
        jmp @ink
@bad:   lda #LES_BAD
@ink:   pha
        lda cptr + 1
        pha
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        pla
        tax
        pla
        sta (cptr),y
        stx cptr + 1
        rts

; blank_row: A is the row. Space, white ink.
blank_row:
        jsr row_addr
        ldy #0
        lda #$20
@s:     sta (cptr),y
        iny
        cpy #40
        bne @s
        lda cptr + 1
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        ldy #0
        lda #COL_TEXT
@k:     sta (cptr),y
        iny
        cpy #40
        bne @k
        rts

; err_on: set the bit for character A. err_test: carry set when it is.
err_on:
        jsr mark_addr
        ora bit_tab,y
        sta les_mark,x
        rts

err_test:
        jsr mark_addr
        and bit_tab,y
        beq @no
        sec
        rts
@no:    clc
        rts

; mark_addr: A is the index. X is the byte, Y the bit, A the byte value.
mark_addr:
        pha
        lsr
        lsr
        lsr
        tax
        pla
        and #7
        tay
        lda les_mark,x
        rts

clear_marks:
        ldx #0
        lda #0
@c:     sta les_mark,x
        inx
        cpx #LES_MARK_N
        bne @c
        rts

clear_now:
        ldx #0
        lda #0
@c:     sta key_now,x
        inx
        cpx #KEY_ERR_N
        bne @c
        rts

; flash_current: light the key that makes the character under the cursor.
flash_current:
        jsr cur_char
        jsr find_key
        jmp flash_set

; find_key: A is a glyph. Returns the matrix index, or $FF.
find_key:
        sta clock_dig
        ldx #0
@s:     lda layout_mode
        bne @c64
        lda pc_plain,x
        jmp @cmp
@c64:   lda c64_plain,x
@cmp:   cmp clock_dig
        beq @got
        inx
        cpx #64
        bne @s
        lda #$ff
        rts
@got:   txa
        rts

; flash_set: A is the key to hold lit, or $FF.
flash_set:
        cmp flash_key
        beq @out
        pha
        lda flash_key
        cmp #$ff
        beq @now
        jsr paint_up
@now:   pla
        sta flash_key
        cmp #$ff
        beq @out
        jmp paint_down
@out:   rts

flash_off:
        lda #$ff
        jmp flash_set

paint_up:
        sta index
        lda #0
        sta idown
        sei
        jsr paint_one
        cli
        rts

paint_down:
        lda flash_key
        sta index
        lda #1
        sta idown
        sei
        jsr paint_one
        cli
        rts

; paint_index: A is a matrix index. idown is already 0 or 1.
paint_index:
        sta index
        sei
        jsr paint_one
        cli
        rts

; tod_start: writing the hours latches the clock. Writing the tenths
; starts it. Bit 7 of $DC0E clear is the 60 Hz NTSC clock.
tod_start:
        lda tod_on
        bne @out
        lda #1
        sta tod_on
        lda $dc0e
        and #$7f
        sta $dc0e
        lda #0
        sta $dc0b
        sta $dc0a
        sta $dc09
        sta $dc08
@out:   rts

; clock_read: seconds in clock_s. A debug poke replaces the CIA.
clock_read:
        lda dbg_time
        beq @tod
        lda dbg_secs
        sta clock_s
        lda dbg_secs + 1
        sta clock_s + 1
        rts
@tod:   lda tod_on
        bne @run
        lda #0
        sta clock_s
        sta clock_s + 1
        rts
@run:   lda $dc0b
        lda $dc0a
        jsr bcd_bin
        sta clock_hi
        lda $dc09
        jsr bcd_bin
        sta clock_dig
        lda $dc08
        lda #0
        sta clock_s
        sta clock_s + 1
        lda clock_hi
        beq @sec
        ldx clock_hi
@min:   lda clock_s
        clc
        adc #60
        sta clock_s
        bcc @nc
        inc clock_s + 1
@nc:    dex
        bne @min
@sec:   lda clock_s
        clc
        adc clock_dig
        sta clock_s
        bcc @out
        inc clock_s + 1
@out:   rts

; bcd_bin: A is one BCD byte. A comes back binary.
bcd_bin:
        sta clock_dig
        and #$f0
        lsr
        sta mul_a
        lsr
        lsr
        clc
        adc mul_a
        sta mul_a
        lda clock_dig
        and #$0f
        clc
        adc mul_a
        rts

; hud_draw: TIME M:SS, gross WPM, accuracy. The picture's status
; line shares this row, so the row is cleared before the fields.
hud_draw:
        lda #HUD_ROW
        jsr blank_row
        lda #<hud_time
        sta ptr
        lda #>hud_time
        sta ptr + 1
        lda #HUD_ROW
        ldx #HUD_LAB_TIME
        ldy #HUD_TIME_LEN
        jsr words_at
        lda #<hud_wpm
        sta ptr
        lda #>hud_wpm
        sta ptr + 1
        lda #HUD_ROW
        ldx #HUD_LAB_WPM
        ldy #HUD_WPM_LEN
        jsr words_at
        lda #<hud_acc
        sta ptr
        lda #>hud_acc
        sta ptr + 1
        lda #HUD_ROW
        ldx #HUD_LAB_ACC
        ldy #HUD_ACC_LEN
        jsr words_at
        lda #HUD_ROW
        jsr row_addr
        ldy #HUD_CLOCK_COL
        lda clock_s + 1
        bne @cap
        lda clock_s
        cmp #60
        bcc @split
@cap:   lda #$39
        sta (cptr),y
        iny
        lda #$3a
        sta (cptr),y
        iny
        lda #$35
        sta (cptr),y
        iny
        lda #$39
        sta (cptr),y
        jmp @nums
@split: lda clock_s
        sta div_n
        lda #0
        sta div_n + 1
        lda #60
        sta div_d
        lda #0
        sta div_d + 1
        jsr div16
        lda div_n
        clc
        adc #$30
        sta (cptr),y
        iny
        lda #$3a
        sta (cptr),y
        iny
        lda div_r
        jsr two_digits
@nums:  lda #HUD_ROW
        jsr row_addr
        ldy #HUD_WPM_COL
        jsr live_gross
        jsr three_here
        lda #HUD_ROW
        jsr row_addr
        ldy #HUD_ACC_COL
        jsr live_acc
        jsr three_here
        lda #$25                ; '%'
        sta (cptr),y
        jmp hud_ink

; words_at: A is the row, X the column, Y the length. ptr is the text.
words_at:
        sta draw_row
        stx draw_col
        sty draw_len
        lda #COL_TEXT
        sta draw_ink
        lda #0
        sta draw_rev
        jmp draw_text

; two_digits: A is 0..59. Writes two screen codes at Y and leaves Y
; on the last one. cptr is the row.
two_digits:
        sta div_n
        lda #0
        sta div_n + 1
        lda #10
        sta div_d
        lda #0
        sta div_d + 1
        jsr div16
        lda div_n
        clc
        adc #$30
        sta (cptr),y
        iny
        lda div_r
        clc
        adc #$30
        sta (cptr),y
        rts

; three_here: div_n is the value. Three columns, spaces for leading
; zeros, so 42 is " 42" and 0 is "  0". Y comes back past the field.
three_here:
        lda div_n + 1
        beq @use
        lda #255
        sta div_n
@use:   lda div_n
        sta mul_a
        lda #10
        sta div_d
        lda #0
        sta div_d + 1
        sta div_n + 1
        jsr div16
        lda div_r
        pha
        lda div_n
        sta div_n
        lda #0
        sta div_n + 1
        jsr div16
        lda div_r
        pha
        lda div_n
        ldx #1                  ; 1 = still skipping leading zeros
        cmp #0
        bne @hd
        lda #$20
        bne @hs
@hd:    ldx #0
        clc
        adc #$30
@hs:    sta (cptr),y
        iny
        pla
        cpx #1
        bne @td
        cmp #0
        bne @td
        lda #$20
        bne @ts
@td:    clc
        adc #$30
@ts:    sta (cptr),y
        iny
        pla
        clc
        adc #$30
        sta (cptr),y
        iny
        rts

hud_ink:
        lda #HUD_ROW
        jsr row_addr
        lda cptr + 1
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        ldy #0
        lda #COL_TEXT
@k:     sta (cptr),y
        iny
        cpy #40
        bne @k
        rts

; live_gross: div_n is the WPM from the counts so far, or 0.
live_gross:
        lda clock_s
        ora clock_s + 1
        beq @zero
        lda les_typed
        beq @zero
        lda clock_s
        sta div_d
        lda clock_s + 1
        sta div_d + 1
        jsr mul_typed_12
        jmp div16
@zero:  lda #0
        sta div_n
        sta div_n + 1
        rts

live_acc:
        lda les_typed
        beq @full
        lda les_correct
        sta mul_a
        lda #0
        sta mul_a + 1
        sta div_n
        sta div_n + 1
        ldx #2
        jsr add_shift
        ldx #5
        jsr add_shift
        ldx #6
        jsr add_shift
        lda les_typed
        sta div_d
        lda #0
        sta div_d + 1
        jmp div16
@full:  lda #100
        sta div_n
        lda #0
        sta div_n + 1
        rts

; grade: sess_gross, sess_acc, sess_stars. Speed is gross WPM.
; A mistake changes accuracy only. Accuracy is computed whenever a
; character was typed, including a city hit before the clock starts.
grade:
        lda #0
        sta sess_gross
        sta sess_net
        sta sess_acc
        sta sess_stars
        lda les_typed
        beq @stars
        lda les_correct
        sta mul_a
        lda #0
        sta mul_a + 1
        sta div_n
        sta div_n + 1
        ldx #2
        jsr add_shift
        ldx #5
        jsr add_shift
        ldx #6
        jsr add_shift
        lda les_typed
        sta div_d
        lda #0
        sta div_d + 1
        jsr div16
        jsr clamp_byte
        sta sess_acc
        jsr clock_read
        lda clock_s
        ora clock_s + 1
        beq @stars
        lda clock_s
        sta div_d
        lda clock_s + 1
        sta div_d + 1
        jsr mul_typed_12
        jsr div16
        jsr clamp_byte
        sta sess_gross
@stars: jsr pick_stars
        rts

clamp_byte:
        lda div_n + 1
        beq @lo
        lda #255
        rts
@lo:    lda div_n
        rts

; mul_typed_12: div_n = les_typed * 12.
mul_typed_12:
        lda les_typed
        sta div_n
        lda #0
        sta div_n + 1
        asl div_n
        rol div_n + 1
        asl div_n
        rol div_n + 1
        lda div_n
        sta div_r
        lda div_n + 1
        sta div_r + 1
        asl div_n
        rol div_n + 1
        clc
        lda div_n
        adc div_r
        sta div_n
        lda div_n + 1
        adc div_r + 1
        sta div_n + 1
        rts

; add_shift: div_n += mul_a << X.
add_shift:
        lda mul_a
        sta div_r
        lda mul_a + 1
        sta div_r + 1
@s:     asl div_r
        rol div_r + 1
        dex
        bne @s
        clc
        lda div_n
        adc div_r
        sta div_n
        lda div_n + 1
        adc div_r + 1
        sta div_n + 1
        rts

; pick_stars: highest rung whose WPM and accuracy both hold.
pick_stars:
        lda #0
        sta sess_stars
        lda prog_zone
        beq @out
        sec
        sbc #1
        cmp #8
        bcc @ix
        lda #0
@ix:    asl
        sta clock_dig
        asl
        clc
        adc clock_dig
        tax
        lda sess_gross
        cmp star_tab + 4,x
        bcc @two
        lda sess_acc
        cmp star_tab + 5,x
        bcc @two
        lda #3
        sta sess_stars
        rts
@two:   lda sess_gross
        cmp star_tab + 2,x
        bcc @one
        lda sess_acc
        cmp star_tab + 3,x
        bcc @one
        lda #2
        sta sess_stars
        rts
@one:   lda sess_gross
        cmp star_tab,x
        bcc @out
        lda sess_acc
        cmp star_tab + 1,x
        bcc @out
        lda #1
        sta sess_stars
@out:   rts

; div16: div_n / div_d. Quotient comes back in div_n. Remainder in div_r.
; A zero divisor yields zero.
div16:
        lda div_d
        ora div_d + 1
        bne @go
        lda #0
        sta div_n
        sta div_n + 1
        sta div_r
        sta div_r + 1
        rts
@go:    lda #0
        sta div_r
        sta div_r + 1
        ldx #16
@bit:   asl div_n
        rol div_n + 1
        rol div_r
        rol div_r + 1
        lda div_r
        sec
        sbc div_d
        sta clock_hi
        lda div_r + 1
        sbc div_d + 1
        bcc @next
        sta div_r + 1
        lda clock_hi
        sta div_r
        inc div_n
@next:  dex
        bne @bit
        rts

; show_result: gross, accuracy, the next star, errors, and the worst keys.
show_result:
        jsr screen_off
        jsr face_main
        jsr clear_display
        lda #0
        sta menu_count
        ; A meteor round stores the pass index in sess_stop. That index
        ; is not zero, so the lesson title would be wrong. MET_KIND
        ; selects the mode name instead: METEOR, or FISHING in zone 5,
        ; where the game node runs the Fishing round. show_map clears
        ; MET_KIND afterwards.
        lda MET_KIND
        beq @stop
        lda prog_zone
        cmp #5
        bne @mete
        lda #<met_fish_name
        sta ptr
        lda #>met_fish_name
        sta ptr + 1
        lda #MET_FISH_LEN
        jmp @tlen
@mete:  lda #<met_name
        sta ptr
        lda #>met_name
        sta ptr + 1
        lda #MET_NAME_LEN
        jmp @tlen
@stop:  lda sess_stop
        beq @gate
        clc
        adc #$30
        sta lesson_digit
        lda #<lesson_title
        sta ptr
        lda #>lesson_title
        sta ptr + 1
        lda #LESSON_TITLE_LEN
        jmp @tlen
@gate:  lda #<gate_title
        sta ptr
        lda #>gate_title
        sta ptr + 1
        lda #LESSON_TITLE_LEN
@tlen:  sta draw_len
@title: lda #TITLE_ROW
        sta draw_row
        lda #TITLE_NAME_COL
        sta draw_col
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #<res_gross
        sta clock_dig
        ldx #>res_gross
        ldy #3
        lda #RES_GROSS_ROW
        jsr label_at
        lda sess_gross
        jsr digits_at_8
        lda #<res_acc
        sta clock_dig
        ldx #>res_acc
        ldy #3
        lda #RES_ACC_ROW
        jsr label_at
        lda sess_acc
        jsr digits_at_8
        lda #RES_ACC_ROW
        jsr row_addr
        ldy #RES_NUM_COL + 3
        lda #$25                ; '%'
        sta (cptr),y
        lda #<res_err
        sta clock_dig
        ldx #>res_err
        ldy #6
        lda #RES_ERR_ROW
        jsr label_at
        lda les_errors
        jsr digits_at_8
        lda #<res_star
        sta clock_dig
        ldx #>res_star
        ldy #5
        lda #RES_STAR_ROW
        jsr label_at
        jsr draw_stars
        jsr draw_verdict
        jsr worst_keys
        lda #<res_worst
        sta clock_dig
        ldx #>res_worst
        ldy #5
        lda #RES_WORST_ROW
        jsr label_at
        lda #RES_WORST_ROW
        jsr row_addr
        ldy #RES_WORST_COL
        lda wch
        sta (cptr),y
        iny
        iny
        lda wch + 1
        sta (cptr),y
        iny
        iny
        lda wch + 2
        sta (cptr),y
        lda #<res_go
        sta clock_dig
        ldx #>res_go
        ldy #16
        lda #RES_GO_ROW
        jsr label_at
        jsr draw_target
        lda #SCR_RESULT
        sta screen_id
        ; No back hint: "RETURN CONTINUES" already says how to leave, and
        ; BACK commits the result the same way Return does.
        jsr screen_on
        jmp flush_queue

; label_at: clock_dig is the low pointer. X is the high byte.
; Y is the length. A is the row. The whole row is painted, because
; clear_display left the colour at black.
label_at:
        sta draw_row
        sty draw_len
        stx ptr + 1
        lda clock_dig
        sta ptr
        lda #1
        sta draw_col
        lda #COL_TEXT
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        jmp hud_ink_row

; draw_stars: three stars. Earned ones are the filled glyph in
; yellow. The rest are the hollow glyph in white.
draw_stars:
        lda #RES_STAR_ROW
        jsr row_addr
        ldy #RES_STAR_COL
        ldx #0
@s:     stx clock_dig
        cpx sess_stars
        bcc @got
        lda #STAR_EMPTY
        ldx #COL_TEXT
        bne @put
@got:   lda #STAR_CH
        ldx #COL_STAR
@put:   sta (cptr),y
        txa
        pha
        ldx clock_dig
        lda cptr + 1
        pha
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        pla
        tax
        pla
        sta (cptr),y
        stx cptr + 1
        ldx clock_dig
        iny
        inx
        cpx #3
        bne @s
        rts

; draw_verdict: PASSED in green when the star bar was met, else
; TRY AGAIN in red. Spaces stay the black that clear_display stored.
draw_verdict:
        lda sess_stars
        beq @again
        lda #<res_pass
        sta ptr
        lda #>res_pass
        sta ptr + 1
        lda #RES_PASS_LEN
        sta draw_len
        lda #LES_OK
        bne @draw
@again: lda #<res_again
        sta ptr
        lda #>res_again
        sta ptr + 1
        lda #RES_AGAIN_LEN
        sta draw_len
        lda #LES_BAD
@draw:  sta draw_ink
        lda #RES_PASS_ROW
        sta draw_row
        lda #1
        sta draw_col
        lda #0
        sta draw_rev
        jmp draw_text

digits_at_8:
        pha
        lda draw_row
        jsr row_addr
        ldy #RES_NUM_COL
        pla
        sta div_n
        lda #0
        sta div_n + 1
        jsr three_here
        jmp hud_ink_row

hud_ink_row:
        lda draw_row
        jmp hud_ink_a

hud_ink_a:
        jsr row_addr
        lda cptr + 1
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        ldy #0
        lda #COL_TEXT
@k:     sta (cptr),y
        iny
        cpy #40
        bne @k
        rts

; draw_target: a tick or a cross beside gross and accuracy, then the
; rung above the stars just earned. Three stars says ALL 3 STARS!
; and still marks that top rung. digits_at_8 has already painted
; those rows, so the mark ink is applied after the numbers.
draw_target:
        jsr next_bar
        php
        lda #RES_GROSS_ROW
        sta draw_row
        lda sess_gross
        ldx next_wpm
        jsr mark_bar
        lda #RES_ACC_ROW
        sta draw_row
        lda sess_acc
        ldx next_acc
        jsr mark_bar
        plp
        bcc @line
        lda #<res_all
        sta ptr
        lda #>res_all
        sta ptr + 1
        lda #RES_ALL_LEN
        sta draw_len
        lda #RES_NEXT_ROW
        sta draw_row
        lda #1
        sta draw_col
        lda #COL_TEXT
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #RES_NEXT_ROW
        jmp hud_ink_a
@line:  lda #1
        sta draw_col
        lda #<res_next
        sta ptr
        lda #>res_next
        sta ptr + 1
        lda #RES_NEXT_LEN
        jsr @piece
        lda #RES_NEXT_ROW
        jsr row_addr
        ldy #RES_NEXT_LEN + 1
        lda next_wpm
        jsr two_digits
        iny
        sty draw_col
        lda #<res_mid
        sta ptr
        lda #>res_mid
        sta ptr + 1
        lda #RES_MID_LEN
        jsr @piece
        lda #RES_NEXT_ROW
        jsr row_addr
        ldy #RES_NEXT_LEN + 1 + 2 + RES_MID_LEN
        lda next_acc
        jsr two_digits
        iny
        lda #$25                ; '%'
        sta (cptr),y
        lda #RES_NEXT_ROW
        jmp hud_ink_a
@piece: sta draw_len
        lda #RES_NEXT_ROW
        sta draw_row
        lda #COL_TEXT
        sta draw_ink
        lda #0
        sta draw_rev
        jmp draw_text

; next_bar: next_wpm and next_acc are the rung above sess_stars.
; Stars 0 names the pass line, 1 the two-star line, and 2 or 3 the
; three-star line. Carry is set when the student already has 3.
; Zone 0 is shown as zone 1. The index matches pick_stars.
next_bar:
        lda prog_zone
        bne @nz
        lda #1
@nz:    sec
        sbc #1
        cmp #8
        bcc @ix
        lda #0
@ix:    asl
        sta clock_dig
        asl
        clc
        adc clock_dig
        sta clock_dig
        lda sess_stars
        cmp #3
        php
        bcc @use
        lda #2
@use:   asl
        clc
        adc clock_dig
        tax
        lda star_tab,x
        sta next_wpm
        lda star_tab + 1,x
        sta next_acc
        plp
        rts

; mark_bar: draw_row is set. A is the student's number, X the target.
; CHECK_CH in LES_OK when A reached X, otherwise X in LES_BAD.
mark_bar:
        sta clock_dig
        cpx clock_dig
        beq @tick
        bcc @tick
        lda #'X'
        ldx #LES_BAD
        bne @put
@tick:  lda #CHECK_CH
        ldx #LES_OK
@put:   pha
        txa
        pha
        lda draw_row
        jsr row_addr
        ldy #RES_MARK_COL
        pla
        tax
        pla
        sta (cptr),y
        lda cptr + 1
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        txa
        sta (cptr),y
        rts

; worst_keys: the three expected keys missed most often this attempt.
worst_keys:
        lda #<key_now
        sta ptr
        lda #>key_now
        sta ptr + 1
        jmp worst_scan

; worst_scan: ptr is 64 counts. An earlier index keeps a tie.
worst_scan:
        lda #0
        sta wcnt
        sta wcnt + 1
        sta wcnt + 2
        lda #$20
        sta wch
        sta wch + 1
        sta wch + 2
        ldy #0
@k:     lda (ptr),y
        beq @next
        cmp wcnt
        bcc @s2
        beq @s2                 ; an earlier key keeps a tie
        pha
        lda wcnt + 1
        sta wcnt + 2
        lda wch + 1
        sta wch + 2
        lda wcnt
        sta wcnt + 1
        lda wch
        sta wch + 1
        pla
        sta wcnt
        tya
        tax
        jsr key_glyph
        sta wch
        jmp @next
@s2:    cmp wcnt + 1
        bcc @s3
        beq @s3
        pha
        lda wcnt + 1
        sta wcnt + 2
        lda wch + 1
        sta wch + 2
        pla
        sta wcnt + 1
        tya
        tax
        jsr key_glyph
        sta wch + 1
        jmp @next
@s3:    cmp wcnt + 2
        bcc @next
        beq @next
        sta wcnt + 2
        tya
        tax
        jsr key_glyph
        sta wch + 2
@next:  iny
        cpy #KEY_ERR_N
        bne @k
        rts

; key_glyph: X is the matrix index. A is its unshifted glyph, or space.
key_glyph:
        lda layout_mode
        bne @c64
        lda pc_plain,x
        jmp @nz
@c64:   lda c64_plain,x
@nz:    bne @ok
        lda #$20
@ok:    rts

.segment "RODATA"

gate_title:
        .byte "ZONE GATE  "
res_gross:
        .byte "WPM"
res_acc:
        .byte "ACC"
res_next:
        .byte "NEXT *: "
res_mid:
        .byte " WPM AND "
res_all:
        .byte "ALL 3 STARS!"
res_err:
        .byte "ERRORS"
res_star:
        .byte "STARS"
res_worst:
        .byte "WORST"
res_go:
        .byte "RETURN CONTINUES"
ready_msg:
        .byte "START TYPING WHEN READY"
met_ready_msg:
        .byte "PRESS ANY KEY TO START"
hud_time:
        .byte "TIME"
hud_wpm = res_gross
hud_acc = res_acc
res_pass:
        .byte "PASSED"
res_again:
        .byte "TRY AGAIN"
star_tab:
        .byte Z1_PASS_WPM, Z1_PASS_ACC, Z1_STAR2_WPM, Z1_STAR2_ACC, Z1_STAR3_WPM, Z1_STAR3_ACC
        .byte Z2_PASS_WPM, Z2_PASS_ACC, Z2_STAR2_WPM, Z2_STAR2_ACC, Z2_STAR3_WPM, Z2_STAR3_ACC
        .byte Z3_PASS_WPM, Z3_PASS_ACC, Z3_STAR2_WPM, Z3_STAR2_ACC, Z3_STAR3_WPM, Z3_STAR3_ACC
        .byte Z4_PASS_WPM, Z4_PASS_ACC, Z4_STAR2_WPM, Z4_STAR2_ACC, Z4_STAR3_WPM, Z4_STAR3_ACC
        .byte Z5_PASS_WPM, Z5_PASS_ACC, Z5_STAR2_WPM, Z5_STAR2_ACC, Z5_STAR3_WPM, Z5_STAR3_ACC
        .byte Z6_PASS_WPM, Z6_PASS_ACC, Z6_STAR2_WPM, Z6_STAR2_ACC, Z6_STAR3_WPM, Z6_STAR3_ACC
        .byte Z7_PASS_WPM, Z7_PASS_ACC, Z7_STAR2_WPM, Z7_STAR2_ACC, Z7_STAR3_WPM, Z7_STAR3_ACC
        .byte Z8_PASS_WPM, Z8_PASS_ACC, Z8_STAR2_WPM, Z8_STAR2_ACC, Z8_STAR3_WPM, Z8_STAR3_ACC

.segment "CODE"
