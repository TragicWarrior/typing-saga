; World map. Included from main.s.
;
; A zone file unpacks at MAP_BASE. The traveller (sprite 1) walks the
; graph. Stops open in order. Stars sit in the three cells to the right.
; Tunnel names match the name line in maps/zone1.txt and zone2.txt.

.segment "RODATA"

lesson_title:
        .byte "LESSON "
lesson_digit:
        .byte "1"
        .byte "   "
soon_msg:
        .byte "COMING SOON"
gate_msg:
        .byte "ZONE GATE"
tun_title:
        .byte "TUNNEL"
zone_nm1:
        .byte "HOME MEADOW"
zone_nm2:
        .byte "TOP RIDGE"

.segment "CODE"

; enter_map: menu Start. Load the saved zone, then draw it.
enter_map:
        jsr load_zone
        jmp show_map

; leave_map: BACK from the map. The node is kept for the next visit.
leave_map:
        lda #0
        sta walk_on
        lda map_node
        sta prog_node
        jsr trav_off
        jmp show_menu

; load_zone: unpack prog_zone if that file is not already resident.
; The raster IRQ is off across KERNAL LOAD. The scan writes $DC00,
; which the serial bus also uses. $C003 is the loader's jump slot.
load_zone:
        lda prog_zone
        cmp zone_loaded
        beq @out
        cmp #1
        bcc @out
        cmp #ZONE_MAPS + 1
        bcs @out
        lda #0
        sta $d01a
        sei
        ldx prog_zone
        jsr LOAD_MODULE
        jsr restore_vic
        lda prog_zone
        sta zone_loaded
        lda #$ff
        sta $d019
        lda #1                  ; (1 << 0), raster IRQ back on
        sta $d01a
        cli
@out:   rts

; restore_vic: KERNAL LOAD rewrites the bank bits in $DD00.
restore_vic:
        lda #$36
        sta $01
        lda $dd00
        and #$fc
        ora #VIC_BANK_BITS      ; 1, bank 2
        sta $dd00
        lda #D018_VALUE
        sta $d018
        lda #D016_MODE
        sta $d016
        rts

; show_map: copy the resident image, then locks, stars, and the sprite.
show_map:
        lda #0
        sta walk_on
        jsr apply_palette
        jsr copy_map
        jsr resolve_node
        jsr overlay
        jsr stand_at_node
        jsr trav_on
        lda #SCR_MAP
        sta screen_id
        jmp flush_queue

; apply_palette: the zone's own bg / mc1 / mc2 from the map header.
apply_palette:
        lda MAP_BASE + 1
        sta $d021
        lda MAP_BASE + 2
        sta $d022
        lda MAP_BASE + 3
        sta $d023
        rts

; plain_palette: the typing picture. Black field, grey key faces.
plain_palette:
        lda #BG
        sta $d021
        lda #MC1
        sta $d022
        lda #MC2
        sta $d023
        rts

; copy_map: 1000 screen bytes and 1000 colour bytes from the image.
copy_map:
        lda #<MAP_SCREEN
        sta ptr
        lda #>MAP_SCREEN
        sta ptr + 1
        lda #<SCREEN
        sta cptr
        lda #>SCREEN
        sta cptr + 1
        jsr copy_block
        lda #<MAP_COLOR
        sta ptr
        lda #>MAP_COLOR
        sta ptr + 1
        lda #<COLORRAM
        sta cptr
        lda #>COLORRAM
        sta cptr + 1
        jmp copy_block

; copy_block: 1000 bytes from ptr to cptr. The source need not be
; page aligned. (ptr),y adds y to the whole address, then the high
; byte steps to the next run of 256.
copy_block:
        ldx #3
@pg:    ldy #0
@b:     lda (ptr),y
        sta (cptr),y
        iny
        bne @b
        inc ptr + 1
        inc cptr + 1
        dex
        bne @pg
        ldy #0
@t:     lda (ptr),y
        sta (cptr),y
        iny
        cpy #232                ; 1000 - 768
        bne @t
        rts

; resolve_node: NODE_NONE means "the start cell in this map's header".
resolve_node:
        lda prog_node
        cmp #NODE_NONE
        bne @have
        lda MAP_BASE + 5
        sta prog_node
@have:  sta map_node
        rts

; node_addr: X is a node index. ptr points at its 18-byte record.
node_addr:
        lda #<MAP_NODES
        sta ptr
        lda #>MAP_NODES
        sta ptr + 1
        cpx #0
        beq @done
@step:  lda ptr
        clc
        adc #NODE_SIZE
        sta ptr
        bcc @nc
        inc ptr + 1
@nc:    dex
        bne @step
@done:  rts

; node_open: carry set when the node at ptr may be walked or entered.
; Start and tunnel are always open. A stop is open when its pass
; index is at most the number already passed (the next one, or earlier).
node_open:
        ldy #NODE_TYPE
        lda (ptr),y
        cmp #NT_START
        beq @yes
        cmp #NT_TUNNEL
        beq @yes
        ldy #NODE_PASS
        lda (ptr),y
        ldx prog_zone
        dex
        cmp prog_passed,x
        beq @yes
        bcc @yes
        clc
        rts
@yes:   sec
        rts

; overlay: locked stops turn red. Passed stops gain star glyphs.
overlay:
        lda MAP_BASE + 4
        sta walk_dest
        lda #0
        sta draw_i
@next:  lda draw_i
        cmp walk_dest
        beq @done
        ldx draw_i
        jsr node_addr
        jsr node_open
        bcs @open
        jsr paint_locked
        jmp @adv
@open:  jsr paint_passed
        jsr paint_stars
@adv:   inc draw_i
        jmp @next
@done:  rts

; paint_locked: the stop's own cell, hires red.
paint_locked:
        jsr cell_color
        ldy #0
        lda #COL_LOCKED
        sta (cptr),y
        rts

; cell_color: cptr is the colour RAM byte of the node at ptr.
cell_color:
        ldy #NODE_COL
        lda (ptr),y
        sta draw_col
        ldy #NODE_ROW
        lda (ptr),y
        jsr row_addr
        lda cptr
        clc
        adc draw_col
        sta cptr
        bcc @nc
        inc cptr + 1
@nc:    lda cptr + 1
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        rts

; paint_passed: a stop that already has stars turns blue. Open stops
; keep the plate colour from the map. Locked stops are painted red
; and never reach here. Start and tunnel have no stars.
paint_passed:
        ldy #NODE_TYPE
        lda (ptr),y
        cmp #NT_LESSON
        beq @yes
        cmp #NT_GAME
        beq @yes
        cmp #NT_GATE
        beq @yes
        rts
@yes:   jsr star_ptr
        ldy #0
        lda (cptr),y
        beq @out
        jsr cell_color
        ldy #0
        lda #COL_PASSED
        sta (cptr),y
@out:   rts

; paint_stars: up to three hires stars in the cells to the right.
; Start and tunnel have no stars. A count of zero leaves the grass.
paint_stars:
        ldy #NODE_TYPE
        lda (ptr),y
        cmp #NT_LESSON
        beq @yes
        cmp #NT_GAME
        beq @yes
        cmp #NT_GATE
        beq @yes
        rts
@yes:   jsr star_ptr
        ldy #0
        lda (cptr),y
        beq @out
        cmp #4
        bcc @count
        lda #3
@count: sta draw_len
        ldy #NODE_COL
        lda (ptr),y
        clc
        adc #1
        sta draw_col
        ldy #NODE_ROW
        lda (ptr),y
        jsr row_addr
        lda cptr
        clc
        adc draw_col
        sta cptr
        bcc @nc
        inc cptr + 1
@nc:    ldy #0
@d:     lda #STAR_CH
        sta (cptr),y
        lda cptr + 1
        pha
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        lda #COL_STAR
        sta (cptr),y
        pla
        sta cptr + 1
        iny
        cpy draw_len
        bne @d
@out:   rts

; star_ptr: cptr points at prog_stars for this zone and this stop.
star_ptr:
        ldy #NODE_PASS
        lda (ptr),y
        sta tmp
        lda #<prog_stars
        sta cptr
        lda #>prog_stars
        sta cptr + 1
        ldx prog_zone
        dex
        beq @add
@shift: lda cptr
        clc
        adc #8
        sta cptr
        bcc @nc
        inc cptr + 1
@nc:    dex
        bne @shift
@add:   lda cptr
        clc
        adc tmp
        sta cptr
        bcc @ok
        inc cptr + 1
@ok:    rts

; stand_at_node: sprite 1 sits on map_node, frame 0.
stand_at_node:
        ldx map_node
        jsr node_addr
        ldy #NODE_COL
        lda (ptr),y
        sta draw_col
        ldy #NODE_ROW
        lda (ptr),y
        sta draw_row
        lda #0
        sta walk_frame
        jsr trav_frame
        jmp place_trav_cell

; trav_on / trav_off: sprite 1. Sprite 0, the pointer, stays as it was.
trav_on:
        sei
        lda $d015
        ora #(1 << 1)           ; 2, sprite 1
        sta $d015
        cli
        rts

trav_off:
        sei
        lda $d015
        and #$fd                ; clear (1 << 1), sprite 1
        sta $d015
        cli
        rts

; trav_frame: pointer slot 1 or 2, selected by walk_frame bit 0.
trav_frame:
        lda walk_frame
        and #(1 << 0)           ; 1
        clc
        adc #TRAV_SLOT
        sta SCREEN + $03F9
        rts

; place_trav_cell: draw_col and draw_row are the cell. Sprite x is
; col*8+24. Columns past 28 set bit 1 of $D010 and leave bit 0 alone.
place_trav_cell:
        lda #0
        sta ptr + 1
        lda draw_col
        asl
        rol ptr + 1
        asl
        rol ptr + 1
        asl
        rol ptr + 1
        clc
        adc #SPRITE_X0
        sta ptr
        lda ptr + 1
        adc #0
        sta ptr + 1
        sei
        lda ptr
        sta $d002
        lda ptr + 1
        beq @clr
        lda $d010
        ora #(1 << 1)           ; 2, sprite 1 X bit 8
        bne @st
@clr:   lda $d010
        and #$fd                ; clear (1 << 1)
@st:    sta $d010
        lda draw_row
        asl
        asl
        asl
        clc
        adc #SPRITE_Y0
        sta $d003
        cli
        rts

; map_event: cursor picks a neighbour, Return enters, click walks.
; Events are dropped while a walk is in progress.
; A is the event. The walk flag is read into X so the compare still sees it.
map_event:
        ldx walk_on
        bne @drop
        cmp #EV_UP
        bne @dn
        lda #DIR_UP
        jmp map_dir
@dn:    cmp #EV_DOWN
        bne @lf
        lda #DIR_DOWN
        jmp map_dir
@lf:    cmp #EV_LEFT
        bne @rt
        lda #DIR_LEFT
        jmp map_dir
@rt:    cmp #EV_RIGHT
        bne @ok
        lda #DIR_RIGHT
        jmp map_dir
@ok:    cmp #EV_OK
        bne @click
        jmp enter_node
@click: cmp #EV_CLICK
        bne @back
        jmp map_click
@back:  cmp #EV_BACK
        bne @drop
        jmp leave_map
@drop:  rts

; map_dir: A is DIR_*. One edge, if that neighbour is open.
map_dir:
        sta draw_i
        ldx map_node
        jsr node_addr
        lda draw_i
        clc
        adc #NODE_N
        tay
        lda (ptr),y
        cmp #NODE_NONE
        beq @out
        sta path_nodes
        tax
        lda ptr
        pha
        lda ptr + 1
        pha
        jsr node_addr
        jsr node_open
        pla
        sta ptr + 1
        pla
        sta ptr
        bcc @out
        lda #1
        sta path_n
        lda #0
        sta path_i
        jmp begin_edge
@out:   rts

; map_click: the cell under the pointer. The current node is entered.
; Another open node is a walk along the graph.
map_click:
        jsr find_click
        cmp #NODE_NONE
        beq @out
        cmp map_node
        bne @walk
        jmp enter_node
@walk:  sta walk_goal
        jsr build_path
        bcc @out
        lda #0
        sta path_i
        jmp begin_edge
@out:   rts

; find_click: A is the open node under the pointer, or NODE_NONE.
find_click:
        lda MAP_BASE + 4
        sta walk_dest
        ldx #0
@loop:  cpx walk_dest
        beq @none
        stx draw_i
        jsr node_addr
        ldy #NODE_COL
        lda (ptr),y
        cmp mouse_col
        bne @next
        ldy #NODE_ROW
        lda (ptr),y
        cmp mouse_row
        bne @next
        jsr node_open
        bcc @none
        lda draw_i
        rts
@next:  ldx draw_i
        inx
        jmp @loop
@none:  lda #NODE_NONE
        rts

; build_path: BFS over open neighbours from map_node to walk_goal.
; Carry set when path_nodes holds the nodes to visit, start excluded.
build_path:
        ldy #0
        lda #NODE_NONE
@clr:   sta bfs_par,y
        iny
        cpy #9
        bne @clr
        ldx map_node
        lda #$fe
        sta bfs_par,x
        lda map_node
        sta bfs_q
        lda #0
        sta draw_i
        lda #1
        sta draw_len
@pop:   lda draw_i
        cmp draw_len
        beq @fail
        tay
        lda bfs_q,y
        sta tmp
        inc draw_i
        lda tmp
        cmp walk_goal
        beq @found
        ldx tmp
        jsr node_addr
        ldy #NODE_N
        lda #4
        sta walk_mark
@dir:   lda (ptr),y
        cmp #NODE_NONE
        beq @nd
        tax
        lda bfs_par,x
        cmp #NODE_NONE
        bne @nd
        stx walk_step
        lda ptr
        pha
        lda ptr + 1
        pha
        tya
        pha
        ldx walk_step
        jsr node_addr
        jsr node_open
        pla
        tay
        pla
        sta ptr + 1
        pla
        sta ptr
        bcc @nd
        ldx walk_step
        lda tmp
        sta bfs_par,x
        ; Y is the direction slot. The queue index goes in X so iny
        ; below still advances to the next neighbour.
        ldx draw_len
        cpx #9
        bcs @nd
        lda walk_step
        sta bfs_q,x
        inc draw_len
@nd:    iny
        dec walk_mark
        bne @dir
        jmp @pop
@fail:  clc
        rts
@found: jsr unwind
        sec
        rts

; unwind: parents point back at the start. Reverse the nodes to visit.
; The start is the $FE marker and is not stored. begin_edge walks
; from map_node toward path_nodes[0], so storing the start would make
; the first step a search for a node that is its own neighbour.
unwind:
        lda walk_goal
        ldx #0
@back:  tay
        lda bfs_par,y
        cmp #$fe
        beq @rev
        tya
        sta path_nodes,x
        inx
        lda bfs_par,y
        cpx #9
        bne @back
@rev:   stx path_n
        ; stx does not change Z. Both entries arrive with Z set
        ; (the $FE compare, or cpx #9 falling through), so test X itself.
        cpx #0
        beq @done
        lda #0
        sta draw_i
        lda path_n
        sec
        sbc #1
        sta draw_col
@sw:    lda draw_i
        cmp draw_col
        bcs @done
        ldy draw_i
        lda path_nodes,y
        pha
        ldy draw_col
        lda path_nodes,y
        ldy draw_i
        sta path_nodes,y
        pla
        ldy draw_col
        sta path_nodes,y
        inc draw_i
        dec draw_col
        jmp @sw
@done:  rts

; begin_edge: walk map_node toward path_nodes[path_i].
; The route index and length come from the source node's record.
begin_edge:
        ldx path_i
        lda path_nodes,x
        sta walk_dest
        ldx map_node
        jsr node_addr
        ldy #NODE_N
        ldx #0
@find:  lda (ptr),y
        cmp walk_dest
        beq @got
        iny
        inx
        cpx #4
        bne @find
        lda #0
        sta walk_on
        rts
@got:   txa
        clc
        adc #NODE_LEN
        tay
        lda (ptr),y
        sta walk_len
        tya
        sec
        sbc #(NODE_LEN - NODE_OFF)
        tay
        lda (ptr),y
        sta walk_base
        lda #0
        sta walk_step
        lda frames
        sta walk_mark
        lda #1
        sta walk_on
        rts

; poll_walk: one cell every WALK_EVERY frames. Main loop, not the IRQ.
poll_walk:
        lda walk_on
        beq @out
        lda screen_id
        cmp #SCR_MAP
        bne @out
        lda frames
        sec
        sbc walk_mark
        cmp #WALK_EVERY
        bcc @out
        lda frames
        sta walk_mark
        jmp one_step
@out:   rts

; one_step: the route includes the destination cell. Landing on the
; last cell of an edge moves map_node, then the next edge if any.
one_step:
        lda walk_step
        cmp walk_len
        bcc @move
        lda walk_dest
        sta map_node
        sta prog_node
        inc path_i
        ldx path_i
        cpx path_n
        bcs @stop
        jmp begin_edge
@stop:  lda #0
        sta walk_on
        rts
@move:  jsr route_cell
        jsr place_trav_cell
        lda walk_frame
        eor #(1 << 0)           ; 1, the other frame
        sta walk_frame
        jsr trav_frame
        inc walk_step
        rts

; route_cell: draw_col / draw_row from the current route pair.
route_cell:
        lda MAP_BASE + 8
        clc
        adc #<MAP_BASE
        sta ptr
        lda MAP_BASE + 9
        adc #>MAP_BASE
        sta ptr + 1
        lda walk_base
        clc
        adc walk_step
        asl
        clc
        adc ptr
        sta ptr
        bcc @nc
        inc ptr + 1
@nc:    ldy #0
        lda (ptr),y
        sta draw_col
        iny
        lda (ptr),y
        sta draw_row
        rts

; enter_node: the stop the traveller is standing on.
enter_node:
        ldx map_node
        jsr node_addr
        ldy #NODE_TYPE
        lda (ptr),y
        cmp #NT_LESSON
        bne @game
        jmp show_lesson
@game:  cmp #NT_GAME
        bne @gate
        jmp show_game
@gate:  cmp #NT_GATE
        bne @tun
        jmp show_gate
@tun:   cmp #NT_TUNNEL
        bne @out
        jmp show_tunnel
@out:   rts

; show_lesson: the typing picture, titled for this stop. BACK returns
; to the map and does not mark the stop passed.
show_lesson:
        ldx map_node
        jsr node_addr
        ldy #NODE_NUM
        lda (ptr),y
        clc
        adc #$30
        sta lesson_digit
        lda #0
        sta walk_on
        jsr trav_off
        jsr plain_palette
        jsr copy_screen
        jsr copy_color
        lda #<lesson_title
        sta ptr
        lda #>lesson_title
        sta ptr + 1
        lda #TITLE_ROW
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
        lda #0
        sta cur_r
        sta cur_c
        jsr draw_status
        jsr draw_legends
        jsr draw_cursor
        lda #SCR_LESSON
        sta screen_id
        jmp flush_queue

; show_game: placeholder. Nothing is marked passed.
show_game:
        lda #0
        sta walk_on
        jsr trav_off
        jsr plain_palette
        jsr clear_display
        lda #<soon_msg
        sta ptr
        lda #>soon_msg
        sta ptr + 1
        lda #SOON_ROW
        sta draw_row
        lda #SOON_COL
        sta draw_col
        lda #SOON_LEN
        sta draw_len
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #SCR_GAME
        sta screen_id
        jmp flush_queue

; show_gate: placeholder. dbg_pass marks it when it is the next stop.
show_gate:
        lda #0
        sta walk_on
        jsr trav_off
        jsr plain_palette
        jsr clear_display
        lda #<gate_msg
        sta ptr
        lda #>gate_msg
        sta ptr + 1
        lda #GATE_ROW
        sta draw_row
        lda #GATE_COL
        sta draw_col
        lda #GATE_LEN
        sta draw_len
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #SCR_GATE
        sta screen_id
        jmp flush_queue

; show_tunnel: zones that are open and have a map file. The menu
; widget draws them. Picking one loads that map at its start.
show_tunnel:
        lda #0
        sta walk_on
        jsr trav_off
        jsr plain_palette
        jsr clear_display
        lda #<tun_title
        sta ptr
        lda #>tun_title
        sta ptr + 1
        lda #TUN_ROW
        sta draw_row
        lda #TUN_COL
        sta draw_col
        lda #TUN_LEN
        sta draw_len
        lda #COL_TITLE
        sta draw_ink
        lda #0
        sta draw_rev
        jsr draw_text
        lda #0
        sta menu_count
        sta menu_sel
        lda prog_open
        and #(1 << 0)           ; 1, zone 1
        beq @zone2
        lda #1
        sta tunnel_id
        lda #<zone_nm1
        sta menu_lo
        lda #>zone_nm1
        sta menu_hi
        lda #ZONE1_NAME_LEN
        sta menu_len
        lda #MENU_ITEM0_ROW
        sta menu_row
        lda #MENU_ITEM_COL
        sta menu_col
        inc menu_count
@zone2: lda prog_open
        and #(1 << 1)           ; 2, zone 2
        beq @draw
        ldy menu_count
        lda #2
        sta tunnel_id,y
        lda #<zone_nm2
        sta menu_lo,y
        lda #>zone_nm2
        sta menu_hi,y
        lda #ZONE2_NAME_LEN
        sta menu_len,y
        lda #MENU_ITEM0_ROW
        cpy #0
        beq @row
        lda #MENU_ITEM1_ROW
@row:   sta menu_row,y
        lda #MENU_ITEM_COL
        sta menu_col,y
        inc menu_count
@draw:  lda #SCR_TUNNEL
        sta screen_id
        jsr draw_items
        jmp flush_queue

; tunnel_go: the highlighted zone. prog_node NODE_NONE picks its start.
tunnel_go:
        ldy menu_sel
        lda tunnel_id,y
        sta prog_zone
        lda #NODE_NONE
        sta prog_node
        jsr load_zone
        jmp show_map

; poll_pass: dbg_pass marks the stop under the traveller when that
; stop is the next one. dbg_stars is clamped to 0..3. Passing the
; gate opens the next zone. A zone with no map file stays put.
poll_pass:
        lda zone_loaded
        beq @out
        lda dbg_pass
        beq @out
        lda #0
        sta dbg_pass
        ldx map_node
        jsr node_addr
        ldy #NODE_PASS
        lda (ptr),y
        cmp #NODE_NONE
        beq @out
        sta draw_len
        ldx prog_zone
        dex
        cmp prog_passed,x
        bne @out
        lda dbg_stars
        cmp #4
        bcc @use
        lda #3
@use:   pha
        jsr star_ptr
        pla
        ldy #0
        sta (cptr),y
        ldx prog_zone
        dex
        inc prog_passed,x
        lda prog_passed,x
        cmp MAP_BASE + 6
        bcc @show
        lda prog_zone
        cmp #ZONE_MAX
        bcs @show
        tay
        lda bit_tab,y
        ora prog_open
        sta prog_open
        lda prog_zone
        cmp #ZONE_MAPS
        bcs @show
        inc prog_zone
        lda #NODE_NONE
        sta prog_node
        jsr load_zone
@show:  jmp show_map
@out:   rts
