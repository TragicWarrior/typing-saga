; Meteor Shower. Included from main.s.
;
; Words fall as hires letters. The lowest one takes the keys, and the
; cannon (sprite 1) stands under its first letter. A city hit counts
; each untyped letter as typed-and-wrong. The round uses the lesson
; grade and the lesson result screen.

.segment "CODE"

; meteor_open: the game node. Zone 1 is one word, zone 2 is two.
meteor_open:
        jsr screen_off
        lda #0
        sta walk_on
        sta rab_step
        sta rab_ysgn
        sta met_hop_col       ; the first word is a stand
        jsr trav_off
        jsr map_font_off
        lda #RAB_MC1
        sta $d025
        lda #RAB_MC2
        sta $d026
        lda #RAB_BODY_COL
        sta $d02a
        lda #RAB_LINE_COL
        sta $d028
        lda $d01c
        ora #8
        sta $d01c
        lda #SCR_GAME
        sta screen_id
        lda #0
        ldx #MET_NSLOT * MET_WSIZE + 9
@clr:   sta MET_BASE - 1,x
        dex
        bne @clr
        lda #0
        sta tod_on
        sta hud_sec
        sta les_typed
        sta les_correct
        sta les_errors
        sta les_wrong
        sta dbg_time
        lda #$ff
        sta flash_key
        lda $dc0e
        and #$7f                ; stop the 60 Hz clock
        sta $dc0e
        lda #0
        sta $dc0b               ; writing hours holds the clock
        sta $dc0a
        sta $dc09
        ldx map_node
        jsr node_addr
        ldy #NODE_PASS
        lda (ptr),y
        sta sess_stop
        lda prog_zone
        sta sess_zone
        jsr met_params
        jsr met_rotate
        jsr met_screen
        lda frames
        sta MET_MARK
        lda #1
        sta MET_KIND
        jsr met_ready_prompt
        jsr screen_on
        jmp flush_queue

; meteor_abort: BACK. The stop is not passed and nothing is saved.
meteor_abort:
        lda #0
        sta MET_RUN
        sta MET_KIND
        jsr trav_off
        jmp show_map

; meteor_event: A is the event. Glyphs type the active word.
; Any key leaves READY. That key is not typed, and the clock still
; waits for the first letter. Nothing falls before then.
meteor_event:
        cmp #EV_BACK
        bne @key
        jmp meteor_abort
@key:   cmp #$80
        bcs @out
        ldx MET_RUN
        bne @type
        jmp met_begin
@type:  pha
        jsr tod_start
        pla
        jmp met_type
@out:   rts

; met_begin: the first word appears. The clock stays off.
met_begin:
        lda #1
        sta MET_RUN
        jsr met_spawn
        jsr met_cannon
        lda #HUD_ROW
        jmp blank_row

; poll_meteor: fall, blast timers, and the HUD. A finished quota ends
; on the lesson result screen.
poll_meteor:
        lda MET_RUN
        bne @go
        rts
; One read of frames. Two reads lose a tick when the raster IRQ lands
; between them, and a main loop in phase with the raster can land
; there every frame, so the words never fall.
@go:    ldx frames
        txa
        sec
        sbc MET_MARK
        sta clock_hi
        stx MET_MARK
        lda clock_hi
        beq @hud
        clc
        adc MET_ACC
        bcc @fit
        lda #$ff
@fit:   sta MET_ACC
        jsr met_blasts
@step:  lda MET_RUN           ; show_result ends in flush_queue: its rts
        beq @out              ; lands here. Stop when the round is over.
        lda MET_ACC
        cmp MET_EVERY
        bcc @after
        sec
        sbc MET_EVERY
        sta MET_ACC
        jsr met_fall
        jsr met_after
        jmp @step
@after: jsr met_cannon
@hud:   jsr clock_read
        lda clock_s
        cmp hud_sec
        beq @out
        sta hud_sec
        jmp hud_draw
@out:   rts

; met_params: quota, step, and how many words may be up at once.
met_params:
        lda prog_zone
        cmp #2
        beq @z2
        cmp #3
        beq @z3
        cmp #4
        beq @z4
        cmp #5
        beq @z5
        lda #MET_Z1_QUOTA
        sta MET_QUOTA
        lda #MET_Z1_EVERY
        sta MET_EVERY
        lda #1
        sta MET_MAX
        rts
@z2:    lda #MET_Z2_QUOTA
        sta MET_QUOTA
        lda #MET_Z2_EVERY
        sta MET_EVERY
        lda #2
        sta MET_MAX
        rts
@z3:    lda #MET_Z3_QUOTA
        sta MET_QUOTA
        lda #MET_Z3_EVERY
        sta MET_EVERY
        lda #2
        sta MET_MAX
        rts
@z4:    lda #MET_Z4_QUOTA
        sta MET_QUOTA
        lda #MET_Z4_EVERY
        sta MET_EVERY
        lda #2
        sta MET_MAX
        rts
@z5:    lda #MET_Z5_QUOTA
        sta MET_QUOTA
        lda #MET_Z5_EVERY
        sta MET_EVERY
        lda #2
        sta MET_MAX
        rts

; met_screen: black sky, brown and blue city inks, titles, HUD.
met_screen:
        jsr clear_display
        lda #0
@row:   pha
        jsr blank_row
        pla
        clc
        adc #1
        cmp #25
        bne @row
        lda #BG
        sta $d021
        lda #MET_MC1
        sta $d022
        lda #MET_MC2
        sta $d023
        jsr met_city
        lda prog_zone
        cmp #5
        bne @mb
        lda #<met_fish_banner
        sta ptr
        lda #>met_fish_banner
        sta ptr + 1
        lda #MET_FISH_LEN
        sta draw_len
        jmp @bt
@mb:    lda #<met_banner
        sta ptr
        lda #>met_banner
        sta ptr + 1
        lda #MET_TITLE_LEN
        sta draw_len
@bt:    lda #0
        sta draw_row
        lda #MET_TITLE_COL
        sta draw_col
        lda #COL_TEXT
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #0
        jsr row_addr
        ldy #MET_ZONE_COL
        lda #'Z'
        sta (cptr),y
        iny
        lda prog_zone
        clc
        adc #$30
        sta (cptr),y
        lda cptr + 1
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        ldy #MET_ZONE_COL
        lda #COL_HINT
        sta (cptr),y
        iny
        sta (cptr),y
        lda prog_zone
        cmp #5
        bne @mh
        lda #<met_fish_hint
        sta ptr
        lda #>met_fish_hint
        sta ptr + 1
        jmp @hd
@mh:    lda #<met_hint
        sta ptr
        lda #>met_hint
        sta ptr + 1
@hd:    lda #24
        sta draw_row
        lda #MET_HINT_COL
        sta draw_col
        lda #MET_HINT_LEN
        sta draw_len
        lda #COL_TEXT
        sta draw_ink
        jsr draw_text
        ; Zone 4 words are capitals: both B forms type a B here, so the
        ; back row names RUN/STOP, which still goes back.
        lda sess_zone
        cmp #4
        bne @shiftb
        lda #MET_BACK_ROW
        sta draw_row
        lda #BACK_HINT_COL
        sta draw_col
        jmp draw_z4_hint
@shiftb:
        lda #MET_BACK_ROW
        jmp draw_stop_row

; met_city: row 21 is rock and trees on grass, or the lake in zone 5,
; where the Fishing round replaces the city. Row 22 is grass: the bank
; the rabbit hops along in both games.
met_city:
        lda #MET_CITY
        jsr row_addr
        ldy #0
@c:     lda prog_zone
        cmp #5
        bne @city
        lda #TILE_WATER
        ldx #CITY_WATER
        bne @st
@city:  tya
        and #$07
        cmp #3
        beq @tree
        cmp #5
        beq @rock
        lda #TILE_GRASS
        ldx #CITY_GRASS
        bne @st
@tree:  lda #TILE_TREE
        ldx #CITY_GRASS
        bne @st
@rock:  lda #TILE_ROCK
        ldx #CITY_ROCK
@st:    sta (cptr),y
        pha
        lda cptr + 1
        pha
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        txa
        sta (cptr),y
        pla
        sta cptr + 1
        pla
        iny
        cpy #40
        bne @c
        lda #MET_CANNON
        jsr row_addr
        ldy #0
        lda #TILE_GRASS
@g:     sta (cptr),y
        iny
        cpy #40
        bne @g
        lda cptr + 1
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        ldy #0
        lda #CITY_GRASS
@k:     sta (cptr),y
        iny
        cpy #40
        bne @k
        rts

; met_type: A is the glyph. The active word is the lowest, then the left.
met_type:
        sta typed_ch
        jsr met_active
        bcc @out
        jsr slot_ptr
        ldy #W_POS
        lda (ptr),y
        clc
        adc #W_TEXT
        tay
        lda (ptr),y
        cmp typed_ch
        beq @good
        jsr met_miss
        jsr sfx_gong
        jmp met_cannon
@good:  jsr note_good
        jsr sfx_clack
        lda #0
        ldy #W_BAD
        sta (ptr),y
        ldy #W_POS
        lda (ptr),y
        clc
        adc #1
        sta (ptr),y
        ldy #W_LEN
        cmp (ptr),y
        bcc @paint
        jmp met_blast_on
@paint: jsr met_paint
        jsr met_cannon
        jmp hud_draw
@out:   rts

; met_miss: the expected letter is the missed key. The word keeps falling.
met_miss:
        ldy #W_POS
        lda (ptr),y
        clc
        adc #W_TEXT
        tay
        lda (ptr),y
        jsr find_key
        sta flash_key
        jsr note_error
        lda #1
        ldy #W_BAD
        sta (ptr),y
        jmp met_paint

; met_blast_on: the finished word is stars for MET_BLAST_N frames.
met_blast_on:
        lda #PHASE_BLAST
        ldy #W_PHASE
        sta (ptr),y
        lda #MET_BLAST_N
        ldy #W_BLAST
        sta (ptr),y
        jsr met_stars
        jmp met_cannon

; met_blasts: clock_hi is how many frames just passed.
; A blast that ends can leave the quota finished with an empty sky.
; That has to grade now. Waiting for the next fall step never comes
; when the step is held off.
met_blasts:
        ldx #0
@s:     stx draw_i
        jsr slot_ptr
        ldy #W_PHASE
        lda (ptr),y
        cmp #PHASE_BLAST
        bne @next
        ldy #W_BLAST
        lda (ptr),y
        sec
        sbc clock_hi
        beq @end
        bcc @end
        sta (ptr),y
        jmp @next
@end:   jsr met_erase
        lda #0
        ldy #W_PHASE
        sta (ptr),y
@next:  ldx draw_i
        inx
        cpx #MET_NSLOT
        bne @s
        jmp met_maybe_end

; met_fall: every falling word moves down one cell.
; The slot index stays on the stack. met_paint stores the letter
; index in draw_i, so a word of four or more letters used to leave
; the walker past MET_NSLOT and it never returned to the main loop.
met_fall:
        ldx #0
@s:     txa
        pha
        jsr slot_ptr
        ldy #W_PHASE
        lda (ptr),y
        cmp #PHASE_FALL
        bne @next
        jsr met_erase
        ldy #W_ROW
        lda (ptr),y
        clc
        adc #1
        sta (ptr),y
        cmp #MET_CITY
        bcc @draw
        lda #0
        ldy #W_PHASE
        sta (ptr),y
        jsr met_city_miss
        jmp @next
@draw:  jsr met_paint
@next:  pla
        tax
        inx
        cpx #MET_NSLOT
        bne @s
        rts

; met_city_miss: each letter still untyped counts as typed-and-wrong.
; Accuracy falls. There is no separate WPM penalty. ptr is the slot.
; find_key and note_error leave ptr alone. The fall loop already has
; the slot index on the stack, and this routine balances its own.
met_city_miss:
        ldy #W_LEN
        lda (ptr),y
        ldy #W_POS
        sec
        sbc (ptr),y
        beq @out
        tax
@one:   txa
        pha
        ldy #W_POS
        lda (ptr),y
        clc
        adc #1
        sta (ptr),y
        clc
        adc #(W_TEXT - 1)
        tay
        lda (ptr),y
        pha
        jsr find_key
        sta flash_key
        jsr note_error
        pla
        pla
        tax
        dex
        bne @one
@out:   rts

; met_after: spawn if the sky has room, then end a finished quota.
met_after:
        jsr met_count
        cmp #0
        beq @spawn
        cmp MET_MAX
        bcs @end
        jsr met_deep
        bcc @end
@spawn: jsr met_spawn
@end:   jmp met_maybe_end

; met_deep: carry set when a falling word has dropped MET_DROP rows.
met_deep:
        ldx #0
@s:     stx draw_i
        jsr slot_ptr
        ldy #W_PHASE
        lda (ptr),y
        cmp #PHASE_FALL
        bne @next
        ldy #W_ROW
        lda (ptr),y
        cmp #MET_ROW0 + MET_DROP
        bcs @yes
@next:  ldx draw_i
        inx
        cpx #MET_NSLOT
        bne @s
        clc
        rts
@yes:   sec
        rts

; met_maybe_end: quota spawned and the sky empty. Grade, then results.
met_maybe_end:
        lda MET_SPAWNED
        cmp MET_QUOTA
        bcc @out
        jsr met_count
        cmp #0
        bne @out
        lda #0
        sta MET_RUN
        jsr grade
        jmp show_result
@out:   rts

; met_spawn: one word, if a column and a slot are free.
met_spawn:
        lda MET_SPAWNED
        cmp MET_QUOTA
        bcs @no
        jsr met_count
        cmp MET_MAX
        bcs @no
        jsr met_fetch
        jsr met_find_slot
        bcc @no
        txa
        pha
        jsr met_find_col
        pla
        tax
        bcc @no
        jsr met_fill
        inc MET_SPAWNED
        jsr met_paint
        sec
        rts
@no:    clc
        rts

; met_rotate: the round starts at a pseudo-random word of this zone's
; own table, so two rounds differ in word order and layout. The walk
; still goes in table order and wraps, and the quota stays under the
; table size, so no word repeats within a round and none is dropped.
; The zone 3, 4, and 5 tables ride in the zone file, so their count is
; read from the map header there instead of from metwords.inc.
met_rotate:
        jsr met_random
        lda prog_zone
        cmp #2
        beq @z2
        cmp #3
        beq @z3
        cmp #4
        beq @z4
        cmp #5
        beq @z5
        ldy met_z1_n
        jmp @go
@z2:    ldy met_z2_n
        jmp @go
@z3:    jsr met_blob_ptr
        tay
        jmp @go
@z4:    jsr met_blob_ptr
        tay
        jmp @go
@z5:    jsr met_blob_ptr
        tay
@go:    cpy #0
        beq @out
        sty tmp
        txa
@red:   sec
        sbc tmp
        bcs @red
        clc
        adc tmp
        sta MET_INDEX
@out:   rts

; met_random: X is a fresh value each call. frames counts raster IRQs
; since power-on, so the value moves between rounds and between the
; spawns of one round; clock_s mixes in the seconds of the session.
met_random:
        lda frames
        eor clock_s
        tax
        rts

; met_fetch: the next word of this zone lands in MET_SCRATCH.
met_fetch:
        jsr met_word_ptr
        ldy #0
        lda (ptr),y
        sta MET_SCRATCH
        tax
@c:     iny
        lda (ptr),y
        sta MET_SCRATCH,y
        dex
        bne @c
        rts

; met_word_ptr: ptr is the length byte. The index wraps.
met_word_ptr:
        lda prog_zone
        cmp #2
        beq @z2
        cmp #3
        beq @z3
        cmp #4
        beq @z4
        cmp #5
        beq @z5
        lda #<met_z1
        ldx #>met_z1
        ldy met_z1_n
        jmp @set
@z2:    lda #<met_z2
        ldx #>met_z2
        ldy met_z2_n
@set:   sta ptr
        stx ptr + 1
        sty clock_dig
@wrap:  lda MET_INDEX
        cmp clock_dig
        bcc @ix
        lda #0
        sta MET_INDEX
@ix:    ldx MET_INDEX
        beq @at
@sk:    ldy #0
        lda (ptr),y
        sta tmp
        inc tmp
        clc
        lda ptr
        adc tmp
        sta ptr
        bcc @nh
        inc ptr + 1
@nh:    dex
        bne @sk
@at:    inc MET_INDEX
        lda MET_INDEX
        cmp clock_dig
        bcc @out
        lda #0
        sta MET_INDEX
@out:   rts
@z3:    jsr met_blob_ptr
        sta clock_dig
        jmp @wrap
@z4:    jsr met_blob_ptr
        sta clock_dig
        jmp @wrap
@z5:    jsr met_blob_ptr
        sta clock_dig
        jmp @wrap

; met_blob_ptr: ptr is the resident zone's word blob, which rides in
; the zone file for zones 3, 4, and 5: header bytes 12 and 13 are its
; offset from MAP_BASE, rebased here the way the route and lesson
; offsets are. A is the word count, the byte at the blob's start. The
; count byte is not a word: ptr steps past it, so the walk and
; met_fetch see a length byte, as they do for the resident tables.
met_blob_ptr:
        lda MAP_BASE+MAP_MET
        clc
        adc #<MAP_BASE
        sta ptr
        lda MAP_BASE+MAP_MET+1
        adc #>MAP_BASE
        sta ptr + 1
        ldy #0
        lda (ptr),y
        inc ptr
        bne @out
        inc ptr + 1
@out:   rts

; met_find_slot: X is an empty slot. Carry clear when all three are full.
met_find_slot:
        ldx #0
@s:     jsr slot_ptr
        ldy #W_PHASE
        lda (ptr),y
        beq @yes
        inx
        cpx #MET_NSLOT
        bne @s
        clc
        rts
@yes:   sec
        rts

; met_find_col: draw_col is a free column for the scratch word.
; A free span keeps one blank cell beside every word already up.
; The start column is a fresh lattice point each spawn, so the layout
; of a round varies with the round.
met_find_col:
        lda MET_SCRATCH
        sta draw_len
        jsr met_random
        txa
        and #$07
        asl
        asl
        clc
        adc #2
        sta draw_col
        ldx #24
@try:   txa
        pha
        jsr col_free
        pla
        tax
        bcs @yes
        inc draw_col
        lda draw_col
        clc
        adc draw_len
        cmp #40
        bcs @no
        dex
        bne @try
@no:    clc
        rts
@yes:   sec
        rts

; col_free: carry set when draw_col / draw_len does not touch a word.
col_free:
        ldx #0
@s:     stx draw_i
        jsr slot_ptr
        ldy #W_PHASE
        lda (ptr),y
        beq @next
        ldy #W_COL
        lda (ptr),y
        sta clock_dig
        ldy #W_LEN
        lda (ptr),y
        clc
        adc clock_dig
        sta clock_hi            ; other end, exclusive
        adc #1
        sta tmp                 ; one blank cell past that end
        lda draw_col
        cmp tmp
        bcs @next
        lda draw_col
        clc
        adc draw_len
        adc #1
        sta tmp
        lda clock_dig
        cmp tmp
        bcs @next
        jmp @bad
@next:  ldx draw_i
        inx
        cpx #MET_NSLOT
        bne @s
        sec
        rts
@bad:   clc
        rts

; met_fill: X is the slot. Scratch and draw_col describe the word.
met_fill:
        jsr slot_ptr
        lda #MET_ROW0
        ldy #W_ROW
        sta (ptr),y
        lda draw_col
        ldy #W_COL
        sta (ptr),y
        lda MET_SCRATCH
        ldy #W_LEN
        sta (ptr),y
        lda #0
        ldy #W_POS
        sta (ptr),y
        ldy #W_BAD
        sta (ptr),y
        ldy #W_BLAST
        sta (ptr),y
        lda #PHASE_FALL
        ldy #W_PHASE
        sta (ptr),y
        ldx #0
@c:     cpx MET_SCRATCH
        beq @out
        txa
        tay
        lda MET_SCRATCH + 1,y
        pha
        txa
        clc
        adc #W_TEXT
        tay
        pla
        sta (ptr),y
        inx
        bne @c
@out:   rts

; met_active: X is the falling word that takes keys. Carry clear if none.
met_active:
        lda #0
        sta clock_dig
        lda #$ff
        sta draw_rev
        ldx #0
@s:     stx draw_i
        jsr slot_ptr
        ldy #W_PHASE
        lda (ptr),y
        cmp #PHASE_FALL
        bne @next
        ldy #W_ROW
        lda (ptr),y
        cmp clock_dig
        bcc @next
        bne @take
        ldy #W_COL
        lda (ptr),y
        cmp clock_hi
        bcs @next
@take:  ldy #W_ROW
        lda (ptr),y
        sta clock_dig
        ldy #W_COL
        lda (ptr),y
        sta clock_hi
        lda draw_i
        sta draw_rev
@next:  ldx draw_i
        inx
        cpx #MET_NSLOT
        bne @s
        lda draw_rev
        cmp #$ff
        beq @no
        tax
        sec
        rts
@no:    clc
        rts

; met_count: A is how many slots are in use. X is clobbered.
met_count:
        ldx #0
        stx clock_dig
@s:     stx draw_i
        jsr slot_ptr
        ldy #W_PHASE
        lda (ptr),y
        beq @next
        inc clock_dig
@next:  ldx draw_i
        inx
        cpx #MET_NSLOT
        bne @s
        lda clock_dig
        rts

; slot_ptr: X is the slot. ptr points at it. X is kept.
slot_ptr:
        lda #<MET_SLOTS
        sta ptr
        lda #>MET_SLOTS
        sta ptr + 1
        txa
        beq @out
        sta tmp
@add:   lda ptr
        clc
        adc #MET_WSIZE
        sta ptr
        bcc @nc
        inc ptr + 1
@nc:    dec tmp
        bne @add
@out:   rts

; met_erase: the slot's current cells become sky.
met_erase:
        jsr met_load
        lda draw_row
        jsr row_addr
        ldy draw_col
        ldx draw_len
        lda #$20
@c:     sta (cptr),y
        iny
        dex
        bne @c
        rts

; met_paint: letters. Typed cells are green, a miss is red, the rest white.
met_paint:
        jsr met_load
        ldy #W_POS
        lda (ptr),y
        sta clock_dig
        ldy #W_BAD
        lda (ptr),y
        sta clock_hi
        ldx #0
@c:     cpx draw_len
        beq @out
        stx draw_i
        cpx clock_dig
        bcc @ok
        bne @white
        lda clock_hi
        beq @white
        lda #LES_BAD
        bne @ink
@ok:    lda #LES_OK
        bne @ink
@white: lda #COL_TEXT
@ink:   sta draw_ink
        lda draw_i
        clc
        adc #W_TEXT
        tay
        lda (ptr),y
        jsr met_cell
        ldx draw_i
        inx
        bne @c
@out:   rts

; met_stars: the blast. Every letter of the slot is the filled star.
met_stars:
        jsr met_load
        ldx #0
@c:     cpx draw_len
        beq @out
        stx draw_i
        lda #COL_STAR
        sta draw_ink
        lda #STAR_CH
        jsr met_cell
        ldx draw_i
        inx
        bne @c
@out:   rts

; met_load: draw_row, draw_col, and draw_len from the slot at ptr.
met_load:
        ldy #W_ROW
        lda (ptr),y
        sta draw_row
        ldy #W_COL
        lda (ptr),y
        sta draw_col
        ldy #W_LEN
        lda (ptr),y
        sta draw_len
        rts

; met_cell: A is the glyph. draw_ink is the colour. draw_i is the
; letter index, added to draw_col.
met_cell:
        pha
        lda draw_row
        jsr row_addr
        lda draw_i
        clc
        adc draw_col
        tay
        pla
        sta (cptr),y
        lda cptr + 1
        pha
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        lda draw_ink
        sta (cptr),y
        pla
        sta cptr + 1
        rts

; met_cannon: rabbit hops across the cannon row to the active word.
; Stands on the first point. Hops two columns per arc when the point
; changes. Lands on the point when an arc reaches or passes it.
; Between words it waits on the last point, not hidden.
met_cannon:
        jsr met_active
        bcs @c
        lda met_hop_col       ; no falling word: wait where it stands,
        beq @gone             ; hidden only before the first point
        lda #MET_CANNON
        sta draw_row
        lda met_hop_col
        sta draw_col
        jmp @idle
@gone:  jmp trav_off
@c:    lda #MET_CANNON
        sta draw_row
        lda met_hop_col
        cmp clock_hi
        sta draw_col
        beq @idle
        lda met_hop_col
        bne @hop
        lda clock_hi
        sta met_hop_col
        sta draw_col
        jmp @idle
@idle: lda #0
        sta walk_on
        lda #RAB_IDLE
        jsr rab_frame
        jsr place_trav_cell
        jmp trav_on
@hop:  lda walk_on
        bne @cont
        lda #1
        sta walk_on
        lda #0
        sta rab_step
        bcs @dl
        lda #1
        sta rab_xsgn
        lda #0
        sta rab_face
        jmp @cont
@dl:   lda #$ff
        sta rab_xsgn
        lda #1
        sta rab_face
@cont: sei
        lda rab_face
        cmp rab_loaded
        beq @mf
        sta rab_loaded
        jsr rab_mirror
@mf:   cli
        ldx rab_step
        lda rab_hop_frame, x
        jsr rab_frame
@draw: jsr place_trav_cell
        inc rab_step
        lda rab_step
        cmp #RAB_STEPS
        bcc @show
        lda #0
        sta rab_step
        lda rab_xsgn
        bmi @al
        lda met_hop_col
        clc
        adc #2
        sta met_hop_col
        cmp clock_hi
        bcc @show
        lda clock_hi
        sta met_hop_col
        lda #0
        sta walk_on
        jmp @show
@al:   lda met_hop_col
        sec
        sbc #2
        sta met_hop_col
        cmp clock_hi
        bcc @land
        beq @land
        jmp @show
@land: lda clock_hi
        sta met_hop_col
        lda #0
        sta walk_on
@show: jmp trav_on

.segment "RODATA"

met_banner:
        .byte "METEOR SHOWER"
met_fish_banner:
        .byte "FISHING"
met_hint:
        .byte "TYPE THE LOWEST WORD"
met_fish_hint:
        .byte "TYPE THE LOWEST FISH"
met_name = met_banner         ; "METEOR", first MET_NAME_LEN cells
met_fish_name = met_fish_banner ; "FISHING", MET_FISH_LEN cells

.include "gen/metwords.inc"
