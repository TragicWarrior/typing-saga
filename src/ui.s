; Title, main menu, settings, and the move to the typing screen.
; Included from main.s. Menus speak only the navigation events.

.segment "RODATA"

; Shared strings live once. The title, the layout names and the status
; texts are the report, menu and status copies of themselves.
ui_title = rpt_title          ; print.s: "TYPING SAGA REPORT CARD"
ui_press:       .byte "PRESS RETURN OR CLICK"
ui_start:       .byte "Start"
ui_settings:    .byte "Settings"
ui_print:       .byte "Print report card"
ui_who_you:     .byte "WHO ARE YOU?"
ui_student:     .byte "Student"
ui_teacher:     .byte "Teacher"
ui_set_name:    .byte "SETTINGS"
ui_pc = pc_status             ; keys.inc: same 25 cells
ui_c64 = c64_status           ; keys.inc: "Use C64 layout" + padding
ui_snd_on:      .byte "Sound: on "
ui_snd_off:     .byte "Sound: off"
ui_back:        .byte "Back"
ui_back_hint:   .byte "SHIFT+B = BACK"
ui_b_hint = ui_back_hint
; Zone 4 words are all capitals, so both B forms type a B on its
; lesson and Meteor screens (keyboard.s). RUN/STOP still goes back.
ui_z4_hint:     .byte "RUN/STOP = BACK"

.segment "CODE"

; clear_display: 1000 screen and colour bytes to blank. Stops before
; the sprite pointers at SCREEN+$03F8.
clear_display:
        lda #0
        sta ptr
        sta cptr
        lda #>SCREEN
        sta ptr + 1
        lda #>COLORRAM
        sta cptr + 1
        ldx #3
@pg:    ldy #0
        lda #0
@b:     sta (ptr),y
        sta (cptr),y
        iny
        bne @b
        inc ptr + 1
        inc cptr + 1
        dex
        bne @pg
        ldy #0
        lda #0
@t:     sta (ptr),y
        sta (cptr),y
        iny
        cpy #232                ; 1000 - 768
        bne @t
        rts

; row_addr: A is a row. cptr points at the first cell of that row.
row_addr:
        sta tmp
        lda #0
        sta cptr
        lda #>SCREEN
        sta cptr + 1
        ldx tmp
        beq @done
@add:   lda cptr
        clc
        adc #40
        sta cptr
        bcc @nc
        inc cptr + 1
@nc:    dex
        bne @add
@done:  rts

; draw_text: ptr is the string. draw_row, draw_col, draw_len, draw_ink
; and draw_rev describe the cell. 0 stores the glyph, 1 sets the
; reverse bit, 2 stores it and skips spaces (the map status row,
; whose cells are already the black bar).
draw_text:
        lda draw_row
        jsr row_addr
        lda cptr
        clc
        adc draw_col
        sta cptr
        bcc @nc
        inc cptr + 1
@nc:    ldy #0
@c:     lda (ptr),y
        ldx draw_rev
        cpx #2
        bne @rev
        cmp #32
        beq @next
@rev:   cpx #1
        bne @put
        ora #(1 << 7)           ; 128, highlight bar
@put:   sta (cptr),y
        lda cptr + 1
        pha
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        lda draw_ink
        sta (cptr),y
        pla
        sta cptr + 1
@next:  iny
        cpy draw_len
        bne @c
        rts

; draw_items: each menu row, reverse when it is menu_sel.
draw_items:
        lda #0
        sta draw_i
@next:  lda draw_i
        cmp menu_count
        beq @done
        tay
        lda menu_lo,y
        sta ptr
        lda menu_hi,y
        sta ptr + 1
        lda menu_len,y
        sta draw_len
        lda menu_row,y
        sta draw_row
        lda menu_col,y
        sta draw_col
        lda #0
        sta draw_rev
        lda #COL_MENU
        sta draw_ink
        cpy menu_sel
        bne @draw
        lda #1
        sta draw_rev
        lda #COL_MENU_HI
        sta draw_ink
@draw:  jsr draw_text
        inc draw_i
        jmp @next
@done:  lda screen_id
        cmp #SCR_SETTINGS
        bne @out
        jmp mark_layout
@out:   rts

; draw_back_hint: "SHIFT+B = BACK" on the bottom row (plain B also works there).
; draw_back_row: the same line on the row in A.
; draw_stop_hint / draw_stop_row: the same string on a typing screen. It
; draws the same cells the same way, so it is draw_back_hint itself.
; Meteor's own hint already owns the bottom row, so it passes the row above.
draw_back_hint:
        lda #BACK_HINT_ROW
draw_back_row:
draw_stop_row:
        sta draw_row
        lda #<ui_back_hint
        sta ptr
        lda #>ui_back_hint
        sta ptr + 1
        lda #BACK_HINT_COL
        sta draw_col
        lda #BACK_HINT_LEN
        sta draw_len
draw_hint_ink:
        lda #COL_HINT
        sta draw_ink
        lda #0
        sta draw_rev
draw_hint_tail:
        jmp draw_text
draw_stop_hint = draw_back_hint

; draw_z4_hint: the zone 4 back string at draw_row and draw_col, which
; the caller sets. Both B forms type a B there, so the hint names
; RUN/STOP instead. It does not move the shared string.
draw_z4_hint:
        lda #<ui_z4_hint
        sta ptr
        lda #>ui_z4_hint
        sta ptr + 1
        lda #Z4_HINT_LEN
        sta draw_len
        jmp draw_hint_ink

; mark_layout: a check beside the saved layout. The highlight bar is
; the row you are about to pick, and it can sit on the other row.
mark_layout:
        lda #MENU_ITEM0_ROW
        ldx layout_mode
        bne @c64
        jsr mark_on
        lda #MENU_ITEM1_ROW
        jmp mark_off
@c64:   jsr mark_off
        lda #MENU_ITEM1_ROW
        jmp mark_on

; mark_on / mark_off: A is the row. The mark is not reversed.
mark_on:
        jsr mark_ptr
        lda #CHECK_CH
        ldy #0
        sta (cptr),y
        lda #COL_MARK
        jmp mark_ink

mark_off:
        jsr mark_ptr
        lda #$20
        ldy #0
        sta (cptr),y
        lda #COL_MENU
        jmp mark_ink

mark_ink:
        pha
        lda cptr + 1
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        pla
        ldy #0
        sta (cptr),y
        rts

; mark_ptr: cptr points at the marker cell of the row in A.
mark_ptr:
        jsr row_addr
        lda cptr
        clc
        adc #MARK_COL
        sta cptr
        bcc @nc
        inc cptr + 1
@nc:    rts

; flush_queue: drop events that belonged to the screen we just left.
; The map music is the one sound tied to a screen: any other screen
; stops it, so a hop or a zone switch, which stay on the map, do not.
flush_queue:
        sei
        lda q_w
        sta q_r
        cli
        lda screen_id
        cmp #SCR_MAP
        beq @out
        jsr music_stop
@out:   rts

show_title:
        jsr screen_off
        jsr face_main
        jsr clear_display
        lda #<ui_title
        sta ptr
        lda #>ui_title
        sta ptr + 1
        lda #TITLE_NAME_ROW
        sta draw_row
        lda #TITLE_NAME_COL
        sta draw_col
        lda #TITLE_NAME_LEN
        sta draw_len
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #<ui_press
        sta ptr
        lda #>ui_press
        sta ptr + 1
        lda #TITLE_HINT_ROW
        sta draw_row
        lda #TITLE_HINT_COL
        sta draw_col
        lda #TITLE_HINT_LEN
        sta draw_len
        lda #COL_HINT
        sta draw_ink
        jsr draw_text
        lda #0
        sta menu_count
        lda #SCR_TITLE
        sta screen_id
        jsr screen_on
        jmp flush_queue

show_menu:
        jsr screen_off
        jsr face_main
        jsr clear_display
        lda #<ui_title
        sta ptr
        lda #>ui_title
        sta ptr + 1
        lda #MENU_TITLE_ROW
        sta draw_row
        lda #MENU_TITLE_COL
        sta draw_col
        lda #TITLE_NAME_LEN
        sta draw_len
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #4
        sta menu_count
        lda #0
        sta menu_sel
        lda #<ui_start
        sta menu_lo
        lda #>ui_start
        sta menu_hi
        lda #MENU_START_LEN
        sta menu_len
        lda #MENU_ITEM0_ROW
        sta menu_row
        lda #MENU_ITEM_COL
        sta menu_col
        lda #<ui_settings
        sta menu_lo + 1
        lda #>ui_settings
        sta menu_hi + 1
        lda #MENU_SET_LEN
        sta menu_len + 1
        lda #MENU_ITEM1_ROW
        sta menu_row + 1
        lda #MENU_ITEM_COL
        sta menu_col + 1
        lda #<ui_print
        sta menu_lo + 2
        lda #>ui_print
        sta menu_hi + 2
        lda #MENU_PRINT_LEN
        sta menu_len + 2
        lda #MENU_ITEM2_ROW
        sta menu_row + 2
        lda #MENU_ITEM_COL
        sta menu_col + 2
        lda #<ui_back
        sta menu_lo + 3
        lda #>ui_back
        sta menu_hi + 3
        lda #SET_BACK_LEN
        sta menu_len + 3
        lda #MENU_ITEM3_ROW
        sta menu_row + 3
        lda #MENU_ITEM_COL
        sta menu_col + 3
        lda #SCR_MENU
        sta screen_id
        jsr draw_items
        jsr draw_back_hint
        jsr screen_on
        jmp flush_queue

show_settings:
        jsr screen_off
        jsr face_main
        jsr clear_display
        lda #<ui_set_name
        sta ptr
        lda #>ui_set_name
        sta ptr + 1
        lda #MENU_TITLE_ROW
        sta draw_row
        lda #16                 ; (40 - 8) / 2
        sta draw_col
        lda #8
        sta draw_len
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #4
        sta menu_count
        lda layout_mode
        sta menu_sel
        lda #<ui_pc
        sta menu_lo
        lda #>ui_pc
        sta menu_hi
        lda #SET_PC_LEN
        sta menu_len
        lda #MENU_ITEM0_ROW
        sta menu_row
        lda #MENU_ITEM_COL
        sta menu_col
        lda #<ui_c64
        sta menu_lo + 1
        lda #>ui_c64
        sta menu_hi + 1
        lda #SET_C64_LEN
        sta menu_len + 1
        lda #MENU_ITEM1_ROW
        sta menu_row + 1
        lda #MENU_ITEM_COL
        sta menu_col + 1
        lda #<ui_snd_on
        sta menu_lo + 2
        lda #>ui_snd_on
        sta menu_hi + 2
        lda sound_on
        bne @snd_len
        lda #<ui_snd_off
        sta menu_lo + 2
        lda #>ui_snd_off
        sta menu_hi + 2
@snd_len:
        lda #SET_SND_LEN
        sta menu_len + 2
        lda #MENU_ITEM2_ROW
        sta menu_row + 2
        lda #MENU_ITEM_COL
        sta menu_col + 2
        lda #<ui_back
        sta menu_lo + 3
        lda #>ui_back
        sta menu_hi + 3
        lda #SET_BACK_LEN
        sta menu_len + 3
        lda #MENU_ITEM3_ROW
        sta menu_row + 3
        lda #MENU_ITEM_COL
        sta menu_col + 3
        lda #SCR_SETTINGS
        sta screen_id
        jsr draw_items
        jsr draw_back_hint
        jsr screen_on
        jmp flush_queue

; show_role: who is at the keyboard. Student goes on to who's typing,
; teacher waits for the teacher screen.
show_role:
        jsr screen_off
        jsr face_main
        jsr clear_display
        lda #<ui_who_you
        sta ptr
        lda #>ui_who_you
        sta ptr + 1
        lda #MENU_TITLE_ROW
        sta draw_row
        lda #ROLE_TITLE_COL
        sta draw_col
        lda #ROLE_TITLE_LEN
        sta draw_len
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #3
        sta menu_count
        lda #0
        sta menu_sel
        lda #<ui_student
        sta menu_lo
        lda #>ui_student
        sta menu_hi
        lda #ROLE_STUDENT_LEN
        sta menu_len
        lda #MENU_ITEM0_ROW
        sta menu_row
        lda #MENU_ITEM_COL
        sta menu_col
        lda #<ui_teacher
        sta menu_lo + 1
        lda #>ui_teacher
        sta menu_hi + 1
        lda #ROLE_TEACHER_LEN
        sta menu_len + 1
        lda #MENU_ITEM1_ROW
        sta menu_row + 1
        lda #MENU_ITEM_COL
        sta menu_col + 1
        lda #<ui_back
        sta menu_lo + 2
        lda #>ui_back
        sta menu_hi + 2
        lda #SET_BACK_LEN
        sta menu_len + 2
        lda #MENU_ITEM2_ROW
        sta menu_row + 2
        lda #MENU_ITEM_COL
        sta menu_col + 2
        lda #SCR_ROLE
        sta screen_id
        jsr draw_items
        jsr draw_back_hint
        jsr screen_on
        jmp flush_queue

; role_teacher: load the teacher module, then hand over to it.
role_teacher:
        jsr load_teach
        jmp teach_start

; load_teach: unpack the TEACH module if it is not already resident.
; The raster IRQ is off across KERNAL LOAD, the quiet-bus shape of
; load_zone. $C003 is the loader's jump slot.
load_teach:
        lda teach_loaded
        bne @out
        jsr disk_show
        jsr iec_off
        ldx #MOD_TEACH
        jsr LOAD_MODULE
        sei
        lda #1
        sta teach_loaded
        jmp iec_on
@out:   rts

; show_type: the stage-1 lesson picture. BACK returns to the menu.
; Entering again copies the blank picture, so a previous attempt is gone.
show_type:
        jsr screen_off
        jsr face_main
        jsr copy_screen
        jsr copy_color
        lda #0
        sta cur_r
        sta cur_c
        jsr draw_status
        jsr draw_legends
        jsr draw_cursor
        lda #SCR_TYPE
        sta screen_id
        jsr draw_back_hint
        jsr screen_on
        jmp flush_queue

; nav_event: A is an event and the current screen is not the typer.
; The map has its own handler. Menus use the list below.
nav_event:
        ldx screen_id
        cpx #SCR_MAP
        bne @nav
        jmp map_event
@nav:   cmp #EV_UP
        bne @nd
        jmp nav_up
@nd:    cmp #EV_DOWN
        bne @nok
        jmp nav_down
@nok:   cmp #EV_OK
        bne @nclick
        jmp nav_ok
@nclick:
        cmp #EV_CLICK
        bne @npoint
        jmp nav_click
@npoint:
        cmp #EV_POINT
        bne @nback
        jmp nav_point
@nback: cmp #EV_BACK
        bne @ignore
        jmp nav_back
@ignore:
        rts

nav_up:
        lda menu_count
        beq @out
        lda menu_sel
        beq @out
        dec menu_sel
        jmp draw_items
@out:   rts

nav_down:
        lda menu_count
        beq @out
        lda menu_sel
        clc
        adc #1
        cmp menu_count
        bcs @out
        sta menu_sel
        jmp draw_items
@out:   rts

nav_ok:
        lda screen_id
        cmp #SCR_TITLE
        beq @role
        jmp activate
@role:  jmp show_role

nav_click:
        lda screen_id
        cmp #SCR_TITLE
        bne @item
        jmp show_role
@item:  jsr nav_point           ; a still pointer is the pick too
        jsr pointer_on_sel
        bcc @out
        jmp activate
@out:   rts

; pointer_on_sel: carry set when the pointer cell sits on menu_sel.
pointer_on_sel:
        ldx menu_sel
        lda mouse_row
        cmp menu_row,x
        bne @no
        lda mouse_col
        cmp menu_col,x
        bcc @no
        sec
        sbc menu_col,x
        cmp #MENU_HIT_W
        bcs @no
        sec
        rts
@no:    clc
        rts

nav_point:
        lda menu_count
        beq @out
; Two items can share a row (the review's Print report and Reset scores).
; Scan from the last item down to the first so the item starting furthest
; right on the row wins the hit test.
        sec
        sbc #1
        tax
@l:     lda mouse_row
        cmp menu_row,x
        bne @next
        lda mouse_col
        cmp menu_col,x
        bcc @next
        sec
        sbc menu_col,x
        cmp #MENU_HIT_W
        bcs @next
        cpx menu_sel
        beq @out
        stx menu_sel
        jmp draw_items
@next:  dex
        bpl @l
@out:   rts

nav_back:
        lda screen_id
        cmp #SCR_ROLE
        bne @menu
        jmp show_title
@menu:  cmp #SCR_MENU
        bne @set
        jmp show_who
@set:   cmp #SCR_SETTINGS
        bne @who
        jmp show_menu
@who:   cmp #SCR_WHO
        bne @name
        jmp show_role
@name:  cmp #SCR_NAME
        bne @pw
        jmp show_who
@pw:    cmp #SCR_PW
        bne @review
        jmp pw_back
@review: cmp #SCR_REVIEW
        bne @tlist
        jmp show_tlist
@tlist: cmp #SCR_TLIST
        bne @thome
        jmp show_thome
 @thome: cmp #SCR_THOME
         bne @rzon
         jmp teach_logout
 @rzon:  cmp #SCR_RZONE
         bne @rsto
         jmp show_review
 @rsto:  cmp #SCR_RSTOP
         bne @ract
         jmp show_rzone
 @ract:  cmp #SCR_RACT
         bne @rcon
         jmp show_rstop
 @rcon:  cmp #SCR_RCONF
         bne @map
         jmp show_ract
 @map:   cmp #SCR_MAP
         bne @away
         jmp leave_map
@away:  cmp #SCR_TUNNEL
        beq @stay
        cmp #SCR_GAME
        beq @stay
        cmp #SCR_GATE
        beq @stay
        cmp #SCR_RESULT
        bne @out
        jmp lesson_commit
@stay:  jmp show_map
@out:   rts

; activate: Return, or a click that landed on the highlight.
activate:
        lda screen_id
        cmp #SCR_ROLE
        bne @thome
        lda menu_sel
        beq @student
        cmp #1
        bne @roleback
        jmp role_teacher
@student:
        jmp show_who
@roleback:
        jmp show_title
@thome: cmp #SCR_THOME
        bne @pw
        jmp thome_pick
@pw:    cmp #SCR_PW
        bne @menu
        lda menu_sel
        beq @pw_submit
        jmp pw_back
@pw_submit:
        jmp pw_submit
@menu:  cmp #SCR_MENU
        bne @set
        lda menu_sel
        beq @map
        cmp #1
        bne @print
        jmp show_settings
@print: cmp #2
        bne @menuback
        jmp print_card
@menuback:
        jmp show_who
@map:   jmp enter_map
@set:   cmp #SCR_SETTINGS
        bne @who
        lda menu_sel
        cmp #3
        bne @snd
        jmp show_menu
@snd:   cmp #2
        bne @lay
        lda sound_on
        eor #1                  ; Z set means the new value is 0
        sta sound_on
        beq @snd_off
        lda #<ui_snd_on
        sta menu_lo + 2
        lda #>ui_snd_on
        sta menu_hi + 2
        jmp @snd_save
@snd_off:
        lda #<ui_snd_off
        sta menu_lo + 2
        lda #>ui_snd_off
        sta menu_hi + 2
@snd_save:
        jsr stu_save            ; no-op with no student
        jsr draw_items
        jmp disk_msg
@lay:   sta layout_mode
        sta prog_layout
        jsr stu_save
        lda #3                  ; park the bar on Back
        sta menu_sel
        jsr draw_items
        jmp disk_msg
@who:   cmp #SCR_WHO
        bne @tun
        jmp who_pick
@tun:   cmp #SCR_TUNNEL
        bne @res
        jmp tunnel_go
@res:   cmp #SCR_RESULT
        bne @tlist
        jmp lesson_commit
@tlist: cmp #SCR_TLIST
        bne @review
        jmp tlist_pick
 @review: cmp #SCR_REVIEW
         bne @rzona
         jmp review_pick
 @rzona: cmp #SCR_RZONE
         bne @rstoa
         jmp rzone_pick
 @rstoa: cmp #SCR_RSTOP
         bne @racta
         jmp rstop_pick
 @racta: cmp #SCR_RACT
         bne @rcona
         jmp ract_pick
 @rcona: cmp #SCR_RCONF
         bne @out
         jmp rconf_pick
 @out:   rts
