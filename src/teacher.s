; Teacher mode, its own module on the disk. load_teach unpacks it at
; $B000 when the role screen picks teacher. It runs alongside MAIN: it
; may call any MAIN routine and touch any MAIN variable, and MAIN may
; only jump here once teach_loaded is set.
;
; The password lives on the disk as TEACHER.PW, 16 bytes. The layout is
; PW_* in constants: a version, a length, the 12 folded bytes walked with
; a running add, a sum check, a zero. Setting one needs two matching
; entries; entering one checks the bytes on the disk.

.segment "TLOADADDR"
        .word TEACH_BASE

.segment "TBSS"

pw_buf:         .res PW_MAX          ; what is being typed
pw_len:         .res 1
pw_first:       .res PW_MAX          ; first entry while setting
pw_flen:        .res 1
pw_mode:        .res 1               ; PW_MODE_*
pw_enc:         .res PW_FILE_SIZE    ; pw_encode output
pw_file:        .res PW_FILE_SIZE    ; bytes read from TEACHER.PW

.segment "TCODE"

; teach_start: the teacher picked the role. Read the password file:
; missing sets one, present enters one, any other trouble says so on
; the role screen.
teach_start:
        jsr pw_read
        bcc @enter
        cmp #DOS_MISSING
        beq @set
        sta disk_err
        jsr show_role
        jmp disk_msg
@enter: lda #PW_MODE_ENTER
        jmp @mode
@set:   lda #PW_MODE_SET1
@mode:  sta pw_mode
        jmp show_pw

; teach_start_list: for now the TEACHER MODE placeholder, until the
; student list lands here. BACK goes to the role screen.
teach_start_list:
        jsr screen_off
        jsr face_main
        jsr clear_display
        lda #<teach_title
        sta ptr
        lda #>teach_title
        sta ptr + 1
        lda #TEACH_TITLE_ROW
        sta draw_row
        lda #TEACH_TITLE_COL
        sta draw_col
        lda #TEACH_TITLE_LEN
        sta draw_len
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #SCR_TLIST
        sta screen_id
        jsr draw_back_hint
        jsr screen_on
        jmp flush_queue

; teach_logout: the teacher leaves. The roster closes, the role screen
; asks again.
teach_logout:
        lda #0
        sta stu_on
        jmp show_role

; pw_dos_name: A is 'R' or 'W'. 0:TEACHER.PW,S,A into stu_file, the
; length in cmd_len. The shape of build_read in student.s.
pw_dos_name:
        pha
        ldy #0
        lda #'0'
        sta stu_file,y
        iny
        lda #':'
        sta stu_file,y
        iny
        ldx #0
@n:     lda pw_fname,x
        sta stu_file,y
        inx
        iny
        cpx #PW_FNAM_LEN
        bne @n
        lda #','
        sta stu_file,y
        iny
        lda #'S'
        sta stu_file,y
        iny
        lda #','
        sta stu_file,y
        iny
        pla
        sta stu_file,y
        iny
        sty cmd_len
        rts

; pw_read: the 16 file bytes into pw_file. Carry clear + A = 0 on
; success. Carry set + A = disk_code on trouble; 62 is no file yet.
pw_read:
        jsr disk_show
        jsr iec_off
        jsr cmd_open
        bcs @bad
        lda #'R'
        jsr pw_dos_name
        jsr open_data
        bcs @bad
        ldx #LFN_DATA
        jsr CHKIN
        ldy #0
@f:     jsr chrin_io
        sta pw_file,y
        iny
        cpy #PW_FILE_SIZE
        bne @f
        jsr CLRCHN
        lda #LFN_DATA
        jsr CLOSE
        jsr iec_close
        jsr iec_on
        lda #0
        clc
        rts
@bad:   jsr iec_close
        jsr iec_on
        lda disk_code
        sec
        rts

; pw_write: pw_enc out to the file. Carry clear on success. Trouble
; sets disk_err and says so on the row, and stays on this screen.
pw_write:
        jsr disk_show
        jsr iec_off
        jsr cmd_open
        bcs @fail
        lda #'W'
        jsr pw_dos_name
        jsr open_data
        bcs @fail
        ldx #LFN_DATA
        jsr CHKOUT
        ldy #0
@w:     lda pw_enc,y
        jsr chrout_io
        iny
        cpy #PW_FILE_SIZE
        bne @w
        jsr CLRCHN
        lda #LFN_DATA
        jsr CLOSE
        jsr read_status
        lda disk_code
        bne @fail
        lda #0
        sta disk_err
        jsr iec_close
        jsr iec_on
        clc
        rts
@fail:  lda disk_code
        sta disk_err
        jsr iec_close
        jsr iec_on
        jsr disk_msg
        sec
        rts

; pw_encode: pw_buf / pw_len into pw_enc. The running add keeps
; PW_STEP * i without a multiply. enc[14] is the sum of enc[0..13].
pw_encode:
        lda #PW_VER
        sta pw_enc
        lda pw_len
        sta pw_enc + 1
        lda #PW_BASE
        ldx #0
@i:     sta tmp
        txa
        cmp pw_len
        bcc @have
        lda #$20
        jmp @eor
@have:  lda pw_buf,x
@eor:   eor #PW_KEY
        clc
        adc tmp
        sta pw_enc + 2,x
        lda tmp
        clc
        adc #PW_STEP
        inx
        cpx #PW_MAX
        bcc @i
        ldx #0
        lda #0
@sum:   clc
        adc pw_enc,x
        inx
        cpx #PW_SUM_OFF
        bcc @sum
        sta pw_enc + PW_SUM_OFF
        lda #0
        sta pw_enc + PW_SUM_OFF + 1
        rts

; pw_matches: carry set when pw_enc[1..14] equals pw_file[1..14].
pw_matches:
        ldx #1
@b:     lda pw_enc,x
        cmp pw_file,x
        bne @no
        inx
        cpx #PW_SUM_OFF + 1
        bcc @b
        sec
        rts
@no:    clc
        rts

; pw_file_ok: carry set when the file is the right version and its
; sum check holds.
pw_file_ok:
        lda pw_file
        cmp #PW_VER
        bne @no
        ldx #0
        lda #0
@sum:   clc
        adc pw_file,x
        inx
        cpx #PW_SUM_OFF
        bcc @sum
        cmp pw_file + PW_SUM_OFF
        bne @no
        sec
        rts
@no:    clc
        rts

; show_pw: the entry screen. Title by mode, the name hint, and the OK
; and Back items. Every typed cell shows as a star.
show_pw:
        jsr screen_off
        jsr face_main
        jsr clear_display
        lda pw_mode
        cmp #PW_MODE_ENTER
        beq @enter
        cmp #PW_MODE_SET1
        bne @again
        lda #<pw_set
        sta ptr
        lda #>pw_set
        sta ptr + 1
        lda #PW_SET_COL
        sta draw_col
        lda #PW_SET_LEN
        sta draw_len
        jmp @title
@enter: lda #<pw_enter
        sta ptr
        lda #>pw_enter
        sta ptr + 1
        lda #PW_TITLE_COL
        sta draw_col
        lda #PW_TITLE_LEN
        sta draw_len
        jmp @title
@again: lda #<pw_again
        sta ptr
        lda #>pw_again
        sta ptr + 1
        lda #PW_AGAIN_COL
        sta draw_col
        lda #PW_AGAIN_LEN
        sta draw_len
@title: lda #MENU_TITLE_ROW
        sta draw_row
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #<name_hint
        sta ptr
        lda #>name_hint
        sta ptr + 1
        lda #NAME_HINT_ROW
        sta draw_row
        lda #NAME_HINT_COL
        sta draw_col
        lda #NAME_HINT_LEN
        sta draw_len
        lda #COL_HINT
        sta draw_ink
        jsr draw_text
        lda #2
        sta menu_count
        lda #0
        sta menu_sel
        lda #<pw_ok
        sta menu_lo
        lda #>pw_ok
        sta menu_hi
        lda #PW_OK_LEN
        sta menu_len
        lda #PW_OK_ROW
        sta menu_row
        lda #MENU_ITEM_COL
        sta menu_col
        lda #<ui_back
        sta menu_lo + 1
        lda #>ui_back
        sta menu_hi + 1
        lda #PW_BACK_LEN
        sta menu_len + 1
        lda #PW_BACK_ROW
        sta menu_row + 1
        lda #MENU_ITEM_COL
        sta menu_col + 1
        lda #SCR_PW
        sta screen_id
        lda #0
        sta pw_len
        jsr draw_items
        jsr draw_pw
        jsr draw_back_hint
        jsr screen_on
        jmp flush_queue

; draw_pw: the cells typed so far as stars, and a cursor in the next.
; Like draw_name, but the buffer is pw_buf / pw_len and every glyph is
; a star, so the letters never show.
draw_pw:
        lda #PW_ROW
        jsr blank_row
        lda pw_len
        beq @cur
        lda #<pw_stars
        sta ptr
        lda #>pw_stars
        sta ptr + 1
        lda #PW_ROW
        sta draw_row
        lda #PW_COL
        sta draw_col
        lda pw_len
        sta draw_len
        lda #COL_TEXT
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
@cur:   lda pw_len
        cmp #PW_MAX
        bcs @out
        lda #PW_ROW
        jsr row_addr
        lda cptr
        clc
        adc #PW_COL
        adc pw_len
        sta cptr
        bcc @nc
        inc cptr + 1
@nc:    lda #CURSOR_CH
        ldy #0
        sta (cptr),y
@out:   rts

; pw_event: the entry takes glyphs and delete; navigation goes to the
; menu widget; OK submits, BACK goes to the role screen.
pw_event:
        cmp #EV_DEL
        bne @ok
        jmp pw_del
@ok:    cmp #EV_OK
        bne @back
        jmp pw_submit
@back:  cmp #EV_BACK
        bne @nav
        jmp show_role
@nav:   cmp #$80
        bcc @glyph
        jmp nav_event
@glyph: jmp pw_char

; pw_char: the name filter and a-z fold, into the entry buffer.
pw_char:
        cmp #$61
        bcc @test
        cmp #$7b
        bcs @test
        sec
        sbc #$20
@test:  cmp #$41
        bcc @num
        cmp #$5b
        bcc @take
@num:   cmp #$30
        bcc @sp
        cmp #$3a
        bcc @take
@sp:    cmp #$20
        beq @take
        cmp #$2e
        bne @out
@take:  ldx pw_len
        cpx #PW_MAX
        bcs @out
        sta pw_buf,x
        inc pw_len
        jmp draw_pw
@out:   rts

pw_del:
        lda pw_len
        beq @out
        dec pw_len
        jsr draw_pw
@out:   rts

; pw_msg: A / X / Y point at one of the row-22 messages.
pw_msg:
        sta ptr
        stx ptr + 1
        sty draw_len
        lda #DISK_MSG_ROW
        jsr blank_row
        lda #DISK_MSG_ROW
        sta draw_row
        lda #DISK_MSG_COL
        sta draw_col
        lda #LES_BAD
        sta draw_ink
        lda #0
        sta draw_rev
        jmp draw_text

; pw_submit: too short stays. Enter checks the file. Set1 remembers the
; first entry; set2 compares, then writes and enters.
pw_submit:
        lda pw_len
        cmp #PW_MIN
        bcs @len
        lda #<pw_msg_short
        ldx #>pw_msg_short
        ldy #PW_SHORT_LEN
        jmp pw_msg
@len:   lda pw_mode
        cmp #PW_MODE_ENTER
        beq @enter
        cmp #PW_MODE_SET1
        beq @set1
        jmp @set2
@enter: jsr pw_file_ok
        bcc @badfile
        jsr pw_encode
        jsr pw_matches
        bcs @good
        lda #0
        sta pw_len
        jsr draw_pw
        lda #<pw_msg_wrong
        ldx #>pw_msg_wrong
        ldy #PW_WRONG_LEN
        jmp pw_msg
@badfile:
        lda #<pw_msg_bad
        ldx #>pw_msg_bad
        ldy #PW_BADFILE_LEN
        jmp pw_msg
@good:  jmp teach_start_list
@set1:  ldx #0
@cp:    lda pw_buf,x
        sta pw_first,x
        inx
        cpx pw_len
        bne @cp
        lda pw_len
        sta pw_flen
        lda #PW_MODE_SET2
        sta pw_mode
        jmp show_pw
@set2:  lda pw_len
        cmp pw_flen
        bne @nomatch
        ldx #0
@cmp:   cpx pw_len
        beq @write
        lda pw_buf,x
        cmp pw_first,x
        bne @nomatch
        inx
        jmp @cmp
@write: jsr pw_encode
        jsr pw_write
        bcs @stay
        jmp teach_start_list
@nomatch:
        lda #PW_MODE_SET1
        sta pw_mode
        jsr show_pw
        lda #<pw_msg_nomatch
        ldx #>pw_msg_nomatch
        ldy #PW_NOMATCH_LEN
        jmp pw_msg
@stay:  rts

.segment "TRODATA"

teach_title:
        .byte "TEACHER MODE"
pw_fname:
        .byte "TEACHER.PW"
pw_enter:
        .byte "TEACHER PASSWORD"
pw_set:
        .byte "SET TEACHER PASSWORD"
pw_again:
        .byte "TYPE IT AGAIN"
pw_ok:
        .byte "OK"
pw_stars:
        .byte "************"
pw_msg_wrong:
        .byte "WRONG PASSWORD"
pw_msg_nomatch:
        .byte "DID NOT MATCH"
pw_msg_short:
        .byte "AT LEAST 4 LETTERS"
pw_msg_bad:
        .byte "BAD PASSWORD FILE"
