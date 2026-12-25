; Typing Saga constants. Every tuneable number lives here.
;
; Memory map, VIC bank 2 ($8000-$BFFF).
;
; The VIC sees a 16 KB bank. In bank 2 the 4 KB window at $9000 is the
; character ROM, not RAM, so a font placed at $9000 would be the Commodore
; ROM (which we do not use) and our bytes would be invisible. Bank 2 is
; still the right choice: the screen and our 2 KB font both fit in the RAM
; the VIC can see at $8000-$8FFF, and the loader can live at $C000, clear
; of the unpacked main program and of the KERNAL.
;
;   $0000-$00FF  zero page. Ours is $10-$3F. The exomizer decruncher uses
;                $9E $9F $A7 $A8 $AE $AF $FD $FE $FF while it runs, which
;                is after KERNAL LOAD has finished with $AE.
;   $0400-$07BF  main BSS. clear_bss wipes four pages, including the
;                meteor state at $07C0-$07F2. $07F3-$07FE stays free,
;                ahead of the packed load word at $07FF.
;   $0801-$5FFF  MAIN, unpacked in place. Code, font image, screen image.
;                ld65 fails the build at $6000, where the zone map lands.
;   $6000-$77FF  zone map unpacked by load_module (screen, colour, graph)
;   $8000-$83FF  sprite images in the VIC bank
;   $8000-$803F  sprite 0, the mouse pointer (64-byte slot)
;   $83C0-$83FF  sprite 4, the pointer's black outline (slot 15)
;   $8040-$807F  traveller walk frame 0 (sprite 1, pointer slot 1)
;   $8080-$80BF  traveller walk frame 1 (sprite 1, pointer slot 2)
;   $80C0-$80FF  floppy icon (sprite 2, pointer slot 3, hires)
;   $8400-$87E7  screen (1000 bytes)
;   $87F8-$87FF  sprite pointers. Sprite 0's pointer is $87F8.
;   $8800-$8FFF  our 256-glyph font (2 KB), every screen except the map
;   $9000-$9FFF  VIC character ROM (CPU RAM if BASIC is out; not for the VIC)
;   $A000-$A7FF  this zone's map charset. Nothing else uses it. The VIC
;                sees RAM here. load_module unpacks z1chr / z2chr in place.
;   $A800-$A801  packed load word for the TEACH module
;   $A802-$BDFF  TEACH module, unpacked by load_module (code and text)
;   $BE00-$BFFF  teacher BSS
;   $C000-       resident loader. Later modules call load_module here.
;   $D800-$DBE7  colour RAM
;
; $DD00 bits 0-1 select the bank as (3 - bits). Bits = 1 is bank 2.
; $D018 bits 7-4 are the screen, in 1 KB steps. $10 is +$0400.
; Bits 3-1 are the font, in 2 KB steps (A13-A11). Bit 1 alone is +$0800.
; $12 selects screen $8400 and font $8800.
; $18 selects screen $8400 and font $A000, and only the map uses it.

SCREEN          = $8400
FONT            = $8800
COLORRAM        = $D800
MAIN_ENTRY      = $0801
TEACH_BASE      = $A802
LOADER          = $C000

; VIC mode. D016_MODE is multicolor (bit 4) and 40 columns (bit 3).
VIC_BANK_BITS   = $01
D018_VALUE      = $12
D016_MODE       = $18
D011_ON         = $1B
D011_OFF        = $0B
RASTER_LINE     = 250
; Map title and status are hires white. $D021 is the zone floor, so
; those two rows would show the floor through every clear pixel.
; The IRQ turns $D021 black on the title's last scanline and again
; on the blank row above the status line. VICE uses the same 25-row
; window on NTSC and PAL: row 0 is line 51, YSCROLL is 3.
MAP_SPLIT_LINE  = 57
MAP_ROW1_LINE   = 58
MAP_BAR_LINE    = 235
; The loader's map IRQ reads these. main.s asserts the labels match.
SCREEN_ID       = $0457
MAP_PHASE       = $050B
MAP_BG_LATCH    = $050D

; Palette. BG is $D021 (also multicolor %00). MC1 is $D022 (%01),
; MC2 is $D023 (%10). Finger ink is the low 3 bits; a multicolor cell
; ORs in bit 3.
;
; A legend at rest is the reverse glyph (screen code + 128): the letter
; is background, so it is black, and the cell is the finger ink. Only
; the light inks of 0-7 keep a black letter readable. Red and blue are
; too dark, and purple is weak, so those are not finger letters.
; White is a finger now, so a held key cannot "turn white". It inverts:
; the legend swaps back to the normal glyph (ink letter on black) and
; the multicolor face drops to LIT_FACE. Black reads as pressed; the
; grey bevel (MC1/MC2) stays.
BORDER          = 0
BG              = 0
MC1             = 15
MC2             = 11
LIT_FACE        = 0

; Index yellow, middle cyan, ring green, pinky white. The thumb is the
; space bar, which has no legend, so it can be purple.
COL_PINKY       = 1
COL_RING        = 5
COL_MIDDLE      = 3
COL_INDEX       = 7
COL_THUMB       = 4

COL_TITLE       = 7
COL_STATUS      = 1
COL_HINT        = 3
COL_TEXT        = 1
COL_CURSOR      = 7
COL_STAGE       = 6
COL_RULE        = 6

; Screen geometry, 40 by 25.
TITLE_ROW       = 0
ART_ROW         = 1
STATUS_ROW      = 2
STATUS_COL      = 1
STATUS_LEN      = 25
HINT_ROW        = 3
HINT_COL        = 1
TEXT_ROW        = 4
TEXT_COL        = 1
TEXT_W          = 38
TEXT_H          = 5
STAGE_ROW       = 12
RULE_ROW        = 14
KB_ROW          = 15
KEY_W           = 2
KEY_H           = 2
ROW_INDENT      = 2
FKEY_X          = 36
SPACE_X         = 8
SPACE_W         = 20

CURSOR_CH       = 18
DBG_IDLE        = $FF

; Loader bar, on the KERNAL screen at $0400 (ROM font, bank 0).
BAR_ROW         = 12
BAR_COL         = 4
BAR_W           = 32
MSG_ROW         = 8
MSG_COL         = 10

; Key actions and queued events. Events sit at $80 so a glyph cannot
; look like one: hires glyphs are 0-127. Menus consume the navigation
; events only. The typing screen also consumes glyphs, delete, and OK.
ACT_DEL         = 1
ACT_RET         = 2
ACT_STOP        = 4
ACT_CUD         = 8
ACT_CLR         = 16
EV_DEL          = $81
EV_OK           = $82
EV_UP           = $83
EV_DOWN         = $84
EV_LEFT         = $85
EV_RIGHT        = $86
EV_BACK         = $87
EV_CLICK        = $88
EV_POINT        = $89
EV_QUIT         = $8A
Q_MASK          = 15

; Screens. The main loop dispatches on this.
SCR_TITLE       = 0
SCR_MENU        = 1
SCR_SETTINGS    = 2
SCR_TYPE        = 3
SCR_LESSON      = 4
SCR_GAME        = 5
SCR_GATE        = 6
SCR_TUNNEL      = 7
SCR_MAP         = 8
SCR_RESULT      = 9
SCR_WHO         = 10
SCR_NAME        = 11
SCR_ROLE        = 12
SCR_PW          = 13
SCR_TLIST       = 14
SCR_REVIEW      = 15
SCR_THOME       = 16
SCR_RZONE       = 17
SCR_RSTOP       = 18
SCR_RACT        = 19
SCR_RCONF       = 20

; 1351 in control port 1. Bits 7-6 of $DC00 select the SID pot mux:
; 01 is port 1, 10 is port 2. $7F keeps bits 5-0 high (no extra row)
; and bits 7-6 = 01. Bit 7 low also selects keyboard row 7, so the
; mux is applied only after the matrix scan.
POT_PORT1       = $7F
; Debug mouse. 0 = hardware pots. 1 = absolute pixel poke.
; 2 = raw pot-byte poke through the same 6-bit wrap math.
DBG_MOUSE_HW    = 0
DBG_MOUSE_ABS   = 1
DBG_MOUSE_POT   = 2

; Pointer. Sprite slot 0 is the first 64 bytes of the VIC bank.
; A pixel of (0, 0) is the top-left text cell, which is sprite
; coordinate (24, 50) on NTSC.
SPRITE_DATA     = $8000
SPRITE_SLOT     = 0
; Hardware sprite 4 draws the black outline one pixel up and left of
; the white pointer, so the tip stays the hotspot on every map colour.
PTR_LINE_SLOT   = 15
PTR_LINE_SPR    = 4
SPRITE_X0       = 24
SPRITE_Y0       = 50
MOUSE_X0        = 160
MOUSE_Y0        = 100
MOUSE_XMAX      = 319
MOUSE_YMAX      = 199
COL_POINTER     = 1
COL_POINTER_LINE = 0
COL_MENU        = 1
COL_MENU_HI     = 7
MARK_COL        = 2
CHECK_CH        = 17
COL_MARK        = 5

; Title and menu geometry. Item hit boxes share one column and width.
TITLE_NAME_ROW  = 8
TITLE_NAME_COL  = 14
TITLE_NAME_LEN  = 11
TITLE_HINT_ROW  = 12
TITLE_HINT_COL  = 9
TITLE_HINT_LEN  = 21
MENU_TITLE_ROW  = 2
MENU_SUB_ROW    = 4
MENU_TITLE_COL  = 14
MENU_ITEM_COL   = 4
MENU_HIT_W      = 28
MENU_ITEM0_ROW  = 8
MENU_ITEM1_ROW  = 10
MENU_ITEM2_ROW  = 12
MENU_ITEM3_ROW  = 14
MENU_START_LEN  = 5
MENU_SET_LEN    = 8
MENU_PRINT_LEN  = 17
SET_PC_LEN      = 25
SET_C64_LEN     = 14
SET_BACK_LEN    = 4
SET_SND_LEN     = 10
; Role screen, between title and who's typing. Items ride the menu rows.
ROLE_TITLE_COL  = 14
ROLE_TITLE_LEN  = 12
ROLE_STUDENT_LEN = 7
ROLE_TEACHER_LEN = 7
; Teacher student list: the roster rows plus Log out.
TLIST_TITLE_COL = 13
TLIST_TITLE_LEN = 14
LOGOUT_LEN      = 7
; Teacher password, TEACHER.PW on the disk. 16 bytes: version, length,
; the 12 folded bytes walked with a running add, a sum check over
; +0..+13, a zero. A folded byte is the PETSCII letter or digit,
; $20 where there is none. Not security, just not plain text.
PW_VER          = 1
PW_MIN          = 4
PW_MAX          = 12
PW_FILE_SIZE    = 16
PW_KEY          = $A7
PW_STEP         = 29
PW_BASE         = 11
PW_SUM_OFF      = 14
PW_MODE_ENTER   = 0
PW_MODE_SET1    = 1
PW_MODE_SET2    = 2
PW_ROW          = 6
PW_COL          = 4
PW_OK_ROW       = 10
PW_BACK_ROW     = 12
PW_OK_LEN       = 2
PW_BACK_LEN     = 4
; Title, centered. (40 - len) / 2.
PW_TITLE_LEN    = 16
PW_TITLE_COL    = 12
PW_SET_LEN      = 20
PW_SET_COL      = 10
PW_AGAIN_LEN    = 13
PW_AGAIN_COL    = 13
PW_FNAM_LEN     = 10
; Row 22 messages, red.
PW_WRONG_LEN    = 14
PW_NOMATCH_LEN  = 13
PW_SHORT_LEN    = 18
PW_BADFILE_LEN  = 17
PW_CHANGED_LEN  = 16
; Teacher home: the title, and the three menu items at WHO_ROW0 + 2*i.
THOME_TITLE_COL = 16
THOME_TITLE_LEN = 7
THOME_STUDENTS_LEN = 8
THOME_PLAY_LEN    = 12
THOME_PW_LEN      = 15
RS_DONE_OK      = 1             ; review after a reset: say DONE
RS_DONE_DISK    = 2             ; review after a reset: the save failed
THOME_ITEMS       = 4           ; Students, Play lessons, Change pw, Log out
TLIST_BACK_LEN  = 4             ; "Back", the teacher list's last row
BACK_HINT_ROW   = 24
BACK_HINT_COL   = 13
BACK_HINT_LEN   = 14
B_HINT_COL      = 13
B_HINT_LEN      = 14
MET_BACK_ROW    = 23
Z4_HINT_LEN     = 15            ; "RUN/STOP = BACK", zone 4 only

; B and Q are matrix indexes (row * 8 + column), so shift and layout
; do not move them. F and J are the home-row index fingers.
KEY_F           = 21
KEY_B           = 28
KEY_J           = 34
KEY_Q           = 62

; Floppy. Hires sprite 2, bottom right. X is past 255, so bit 2 of
; $D010 is set. The flag bytes live in the cassette buffer, which the
; loader and the main program both reach. A tick every 32 bytes is
; about 4 Hz on a 1541.
FLOP_FLAG       = $0334
FLOP_COUNT      = $0335
; Eight matrix bytes saved across a transfer. $033C is the tape
; buffer; tape is unused, so the last two bytes may sit there.
KEY_SNAP        = $0336
FLOP_SLOT       = 3
FLOP_DATA       = $80C0
FLOP_X          = 320
FLOP_Y          = 229
COL_FLOP        = 1
FLOP_MASK       = 31

; "START TYPING WHEN READY" on the HUD row. 23 cells, centered.
READY_COL       = 8
READY_LEN       = 23
; Meteor Shower: "PRESS ANY KEY TO START". 22 cells, centered.
MET_READY_COL   = 9
MET_READY_LEN   = 22

; Map status. The play prompt is shortened so Q=QUIT fits at the right.
ST_PLAY_LEN     = 12
ST_QUIT_COL     = 32
ST_QUIT_LEN     = 6

; Module ids for load_module. Zones 1 and 2 line up with their ids,
; but zone 3 does not: id 3 is the Home Meadow charset, so loader.s
; looks the module up from the zone number instead.
MOD_MAIN        = 0
MOD_ZONE1       = 1
MOD_ZONE2       = 2
MOD_CHR1        = 3
MOD_CHR2        = 4
MOD_TEACH       = 5
MOD_SPRITE      = 6
MOD_ZONE3       = 7
MOD_CHR3        = 8
MOD_ZONE4       = 9
MOD_CHR4        = 10
MOD_ZONE5       = 11
MOD_CHR5        = 12

; Map screen: font at $A000. Every other screen stores D018_VALUE.
MAP_D018        = $18
MAP_FONT        = $A000

; jsr here. loader.s keeps a jump at this address.
LOAD_MODULE     = $C003
MAP_BARS        = $C006
MAP_KEYS        = $C009
MAP_SYNC        = $C00C

; Map image. Unpacked at MAP_BASE by the zone file. The header is 16
; bytes, then 1000 screen bytes, 1000 colour bytes, then nodes.
;   header +0 zone, +1 bg, +2 mc1, +3 mc2, +4 node count,
;   +5 start node, +6 stop count, +8 route offset from MAP_BASE.
;   +12/+13 meteor-word blob offset (zones 3, 4, and 5, 0 elsewhere).
; A node is 18 bytes:
;   +0 type, +1 col, +2 row, +3 pass index ($FF if none),
;   +4 lesson number, +5 four neighbours, +9 four route indexes,
;   +13 four route lengths. $FF is no neighbour.
; Route bytes are (col, screen row) pairs. The pair index is one byte.
MAP_BASE        = $6000
MAP_HDR         = 16
MAP_SCREEN      = $6010
MAP_COLOR       = $63F8
MAP_NODES       = $67E0
NODE_SIZE       = 18
NODE_TYPE       = 0
NODE_COL        = 1
NODE_ROW        = 2
NODE_PASS       = 3
NODE_NUM        = 4
NODE_N          = 5
NODE_OFF        = 9
NODE_LEN        = 13
NODE_NONE       = $FF
NT_LESSON       = 1
NT_GAME         = 2
NT_GATE         = 3
NT_TUNNEL       = 4
NT_START        = 5
DIR_UP          = 0
DIR_DOWN        = 1
DIR_LEFT        = 2
DIR_RIGHT       = 3

; How many zones have a map file. A later zone can be "open" and
; still have nothing to load.
ZONE_MAX        = 8
ZONE_MAPS       = 5

; One cell step every N frames. Short paths stay quick in the tests.
WALK_EVERY      = 2

; Map music: one note every N frames, sixteen steps per pass.
NOTE_FRAMES     = 14

; Traveller sprite. Slot 1 is frame 0. Slot 2 is frame 1.
; On the map the sprite is multicolor: $D025 black, $D026 light red,
; $D028 light blue. TRAV_DX / TRAV_UP put its feet on the stop panel.
; The meteor cannon stays hires and uses COL_TRAV.
TRAV_DATA       = $8040
TRAV_SLOT       = 1
TRAV_DX         = 2
TRAV_UP         = 10
SPR_MC1         = 0
SPR_MC2         = 10
COL_TRAV        = 7
COL_TRAV_MAP    = 14
; Locked panels. A multicolor cell's own colour is only 0-7, so
; grey is impossible and 11 would show as cyan. Black (0|8) keeps
; the white number readable. The gate is not painted with this.
COL_LOCKED      = 8
COL_OPEN        = 10
COL_STAR        = 7
COL_PASSED      = 14
STAR_CH         = 16

; Rabbit traveller. The body is the multicolor sprite (RAB_BODY_SPR) and
; the outline is a hires sprite drawn in front of it at the same x and y.
; Frames, in hop order: 0 crouch, 1 push, 2 air, 3 land. Idle is land.
; Body images are copied to RAB_DATA (slots 4-7); the outline to +$100.
RAB_DATA        = $8100
RAB_SCRATCH     = $8300
RAB_PARK_BODY   = $8340
RAB_PARK_LINE   = $8380
RAB_PARK_BODY_C = 13
RAB_PARK_LINE_C = 14
RAB_BODY_SLOT0  = 4
RAB_LINE_SLOT0  = 8
RAB_FRAMES      = 4
RAB_IDLE        = 3
RAB_STEPS       = 12
RAB_BODY_SPR    = 3
RAB_MC1         = 10
RAB_MC2         = 1
RAB_BODY_COL    = 8
RAB_LINE_COL    = 0

; Lesson picture title is the 11 cells of "TYPING SAGA".
LESSON_TITLE_LEN = 11
SOON_ROW        = 10
SOON_COL        = 14
SOON_LEN        = 11
GATE_ROW        = 10
GATE_COL        = 15
GATE_LEN        = 9
TUN_ROW         = 2
TUN_COL         = 17
TUN_LEN         = 6
ZONE1_NAME_LEN  = 11
ZONE2_NAME_LEN  = 9
ZONE3_NAME_LEN  = 10
ZONE4_NAME_LEN  = 10
ZONE5_NAME_LEN  = 9

; Progress RAM, shaped for the stage-4 student file.
;   prog_ver +0  version (PROG_FILE_VER)
;   prog_layout +1  0 = PC, 1 = C64
;   prog_zone +2  1-based zone the traveller is in
;   prog_node +3  node, or NODE_NONE to mean the map's start
;   prog_open +4  bit 0 = zone 1 is open (1 << zone-1)
;   prog_passed +5  eight bytes, stops passed in that zone
;   prog_stars +13  eight by eight star counts, 0..3
PROG_FILE_VER   = 2
PROG_PASSED_OFF = 5
PROG_STARS_OFF  = 13
; Stops per zone: prog_passed and the score tables are indexed by a flat
; k = zone * STOPS_PER_ZONE + stop.
STOPS_PER_ZONE  = 8
; Every zone has exactly seven scored stops (five lessons, the game,
; the gate); the eighth block byte is padding. A zone counts as fully
; passed at STOPS_SCORED. gen_map.check enforces the seven.
STOPS_SCORED    = 7
; Teacher play: every stop in the zone is open. 8 is past the last
; pass index, so a stop never matches prog_passed and the frontier
; never advances. prog_open opens every zone that has a map file.
PLAY_ALL_PASSED = 8
PLAY_OPEN_ZONES = (1 << ZONE_MAPS) - 1    ; 31, zones 1 to 5

; Lesson text lives in the zone image. Header bytes 10 and 11 are the
; directory's offset from MAP_BASE. A drill holds the cursor on a wrong
; key. The gate moves on, and it also ends at GATE_SECS. LES_W is 32 so
; the column is the low five bits. A string is at most 240 characters.
MAP_LES         = 10
MAP_MET         = 12
LES_REC         = 10
LES_FLAG_GATE   = 1
DRILL_HOLD      = 1
GATE_MOVE       = 2
GATE_SECS       = 60
LES_W           = 32
LES_ROW0        = 4
LES_CUR_ROW     = 5
LES_ROW1        = 6
LES_COL         = 1
HUD_ROW         = 2
; The picture's status line sits on this row, so the HUD clears it
; and writes TIME, WPM, and ACC into these columns.
HUD_LAB_TIME    = 0
HUD_CLOCK_COL   = 5
HUD_LAB_WPM     = 12
HUD_WPM_COL     = 16
HUD_LAB_ACC     = 22
HUD_ACC_COL     = 26
HUD_TIME_LEN    = 4
HUD_WPM_LEN     = 3
HUD_ACC_LEN     = 3
LES_OK          = 5
LES_BAD         = 2
LES_AHEAD       = 1
; Results rows. Numbers are three columns, space where a leading zero was.
RES_GROSS_ROW   = 4
RES_ACC_ROW     = 6
RES_NEXT_ROW    = 8
RES_MARK_COL    = 13
RES_NEXT_LEN    = 8
RES_MID_LEN     = 9
RES_ALL_LEN     = 12
RES_ERR_ROW     = 10
RES_STAR_ROW    = 12
RES_PASS_ROW    = 14
RES_WORST_ROW   = 16
RES_GO_ROW      = 18
RES_NUM_COL     = 8
RES_STAR_COL    = 8
RES_WORST_COL   = 8
RES_PASS_LEN    = 6
RES_AGAIN_LEN   = 9
; Hollow star. Hires, so its ink stays in 0..7. 156 is past the plates.
STAR_EMPTY      = 156
LES_MARK_N      = 30
KEY_ERR_N       = 64
SESS_KEEP       = 8
SESS_SIZE       = 5

; Both gross WPM and accuracy are required. Accuracy is 90 / 95 / 98
; in every zone. Zones 4-6 hold the bar: those keys are shifts,
; numbers, and symbols.
Z1_PASS_WPM     = 10
Z1_PASS_ACC     = 90
Z1_STAR2_WPM    = 15
Z1_STAR2_ACC    = 95
Z1_STAR3_WPM    = 20
Z1_STAR3_ACC    = 98
Z2_PASS_WPM     = 12
Z2_PASS_ACC     = 90
Z2_STAR2_WPM    = 17
Z2_STAR2_ACC    = 95
Z2_STAR3_WPM    = 22
Z2_STAR3_ACC    = 98
Z3_PASS_WPM     = 14
Z3_PASS_ACC     = 90
Z3_STAR2_WPM    = 19
Z3_STAR2_ACC    = 95
Z3_STAR3_WPM    = 24
Z3_STAR3_ACC    = 98
Z4_PASS_WPM     = 15
Z4_PASS_ACC     = 90
Z4_STAR2_WPM    = 20
Z4_STAR2_ACC    = 95
Z4_STAR3_WPM    = 26
Z4_STAR3_ACC    = 98
Z5_PASS_WPM     = 15
Z5_PASS_ACC     = 90
Z5_STAR2_WPM    = 20
Z5_STAR2_ACC    = 95
Z5_STAR3_WPM    = 26
Z5_STAR3_ACC    = 98
Z6_PASS_WPM     = 15
Z6_PASS_ACC     = 90
Z6_STAR2_WPM    = 20
Z6_STAR2_ACC    = 95
Z6_STAR3_WPM    = 26
Z6_STAR3_ACC    = 98
Z7_PASS_WPM     = 18
Z7_PASS_ACC     = 90
Z7_STAR2_WPM    = 24
Z7_STAR2_ACC    = 95
Z7_STAR3_WPM    = 30
Z7_STAR3_ACC    = 98
Z8_PASS_WPM     = 20
Z8_PASS_ACC     = 90
Z8_STAR2_WPM    = 28
Z8_STAR2_ACC    = 95
Z8_STAR3_WPM    = 35
Z8_STAR3_ACC    = 98

; Student file v2. One SEQ file per student. The directory is the list:
; names ending in .TS. 272 bytes, so the file occupies two 1541 blocks.
; Bytes 0-76 are prog_ver through prog_stars. Bytes 77-271 are best_wpm,
; best_acc, stu_keys, the session count, and the sound flag.
;   +0   version (STU_VER)
;   +1   layout, 0 = PC, 1 = C64
;   +2   zone
;   +3   node, or NODE_NONE
;   +4   open bits, (1 << zone-1)
;   +5   passed[8]
;   +13  stars[64]
;   +77  best gross WPM[64]. v1 layout, no version bump.
;   +141 best accuracy[64]
;   +205 per-key error totals[64]
;   +269 session count, low byte then high byte
;   +271 sound flag, 1 = key sounds on. v1 files (STU_VER_V1) stop at
;        +270 and read as sound on; they save back as v2.
; Safe save never uses @0:. It writes NAME.TN, scratches NAME.TS, then
; renames. A .TN with no .TS is renamed on the way into who's typing.
; The list is paged: STU_SLOTS names per page, a More/First row to
; change page, then New student (or Log out). The disk is the limit.
STU_VER         = 2
STU_SIZE        = 272
STU_VER_V1      = 1
STU_SIZE_V1     = 271
STU_HDR         = 77
STU_SLOTS       = 5
STU_NAME_MAX    = 12
WHO_ROW0        = 6
WHO_TITLE_COL   = 13
WHO_TITLE_LEN   = 13
; Teacher score review. One row per completed stop, zone by zone, a
; blank row between zones, nothing past REV_LAST_ROW. Print report and
; Back sit under the table; row 22 stays free for messages.
REV_TITLE_ROW   = 0
REV_TITLE_COL   = 1
REV_SCORES_LEN  = 6
REV_NAME_COL    = 9
REV_INFO_ROW    = 1
REV_SESS_COL    = 1
REV_SESS_LEN    = 8
REV_SESS_NUM_COL = 10
REV_LAYOUT_COL  = 17
REV_TOP_ROW     = 3
REV_LAST_ROW    = 18
REV_LABEL_COL   = 1
REV_LESSON_LEN  = 6
REV_NUM_COL     = 8
REV_KIND_LEN    = 4
REV_STAR_COL    = 12
REV_STARS       = 3
REV_WPM_LAB_COL = 17
REV_WPM_COL     = 21
REV_ACC_LAB_COL = 26
REV_ACC_COL     = 30
REV_LAB_LEN     = 3
REV_NONE_LEN    = 21
REV_ITEM_ROW0   = 19        ; Print report, Reset scores, Back: one per row
REV_PRINT_LEN   = 12
REV_ZONE_STEP   = 8
RV_RESET_LEN    = 12        ; "Reset scores"
RV_DONE_LEN     = 4         ; "DONE"
; Teacher reset screens: clear scores or reset from here, off the review.
; The title is centred on MENU_TITLE_ROW; the name (plus zone, stop) sit
; centred on MENU_SUB_ROW.
RS_TITLE_COL    = 14        ; (40 - 12) / 2, centred "RESET SCORES"
RZONE_TITLE_LEN = 12        ; "RESET SCORES"
RACT_HINT_CLEAR_LEN = 33    ; "CLEAR: STARS AND BEST SCORES ONLY"
RACT_HINT_RESET_LEN = 28    ; "RESET: THIS AND ALL AFTER IT"
RS_LAB_W        = 8         ; a stop label is at most "LESSON 9"
RS_LABS_N       = 8
RS_LAB_STR_LEN  = 7         ; "LESSON " seed for a lesson label
RS_GAME_STR_LEN = 4         ; "GAME"
RS_TEST_STR_LEN = 4         ; "TEST"
; SCR_RACT: the action screen. Clear / Reset / Back at 6 / 8 / 10, the
; help line for the highlighted item at 14.
RACT_ROW_CLEAR  = 6
RACT_ROW_RESET  = 8
RACT_ROW_BACK   = 10
RACT_CLEAR_LEN  = 12        ; "Clear scores"
RACT_RESET_LEN  = 15        ; "Reset from here"
RACT_BACK_LEN   = 4         ; "Back"
RACT_HINT_ROW   = 14
RACT_HINT2_ROW  = 15
; SCR_RCONF: the confirm screen. The title is centred; the name + zone +
; stop are the centred subtitle; two body lines; No (the default) then Yes.
RCONF_CLEAR_T_LEN = 13      ; "CLEAR SCORES?"
RCONF_CLEAR_T_COL = 13      ; (40 - 13) / 2
RCONF_RESET_T_LEN = 16      ; "RESET FROM HERE?"
RCONF_RESET_T_COL = 12      ; (40 - 16) / 2
RCONF_DESC1_ROW   = 6       ; the two body lines, rows 6 and 7
RCONF_DESC2_ROW   = 7
RCONF_ROW_NO      = 10
RCONF_ROW_YES     = 12
RCONF_NO_LEN      = 11      ; "No, go back"
RCONF_YES_LEN     = 10      ; "Yes, clear" / "Yes, reset"
RCONF_CL1_LEN     = 33      ; "Stars and best scores go to zero."
RCONF_CL2_LEN     = 16      ; "It stays passed."
RCONF_RL1_LEN     = 32      ; "This stop and every one after it"
RCONF_RL2_LEN     = 21      ; "must be passed again."
; An empty teacher list says so under the Log out row.
TLIST_EMPTY_ROW = WHO_ROW0 + 4
TLIST_EMPTY_COL = 12
TLIST_EMPTY_LEN = 15
NEW_LEN         = 11
NEW_TITLE_COL   = 14
NAME_ROW        = 6
NAME_COL        = 4
NAME_HINT_ROW   = 8
NAME_HINT_COL   = 9
NAME_HINT_LEN   = 22
DISK_MSG_ROW    = 22
DISK_MSG_COL    = 1
DISK_DEV        = 8
DOS_PROTECT     = 26
DOS_FULL        = 72
DOS_NODISK      = 74
DOS_BANNER      = 73
DOS_MISSING     = 62
DOS_EXISTS      = 63
ERR_NEED        = 128
ERR_TAKEN       = 129
MSG_PROTECT_LEN = 13
MSG_FULL_LEN    = 9
MSG_NODISK_LEN  = 7
MSG_ERR_LEN     = 10
MSG_NEED_LEN    = 11
MSG_TAKEN_LEN   = 18
; Page row between the roster names and New student / Log out.
PAGE_MORE_LEN   = 7
PAGE_FIRST_LEN  = 10
LFN_DIR         = 2
LFN_DATA        = 3
LFN_CMD         = 15
SA_DIR          = 0
SA_DATA         = 2

; Printer. Device 4 is the MPS-801 / 1525. Secondary address 7 selects
; cursor-down mode, which is upper and lower case. Address 0 is the
; uppercase/graphics set. Logical file 4 is not a disk channel.
; The report stops after PRN_CAP characters so a stuck status returns.
PRN_DEV         = 4
PRN_SA          = 7
PRN_LFN         = 4
PRN_CAP         = 240
MSG_PRINTED_LEN = 7
MSG_NOPRN_LEN   = 10
LAY_PC_LEN      = 15
LAY_C64_LEN     = 14

; Teacher printed report. The stop label is padded to TP_LABEL_W; the
; WPM and ACC labels carry their own spacing. tp_cr resets prn_n after
; each line, so PRN_CAP applies per line, not over the whole page.
TP_TITLE_LEN    = 18
TP_STUDENT_LEN  = 8
TP_SESSIONS_LEN = 9
TP_LAYOUT_LEN   = 7
TP_WPM_LEN      = 6
TP_ACC_LEN      = 6
TP_PASSED_LEN   = 7
TP_STOPS_LEN    = 6
TP_LABEL_W      = 10

; Letter grade of the session's best attempt. Both the gross WPM and the
; accuracy have to clear the line, same rule as the stars. A miss on
; the higher line can still earn the line below.
GRADE_A_WPM     = 40
GRADE_A_ACC     = 98
GRADE_B_WPM     = 30
GRADE_B_ACC     = 95
GRADE_C_WPM     = 20
GRADE_C_ACC     = 90
GRADE_D_WPM     = 10
GRADE_D_ACC     = 80

; Meteor Shower. Words are characters. The state block is the free
; RAM above BSS and below the packed load word, and clear_bss wipes it.
; A city hit counts each untyped letter as typed-and-wrong.
; Accuracy falls. Gross WPM has no separate penalty.
MET_BASE        = $07C0
MET_RUN         = $07C0
MET_KIND        = $07C1
MET_SPAWNED     = $07C2
MET_QUOTA       = $07C3
MET_EVERY       = $07C4
MET_MARK        = $07C5
MET_ACC         = $07C6
MET_MAX         = $07C7
MET_INDEX       = $07C8
MET_SLOTS       = $07C9
MET_SCRATCH     = $07F4
MET_WSIZE       = 14
MET_NSLOT       = 3
W_ROW           = 0
W_COL           = 1
W_LEN           = 2
W_POS           = 3
W_PHASE         = 4
W_BLAST         = 5
W_BAD           = 6
W_TEXT          = 7
PHASE_FALL      = 1
PHASE_BLAST     = 2
MET_ROW0        = 3
MET_DROP        = 4
MET_CITY        = 21
MET_CANNON      = 22
MET_BLAST_N     = 20
; Quota per zone. Zone 5's round is Fishing: six catches end it, so
; its quota is shorter than zone 4's, not longer.
MET_Z1_QUOTA    = 8
MET_Z2_QUOTA    = 10
MET_Z3_QUOTA    = 12
MET_Z4_QUOTA    = 14
MET_Z5_QUOTA    = 6
MET_Z1_EVERY    = 36
MET_Z2_EVERY    = 24
MET_Z3_EVERY    = 18
MET_Z4_EVERY    = 15
MET_Z5_EVERY    = 12
MET_TITLE_COL   = 13
MET_TITLE_LEN   = 13
MET_ZONE_COL    = 33
MET_HINT_COL    = 10
MET_HINT_LEN    = 20
MET_NAME_LEN    = 6
MET_FISH_LEN    = 7                 ; "FISHING", the zone 5 result title
MET_MC1         = 9
MET_MC2         = 6
TILE_GRASS      = 28
TILE_WATER      = 29
TILE_TREE       = 30
TILE_ROCK       = 31
; 13 is green 5 with bit 3 set, so the grass and the tree are multicolor.
; 15 is yellow 7 with bit 3 set, so the rock is multicolor.
; 14 is blue 6 with bit 3 set: the zone 5 lake under the fishing words.
CITY_GRASS      = 13
CITY_ROCK       = 15
CITY_WATER      = 14
