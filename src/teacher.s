; Teacher mode, its own module on the disk. load_teach unpacks it at
; $B000 when the role screen picks teacher. It runs alongside MAIN: it
; may call any MAIN routine and touch any MAIN variable, and MAIN may
; only jump here once teach_loaded is set.

.segment "TLOADADDR"
        .word TEACH_BASE

.segment "TCODE"

; teach_start: the placeholder teacher screen, until the student list
; and the password land here. BACK goes to the role screen.
teach_start:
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

.segment "TRODATA"

teach_title:
        .byte "TEACHER MODE"
