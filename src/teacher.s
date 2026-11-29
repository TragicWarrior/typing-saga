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
pw_change:      .res 1               ; 1 while changing the password
pw_ink:         .res 1               ; pw message ink: 0 red, 1 title
rv_row:         .res 1               ; review row being drawn
rv_z:           .res 1               ; zone index, 0-based
rv_i:           .res 1               ; pass index within the zone
rv_n:           .res 1               ; stops to show in this zone
rv_k:           .res 1               ; flat index z * 8 + i
rv_kind:        .res 1               ; stop kind from stops.inc
rv_num:         .res 1               ; lesson number from stops.inc
rv_any:         .res 1               ; 1 once a zone has been drawn
rv_j:           .res 1               ; star counter
tp_pos:         .res 1               ; label chars printed, while padding
tp_total:       .res 1               ; stops printed, for the PASSED line

.segment "TCODE"

; teach_start: the teacher picked the role. Read the password file:
; missing sets one, present enters one, any other trouble says so on
; the role screen.
teach_start:
        lda #0
        sta pw_change
        sta teach_play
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

; show_tlist: the teacher's student list. Coming in lands on page 1: a
; non-zero skip is cleared and the roster re-read. A page change calls
; tlist_refresh instead, which keeps the skip. The roster is the disk
; directory; a failed read still paints, then says so on row 22.
show_tlist:
        lda stu_skip
        beq @same
        lda #0
        sta stu_skip
        sta dir_ok
@same:  jmp tlist_refresh
tlist_refresh:
        lda dir_ok
        bne @fast
        jsr disk_show
        jsr screen_off
        jsr face_main
        jsr clear_display
        jsr disk_show
        jsr screen_on
        jsr stu_catalog
        jmp @paint
@fast:  jsr screen_off
        jsr face_main
@paint: jsr screen_off
        jsr clear_display
        jsr draw_tlist
        jsr draw_back_hint
        jsr screen_on
        jsr disk_msg
        jmp flush_queue

; draw_tlist: "PICK A STUDENT", the roster rows, a page row (More... or
; First page) when the list overflows, then Back. An empty disk says
; so on its own row.
draw_tlist:
        lda #<tlist_title
        sta ptr
        lda #>tlist_title
        sta ptr + 1
        lda #MENU_TITLE_ROW
        sta draw_row
        lda #TLIST_TITLE_COL
        sta draw_col
        lda #TLIST_TITLE_LEN
        sta draw_len
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #0
        sta menu_count
        sta menu_sel
        ldx #0
@slot:  cpx stu_n
        beq @pagerow
        jsr times12
        clc
        adc #<stu_names
        sta ptr
        lda #>stu_names
        adc #0
        sta ptr + 1
        lda ptr
        sta menu_lo,x
        lda ptr + 1
        sta menu_hi,x
        lda stu_len,x
        sta menu_len,x
        txa
        asl
        clc
        adc #WHO_ROW0
        sta menu_row,x
        lda #MENU_ITEM_COL
        sta menu_col,x
        inc menu_count
        inx
        bne @slot
@pagerow:
        ; A page row sits between the names and Log out: More... when the
        ; page overflows, First page on the last page, nothing on a single
        ; page. Same strings and rule as the who list.
        lda stu_more
        beq @skipcheck
        lda #<who_more
        sta ptr
        lda #>who_more
        sta ptr + 1
        lda #PAGE_MORE_LEN
        sta draw_len
        jmp @drawpage
@skipcheck:
        lda stu_skip
        beq @out
        lda #<who_first
        sta ptr
        lda #>who_first
        sta ptr + 1
        lda #PAGE_FIRST_LEN
        sta draw_len
@drawpage:
        ; Store the page row into the menu array only. draw_items repaints
        ; every row (it is the sole drawer), and draw_text would clobber
        ; X -- the item index -- so a direct draw here would push Log out
        ; onto the wrong slot.
        lda ptr
        sta menu_lo,x
        lda ptr + 1
        sta menu_hi,x
        lda draw_len
        sta menu_len,x
        txa
        asl
        clc
        adc #WHO_ROW0
        sta menu_row,x
        lda #MENU_ITEM_COL
        sta menu_col,x
        inc menu_count
        inx
@out:   lda #<ui_back
        sta menu_lo,x
        lda #>ui_back
        sta menu_hi,x
        lda #TLIST_BACK_LEN
        sta menu_len,x
        txa
        asl
        clc
        adc #WHO_ROW0
        sta menu_row,x
        lda #MENU_ITEM_COL
        sta menu_col,x
        inc menu_count
        lda stu_n
        bne @setid
@empty: lda #<tlist_empty
        sta ptr
        lda #>tlist_empty
        sta ptr + 1
        lda #TLIST_EMPTY_ROW
        sta draw_row
        lda #TLIST_EMPTY_COL
        sta draw_col
        lda #TLIST_EMPTY_LEN
        sta draw_len
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
@setid: lda #SCR_TLIST
        sta screen_id
        jmp draw_items

; tlist_pick: a name row loads that student and opens the review. The
; page row (More... or First page, when present) changes page and
; re-reads. The last row is Back, which returns to the teacher home.
; A failed load says so and stays.
tlist_pick:
        lda menu_sel
        cmp stu_n
        bcc @load
        lda stu_more
        bne @haspage
        lda stu_skip
        bne @haspage
        jmp @home
@haspage:
        lda menu_sel
        cmp stu_n
        beq @nav
        jmp @home
@nav:   lda #0
        sta dir_ok          ; a page change re-reads, never reuses a page
        lda stu_more
        bne @adv
        lda #0
        sta stu_skip
        jmp tlist_refresh
@adv:   lda stu_skip
        clc
        adc #STU_SLOTS
        sta stu_skip
        jmp tlist_refresh
@home:  jmp show_thome
@load:  jsr stu_load
        bcs @bad
        jmp show_review
@bad:   jmp disk_msg

; show_review: the loaded student's completed stops, read only. Title
; and info rows, then zone by zone one row per passed stop (passed
; stops are 0 .. prog_passed-1, road order). Print report and Back are
; menu items under the table. Nothing here writes the student file.
show_review:
        jsr screen_off
        jsr face_main
        jsr clear_display
        jsr rv_head
        lda #REV_TOP_ROW
        sta rv_row
        lda #0
        sta rv_any
        sta rv_z
@zone:  ldx rv_z
        lda prog_passed,x
        beq @nextz
        cmp stop_count,x
        bcc @fit
        lda stop_count,x
@fit:   sta rv_n
        lda rv_row
        cmp #REV_LAST_ROW + 1
        bcs @done
        lda #1
        sta rv_any
        jsr rv_zone_name
        inc rv_row
        lda #0
        sta rv_i
@stop:  lda rv_i
        cmp rv_n
        bcs @endz
        lda rv_row
        cmp #REV_LAST_ROW + 1
        bcs @done
        jsr rv_stop_row
        inc rv_row
        inc rv_i
        jmp @stop
@endz:  inc rv_row               ; a blank row between zones
@nextz: inc rv_z
        lda rv_z
        cmp #ZONE_MAPS
        bcc @zone
@done:  lda rv_any
        bne @items
        lda #<rv_none
        ldx #>rv_none
        ldy #REV_NONE_LEN
        jsr rv_text_at_top
@items: jsr rv_items
        jsr draw_back_hint
        jsr screen_on
        jmp flush_queue

; rv_head: "SCORES  NAME" on the title row, then SESSIONS n and the
; layout name on the info row.
rv_head:
        lda #REV_TITLE_ROW
        jsr blank_row
        lda #<rv_scores
        sta ptr
        lda #>rv_scores
        sta ptr + 1
        lda #REV_TITLE_ROW
        sta draw_row
        lda #REV_TITLE_COL
        sta draw_col
        lda #REV_SCORES_LEN
        sta draw_len
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #<stu_name
        sta ptr
        lda #>stu_name
        sta ptr + 1
        lda #REV_NAME_COL
        sta draw_col
        lda name_len
        sta draw_len
        jsr draw_text
        lda #REV_INFO_ROW
        jsr blank_row
        lda #<rv_sess
        sta ptr
        lda #>rv_sess
        sta ptr + 1
        lda #REV_INFO_ROW
        sta draw_row
        lda #REV_SESS_COL
        sta draw_col
        lda #REV_SESS_LEN
        sta draw_len
        lda #COL_TEXT
        sta draw_ink
        jsr draw_text
        lda sessions
        sta div_n
        lda sessions + 1
        sta div_n + 1
        lda #REV_INFO_ROW
        jsr row_addr
        ldy #REV_SESS_NUM_COL
        jsr rv_u16
        lda prog_layout
        bne @c64
        lda #<lay_pc
        sta ptr
        lda #>lay_pc
        sta ptr + 1
        lda #LAY_PC_LEN
        bne @lay
@c64:   lda #<lay_c64
        sta ptr
        lda #>lay_c64
        sta ptr + 1
        lda #LAY_C64_LEN
@lay:   sta draw_len
        lda #REV_INFO_ROW
        sta draw_row
        lda #REV_LAYOUT_COL
        sta draw_col
        lda #COL_TEXT
        sta draw_ink
        jmp draw_text

; rv_zone_name: the zone's name on rv_row, in the title colour.
rv_zone_name:
        lda rv_row
        jsr blank_row
        lda rv_z
        bne @z2
        lda #<zone_nm1
        sta ptr
        lda #>zone_nm1
        sta ptr + 1
        lda #ZONE1_NAME_LEN
        bne @put
@z2:    lda #<zone_nm2
        sta ptr
        lda #>zone_nm2
        sta ptr + 1
        lda #ZONE2_NAME_LEN
@put:   sta draw_len
        lda rv_row
        sta draw_row
        lda #REV_LABEL_COL
        sta draw_col
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jmp draw_text

; rv_stop_row: one stop on rv_row. Label (LESSON n, GAME or TEST),
; three stars, best WPM and best accuracy. rv_z and rv_i pick it.
rv_stop_row:
        lda rv_row
        jsr blank_row
        ldx rv_i
        lda rv_z
        bne @z2
        lda stop_kind_z1,x
        sta rv_kind
        lda stop_num_z1,x
        jmp @num
@z2:    lda stop_kind_z2,x
        sta rv_kind
        lda stop_num_z2,x
@num:   sta rv_num
        lda rv_z
        asl
        asl
        asl                     ; zone * REV_ZONE_STEP (8)
        clc
        adc rv_i
        sta rv_k
        jsr rv_label
        jsr rv_stars
        lda #<rv_wpm
        ldx #>rv_wpm
        ldy #REV_WPM_LAB_COL
        jsr rv_lab
        ldx rv_k
        lda best_wpm,x
        ldy #REV_WPM_COL
        jsr rv_three
        lda #<rv_acc
        ldx #>rv_acc
        ldy #REV_ACC_LAB_COL
        jsr rv_lab
        ldx rv_k
        lda best_acc,x
        ldy #REV_ACC_COL
        jsr rv_three
        lda #$25                ; '%'
        sta (cptr),y
        rts

; rv_label: LESSON and its number, or GAME, or TEST, on rv_row.
rv_label:
        lda rv_kind
        cmp #NT_LESSON
        bne @game
        lda #<rv_lesson
        sta ptr
        lda #>rv_lesson
        sta ptr + 1
        lda #REV_LESSON_LEN
        jsr rv_label_text
        lda rv_row
        jsr row_addr
        ldy #REV_NUM_COL
        lda rv_num
        clc
        adc #$30
        sta (cptr),y
        rts
@game:  cmp #NT_GAME
        bne @test
        lda #<rv_game
        sta ptr
        lda #>rv_game
        sta ptr + 1
        lda #REV_KIND_LEN
        jmp rv_label_text
@test:  lda #<rv_test
        sta ptr
        lda #>rv_test
        sta ptr + 1
        lda #REV_KIND_LEN
        ; fall through

; rv_label_text: ptr is the label, A its length, drawn at REV_LABEL_COL.
rv_label_text:
        sta draw_len
        lda rv_row
        sta draw_row
        lda #REV_LABEL_COL
        sta draw_col
        lda #COL_TEXT
        sta draw_ink
        lda #0
        sta draw_rev
        jmp draw_text

; rv_lab: A / X is a three-letter label, Y its column on rv_row.
rv_lab:
        sta ptr
        stx ptr + 1
        sty draw_col
        lda #REV_LAB_LEN
        sta draw_len
        lda rv_row
        sta draw_row
        lda #COL_TEXT
        sta draw_ink
        lda #0
        sta draw_rev
        jmp draw_text

; rv_three: A is 0-255, Y the column on rv_row. Three cells, spaces for
; leading zeros. Y comes back past the field, cptr is the row.
rv_three:
        sta div_n
        lda #0
        sta div_n + 1
        tya
        pha
        lda rv_row
        jsr row_addr
        pla
        tay
        jmp three_here

; rv_stars: prog_stars[rv_k] filled stars, the rest hollow, three in all.
; Earned stars use COL_STAR, hollow ones COL_TEXT.
rv_stars:
        lda rv_row
        jsr row_addr
        ldy #REV_STAR_COL
        lda #0
        sta rv_j
@s:     ldx rv_k
        lda rv_j
        cmp prog_stars,x
        bcc @got
        lda #STAR_EMPTY
        ldx #COL_TEXT
        bne @put
@got:   lda #STAR_CH
        ldx #COL_STAR
@put:   sta (cptr),y
        lda cptr + 1
        pha
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        txa
        sta (cptr),y
        pla
        sta cptr + 1
        iny
        inc rv_j
        lda rv_j
        cmp #REV_STARS
        bne @s
        rts

; rv_u16: div_n is the value (0-65535), cptr the row, Y the column.
; No leading zeros; zero is "0". The digits go on the stack first.
rv_u16:
        lda #0
        sta rv_j
@div:   lda #10
        sta div_d
        lda #0
        sta div_d + 1
        tya
        pha
        jsr div16
        pla
        tay
        lda div_r
        pha
        inc rv_j
        lda div_n
        ora div_n + 1
        bne @div
@emit:  pla
        clc
        adc #$30
        sta (cptr),y
        iny
        dec rv_j
        bne @emit
        rts

; rv_text_at_top: A / X / Y is a message, drawn on REV_TOP_ROW.
rv_text_at_top:
        sta ptr
        stx ptr + 1
        sty draw_len
        lda #REV_TOP_ROW
        jsr blank_row
        lda #REV_TOP_ROW
        sta draw_row
        lda #REV_LABEL_COL
        sta draw_col
        lda #COL_TEXT
        sta draw_ink
        lda #0
        sta draw_rev
        jmp draw_text

; rv_items: Print report and Back under the table, screen id set
; before draw_items so a hover lands on this screen.
rv_items:
        lda #2
        sta menu_count
        lda #0
        sta menu_sel
        lda #<rv_print
        sta menu_lo
        lda #>rv_print
        sta menu_hi
        lda #REV_PRINT_LEN
        sta menu_len
        lda #REV_PRINT_ROW
        sta menu_row
        lda #MENU_ITEM_COL
        sta menu_col
        lda #<ui_back
        sta menu_lo + 1
        lda #>ui_back
        sta menu_hi + 1
        lda #SET_BACK_LEN
        sta menu_len + 1
        lda #REV_BACK_ROW
        sta menu_row + 1
        lda #MENU_ITEM_COL
        sta menu_col + 1
        lda #SCR_REVIEW
        sta screen_id
        jmp draw_items

; review_pick: item 0 is Print report, item 1 Back.
review_pick:
        lda menu_sel
        beq @print
        jmp show_tlist
@print: jmp teach_print

; teach_print: the review's Print report. Open the printer, send the
; page, close it, and say PRINTED or NO PRINTER. The shape of
; print_card in print.s.
teach_print:
        lda #0
        sta print_err
        sta prn_n
        jsr iec_off
        jsr prn_open
        bcs @bad
        jsr tp_body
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

; tp_cr: a line end that also resets the per-job cap, so PRN_CAP
; applies per line instead of over the whole report.
tp_cr:
        jsr prn_cr
        lda #0
        sta prn_n
        rts

; tp_body: the page. Carry set when a status bit or the cap tripped.
tp_body:
        lda #<tp_title
        ldx #>tp_title
        ldy #TP_TITLE_LEN
        jsr prn_str
        jsr tp_cr
        lda #<tp_student
        ldx #>tp_student
        ldy #TP_STUDENT_LEN
        jsr prn_str
        lda #<stu_name
        ldx #>stu_name
        ldy name_len
        jsr prn_str
        jsr tp_cr
        lda #<tp_sessions
        ldx #>tp_sessions
        ldy #TP_SESSIONS_LEN
        jsr prn_str
        lda sessions
        sta div_n
        lda sessions + 1
        sta div_n + 1
        jsr prn_u16
        jsr tp_cr
        lda #<tp_layout
        ldx #>tp_layout
        ldy #TP_LAYOUT_LEN
        jsr prn_str
        lda prog_layout
        bne @c64
        lda #<lay_pc
        ldx #>lay_pc
        ldy #LAY_PC_LEN
        jmp @lay
@c64:   lda #<lay_c64
        ldx #>lay_c64
        ldy #LAY_C64_LEN
@lay:   jsr prn_str
        jsr tp_cr
        jsr tp_cr
        jsr tp_zones
        lda rv_any
        bne @skip
        lda #<rv_none
        ldx #>rv_none
        ldy #REV_NONE_LEN
        jsr prn_str
        jsr tp_cr
@skip:  lda #<tp_passed
        ldx #>tp_passed
        ldy #TP_PASSED_LEN
        jsr prn_str
        lda tp_total
        sta div_n
        lda #0
        sta div_n + 1
        jsr prn_u16
        lda #<tp_stops
        ldx #>tp_stops
        ldy #TP_STOPS_LEN
        jsr prn_str
        jsr tp_cr
        lda print_err
        bne @bad
        clc
        rts
@bad:   sec
        rts

; tp_zones: the zone blocks and the blank line after each. tp_total
; ends as the number of stops printed.
tp_zones:
        lda #0
        sta rv_z
        sta rv_any
        sta tp_total
@z:     ldx rv_z
        lda prog_passed,x
        beq @nz
        cmp stop_count,x
        bcc @f
        lda stop_count,x
@f:     sta rv_n
        lda #1
        sta rv_any
        lda rv_z
        beq @z1
        lda #<zone_nm2
        ldx #>zone_nm2
        ldy #ZONE2_NAME_LEN
        jmp @zn
@z1:    lda #<zone_nm1
        ldx #>zone_nm1
        ldy #ZONE1_NAME_LEN
@zn:    jsr prn_str
        jsr tp_cr
        lda #0
        sta rv_i
@s:     lda rv_i
        cmp rv_n
        bcs @ez
        lda rv_z
        asl
        asl
        asl
        clc
        adc rv_i
        sta rv_k
        jsr tp_stop
        inc rv_i
        jmp @s
@ez:    jsr tp_cr
        lda rv_n
        clc
        adc tp_total
        sta tp_total
@nz:    inc rv_z
        lda rv_z
        cmp #ZONE_MAPS
        bcc @z
        rts

; tp_stop: one stop on a line: the label padded to TP_LABEL_W, three
; star marks, then best WPM and best accuracy.
tp_stop:
        ldx rv_i
        lda rv_z
        bne @z2
        lda stop_kind_z1,x
        sta rv_kind
        lda stop_num_z1,x
        jmp @num
@z2:    lda stop_kind_z2,x
        sta rv_kind
        lda stop_num_z2,x
@num:   sta rv_num
        lda rv_kind
        cmp #NT_LESSON
        bne @game
        lda #<rv_lesson
        ldx #>rv_lesson
        ldy #REV_LESSON_LEN
        jsr prn_str
        lda #' '
        jsr prn_ascii
        lda rv_num
        clc
        adc #$30
        jsr prn_ascii
        lda #REV_LESSON_LEN + 2
        jmp @pad
@game:  cmp #NT_GAME
        bne @test
        lda #<rv_game
        ldx #>rv_game
        ldy #REV_KIND_LEN
        jsr prn_str
        lda #REV_KIND_LEN
        jmp @pad
@test:  lda #<rv_test
        ldx #>rv_test
        ldy #REV_KIND_LEN
        jsr prn_str
        lda #REV_KIND_LEN
@pad:   sta tp_pos
@sp:    lda tp_pos
        cmp #TP_LABEL_W
        bcs @stars
        lda #' '
        jsr prn_ascii
        inc tp_pos
        jmp @sp
@stars: lda #0
        sta rv_j
@st:    ldx rv_k
        lda rv_j
        cmp prog_stars,x
        bcc @on
        lda #'-'
        jmp @put
@on:    lda #'*'
@put:   jsr prn_ascii
        inc rv_j
        lda rv_j
        cmp #REV_STARS
        bcc @st
        lda #<tp_wpm
        ldx #>tp_wpm
        ldy #TP_WPM_LEN
        jsr prn_str
        ldx rv_k
        lda best_wpm,x
        jsr prn_u8
        lda #<tp_acc
        ldx #>tp_acc
        ldy #TP_ACC_LEN
        jsr prn_str
        ldx rv_k
        lda best_acc,x
        jsr prn_u8
        jsr tp_cr
        rts

; teach_logout: the teacher leaves. The roster closes, the role screen
; asks again.
teach_logout:
        lda #0
        sta stu_on
        jmp show_role

; show_thome: the teacher's home. Students, Play lessons, Change
; password, Log out. Ends at flush_queue like the other screens, so a
; jsr caller (the changed-password notice) can draw after it returns.
show_thome:
        jsr screen_off
        jsr face_main
        jsr clear_display
        lda #<thome_title
        sta ptr
        lda #>thome_title
        sta ptr + 1
        lda #MENU_TITLE_ROW
        sta draw_row
        lda #THOME_TITLE_COL
        sta draw_col
        lda #THOME_TITLE_LEN
        sta draw_len
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #THOME_ITEMS
        sta menu_count
        lda #0
        sta menu_sel
        lda #<thome_students
        sta menu_lo
        lda #>thome_students
        sta menu_hi
        lda #THOME_STUDENTS_LEN
        sta menu_len
        lda #WHO_ROW0
        sta menu_row
        lda #MENU_ITEM_COL
        sta menu_col
        lda #<thome_play
        sta menu_lo + 1
        lda #>thome_play
        sta menu_hi + 1
        lda #THOME_PLAY_LEN
        sta menu_len + 1
        lda #WHO_ROW0 + 2
        sta menu_row + 1
        lda #MENU_ITEM_COL
        sta menu_col + 1
        lda #<thome_pw
        sta menu_lo + 2
        lda #>thome_pw
        sta menu_hi + 2
        lda #THOME_PW_LEN
        sta menu_len + 2
        lda #WHO_ROW0 + 4
        sta menu_row + 2
        lda #MENU_ITEM_COL
        sta menu_col + 2
        lda #<tlist_logout
        sta menu_lo + 3
        lda #>tlist_logout
        sta menu_hi + 3
        lda #LOGOUT_LEN
        sta menu_len + 3
        lda #WHO_ROW0 + 6
        sta menu_row + 3
        lda #MENU_ITEM_COL
        sta menu_col + 3
        lda #SCR_THOME
        sta screen_id
        jsr draw_items
        jsr draw_back_hint
        jsr screen_on
        jmp flush_queue

; thome_pick: Students loads the roster, Play lessons enters the map
; with every stop open, Change password opens the entry, Log out goes
; back to the role screen.
thome_pick:
        lda menu_sel
        beq @students
        cmp #1
        beq @play
        cmp #2
        beq @change
        jmp teach_logout
@play:  jmp teach_play_start
@change: jmp pw_change_start
@students: jmp show_tlist

; pw_change_start: the teacher is changing the password, so the entry
; lands back on the home screen instead of the roster.
pw_change_start:
        lda #1
        sta pw_change
        lda #PW_MODE_SET1
        sta pw_mode
        jmp show_pw

; pw_back: leaving the entry. A change in progress clears and returns
; to the home screen; a plain login goes back to the role screen.
pw_back:
        lda pw_change
        beq @role
        lda #0
        sta pw_change
        jmp show_thome
@role:  jmp show_role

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

; pw_scratch: S0:TEACHER.PW into stu_file, then scratch_ok. The file
; may be missing on a first set; that is fine.
pw_scratch:
        ldy #0
        lda #'S'
        sta stu_file,y
        iny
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
        sty cmd_len
        jmp scratch_ok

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
        jsr pw_scratch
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

; show_pw: the entry screen. Title by mode (SET1 says NEW TEACHER
; PASSWORD while pw_change is set), the name hint, and the OK and Back
; items. Every typed cell shows as a star.
show_pw:
        jsr screen_off
        jsr face_main
        jsr clear_display
        lda pw_mode
        cmp #PW_MODE_ENTER
        beq @enter
        cmp #PW_MODE_SET1
        bne @again
        lda pw_change
        bne @new
        lda #<pw_set
        sta ptr
        lda #>pw_set
        sta ptr + 1
        jmp @setcol
@new:   lda #<pw_new
        sta ptr
        lda #>pw_new
        sta ptr + 1
@setcol:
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
        jmp pw_back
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

; pw_msg: A / X / Y point at a row-22 message, red.
pw_msg:
        sta ptr
        stx ptr + 1
        sty draw_len
        lda #0
        sta pw_ink
        jmp pw_msg_draw
; pw_msg_ok: the same message, title ink (a success).
pw_msg_ok:
        sta ptr
        stx ptr + 1
        sty draw_len
        lda #1
        sta pw_ink
        jmp pw_msg_draw
; pw_msg_draw: paint the row-22 message, ink chosen by pw_ink.
pw_msg_draw:
        lda #DISK_MSG_ROW
        jsr blank_row
        lda #DISK_MSG_ROW
        sta draw_row
        lda #DISK_MSG_COL
        sta draw_col
        lda pw_ink
        beq @red
        lda #COL_TITLE
        bne @ink
@red:   lda #LES_BAD
@ink:   sta draw_ink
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
@good:  jmp show_thome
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
        lda pw_change
        beq @first
        lda #0
        sta pw_change
        jsr show_thome
        lda #<pw_msg_changed
        ldx #>pw_msg_changed
        ldy #PW_CHANGED_LEN
        jmp pw_msg_ok
@first: jmp show_thome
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

; The scored stops per zone, generated by tools/gen_map.py.
.include "gen/stops.inc"

tlist_title:
        .byte "PICK A STUDENT"
tlist_empty:
        .byte "NO STUDENTS YET"
tlist_logout:
        .byte "Log out"
rv_scores:
        .byte "SCORES"
rv_sess:
        .byte "SESSIONS"
rv_lesson:
        .byte "LESSON"
rv_game:
        .byte "GAME"
rv_test:
        .byte "TEST"
rv_wpm:
        .byte "WPM"
rv_acc:
        .byte "ACC"
rv_print:
        .byte "Print report"
rv_none:
        .byte "NO LESSONS PASSED YET"
tp_title:
        .byte "TYPING SAGA SCORES"
tp_student:
        .byte "STUDENT "
tp_sessions:
        .byte "SESSIONS "
tp_layout:
        .byte "LAYOUT "
tp_wpm:
        .byte "  WPM "
tp_acc:
        .byte "  ACC "
tp_passed:
        .byte "PASSED "
tp_stops:
        .byte " STOPS"
pw_fname:
        .byte "TEACHER.PW"
pw_enter:
        .byte "TEACHER PASSWORD"
pw_set:
        .byte "SET TEACHER PASSWORD"
pw_new:
        .byte "NEW TEACHER PASSWORD"         ; PW_SET_LEN, same as pw_set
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
pw_msg_changed:
        .byte "PASSWORD CHANGED"
thome_title:
        .byte "TEACHER"
thome_students:
        .byte "Students"
thome_play:
        .byte "Play lessons"
thome_pw:
        .byte "Change password"
