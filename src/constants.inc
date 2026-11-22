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
;   $0400-$04FF  main BSS (the load screen used this, then main owns it)
;   $0801-       MAIN, unpacked in place. Code, font image, screen image.
;   $8000-$83FF  free RAM in the VIC bank
;   $8400-$87E7  screen (1000 bytes)
;   $8000-$803F  sprite 0, the mouse pointer (64-byte slot)
;   $87F8-$87FF  sprite pointers. Sprite 0's pointer is $87F8.
;   $8800-$8FFF  our 256-glyph font (2 KB)
;   $9000-$9FFF  VIC character ROM (CPU RAM if BASIC is out; not for the VIC)
;   $C000-       resident loader. Later modules call load_module here.
;   $D800-$DBE7  colour RAM
;
; $DD00 bits 0-1 select the bank as (3 - bits). Bits = 1 is bank 2.
; $D018 bits 7-4 are the screen, in 1 KB steps. $10 is +$0400.
; Bits 3-1 are the font, in 2 KB steps (A13-A11). Bit 1 alone is +$0800.
; $12 selects screen $8400 and font $8800. $18 would select font $A000.

SCREEN          = $8400
FONT            = $8800
COLORRAM        = $D800
MAIN_ENTRY      = $0801
LOADER          = $C000

; VIC mode. D016_MODE is multicolor (bit 4) and 40 columns (bit 3).
VIC_BANK_BITS   = $01
D018_VALUE      = $12
D016_MODE       = $18
D011_ON         = $1B
D011_OFF        = $0B
RASTER_LINE     = 250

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
Q_MASK          = 15

; Screens. The main loop dispatches on this.
SCR_TITLE       = 0
SCR_MENU        = 1
SCR_SETTINGS    = 2
SCR_TYPE        = 3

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
SPRITE_X0       = 24
SPRITE_Y0       = 50
MOUSE_X0        = 160
MOUSE_Y0        = 100
MOUSE_XMAX      = 319
MOUSE_YMAX      = 199
COL_POINTER     = 1
COL_MENU        = 1
COL_MENU_HI     = 7

; Title and menu geometry. Item hit boxes share one column and width.
TITLE_NAME_ROW  = 8
TITLE_NAME_COL  = 14
TITLE_NAME_LEN  = 11
TITLE_HINT_ROW  = 12
TITLE_HINT_COL  = 9
TITLE_HINT_LEN  = 21
MENU_TITLE_ROW  = 2
MENU_TITLE_COL  = 14
MENU_ITEM_COL   = 4
MENU_HIT_W      = 28
MENU_ITEM0_ROW  = 8
MENU_ITEM1_ROW  = 10
MENU_START_LEN  = 5
MENU_SET_LEN    = 8
SET_PC_LEN      = 25
SET_C64_LEN     = 14

; Module ids for load_module. Stage 1 ships main only.
MOD_MAIN        = 0
