; One zone's map charset, linked so load_module unpacks it at MAP_FONT.
; ZONE is 1, 2, 3, 4, or 5. The bytes come from tools/gen_map.py.

.setcpu "6502"

.include "constants.inc"

.segment "LOADADDR"
        .word MAP_FONT

.segment "CHRDATA"
.if ZONE = 1
        .incbin "src/gen/zone1.chr"
.elseif ZONE = 2
        .incbin "src/gen/zone2.chr"
.elseif ZONE = 3
        .incbin "src/gen/zone3.chr"
.elseif ZONE = 4
        .incbin "src/gen/zone4.chr"
.elseif ZONE = 5
        .incbin "src/gen/zone5.chr"
.else
        .error "ZONE must be 1, 2, 3, 4, or 5"
.endif
