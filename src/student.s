; Students on disk. Included from main.s.
;
; The directory is the class list. One SEQ file per student, suffix
; .TS, 272 bytes (two 1541 blocks). The layout is STU_VER in constants.
; v1 files (271 bytes) still read: they carry no sound flag, which
; reads as on, and save back as v2.
; Safe save writes NAME.TN, scratches NAME.TS, then renames. It never
; sends @0:. On the way in, a .TN with no matching .TS is renamed.
; The raster IRQ is off across every IEC call: the scan writes $DC00,
; and the serial bus uses that port too.

.segment "BSS"

best_wpm:       .res 64
best_acc:       .res 64
stu_keys:       .res 64
sessions:       .res 2
sound_on:       .res 1          ; key sounds, 1 on; file index 271
stu_name:       .res STU_NAME_MAX
name_len:       .res 1
stu_on:         .res 1
stu_n:          .res 1
stu_len:        .res STU_SLOTS
stu_names:      .res STU_SLOTS * STU_NAME_MAX
; Paging: skip is the .TS names on earlier pages (page * STU_SLOTS),
; seen counts .TS names in the current directory pass, more is set
; when a .TS exists past this page.
stu_skip:       .res 1
stu_seen:       .res 1
stu_more:       .res 1
dir_name:       .res 16
dir_len:        .res 1
dir_quo:        .res 1
stu_file:       .res 36
stu_i:          .res 2
stu_end:        .res 2          ; file size bound for file_more
disk_err:       .res 1
disk_code:      .res 1
pend_name:      .res STU_NAME_MAX
pend_len:       .res 1
pend_on:        .res 1
cmd_len:        .res 1
scan_n:         .res 1
dos_dig:        .res 1
flop_hold:      .res 1          ; test: leave sprite 2 on after the access
flop_seen:      .res 1          ; latched when the icon was shown
dir_ok:         .res 1          ; 1 = roster RAM matches the disk names

.segment "RODATA"

who_title:      .byte "WHO'S TYPING?"
who_new:        .byte "New student"
who_more:       .byte "More..."
who_first:      .byte "First page"
name_hint:      .byte "LETTERS DIGITS SPACE ."
msg_protect:    .byte "WRITE PROTECT"
msg_full:       .byte "DISK FULL"
msg_nodisk:     .byte "NO DISK"
msg_error:      .byte "DISK ERROR"
msg_need:       .byte "NEED A NAME"
msg_taken:      .byte "THAT NAME IS TAKEN"
dir_dollar:     .byte "$"

.segment "CODE"

SETLFS  = $FFBA
SETNAM  = $FFBD
OPEN    = $FFC0
CLOSE   = $FFC3
CHKIN   = $FFC6
CHKOUT  = $FFC9
CLRCHN  = $FFCC
CHRIN   = $FFCF
CHROUT  = $FFD2
READST  = $FFB7

; iec_off: the keyboard scan must not touch $DC00 during a transfer.
; The held matrix is copied first. KERNAL leaves $DC00 looking
; already down, which would swallow the next Return.
iec_off:
        lda #0
        sta $d01a
        sei
        ldx #0
@snap:  lda matrix_held,x
        sta KEY_SNAP,x
        inx
        cpx #8
        bne @snap
        rts

; iec_on: KERNAL LOAD and OPEN rewrite the VIC bank. Put it back,
; restore the matrix from before the bus, then let the raster IRQ
; run again. The floppy goes away with it. A key that was already
; down stays "already held", so the Return that started this access
; does not fire again. A key that went down during the icon and is
; still down becomes one edge after the two-frame debounce.
iec_on:
        jsr disk_hide
        jsr restore_vic
        ldx #0
@rest:  lda KEY_SNAP,x
        sta matrix_now,x
        sta matrix_prev,x
        sta matrix_held,x
        sta matrix_old,x
        lda #0
        sta matrix_edge,x
        inx
        cpx #8
        bne @rest
        lda #$ff
        sta $d019
        lda #(1 << 0)           ; 1, raster IRQ
        sta $d01a
        cli
        rts

; iec_close: drop whichever channels this attempt opened.
iec_close:
        jsr CLRCHN
        lda #LFN_DATA
        jsr CLOSE
        lda #LFN_DIR
        jsr CLOSE
        lda #LFN_CMD
        jsr CLOSE
        rts

; disk_show: sprite 2 on, bottom right, before the first byte.
; Hires, so the traveller's multicolor registers are left alone.
disk_show:
        lda #1
        sta FLOP_FLAG
        sta flop_seen
        lda #0
        sta FLOP_COUNT
        lda $d01c
        and #$fb                ; clear (1 << 2), hires floppy
        sta $d01c
        lda #COL_FLOP
        sta $d029
        lda #FLOP_SLOT
        sta SCREEN + $03FA
        lda #<FLOP_X
        sta $d004
        lda #FLOP_Y
        sta $d005
        lda $d010
        ora #(1 << 2)           ; 4, sprite 2 X bit 8
        sta $d010
        lda $d015
        ora #(1 << 2)           ; 4, sprite 2 on
        sta $d015
        rts

; disk_hide: sprite 2 off. flop_hold leaves it on so a test can see it.
disk_hide:
        lda #0
        sta FLOP_FLAG
        lda flop_hold
        bne @stay
        lda $d015
        and #$fb                ; clear (1 << 2)
        sta $d015
        rts
@stay:  lda $d015
        ora #(1 << 2)           ; 4, still on
        sta $d015
        rts

; flop_tick: flip sprite 2 every 32 bytes. A, X, and Y come back.
; The VIC bank is put back on every byte. Serial bits of $DD00 stay.
flop_tick:
        pha
        lda $dd00
        and #$fc
        ora #VIC_BANK_BITS      ; 1, bank 2
        sta $dd00
        lda FLOP_FLAG
        beq @out
        inc FLOP_COUNT
        lda FLOP_COUNT
        and #FLOP_MASK          ; 31
        bne @out
        lda $d015
        eor #(1 << 2)           ; 4, sprite 2
        sta $d015
@out:   pla
        rts

; chrin_io / chrout_io: one transferred byte, then a floppy tick.
chrin_io:
        jsr CHRIN
        jmp flop_tick

chrout_io:
        jsr CHROUT
        jmp flop_tick

; stu_ptr: stu_i (A low, X high) selects one file byte.
; 0-76 are prog_ver through prog_stars. 77-271 are the best block.
; X is kept. The high byte is only 0 or 1.
stu_ptr:
        cpx #0
        bne @hi
        cmp #STU_HDR
        bcs @best
        clc
        adc #<prog_ver
        sta ptr
        lda #>prog_ver
        adc #0
        sta ptr + 1
        rts
@best:  sec
        sbc #STU_HDR
        clc
        adc #<best_wpm
        sta ptr
        lda #>best_wpm
        adc #0
        sta ptr + 1
        rts
@hi:    clc
        adc #179                ; 256 - 77, so index 256 is best_wpm+179
        adc #<best_wpm
        sta ptr
        lda #>best_wpm
        adc #0
        sta ptr + 1
        rts

; file_more: carry set while stu_i still names a byte of the file.
; stu_end is the bound: 271 for a v1 read, 272 for v2.
file_more:
        lda stu_i + 1
        cmp stu_end + 1
        bcc @yes
        bne @no
        lda stu_i
        cmp stu_end
        bcc @yes
@no:    clc
        rts
@yes:   sec
        rts

; times12: A becomes X * 12. X is kept. Used for the name table.
times12:
        txa
        asl
        asl
        sta dos_dig
        asl
        clc
        adc dos_dig
        rts

; sync_keys: the live totals follow the file, and this attempt starts
; from a clear key_now so a later commit does not add the old errors.
sync_keys:
        ldx #0
@c:     lda stu_keys,x
        sta key_all,x
        lda #0
        sta key_now,x
        inx
        cpx #KEY_ERR_N
        bne @c
        rts

; stu_fresh: a new student starts where a boot with no file would.
; The name already in stu_name is kept.
stu_fresh:
        ldx #0
        lda #0
@z:     sta best_wpm,x
        inx
        cpx #194                ; best_wpm through sessions
        bne @z
        ldx #0
@p:     sta prog_passed,x
        inx
        cpx #8
        bne @p
        ldx #0
@s:     sta prog_stars,x
        inx
        cpx #KEY_ERR_N
        bne @s
        lda #STU_VER
        sta prog_ver
        lda #0
        sta prog_layout
        sta layout_mode
        sta sess_n
        jsr clear_sess
        lda #1
        sta prog_zone
        sta stu_on
        sta sound_on
        lda #(1 << 0)           ; 1, zone 1 is open
        sta prog_open
        lda #NODE_NONE
        sta prog_node
        jmp sync_keys

; stu_note: fold this attempt into the file image. Called before the
; zone advances, while the map that holds NODE_PASS is still resident.
; Sessions count the commit, not an abort. Bests keep the higher
; score. The speed compared here is gross WPM.
stu_note:
        lda stu_on
        bne @go
        rts
@go:    lda sessions
        cmp #$ff
        bne @inc
        lda sessions + 1
        cmp #$ff
        beq @keys
@inc:   inc sessions
        bne @keys
        inc sessions + 1
@keys:  ldx #0
@k:     lda stu_keys,x
        clc
        adc key_now,x
        bcc @fit
        lda #$ff
@fit:   sta stu_keys,x
        inx
        cpx #KEY_ERR_N
        bne @k
        jsr clear_now
        ldx map_node
        jsr node_addr
        ldy #NODE_PASS
        lda (ptr),y
        cmp #NODE_NONE
        beq @out
        sta draw_i
        lda sess_zone
        beq @out
        sec
        sbc #1
        cmp #ZONE_MAX
        bcs @out
        asl
        asl
        asl                     ; (zone - 1) * 8
        clc
        adc draw_i
        bcs @out
        cmp #KEY_ERR_N
        bcs @out
        tax
        ldy sess_n
        beq @best
        dey
        lda best_wpm,x
        sta sess_prior,y
@best:  lda sess_gross
        cmp best_wpm,x
        bcc @acc
        beq @acc
        sta best_wpm,x
@acc:   lda sess_acc
        cmp best_acc,x
        bcc @out
        beq @out
        sta best_acc,x
@out:   rts

; disk_fail: disk_code is on screen and carry is set for the caller.
; The roster may be stale, so the next who's-typing reads the directory.
disk_fail:
        lda #0
        sta dir_ok
        lda disk_code
        bne @have
        lda #DOS_NODISK
@have:  sta disk_err
        jsr iec_close
        jsr iec_on
        sec
        rts

; stu_save: nothing to do until a student has been chosen.
; Carry clear on success. The drive sees S0:, then a SEQ write,
; then S0: of the old file, then R0:new=old.
stu_save:
        lda stu_on
        bne @go
        clc
        rts
@go:    jsr disk_show
        jsr iec_off
        jsr cmd_open
        bcs @bad
        lda #'N'
        jsr build_scratch
        jsr scratch_ok
        bcs @bad
        jsr build_write
        jsr write_body
        bcs @bad
        lda #'S'
        jsr build_scratch
        jsr scratch_ok
        bcs @bad
        jsr build_rename
        jsr send_cmd
        lda disk_code
        bne @bad
        lda #0
        sta disk_err
        jsr iec_close
        jsr iec_on
        clc
        rts
@bad:   jmp disk_fail

; stu_catalog: fill the roster and rename the first orphan .TN.
; Eight passes cover eight leftovers. A failed rename stops the loop,
; except DOS 63 (file exists): that .TN's .TS sits on another page, so
; the stale copy is left behind for its next save to scratch. A second
; visit skips the directory when dir_ok is set. A new name or a disk
; error clears that flag.
stu_catalog:
        lda dir_ok
        beq @read
        lda #0
        sta disk_err
        clc
        rts
@read:  lda #0
        sta disk_err
        sta scan_n
        jsr disk_show
        jsr iec_off
        jsr cmd_open
        bcs @bad
@again: jsr dir_collect
        bcs @bad
        lda pend_on
        beq @done
        lda scan_n
        cmp #8
        bcs @done
        inc scan_n
        jsr rename_pend
        bcc @againok
        lda disk_code
        cmp #DOS_EXISTS
        beq @done           ; .TS on another page: leave the stale .TN
        jmp @bad
@againok:
        jmp @again
@done:  lda #0
        sta disk_err
        lda #1
        sta dir_ok
        jsr iec_close
        jsr iec_on
        clc
        rts
@bad:   jmp disk_fail

; stu_load: the highlighted roster name. A bad version does not
; replace the RAM record.
stu_load:
        jsr copy_sel
        jsr disk_show
        jsr iec_off
        jsr cmd_open
        bcs @bad
        jsr build_read
        jsr open_data
        bcs @bad
        ldx #LFN_DATA
        jsr CHKIN
        jsr read_body
        php
        jsr CLRCHN
        lda #LFN_DATA
        jsr CLOSE
        plp
        bcs @bad
        lda #0
        sta disk_err
        lda #1
        sta stu_on
        lda #0
        sta sess_n
        jsr clear_sess
        lda prog_layout
        sta layout_mode
        jsr sync_keys
        jsr iec_close
        jsr iec_on
        clc
        rts
@bad:   jmp disk_fail

; cmd_open: channel 15, no command yet. The DOS banner (73) is OK.
cmd_open:
        lda #LFN_CMD
        ldx #DISK_DEV
        ldy #LFN_CMD
        jsr SETLFS
        lda #0
        jsr SETNAM
        jsr OPEN
        jsr READST
        and #((1 << 7) | (1 << 1)) ; 130, no device or a timeout
        beq @banner
        lda #DOS_NODISK
        sta disk_code
        sec
        rts
@banner:
        jsr read_status
        lda disk_code
        beq @ok
        sec
        rts
@ok:    clc
        rts

; read_status: two PETSCII digits, then throw the rest away through CR.
; 73, the power-up banner, counts as success.
read_status:
        ldx #LFN_CMD
        jsr CHKIN
        jsr READST
        and #((1 << 7) | (1 << 1)) ; 130, no device or a timeout
        beq @digits
        lda #DOS_NODISK
        sta disk_code
        jsr CLRCHN
        rts
@digits:
        jsr chrin_io
        sec
        sbc #$30
        sta dos_dig
        jsr chrin_io
        sec
        sbc #$30
        sta disk_code
        lda dos_dig
        asl
        sta dos_dig
        asl
        asl
        clc
        adc dos_dig
        clc
        adc disk_code
        sta disk_code
        ldx #0
@eat:   jsr READST
        and #(1 << 6)           ; 64, end of the status line
        bne @done
        jsr chrin_io
        cmp #$0d
        beq @done
        inx
        cpx #40
        bne @eat
@done:  jsr CLRCHN
        lda disk_code
        cmp #DOS_BANNER
        bne @keep
        lda #0
        sta disk_code
@keep:  lda disk_code
        rts

; send_cmd: stu_file holds the bytes. No CR; UNLISTEN ends the line.
send_cmd:
        ldx #LFN_CMD
        jsr CHKOUT
        ldy #0
@s:     cpy cmd_len
        beq @end
        lda stu_file,y
        jsr chrout_io
        iny
        bne @s
@end:   jsr CLRCHN
        jmp read_status

; scratch_ok: 00, 01 FILES SCRATCHED, and 62 FILE NOT FOUND are fine.
scratch_ok:
        jsr send_cmd
        lda disk_code
        beq @yes
        cmp #1
        beq @yes
        cmp #DOS_MISSING
        beq @yes
        sec
        rts
@yes:   clc
        rts

; append_name / append_pend: Y is the next free column in stu_file.
append_name:
        ldx #0
@c:     cpx name_len
        beq @out
        lda stu_name,x
        sta stu_file,y
        iny
        inx
        bne @c
@out:   rts

append_pend:
        ldx #0
@c:     cpx pend_len
        beq @out
        lda pend_name,x
        sta stu_file,y
        iny
        inx
        bne @c
@out:   rts

; append_dot_t: the caller supplies the last letter, S or N.
append_dot_t:
        lda #'.'
        sta stu_file,y
        iny
        lda #'T'
        sta stu_file,y
        iny
        rts

; build_scratch: A is 'S' or 'N'. Command is S0:NAME.T?
build_scratch:
        pha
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
        jsr append_name
        jsr append_dot_t
        pla
        sta stu_file,y
        iny
        sty cmd_len
        rts

; build_write: 0:NAME.TN,S,W on secondary 2. The suffix makes it SEQ.
build_write:
        ldy #0
        lda #'0'
        sta stu_file,y
        iny
        lda #':'
        sta stu_file,y
        iny
        jsr append_name
        jsr append_dot_t
        lda #'N'
        sta stu_file,y
        iny
        lda #','
        sta stu_file,y
        iny
        lda #'S'
        sta stu_file,y
        iny
        lda #','
        sta stu_file,y
        iny
        lda #'W'
        sta stu_file,y
        iny
        sty cmd_len
        rts

; build_read: 0:NAME.TS,S,R
build_read:
        ldy #0
        lda #'0'
        sta stu_file,y
        iny
        lda #':'
        sta stu_file,y
        iny
        jsr append_name
        jsr append_dot_t
        lda #'S'
        sta stu_file,y
        iny
        lda #','
        sta stu_file,y
        iny
        lda #'S'
        sta stu_file,y
        iny
        lda #','
        sta stu_file,y
        iny
        lda #'R'
        sta stu_file,y
        iny
        sty cmd_len
        rts

; build_rename: R0:NAME.TS=NAME.TN
build_rename:
        ldy #0
        lda #'R'
        sta stu_file,y
        iny
        lda #'0'
        sta stu_file,y
        iny
        lda #':'
        sta stu_file,y
        iny
        jsr append_name
        jsr append_dot_t
        lda #'S'
        sta stu_file,y
        iny
        lda #'='
        sta stu_file,y
        iny
        jsr append_name
        jsr append_dot_t
        lda #'N'
        sta stu_file,y
        iny
        sty cmd_len
        rts

; rename_pend: the orphan remembered by the last full scan.
rename_pend:
        ldy #0
        lda #'R'
        sta stu_file,y
        iny
        lda #'0'
        sta stu_file,y
        iny
        lda #':'
        sta stu_file,y
        iny
        jsr append_pend
        jsr append_dot_t
        lda #'S'
        sta stu_file,y
        iny
        lda #'='
        sta stu_file,y
        iny
        jsr append_pend
        jsr append_dot_t
        lda #'N'
        sta stu_file,y
        iny
        sty cmd_len
        jsr send_cmd
        lda disk_code
        beq @ok
        sec
        rts
@ok:    clc
        rts

; open_data: stu_file is the filename. Status 00 means the channel is up.
open_data:
        lda #LFN_DATA
        ldx #DISK_DEV
        ldy #SA_DATA
        jsr SETLFS
        lda cmd_len
        ldx #<stu_file
        ldy #>stu_file
        jsr SETNAM
        jsr OPEN
        jsr read_status
        lda disk_code
        beq @ok
        sec
        rts
@ok:    clc
        rts

; write_body: STU_SIZE bytes, then close so the drive flushes the
; buffer. RAM prog_ver is byte 0, so a v1 load saves back as v2.
write_body:
        jsr open_data
        bcs @out
        ldx #LFN_DATA
        jsr CHKOUT
        lda #<STU_SIZE
        sta stu_end
        lda #>STU_SIZE
        sta stu_end + 1
        lda #0
        sta stu_i
        sta stu_i + 1
@w:     jsr file_more
        bcc @closed
        lda stu_i
        ldx stu_i + 1
        jsr stu_ptr
        ldy #0
        lda (ptr),y
        jsr chrout_io
        jsr READST
        bne @io
        inc stu_i
        bne @w
        inc stu_i + 1
        jmp @w
@io:    lda #DOS_NODISK
        sta disk_code
@closed:
        jsr CLRCHN
        lda #LFN_DATA
        jsr CLOSE
        jsr read_status
        lda disk_code
        beq @ok
        sec
        rts
@ok:    clc
@out:   rts

; read_body: version first. v1 (271 bytes, no sound flag) reads with
; sound on and saves back as v2. Any other version leaves RAM alone.
read_body:
        jsr chrin_io
        cmp #STU_VER
        beq @v2
        cmp #STU_VER_V1
        beq @v1
        jmp @bad
@v1:    pha
        lda #1
        sta sound_on
        pla
        lda #<STU_SIZE_V1
        sta stu_end
        lda #>STU_SIZE_V1
        sta stu_end + 1
        jmp @ver
@v2:    lda #<STU_SIZE
        sta stu_end
        lda #>STU_SIZE
        sta stu_end + 1
@ver:   sta prog_ver
        lda #1
        sta stu_i
        lda #0
        sta stu_i + 1
@r:     jsr file_more
        bcc @done
        jsr READST
        and #(1 << 6)           ; 64, short file
        bne @short
        jsr chrin_io
        pha
        lda stu_i
        ldx stu_i + 1
        jsr stu_ptr
        ldy #0
        pla
        sta (ptr),y
        inc stu_i
        bne @r
        inc stu_i + 1
        jmp @r
@short: lda #1
        sta disk_code
        sec
        rts
@done:  lda #STU_VER
        sta prog_ver            ; a v1 load is kept as v2 from here
        lda sound_on
        beq @off
        lda #1
@off:   sta sound_on
        ; A student who passed every Top Ridge stop before Sand Dunes
        ; existed gets it opened, once. The record keeps its size and
        ; version; the tunnel menu reads the new bit like any other.
        lda prog_passed + 1
        cmp #STOPS_SCORED
        bcc @z4
        lda prog_open
        and bit_tab + 2         ; bit 2, zone 3
        bne @z4
        lda prog_open           ; the AND test ate the old bits
        ora bit_tab + 2
        sta prog_open
        ; Snow Field follows the same rule: every Sand Dunes stop
        ; passed opens it once.
@z4:    lda prog_passed + 2
        cmp #STOPS_SCORED
        bcc @z5
        lda prog_open
        and bit_tab + 3         ; bit 3, zone 4
        bne @z5
        lda prog_open           ; the AND test ate the old bits
        ora bit_tab + 3
        sta prog_open
        ; Pine Lake follows the same rule: every Snow Field stop
        ; passed opens it once.
@z5:    lda prog_passed + 3
        cmp #STOPS_SCORED
        bcc @out
        lda prog_open
        and bit_tab + 4         ; bit 4, zone 5
        bne @out
        lda prog_open           ; the AND test ate the old bits
        ora bit_tab + 4
        sta prog_open
@out:   clc
        rts
@bad:   lda #1
        sta disk_code
        sec
        rts

; dir_collect: one pass of "$". .TS names fill the roster. The first
; .TN that no .TS in this same pass matches is remembered, including
; one that appears before its .TS and is cleared when that .TS arrives.
dir_collect:
        lda #0
        sta stu_n
        sta stu_seen
        sta stu_more
        sta pend_on
        sta stu_i
        lda #LFN_DIR
        ldx #DISK_DEV
        ldy #SA_DIR
        jsr SETLFS
        lda #1
        ldx #<dir_dollar
        ldy #>dir_dollar
        jsr SETNAM
        jsr OPEN
        jsr read_status
        lda disk_code
        beq @body
        sec
        rts
@body:  ldx #LFN_DIR
        jsr CHKIN
        jsr chrin_io
        jsr chrin_io
@line:  jsr READST
        and #(1 << 6)           ; 64, directory ended
        bne @end
        jsr chrin_io
        sta dos_dig
        jsr READST
        and #(1 << 6)           ; 64, directory ended
        bne @end
        jsr chrin_io
        ora dos_dig
        beq @end
        jsr chrin_io
        jsr chrin_io
        lda #0
        sta dir_len
        sta dir_quo
        lda #80
        sta cmd_len
@char:  dec cmd_len
        beq @eol
        jsr READST
        and #(1 << 6)           ; 64, stop on end
        bne @eol
        jsr chrin_io
        cmp #0
        beq @eol
        ldx dir_quo
        bne @in
        cmp #$22
        bne @char
        lda #1
        sta dir_quo
        jmp @char
@in:    cmp #$22
        beq @shut
        ldx dir_quo
        cpx #2
        beq @char
        ldx dir_len
        cpx #16
        bcs @char
        sta dir_name,x
        inc dir_len
        jmp @char
@shut:  lda #2
        sta dir_quo
        jmp @char
@eol:   jsr trim_name
        jsr consider
        inc stu_i
        beq @end
        jmp @line
@end:   jsr CLRCHN
        lda #LFN_DIR
        jsr CLOSE
        clc
        rts

; trim_name: directory quotes pad with $A0, and a short name may
; also carry spaces.
trim_name:
        ldx dir_len
        beq @out
@t:     lda dir_name - 1,x
        cmp #$a0
        beq @drop
        cmp #$20
        beq @drop
        stx dir_len
@out:   rts
@drop:  dex
        bne @t
        stx dir_len
        rts

; consider: base name is 1..12, then .TS or .TN. Anything else,
; including the disk header, is not a student. A .TS whose pass count
; is at or below stu_skip sits on an earlier page and is dropped; once
; this page is full, a further .TS only raises stu_more (it is not a
; name on this page).
consider:
        lda dir_len
        cmp #4
        bcc @out
        ldx dir_len
        dex
        lda dir_name,x
        sta dos_dig
        dex
        lda dir_name,x
        cmp #'T'
        bne @out
        dex
        lda dir_name,x
        cmp #'.'
        bne @out
        cpx #1
        bcc @out
        cpx #(STU_NAME_MAX + 1)
        bcs @out
        stx dir_len
        lda dos_dig
        cmp #'S'
        beq @ts
        cmp #'N'
        beq @tn
@out:   rts
@ts:    jsr pend_clear
        inc stu_seen
        lda stu_seen
        cmp stu_skip        ; seen <= skip -> an earlier page, skip it
        bcc @out
        beq @out
        ldx stu_n
        cpx #STU_SLOTS
        bcs @past
        jsr copy_slot
        inc stu_n
        rts
@past:  lda #1
        sta stu_more
        rts
@tn:    jsr in_roster
        bcs @out
        lda pend_on
        bne @out
        ldx dir_len
        stx pend_len
        ldy #0
@copy:  cpy dir_len
        beq @on
        lda dir_name,y
        sta pend_name,y
        iny
        bne @copy
@on:    lda #1
        sta pend_on
        rts

; pend_clear: a .TS later in this pass retires the pending .TN.
pend_clear:
        lda pend_on
        beq @no
        lda pend_len
        cmp dir_len
        bne @no
        jsr same_pend
        bcc @no
        lda #0
        sta pend_on
@no:    rts

; same_pend: carry set when pend_name equals the base name in dir_name.
same_pend:
        ldy #0
@c:     cpy dir_len
        beq @yes
        lda dir_name,y
        cmp pend_name,y
        bne @no
        iny
        bne @c
@yes:   sec
        rts
@no:    clc
        rts

; in_roster: carry set when this base name is already a .TS this pass.
in_roster:
        ldx #0
@c:     cpx stu_n
        beq @no
        lda stu_len,x
        cmp dir_len
        bne @next
        jsr slot_eq
        bcs @yes
@next:  inx
        bne @c
@no:    clc
        rts
@yes:   sec
        rts

; slot_eq: carry set when slot X matches dir_name.
slot_eq:
        jsr times12
        clc
        adc #<stu_names
        sta ptr
        lda #>stu_names
        adc #0
        sta ptr + 1
        ldy #0
@c:     cpy dir_len
        beq @yes
        lda (ptr),y
        cmp dir_name,y
        bne @no
        iny
        bne @c
@yes:   sec
        rts
@no:    clc
        rts

; copy_slot: the base name just accepted, into the next roster row.
copy_slot:
        lda dir_len
        sta stu_len,x
        jsr times12
        clc
        adc #<stu_names
        sta ptr
        lda #>stu_names
        adc #0
        sta ptr + 1
        ldy #0
@c:     cpy dir_len
        beq @out
        lda dir_name,y
        sta (ptr),y
        iny
        bne @c
@out:   rts

; copy_sel: menu_sel's roster row becomes the filename.
copy_sel:
        ldx menu_sel
        lda stu_len,x
        sta name_len
        jsr times12
        clc
        adc #<stu_names
        sta ptr
        lda #>stu_names
        adc #0
        sta ptr + 1
        ldy #0
@c:     cpy name_len
        beq @out
        lda (ptr),y
        sta stu_name,y
        iny
        bne @c
@out:   rts

; show_who: coming back to the list lands on page 1. We were on another
; page only when stu_skip is set, and that is the one case that resets
; to page one and re-reads; back on page one with an unchanged roster
; reuses the dir_ok cache. A disk error still draws New student so the
; screen is not a blank dead end. The floppy is on a finished black
; frame while the directory is read.
show_who:
        lda stu_skip
        beq @same
        lda #0
        sta stu_skip
        sta dir_ok
@same:  jmp who_refresh

 ; who_refresh: repaint the who list from whatever page stu_skip points
 ; at. It never touches stu_skip, and it leaves the dir_ok cache to the
 ; caller: a page change or a new student clears it first, so a plain
 ; re-visit on page one reuses the roster.
who_refresh:
        jsr disk_show
        jsr screen_off
        jsr face_main
        jsr clear_display
        jsr disk_show
        jsr screen_on
        jsr stu_catalog
        jsr screen_off
        jsr clear_display
        jsr draw_who
        jsr draw_back_hint
        jsr screen_on
        jsr disk_msg
        jmp flush_queue

; draw_who: students at WHO_ROW0 stepping by two, then New student.
draw_who:
        lda #<who_title
        sta ptr
        lda #>who_title
        sta ptr + 1
        lda #MENU_TITLE_ROW
        sta draw_row
        lda #WHO_TITLE_COL
        sta draw_col
        lda #WHO_TITLE_LEN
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
        ; A page row sits between the names and New student: More...
        ; when the page overflows, First page on the last page, and
        ; nothing on a single page.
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
        beq @new
        lda #<who_first
        sta ptr
        lda #>who_first
        sta ptr + 1
        lda #PAGE_FIRST_LEN
        sta draw_len
@drawpage:
        ; Store the page row into the menu array only. draw_items repaints
        ; every row (it is the sole drawer), and draw_text would clobber
        ; X -- the item index -- so a direct draw here would push New
        ; student onto the wrong slot.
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
@new:   lda #<who_new
        sta menu_lo,x
        lda #>who_new
        sta menu_hi,x
        lda #NEW_LEN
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
@back:  lda #<ui_back
        sta menu_lo,x
        lda #>ui_back
        sta menu_hi,x
        lda #SET_BACK_LEN
        sta menu_len,x
        txa
        asl
        clc
        adc #WHO_ROW0
        sta menu_row,x
        lda #MENU_ITEM_COL
        sta menu_col,x
        inc menu_count
        lda #SCR_WHO
        sta screen_id
        jmp draw_items

; who_pick: a name row loads that student. The last row is Back (to
; the role screen) and the one before it New student; the only other
; row, between the names and New student, is the page row (More... or
; First page), which changes page and re-reads. The disk, not the
; list, is the limit, so a full page no longer refuses another student.
who_pick:
        lda menu_sel
        cmp stu_n
        bcc @load
        ldx menu_count
        dex                     ; the last row: Back
        cpx menu_sel
        beq @back
        dex                     ; the row before it: New student
        cpx menu_sel
        beq @new
@nav:   lda #0
        sta dir_ok          ; a page change re-reads, never reuses a page
        lda stu_more
        bne @adv
        lda #0
        sta stu_skip
        jmp who_refresh
@adv:   lda stu_skip
        clc
        adc #STU_SLOTS
        sta stu_skip
        jmp who_refresh
@back:  jmp show_role
@new:   jmp show_name
@load:  jsr stu_load
        bcs @bad
        jmp show_menu
@bad:   jmp disk_msg

; show_name: empty buffer. DEL works here; a lesson still ignores it.
show_name:
        jsr screen_off
        jsr face_main
        jsr clear_display
        lda #0
        sta name_len
        sta disk_err
        lda #<who_new
        sta ptr
        lda #>who_new
        sta ptr + 1
        lda #MENU_TITLE_ROW
        sta draw_row
        lda #NEW_TITLE_COL
        sta draw_col
        lda #NEW_LEN
        sta draw_len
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
        lda #SCR_NAME
        sta screen_id
        jsr draw_name
        jsr draw_stop_hint
        jsr screen_on
        jmp flush_queue

; name_event: letters, digits, space, and a period. Anything else
; is ignored, so a comma never reaches the DOS name.
name_event:
        cmp #EV_DEL
        bne @ok
        jmp name_del
@ok:    cmp #EV_OK
        bne @back
        jmp name_accept
@back:  cmp #EV_BACK
        bne @glyph
        jmp show_who
@glyph: cmp #$80
        bcs @ignore
        jmp name_char
@ignore:
        rts

name_del:
        lda name_len
        beq @out
        dec name_len
        jsr draw_name
@out:   rts

; name_char: fold a-z up. The screen code is already the PETSCII byte
; this font uses, so the same bytes go to the directory later.
name_char:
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
@take:  ldx name_len
        cpx #STU_NAME_MAX
        bcs @out
        sta stu_name,x
        inc name_len
        jmp draw_name
@out:   rts

; name_accept: empty and duplicate names stay on this screen. A
; duplicate is refused whether it is on this page (name_taken) or
; anywhere on the disk (name_on_disk), so a new name never collides
; with a student on another page. A save that fails does not leave the
; new student selected.
name_accept:
        lda name_len
        bne @dup
        lda #ERR_NEED
        sta disk_err
        jmp disk_msg
@dup:   jsr name_taken
        bcc @ondisk
        lda #ERR_TAKEN
        sta disk_err
        jmp disk_msg
@ondisk: jsr name_on_disk
        bcs @ondup
        lda disk_err
        beq @make
        jmp disk_msg
@ondup: lda #ERR_TAKEN
        sta disk_err
        jmp disk_msg
@make:  lda #0
        sta dir_ok              ; the new file is not in the roster yet
        jsr stu_fresh
        jsr stu_save
        bcc @menu
        lda #0
        sta stu_on
        jmp disk_msg
@menu:  jmp show_menu

 ; name_on_disk: carry set when NAME.TS already exists on the disk,
 ; clear when it is missing. The open name comes from stu_name/name_len
 ; exactly as a load would build it. Any other drive failure leaves
 ; disk_err set and carry clear, so the caller shows it and stays. The
 ; close clobbers the carry, so it rides in dos_dig bit 0 across it.
name_on_disk:
        lda #0
        sta disk_err
        jsr disk_show
        jsr iec_off
        jsr cmd_open
        bcs @fail
        jsr build_read
        jsr open_data
        lda disk_code
        beq @exist
        cmp #DOS_MISSING
        beq @missing
@fail:  lda disk_code
        bne @seterr
        lda #DOS_NODISK
@seterr:sta disk_err
        clc
        jmp @close
@exist: sec
        jmp @close
@missing:
        lda #0
        sta disk_err
        clc
@close: lda #0
        rol                 ; carry into bit 0
        sta dos_dig
        lda #LFN_DATA
        jsr CLOSE
        jsr iec_close
        jsr iec_on
        lda dos_dig
        lsr                 ; bit 0 back into the carry
        rts

; name_taken: carry set when stu_name matches a roster row.
name_taken:
        ldx #0
@c:     cpx stu_n
        beq @no
        lda stu_len,x
        cmp name_len
        bne @next
        jsr name_eq
        bcs @yes
@next:  inx
        bne @c
@no:    clc
        rts
@yes:   sec
        rts

name_eq:
        jsr times12
        clc
        adc #<stu_names
        sta ptr
        lda #>stu_names
        adc #0
        sta ptr + 1
        ldy #0
@c:     cpy name_len
        beq @yes
        lda (ptr),y
        cmp stu_name,y
        bne @no
        iny
        bne @c
@yes:   sec
        rts
@no:    clc
        rts

; draw_name: the cells typed so far, and a cursor in the next one.
draw_name:
        lda #NAME_ROW
        jsr blank_row
        lda name_len
        beq @cur
        lda #<stu_name
        sta ptr
        lda #>stu_name
        sta ptr + 1
        lda #NAME_ROW
        sta draw_row
        lda #NAME_COL
        sta draw_col
        lda name_len
        sta draw_len
        lda #COL_TEXT
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
@cur:   lda name_len
        cmp #STU_NAME_MAX
        bcs @out
        lda #NAME_ROW
        jsr row_addr
        lda cptr
        clc
        adc #NAME_COL
        adc name_len
        sta cptr
        bcc @nc
        inc cptr + 1
@nc:    lda #CURSOR_CH
        ldy #0
        sta (cptr),y
@out:   rts

; disk_msg: row 22, red. Success leaves the screen alone so a map
; row is not wiped after a save.
disk_msg:
        lda disk_err
        beq @out
        cmp #DOS_PROTECT
        bne @full
        lda #<msg_protect
        ldx #>msg_protect
        ldy #MSG_PROTECT_LEN
        jmp @draw
@full:  cmp #DOS_FULL
        bne @none
        lda #<msg_full
        ldx #>msg_full
        ldy #MSG_FULL_LEN
        jmp @draw
@none:  cmp #DOS_NODISK
        bne @need
        lda #<msg_nodisk
        ldx #>msg_nodisk
        ldy #MSG_NODISK_LEN
        jmp @draw
@need:  cmp #ERR_NEED
        bne @taken
        lda #<msg_need
        ldx #>msg_need
        ldy #MSG_NEED_LEN
        jmp @draw
@taken: cmp #ERR_TAKEN
        bne @err
        lda #<msg_taken
        ldx #>msg_taken
        ldy #MSG_TAKEN_LEN
        jmp @draw
@err:   lda #<msg_error
        ldx #>msg_error
        ldy #MSG_ERR_LEN
@draw:  sta ptr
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
@out:   rts
