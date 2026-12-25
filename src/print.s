; Printer report card. Included from main.s.
;
; Device 4, secondary address 7. On an MPS-801 or 1525 that address is
; cursor-down mode: unshifted PETSCII $41-$5A prints as lowercase and
; shifted PETSCII $C1-$DA prints as uppercase. The strings below are
; ASCII. prn_petscii converts them on the way to CHROUT.
; A missing printer sets the KERNAL status. We stop, and PRN_CAP bounds
; the number of bytes so a stuck status cannot spin.

.segment "BSS"

print_err:      .res 1
prn_n:          .res 1
prn_best:       .res 1
prn_acc:        .res 1
prn_idx:        .res 1

.segment "RODATA"

msg_printed:    .byte "PRINTED"
msg_noprn:      .byte "NO PRINTER"
rpt_title:      .byte "TYPING SAGA REPORT CARD"
rpt_name:       .byte "NAME "
rpt_session:    .byte "SESSION "
rpt_layout:     .byte "LAYOUT "
lay_pc = ui_pc                ; "Mimic PC layout", first LAY_PC_LEN cells
lay_c64 = ui_c64
rpt_net:        .byte " WPM "
rpt_acc:        .byte " ACC "
rpt_best:       .byte "BEST "
rpt_grade:      .byte "GRADE "
rpt_worst = res_worst         ; lesson.s: "WORST"
rpt_change:     .byte "CHANGE "
rpt_new:        .byte "NEW"

RPT_TITLE_LEN   = 23
RPT_NAME_LEN    = 5
RPT_SESS_LEN    = 8
RPT_LAYOUT_LEN  = 7
RPT_NET_LEN     = 5
RPT_ACC_LEN     = 5
RPT_BEST_LEN    = 5
RPT_GRADE_LEN   = 6
RPT_WORST_LEN   = 5
RPT_CHANGE_LEN  = 7
RPT_NEW_LEN     = 3

.segment "CODE"

; print_card: the menu item. No student yet asks for a name.
; Success draws PRINTED in green. Failure draws NO PRINTER in red.
print_card:
        lda stu_on
        bne @on
        lda #ERR_NEED
        sta disk_code
        jsr disk_msg
        jmp flush_queue
@on:    lda #0
        sta print_err
        sta prn_n
        jsr iec_off
        jsr prn_open
        bcs @bad
        jsr prn_body
        bcs @bad
        jsr prn_close
        jsr iec_on
        lda #<msg_printed
        sta ptr
        lda #>msg_printed
        sta ptr + 1
        lda #MSG_PRINTED_LEN
        sta draw_len
        lda #LES_OK
        jsr prn_banner
        jmp flush_queue
@bad:   jsr prn_close
        jsr iec_on
        lda #<msg_noprn
        sta ptr
        lda #>msg_noprn
        sta ptr + 1
        lda #MSG_NOPRN_LEN
        sta draw_len
        lda #LES_BAD
        jsr prn_banner
        jmp flush_queue

; prn_open: logical file 4, device 4, secondary address 7, no name.
; Carry set when OPEN or CHKOUT reports a status.
prn_open:
        lda #PRN_LFN
        ldx #PRN_DEV
        ldy #PRN_SA
        jsr SETLFS
        lda #0
        tax
        tay
        jsr SETNAM
        jsr OPEN
        bcs @bad
        jsr READST
        bne @bad
        ldx #PRN_LFN
        jsr CHKOUT
        bcs @bad
        jsr READST
        bne @bad
        clc
        rts
@bad:   sec
        rts

; prn_close: drop the printer channel. A channel that never opened
; is still closed, which the disk path already relies on.
prn_close:
        jsr CLRCHN
        lda #PRN_LFN
        jmp CLOSE

; prn_body: the page. Carry set when a status bit or the cap tripped.
prn_body:
        jsr prn_header
        jsr prn_attempts
        jsr prn_summary
        lda print_err
        bne @bad
        clc
        rts
@bad:   sec
        rts

; prn_header: title, name, session number, layout.
prn_header:
        lda #<rpt_title
        ldx #>rpt_title
        ldy #RPT_TITLE_LEN
        jsr prn_str
        jsr prn_cr
        lda #<rpt_name
        ldx #>rpt_name
        ldy #RPT_NAME_LEN
        jsr prn_str
        lda #<stu_name
        ldx #>stu_name
        ldy name_len
        jsr prn_str
        jsr prn_cr
        lda #<rpt_session
        ldx #>rpt_session
        ldy #RPT_SESS_LEN
        jsr prn_str
        lda sessions
        sta div_n
        lda sessions + 1
        sta div_n + 1
        jsr prn_u16
        jsr prn_cr
        lda #<rpt_layout
        ldx #>rpt_layout
        ldy #RPT_LAYOUT_LEN
        jsr prn_str
        lda layout_mode
        bne @c64
        lda #<lay_pc
        ldx #>lay_pc
        ldy #LAY_PC_LEN
        jmp @lay
@c64:   lda #<lay_c64
        ldx #>lay_c64
        ldy #LAY_C64_LEN
@lay:   jsr prn_str
        jmp prn_cr

; prn_attempts: one line each, and remember the best gross.
; Ties keep the earlier attempt. dos_dig is the record index.
prn_attempts:
        lda #0
        sta prn_best
        sta prn_acc
        sta prn_idx
        ldx #0
@next:  cpx sess_n
        beq @out
        jsr prn_one
        ldx dos_dig
        inx
        jmp @next
@out:   rts

; prn_one: X is the record. "Z1 S1 WPM 36 ACC 97 **".
prn_one:
        stx dos_dig
        lda #'Z'
        jsr prn_ascii
        jsr rec_zone
        jsr prn_u8
        lda #' '
        jsr prn_ascii
        lda #'S'
        jsr prn_ascii
        jsr rec_stop
        jsr prn_u8
        lda #<rpt_net
        ldx #>rpt_net
        ldy #RPT_NET_LEN
        jsr prn_str
        jsr rec_net
        jsr prn_u8
        lda #<rpt_acc
        ldx #>rpt_acc
        ldy #RPT_ACC_LEN
        jsr prn_str
        jsr rec_acc
        jsr prn_u8
        jsr rec_stars
        beq @keep
        tax
        lda #' '
        jsr prn_ascii
@star:  lda #'*'
        jsr prn_ascii
        dex
        bne @star
@keep:  jsr prn_cr
        jsr rec_net
        ldx dos_dig
        bne @cmp
        jmp @take
@cmp:   cmp prn_best
        bcc @out
        bne @take
        jsr rec_acc
        cmp prn_acc
        bcc @out
        beq @out
        jmp @take
@take:  jsr rec_net
        sta prn_best
        jsr rec_acc
        sta prn_acc
        lda dos_dig
        sta prn_idx
@out:   rts

; prn_summary: best gross, letter, three session keys, change vs the file.
prn_summary:
        lda #<rpt_best
        ldx #>rpt_best
        ldy #RPT_BEST_LEN
        jsr prn_str
        lda prn_best
        jsr prn_u8
        jsr prn_cr
        lda #<rpt_grade
        ldx #>rpt_grade
        ldy #RPT_GRADE_LEN
        jsr prn_str
        jsr grade_letter
        jsr prn_ascii
        jsr prn_cr
        lda #<sess_keys
        sta ptr
        lda #>sess_keys
        sta ptr + 1
        jsr worst_scan
        lda #<rpt_worst
        ldx #>rpt_worst
        ldy #RPT_WORST_LEN
        jsr prn_str
        ldy #0
@w:     lda wch,y
        cmp #$20
        beq @wn
        lda #' '
        jsr prn_ascii
        lda wch,y
        jsr prn_ascii
@wn:    iny
        cpy #3
        bne @w
        jsr prn_cr
        lda #<rpt_change
        ldx #>rpt_change
        ldy #RPT_CHANGE_LEN
        jsr prn_str
        ldy prn_idx
        lda sess_prior,y
        bne @delta
        lda #<rpt_new
        ldx #>rpt_new
        ldy #RPT_NEW_LEN
        jsr prn_str
        jmp prn_cr
@delta: sta tmp
        lda prn_best
        cmp tmp
        bcc @down
        lda #'+'
        jsr prn_ascii
        lda prn_best
        sec
        sbc tmp
        jsr prn_u8
        jmp prn_cr
@down:  lda #'-'
        jsr prn_ascii
        lda tmp
        sec
        sbc prn_best
        jsr prn_u8
        jmp prn_cr

; grade_letter: A is A-F for prn_best and prn_acc. Both must clear.
grade_letter:
        lda prn_best
        cmp #GRADE_A_WPM
        bcc @b
        lda prn_acc
        cmp #GRADE_A_ACC
        bcc @b
        lda #'A'
        rts
@b:     lda prn_best
        cmp #GRADE_B_WPM
        bcc @c
        lda prn_acc
        cmp #GRADE_B_ACC
        bcc @c
        lda #'B'
        rts
@c:     lda prn_best
        cmp #GRADE_C_WPM
        bcc @d
        lda prn_acc
        cmp #GRADE_C_ACC
        bcc @d
        lda #'C'
        rts
@d:     lda prn_best
        cmp #GRADE_D_WPM
        bcc @f
        lda prn_acc
        cmp #GRADE_D_ACC
        bcc @f
        lda #'D'
        rts
@f:     lda #'F'
        rts

; rec_zone / rec_stop / rec_net / rec_acc / rec_stars: A is that field.
; dos_dig is the record. X is the byte offset afterwards.
rec_zone:
        jsr rec_off
        lda sess_log,x
        rts

rec_stop:
        jsr rec_off
        lda sess_log + 1,x
        rts

rec_net:
        jsr rec_off
        lda sess_log + 2,x
        rts

rec_acc:
        jsr rec_off
        lda sess_log + 3,x
        rts

rec_stars:
        jsr rec_off
        lda sess_log + 4,x
        rts

; rec_off: X is dos_dig * SESS_SIZE. The record is five bytes.
rec_off:
        lda dos_dig
        asl
        asl
        clc
        adc dos_dig
        tax
        rts

; prn_str: A/X is the address, Y is the length.
prn_str:
        sta ptr
        stx ptr + 1
        sty draw_len
        ldy #0
@c:     lda print_err
        bne @out
        lda (ptr),y
        jsr prn_ascii
        iny
        cpy draw_len
        bne @c
@out:   rts

; prn_cr: one PETSCII return.
prn_cr:
        lda #$0d
        jmp prn_ascii

; prn_u8: A is the value. No leading zeros. Zero prints as 0.
prn_u8:
        sta div_n
        lda #0
        sta div_n + 1
        jmp prn_u16

; prn_u16: div_n is the value. X is preserved. At most five digits.
prn_u16:
        txa
        pha
        lda #0
        sta draw_i
@div:   lda #10
        sta div_d
        lda #0
        sta div_d + 1
        jsr div16
        lda div_r
        pha
        inc draw_i
        lda draw_i
        cmp #6
        bcs @emit
        lda div_n
        ora div_n + 1
        bne @div
@emit:  pla
        clc
        adc #$30
        jsr prn_ascii
        dec draw_i
        bne @emit
        pla
        tax
        rts

; prn_ascii: A is an ASCII byte. Status or the cap sets print_err.
prn_ascii:
        pha
        lda print_err
        beq @go
        pla
        rts
@go:    pla
        jsr prn_petscii
        jsr CHROUT
        inc prn_n
        lda prn_n
        cmp #PRN_CAP
        bcc @st
        lda #1
        sta print_err
        rts
@st:    jsr READST
        beq @ok
        lda #1
        sta print_err
@ok:    rts

; prn_petscii: ASCII letters become the cursor-down PETSCII codes.
; $61-$7A become $41-$5A (lowercase on the printer). $41-$5A become
; $C1-$DA (uppercase). Digits, space, star, plus, minus, and return stay.
prn_petscii:
        cmp #$61
        bcc @upper
        cmp #$7b
        bcs @raw
        sec
        sbc #$20
        rts
@upper: cmp #$41
        bcc @raw
        cmp #$5b
        bcs @raw
        clc
        adc #$80
        rts
@raw:   rts

; prn_banner: ptr and draw_len are the text. A is the ink.
prn_banner:
        sta draw_ink
        lda #DISK_MSG_ROW
        jsr blank_row
        lda #DISK_MSG_ROW
        sta draw_row
        lda #DISK_MSG_COL
        sta draw_col
        lda #0
        sta draw_rev
        jmp draw_text
