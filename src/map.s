; World map. Included from main.s.
;
; A zone file unpacks at MAP_BASE. Its charset unpacks at MAP_FONT.
; The traveller (sprite 1) walks the graph one metatile at a time.
; Stops open in order. The status bar names the stop and its stars.
; Tunnel names match the name line in the maps/zoneN.txt files.

.segment "RODATA"

lesson_title:
        .byte "LESSON "
lesson_digit:
        .byte "1"
        .byte "   "
tun_title:
        .byte "TUNNEL"
zone_nm1:
        .byte "HOME MEADOW"
zone_nm2:
        .byte "TOP RIDGE"
zone_nm3:
        .byte "SAND DUNES"
zone_nm4:
        .byte "SNOW FIELD"
zone_nm5:
        .byte "PINE LAKE"
; The tunnel and the teacher screens walk these tables. Index by
; zone number minus one.
zone_lo:
        .byte <zone_nm1, <zone_nm2, <zone_nm3, <zone_nm4, <zone_nm5
zone_hi:
        .byte >zone_nm1, >zone_nm2, >zone_nm3, >zone_nm4, >zone_nm5
zone_len:
        .byte ZONE1_NAME_LEN, ZONE2_NAME_LEN, ZONE3_NAME_LEN, ZONE4_NAME_LEN, ZONE5_NAME_LEN
; Zone number to module id. The id is not the zone number: module 3
; is the Home Meadow charset, so the lookup is the table's job.
zone_mod:
        .byte MOD_ZONE1, MOD_ZONE2, MOD_ZONE3, MOD_ZONE4, MOD_ZONE5
zone_chr:
        .byte MOD_CHR1, MOD_CHR2, MOD_CHR3, MOD_CHR4, MOD_CHR5
st_start:
        .byte "START"
st_tunnel = tun_title
st_game:
        .byte "GAME"
st_test:
        .byte "TEST"
st_lesson = lesson_title
st_play:
        .byte " RETURN=PLAY"
st_quit:
        .byte "Q=QUIT"

.segment "CODE"

; enter_map: menu Start. Load the saved zone, then draw it.
enter_map:
        jsr load_zone
        jmp show_map

; leave_map: BACK from the map. The node is kept for the next visit.
; The menu is drawn in the main font, and sprite 1 goes back to hires.
leave_map:
        lda #0
        sta walk_on
        jsr music_stop
        lda map_node
        sta prog_node
        jsr save_face
        jsr stu_save
        lda teach_play
        beq @menu
        lda #0
        sta teach_play
        jmp show_thome
@menu:
        jsr show_menu
        jmp disk_msg

; quit_map: Q. Save the student, then the title, so the next person
; can pick themselves. It does not reset to BASIC. The save runs
; against a blank text frame, not the map charset in the text font.
quit_map:
        lda #0
        sta walk_on
        jsr music_stop
        lda map_node
        sta prog_node
        lda #0
        sta teach_play
        jsr save_face
        jsr stu_save
        jsr show_title
        jmp disk_msg

; teach_play_start: the teacher plays any lesson, no gates. Every stop in
; every zone is open (passed index 8 is past the last stop, so the
; frontier never advances), every zone with a map is reachable, and
; nothing is saved: stu_on stays 0, so leave_map's stu_save is a
; no-op. The tunnel list comes up first so the teacher picks the
; world. BACK from that list, before a world is loaded, returns to
; the teacher home. BACK from the map does too (see leave_map).
teach_play_start:
        jsr stu_fresh           ; clears stars/bests, zone 1, node none
        lda #0
        sta stu_on              ; stu_fresh set it to 1
        sta name_len            ; no student name
        sta zone_loaded         ; picker Back must not reopen a map
        lda #PLAY_OPEN_ZONES
        sta prog_open           ; stu_fresh opened zone 1 only
        lda #PLAY_ALL_PASSED
        sta prog_passed
        sta prog_passed + 1
        sta prog_passed + 2
        sta prog_passed + 3
        sta prog_passed + 4
        sta prog_passed + 5
        sta prog_passed + 6
        sta prog_passed + 7
        lda #1
        sta teach_play
        jmp show_tunnel

; save_face: a finished black frame with the floppy, screen on.
; DEN hides sprites, so the icon is shown only after the frame is
; complete. The slow save then keeps that picture.
save_face:
        lda stu_on
        beq @off
        jsr disk_show
        jsr screen_off
        jsr face_main
        jsr clear_display
        jsr disk_show
        jmp screen_on
@off:   jmp screen_off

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
        jsr disk_show
        jsr iec_off
        ; Zone 1 to ZONE_MAPS, so the table is at label minus one.
        ldy prog_zone
        lda zone_mod-1,y
        tax
        jsr LOAD_MODULE
        ; load_module ends with cli. The raster enable is still off,
        ; and the second file should see the same quiet bus.
        sei
        ; The charset is its own module and unpacks at $A000.
        ldy prog_zone
        lda zone_chr-1,y
        tax
        jsr LOAD_MODULE
        sei
        lda prog_zone
        sta zone_loaded
        jmp iec_on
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

; show_map: copy the resident image, then locks and the sprite.
; MET_KIND is cleared here, after a meteor result has already been titled,
; so the next lesson result is not titled METEOR. screen_id is set before
; the sprite is placed, so the feet land on the panel.
show_map:
        jsr screen_off
        lda #0
        sta walk_on
        sta MET_RUN
        sta MET_KIND
        ; screen_id before the sprite, so the feet land on the panel.
        lda #SCR_MAP
        sta screen_id
        jsr map_font_on
        jsr apply_palette
        jsr copy_map
        jsr resolve_node
        jsr overlay
        jsr stand_at_node
        jsr map_status
        jsr trav_on
        jsr screen_on
        jsr music_start
        jmp flush_queue

; map_font_on: screen $8400, font $A000. Sprite 1 is the rabbit outline
; (hires, black); sprite 3 is the rabbit body (multicolor, orange).
map_font_on:
        lda #MAP_D018
        sta $d018
        lda #RAB_LINE_COL
        sta $d028
        lda $d01c
        ora #(1 << 3)           ; 8, sprite 3 multicolor
        sta $d01c
        lda #RAB_MC1
        sta $d025
        lda #RAB_MC2
        sta $d026
        lda #RAB_BODY_COL
        sta $d02a
        rts

; map_font_off: the main font. Clear sprite 3's multicolor bit and give
; sprite 1 back the cannon's hires colour. Sprite 1 is always hires now.
map_font_off:
        lda #D018_VALUE
        sta $d018
        lda $d01c
        and #$f7                ; clear (1 << 3), sprite 3 multicolor
        sta $d01c
        lda #COL_TRAV
        sta $d028
        rts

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

; face_main: text font, plain colours, sprite 1 off.
; Called while the display is blank, before the new screen is drawn.
face_main:
        jsr map_font_off
        jsr plain_palette
        jmp trav_off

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

; node_through: carry set when a path may leave this node.
; Start and the tunnel stay waypoints. A lesson, the game, or the
; gate may be left only after it is passed (pass index strictly
; below the number already passed). The frontier itself is open
; but not a waypoint, so the only steps off it are back.
node_through:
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
        bcc @yes
        clc
        rts
@yes:   sec
        rts

; overlay: locked stops turn to COL_LOCKED. Passed stops with stars
; turn blue. The gate keeps the colour baked into the picture; the
; status bar says whether the test is open. Only colour RAM changes.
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
@adv:   inc draw_i
        jmp @next
@done:  rts

; paint_locked: the panel, in COL_LOCKED. A gate is left alone so the
; fort or tower keeps its own stone. The status bar carries the lock.
paint_locked:
        ldy #NODE_TYPE
        lda (ptr),y
        cmp #NT_GATE
        beq @out
        lda #COL_LOCKED
        jmp paint_block
@out:   rts

; paint_passed: a lesson or the game that already has stars turns blue.
; Open stops keep the colour baked into the map. The gate never does,
; locked or passed. Locked stops never reach here.
paint_passed:
        ldy #NODE_TYPE
        lda (ptr),y
        cmp #NT_LESSON
        beq @yes
        cmp #NT_GAME
        beq @yes
        rts
@yes:   jsr star_ptr
        ldy #0
        lda (cptr),y
        beq @out
        lda #COL_PASSED
        jsr paint_block
@out:   rts

; paint_block: A is the colour, including the multicolor bit.
; A stop is one metatile, so four cells. The gate never comes here.
; Its fort or tower keeps the colour baked into the picture.
; walk_base, walk_mark, walk_step, and walk_len are scratch. The
; overlay runs only while no walk is in progress. draw_i stays put.
paint_block:
        sta draw_ink
        ldy #NODE_COL
        lda (ptr),y
        sta walk_base
        ldy #NODE_ROW
        lda (ptr),y
        sta walk_mark
        lda #2
        sta walk_len
        lda #0
        sta walk_step
@dy:    lda #0
        sta walk_goal
@dx:    lda walk_mark
        clc
        adc walk_step
        jsr row_addr
        lda cptr
        clc
        adc walk_base
        sta cptr
        bcc @nc
        inc cptr + 1
@nc:    lda cptr
        clc
        adc walk_goal
        sta cptr
        bcc @nc2
        inc cptr + 1
@nc2:   lda cptr + 1
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        ldy #0
        lda draw_ink
        sta (cptr),y
        inc walk_goal
        lda walk_goal
        cmp walk_len
        bne @dx
        inc walk_step
        lda walk_step
        cmp walk_len
        bne @dy
        rts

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
        lda #RAB_IDLE
        jsr rab_frame
        jmp place_trav_cell

; trav_on / trav_off: sprite 1, and sprite 3 too on the map (the rabbit
; body). Off the map sprite 3 is always off. Sprite 0, the pointer,
; stays as it was.
trav_on:
        sei
        lda $d015
        ora #(1 << 1) + (1 << 3)
        sta $d015
        cli
        rts

trav_off:
        sei
        lda $d015
        and #$f5                ; clear (1 << 1) and (1 << 3)
        sta $d015
        cli
        rts

.segment "RODATA"
rab_along:
        .byte 0,2,4,6,8,8,8,8,10,12,14,16
rab_dy:
        .byte 0,$fa,$f8,$fa,0,0,0,0,$fa,$f8,$fa,0
rab_hop_frame:
        .byte 0,1,2,1,3,3,3,0,1,2,1,3
.segment "CODE"

; rab_frame: A is a rabbit frame, 0..3. Sprite 1 is the outline (hires,
; drawn in front); sprite 3 is the body (multicolor).
rab_frame:
        sta tmp
        lda #RAB_LINE_SLOT0
        clc
        adc tmp
        sta SCREEN + $03F9
        lda #RAB_BODY_SLOT0
        clc
        adc tmp
        sta SCREEN + $03FB
        rts

; place_trav_cell: draw_col and draw_row are the cell. Sprite x is
; col*8+24. On the map, two extra pixels right and ten up put the
; feet on the stop. The meteor cannon leaves those at zero.
; Columns past 28 set bit 1 of $D010 and leave bit 0 alone.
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
        lda screen_id
        cmp #SCR_MAP
        bne @placed
        lda ptr
        clc
        adc #TRAV_DX
        sta ptr
        bcc @placed
        inc ptr + 1
@placed:
        ldx walk_on
        beq @xoff_done
        lda rab_xsgn
        beq @xoff_done
        ldx rab_step
        lda rab_along, x
        sta tmp
        lda rab_xsgn
        bmi @xoff_neg
        lda ptr
        clc
        adc tmp
        sta ptr
        lda ptr + 1
        adc #0
        sta ptr + 1
        jmp @xoff_done
@xoff_neg:
        lda ptr
        sec
        sbc tmp
        sta ptr
        lda ptr + 1
        sbc #0
        sta ptr + 1
@xoff_done:
        sei
        lda ptr
        sta $d002               ; sprite 1 x
        lda ptr + 1
        bne @xhi
        lda $d010
        and #$f5                ; clear (1 << 1) and (1 << 3)
        sta $d010
        jmp @xdone
@xhi:   lda $d010
        ora #2 + 8              ; set (1 << 1) and (1 << 3), X bit 8
        sta $d010
@xdone: lda ptr
        sta $d006               ; sprite 3 x
        lda draw_row
        asl
        asl
        asl
        clc
        adc #SPRITE_Y0
        ldx screen_id
        cpx #SCR_MAP
        bne @yhop
        sec
        sbc #TRAV_UP
@yhop:  ldx walk_on
        beq @y
        sta tmp
        ldx rab_step
        lda rab_along, x
        sta cptr
        lda rab_ysgn
        beq @ydy
        bmi @yneg
        lda cptr
        clc
        adc tmp
        sta tmp
        jmp @ydy
@yneg:  lda tmp
        sec
        sbc cptr
        sta tmp
@ydy:   ldx rab_step
        lda rab_dy, x
        clc
        adc tmp
@y:     sta $d003               ; sprite 1 y
        sta $d007               ; sprite 3 y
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
        bne @quit
        jmp leave_map
@quit:  cmp #EV_QUIT
        bne @drop
        jmp quit_map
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
        ; Off an unpassed stop, the neighbour has to be a waypoint
        ; (already passed, or the start, or the tunnel).
        jsr node_through
        bcs @take
        lda ptr
        pha
        lda ptr + 1
        pha
        ldx path_nodes
        jsr node_addr
        jsr node_through
        pla
        sta ptr + 1
        pla
        sta ptr
        bcc @out
@take:  lda #1
        sta path_n
        lda #0
        sta path_i
        jmp begin_edge
@out:   rts

; map_click: the cell under the pointer. The current node is entered.
; Another node is a walk along the road toward it, cut where the road
; locks or is still unpassed (see cut_path).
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

; find_click: A is the node under the pointer, locked or not, or
; NODE_NONE. A hit is anywhere in the metatile. The gate's landmark
; is 2x2 metatiles, so its hit box is the whole fort. A locked node
; is a valid click: build_path cuts the walk short of it.
find_click:
        lda MAP_BASE + 4
        sta walk_dest
        ldx #0
@loop:  cpx walk_dest
        beq @none
        stx draw_i
        jsr node_addr
        lda #2
        sta draw_len
        ldy #NODE_TYPE
        lda (ptr),y
        cmp #NT_GATE
        bne @span
        lda #4
        sta draw_len
@span:  lda mouse_col
        ldy #NODE_COL
        sec
        sbc (ptr),y
        cmp draw_len
        bcs @next
        lda mouse_row
        ldy #NODE_ROW
        sec
        sbc (ptr),y
        cmp draw_len
        bcs @next
        lda draw_i
        rts
@next:  ldx draw_i
        inx
        jmp @loop
@none:  lda #NODE_NONE
        rts

; build_path: BFS over the road from map_node to walk_goal, then
; cut_path trims the visit list where the road locks or is still
; unpassed. Locked nodes are road too: the click may point past a
; gate, and the walk then ends at the gate. Carry set when
; path_nodes holds the nodes to visit, start excluded.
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
        ; Every neighbour joins the search, locked or not. cut_path
        ; below is what keeps the walk off locked road and stops it
        ; on the frontier. The road is a chain of at most nine nodes,
        ; so the queue never needs a tenth slot.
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
        jsr cut_path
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

; cut_path: drop the tail of path_nodes at the first node the
; traveller may not enter. The open nodes are a prefix of the road:
; the passed stops and the tunnel and start, then the frontier. A
; click past the frontier therefore ends on the frontier, and a
; click on a locked node ends on the last open node before it. The
; goal itself is walked to when it is open. The slot index rides
; the stack; the slot holds a node number, and that number goes to
; node_addr so ptr points at the record node_open reads. Carry set
; when nodes remain: an empty visit list means the click found no
; step to take.
cut_path:
        ldy #0
@loop:   cpy path_n
        beq @done
        tya
        pha
        tax
        lda path_nodes,x
        tax
        jsr node_addr
        jsr node_open
        pla
        tay
        bcs @keep
        sty path_n
        beq @none
@done:   sec
        rts
@none:   clc
        rts
@keep:   iny
        jmp @loop

; begin_edge: walk map_node toward path_nodes[path_i].
; The route index and length come from the source node's record.
begin_edge:
        lda #0
        sta rab_step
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
        lda dbg_hop
        beq @timed
        cmp #2              ; 2, hold
        beq @out
        lda #2
        sta dbg_hop
        jmp one_step
@timed: lda frames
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
        lda #RAB_IDLE
        jsr rab_frame
        jsr place_trav_cell
        jmp map_status
@move:  lda rab_step
        beq @cont
        jmp @place
@cont:  lda walk_step
        bne @arm_save
        ldx map_node
        jsr node_addr
        ldy #NODE_COL
        lda (ptr),y
        sta draw_col
        ldy #NODE_ROW
        lda (ptr),y
        sta draw_row
@arm_save:
        lda draw_col
        sta cptr
        lda draw_row
        sta cptr + 1
        jsr route_cell
        lda draw_col
        sec
        sbc cptr
        bpl @arm_xnz
        lda #$ff
        sta rab_xsgn
        lda #1
        sta rab_face
        jmp @arm_y
@arm_xnz:
        bne @arm_xpos
        lda #0
        sta rab_xsgn
        jmp @arm_y
@arm_xpos:
        lda #1
        sta rab_xsgn
        lda #0
        sta rab_face
@arm_y:
        lda draw_row
        sec
        sbc cptr + 1
        bpl @arm_ynz
        lda #$ff
        sta rab_ysgn
        jmp @arm_restore
@arm_ynz:
        bne @arm_ypos
        lda #0
        sta rab_ysgn
        jmp @arm_restore
@arm_ypos:
        lda #1
        sta rab_ysgn
@arm_restore:
        lda cptr
        sta draw_col
        lda cptr + 1
        sta draw_row
@place:
        jsr place_trav_cell
        ldx rab_step
        lda rab_hop_frame, x
        jsr rab_frame
        inc rab_step
        lda rab_step
        cmp #RAB_STEPS
        bcc @done
        jsr route_cell
        lda #0
        sta rab_step
        inc walk_step
@done:  lda rab_face
        cmp rab_loaded
        beq @done_rts
        sei
        sta rab_loaded
        jsr rab_mirror
        cli
@done_rts:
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

; map_status: row 24 names the stop under the traveller.
; An open lesson shows its stars and RETURN = PLAY. A locked lesson
; shows the same lesson line without that prompt, so the bar and the
; panel both say the stop is closed. Columns 0 and 39 stay the frame.
map_status:
        jsr bar_clear
        ldx map_node
        jsr node_addr
        ldy #NODE_TYPE
        lda (ptr),y
        cmp #NT_START
        bne @tun
        lda #2
        sta draw_col
        lda #<st_start
        ldx #>st_start
        ldy #5
        jsr bar_put
        jmp bar_quit
@tun:   cmp #NT_TUNNEL
        bne @game
        lda #2
        sta draw_col
        lda #<st_tunnel
        ldx #>st_tunnel
        ldy #6
        jsr bar_put
        jmp bar_quit
@game:  cmp #NT_GAME
        bne @gate
        lda #2
        sta draw_col
        lda #<st_game
        ldx #>st_game
        ldy #4
        jsr bar_put
        jmp bar_quit
@gate:  cmp #NT_GATE
        bne @les
        ; Open says TEST plus RETURN=PLAY. Locked says TEST alone.
        ; Both say Q=QUIT.
        jsr node_open
        lda #0
        bcc @gshut
        lda #1
@gshut: sta bar_open
        lda #2
        sta draw_col
        lda #<st_test
        ldx #>st_test
        ldy #4
        jsr bar_put
        lda bar_open
        beq @gout
        lda #6
        sta draw_col
        lda #<st_play
        ldx #>st_play
        ldy #ST_PLAY_LEN
        jsr bar_put
@gout:  jmp bar_quit
@les:   jmp bar_lesson

; bar_put: A/X point at the string, Y is the length. draw_col is set.
; Ink is white. A set bit in the map charset is the ink.
bar_put:
        sta ptr
        stx ptr + 1
        sty draw_len
        lda #24
        sta draw_row
        lda #1
        sta draw_ink
        lda #2                  ; skip spaces; the bar cell stays black
        sta draw_rev
        jmp draw_text

; bar_quit: "Q=QUIT" at the right of every status bar.
bar_quit:
        lda #ST_QUIT_COL
        sta draw_col
        lda #<st_quit
        ldx #>st_quit
        ldy #ST_QUIT_LEN
        jmp bar_put

; bar_clear: cols 1-38 of the status row, space on black.
bar_clear:
        lda #24
        jsr row_addr
        ldy #1
@c:     lda #32
        sta (cptr),y
        lda cptr + 1
        pha
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        lda #0
        sta (cptr),y
        pla
        sta cptr + 1
        iny
        cpy #39
        bne @c
        rts

; bar_lesson: "LESSON n   ***" and, when the stop is open, the play prompt.
; The digit sits at column 9 and the three stars at column 13.
bar_lesson:
        ldy #NODE_NUM
        lda (ptr),y
        sta walk_mark
        jsr node_open
        lda #0
        bcc @shut
        lda #1
@shut:  sta bar_open
        jsr star_ptr
        ldy #0
        lda (cptr),y
        cmp #4
        bcc @cnt
        lda #3
@cnt:   sta walk_step
        lda #2
        sta draw_col
        lda #<st_lesson
        ldx #>st_lesson
        ldy #7
        jsr bar_put
        lda #24
        jsr row_addr
        lda cptr
        clc
        adc #9
        sta cptr
        bcc @nd
        inc cptr + 1
@nd:    ldy #0
        lda walk_mark
        ora #$30
        sta (cptr),y
        lda cptr + 1
        pha
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        lda #1                  ; white, same ink as the status words
        sta (cptr),y
        pla
        sta cptr + 1
        lda #0
        sta walk_base
@star:  lda #24
        jsr row_addr
        lda cptr
        clc
        adc #13
        sta cptr
        bcc @ns
        inc cptr + 1
@ns:    lda cptr
        clc
        adc walk_base
        sta cptr
        bcc @ns2
        inc cptr + 1
@ns2:   ldy #0
        lda walk_base
        cmp walk_step
        bcs @hollow
        lda #STAR_CH
        bne @glyph
@hollow:
        lda #STAR_EMPTY
@glyph: sta (cptr),y
        lda cptr + 1
        pha
        clc
        adc #>(COLORRAM - SCREEN)
        sta cptr + 1
        lda #1                  ; white star on the black status row
        sta (cptr),y
        pla
        sta cptr + 1
        inc walk_base
        lda walk_base
        cmp #3
        bne @star
        lda bar_open
        beq @quit
        lda #16
        sta draw_col
        lda #<st_play
        ldx #>st_play
        ldy #ST_PLAY_LEN
        jsr bar_put
@quit:  jmp bar_quit

; enter_node: the stop the traveller is standing on.
; A locked stop is not entered. Return does nothing there.
enter_node:
        ldx map_node
        jsr node_addr
        jsr node_open
        bcc @out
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

; show_lesson / show_gate: the picture, then the drill or the minute
; test. The zone file holds the text. BACK does not pass the stop.
show_lesson:
show_gate:
        jsr screen_off
        lda #0
        sta walk_on
        jsr face_main
        jsr copy_screen
        jsr copy_color
        jsr draw_legends
        jsr lesson_open
        jsr screen_on
        jmp flush_queue

; show_game: Meteor Shower. Passing it uses the lesson result screen.
show_game:
        jmp meteor_open

; show_tunnel: zones that are open and have a map file. The menu
; widget draws them. Picking one loads that map at its start.
show_tunnel:
        jsr screen_off
        lda #0
        sta walk_on
        jsr face_main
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
        sta tmp                 ; zone index, 0-based
@zone:  ldx tmp
        cpx #ZONE_MAPS
        bcs @backit
        lda bit_tab,x
        and prog_open
        beq @next
        ldy menu_count          ; y = the menu item index
        txa
        clc
        adc #1                  ; the zone number
        sta tunnel_id,y
        lda zone_lo,x
        sta menu_lo,y
        lda zone_hi,x
        sta menu_hi,y
        lda zone_len,x
        sta menu_len,y
        tya
        asl                     ; two rows per item
        clc
        adc #MENU_ITEM0_ROW
        sta menu_row,y
        lda #MENU_ITEM_COL
        sta menu_col,y
        inc menu_count
@next:  inc tmp
        jmp @zone
@backit: ldy menu_count
        lda #<ui_back
        sta menu_lo,y
        lda #>ui_back
        sta menu_hi,y
        lda #SET_BACK_LEN
        sta menu_len,y
        tya
        asl
        clc
        adc #MENU_ITEM0_ROW
        sta menu_row,y
        lda #MENU_ITEM_COL
        sta menu_col,y
        inc menu_count
@draw:   lda #SCR_TUNNEL
        sta screen_id
        jsr draw_items
        jsr draw_back_hint
        jsr screen_on
        jmp flush_queue

; tunnel_go: the highlighted zone. prog_node NODE_NONE picks its start.
tunnel_go:
        lda menu_sel
        tay
        sta tmp
        lda menu_count
        sec
        sbc #1
        cmp tmp
        beq @back
        lda tunnel_id,y
        sta prog_zone
        lda #NODE_NONE
        sta prog_node
        jsr load_zone
        jsr stu_save
        jsr show_map
        jmp disk_msg
@back:  lda zone_loaded
        bne @map
        lda teach_play
        beq @map
        lda #0
        sta teach_play
        jmp show_thome
@map:   jmp show_map

; poll_pass: dbg_pass marks the stop under the traveller when that
; stop is the next one. dbg_stars is clamped to 0..3. Passing the
; gate opens the next zone. A zone with no map file stays put: the
; ZONE_MAPS test comes before the open bit is set, so the last
; mapped zone's gate opens nothing.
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
        cmp #ZONE_MAPS
        bcs @show
        tay
        lda bit_tab,y
        ora prog_open
        sta prog_open
        inc prog_zone
        lda #NODE_NONE
        sta prog_node
        jsr load_zone
@show:  jsr stu_save
        jsr show_map
        jmp disk_msg
@out:   rts
