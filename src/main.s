; Typing Saga stage 1. Unpacked at MAIN_ENTRY by the resident loader.
; Sets up the bank-2 screen, then a raster IRQ scans the keyboard.

.setcpu "6502"

.include "constants.inc"

.segment "LOADADDR"
        .word MAIN_ENTRY

.segment "ZEROPAGE"
iptr:   .res 2
icptr:  .res 2
idown:  .res 1
icount: .res 1
index:  .res 1
isave:  .res 1
iface:  .res 1          ; resting colour of the cell being painted
ptr:    .res 2
cptr:   .res 2
tmp:    .res 1
; The draw_text scratch lives here so every reference is two bytes
; instead of three. BSS keeps six bytes of padding where these sat,
; so the addresses pinned in constants.inc (MAP_PHASE and after)
; do not move.
draw_row:   .res 1
draw_col:   .res 1
draw_len:   .res 1
draw_ink:   .res 1
draw_rev:   .res 1
draw_i:     .res 1

.segment "BSS"
matrix_now:     .res 8
matrix_prev:    .res 8
matrix_held:    .res 8
matrix_old:     .res 8
matrix_edge:    .res 8          ; bits that changed this frame
q_buf:          .res 16
q_w:            .res 1
q_r:            .res 1
cur_r:          .res 1
cur_c:          .res 1
layout_mode:    .res 1          ; 0 = mimic PC, 1 = C64
ready:          .res 1
frames:         .res 2
dbg_row:        .res 1          ; $FF, or a matrix row to force down
dbg_col:        .res 1
dbg_shift:      .res 1
mouse_x:        .res 2          ; text-screen pixels, 0..319
mouse_y:        .res 1          ; 0..199
mouse_col:      .res 1
mouse_row:      .res 1
pot_x:          .res 1          ; last 6-bit X count
pot_y:          .res 1
pot_old:        .res 1
mbtn:           .res 1          ; bit 0 left, bit 1 right, 1 = down
mouse_hold:     .res 1          ; columns to ignore this frame
mouse_skip:     .res 1          ; first pot sample is a baseline
dbg_mouse:      .res 1          ; DBG_MOUSE_*
dbg_mx:         .res 2
dbg_my:         .res 1
dbg_mbtn:       .res 1
dbg_potx:       .res 1          ; raw pot byte, noise bit included
dbg_poty:       .res 1
dbg_psync:      .res 1          ; non-zero: capture pots, do not move
dbg_hop:        .res 1          ; 0 timed, 1 one step, 2 hold
screen_id:      .res 1
menu_sel:       .res 1
menu_count:     .res 1
menu_lo:        .res 8
menu_hi:        .res 8
menu_len:       .res 8
menu_row:       .res 8
menu_col:       .res 8
        .res 6                  ; was draw_row..draw_i, now zero page

; Student progress. Layout is documented at PROG_FILE_VER in constants.
prog_ver:       .res 1
prog_layout:    .res 1
prog_zone:      .res 1
prog_node:      .res 1
prog_open:      .res 1
prog_passed:    .res 8
prog_stars:     .res 64
map_node:       .res 1
zone_loaded:    .res 1
walk_on:        .res 1
walk_frame:     .res 1
rab_step:       .res 1
rab_xsgn:       .res 1          ; -1 / 0 / +1, pixels per along unit, x
rab_ysgn:       .res 1          ; -1 / 0 / +1, pixels per along unit, y
rab_face:       .res 1          ; 0 right, 1 left
rab_loaded:     .res 1          ; face the sprite data currently shows
walk_step:      .res 1
walk_len:       .res 1
walk_base:      .res 1
walk_mark:      .res 1
walk_dest:      .res 1
walk_goal:      .res 1
bar_open:       .res 1
path_n:         .res 1
path_i:         .res 1
; One entry per node. Both zone maps hold nine nodes, so the BFS
; queue (each node queued once), the parent map, and the visit list
; (start excluded, so eight at most) all fit nine bytes exactly.
path_nodes:     .res 9
bfs_q:          .res 9
bfs_par:        .res 9
tunnel_id:      .res 5          ; one byte per mapped zone; dbg_pass moved so this can grow
dbg_stars:      .res 1
teach_loaded:   .res 1          ; TEACH module is resident at $A802
teach_play:     .res 1          ; teacher is playing a lesson, not reviewing

met_hop_col:    .res 1          ; meteor cannon rabbit column
map_phase:      .res 1          ; 0 keyboard, 1 zone floor, 2 status bar
scan_busy:      .res 1          ; keyboard IRQ is running; a nested bar must not re-enter it
map_bg_latch:   .res 1          ; zone colour last stored into $D021 for the floor
dbg_pass:       .res 1          ; kept after the latches so MAP_PHASE stays put

.segment "CODE"

.assert screen_id = SCREEN_ID, error, "SCREEN_ID is stale"
.assert map_phase = MAP_PHASE, error, "MAP_PHASE is stale"
.assert map_bg_latch = MAP_BG_LATCH, error, "MAP_BG_LATCH is stale"

; main: screen off, copy the pictures, then the IRQ, then the echo loop.
main:
        sei
        cld
        ldx #$ff
        txs
        lda #$36
        sta $01
        jsr clear_bss
        ldx #0
        lda #0
@cass:  sta FLOP_FLAG,x
        inx
        cpx #10                 ; flag, count, and the 8 snap bytes
        bne @cass
        lda #DBG_IDLE
        sta dbg_row
        jsr setup_vic
        jsr copy_font
        ldx #MOD_SPRITE
        jsr LOAD_MODULE
        sei
        jsr restore_vic
        jsr init_pointer
        lda #PROG_FILE_VER
        sta prog_ver
        lda #1
        sta prog_zone
        sta prog_open           ; (1 << 0), zone 1 is open
        lda #NODE_NONE
        sta prog_node
        lda #1
        sta sound_on
        lda #$0f                ; voice 3 volume, filter off
        sta $d418
        jsr show_title
        jsr screen_on
        jsr install_irq
        cli
        lda #1
        sta ready

; Drain the IRQ queue. The IRQ only records events; the screen write
; happens here so the two never share a pointer.
main_loop:
        jsr MAP_SYNC
        jsr poll_walk
        jsr poll_pass
        jsr poll_lesson
        jsr poll_meteor
        jsr music_tick
        lda q_r
        cmp q_w
        beq main_loop
        tay
        lda q_buf,y
        iny
        pha
        tya
        and #Q_MASK
        sta q_r
        pla
        jsr handle_event
        jmp main_loop

; handle_event: A is a screen code, or one of the EV_* actions.
; Menus consume navigation events. The typing screen also takes glyphs.
handle_event:
        ldx screen_id
        cpx #SCR_TYPE
        beq @type
        cpx #SCR_LESSON
        beq @lesson
        cpx #SCR_NAME
        bne @pw
        jmp name_event
@pw:    cpx #SCR_PW
        bne @game
        jmp pw_event
@game:  cpx #SCR_GAME
        bne @nav
        jmp meteor_event
@nav:   jmp nav_event
@type:  cmp #EV_BACK
        bne @keys
        jmp show_menu
@lesson:
        jmp lesson_event
@keys:  cmp #EV_DEL
        bne @not_del
        jmp do_del
@not_del:
        cmp #EV_OK
        bne @not_ok
        jmp do_return
@not_ok:
        cmp #$80
        bcs @ignore
        jmp put_char
@ignore:
        rts

; clear_bss: four pages. The student file sits past $0500 and ends
; before the packed load word at $07FF.
clear_bss:
        ldx #0
        lda #0
@c:     sta $0400,x
        sta $0500,x
        sta $0600,x
        sta $0700,x
        inx
        bne @c
        rts

.include "screen.s"
.include "keyboard.s"
.include "ui.s"
.include "map.s"
.include "lesson.s"
.include "student.s"
.include "sound.s"
.include "music.s"
.include "print.s"
.include "meteor.s"
.include "teacher.s"

.segment "RODATA"

font_bin:
        .incbin "src/gen/font.bin"
screen_bin:
        .incbin "src/gen/screen.bin"
color_rle:
        .include "gen/color_rle.inc"

.include "gen/keys.inc"
