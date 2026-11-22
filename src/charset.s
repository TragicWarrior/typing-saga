; One zone's map charset, linked so load_module unpacks it at MAP_FONT.
; ZONE is 1 or 2. The bytes come from tools/gen_map.py.

.setcpu "6502"

.include "constants.inc"

.segment "LOADADDR"
        .word MAP_FONT

.segment "CHRDATA"
.if ZONE = 1
        .incbin "src/gen/zone1.chr"
.elseif ZONE = 2
        .incbin "src/gen/zone2.chr"
.else
        .error "ZONE must be 1 or 2"
.endif
