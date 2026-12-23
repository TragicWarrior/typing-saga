; One zone map, linked so KERNAL LOAD + exomizer unpack it at MAP_BASE.
; ZONE is 1, 2, or 3, passed by ca65 -D. The bytes come from
; tools/gen_map.py.

.setcpu "6502"

.include "constants.inc"

.segment "LOADADDR"
        .word MAP_BASE

.segment "MAPDATA"
.if ZONE = 1
        .incbin "src/gen/zone1.bin"
.elseif ZONE = 2
        .incbin "src/gen/zone2.bin"
.elseif ZONE = 3
        .incbin "src/gen/zone3.bin"
.else
        .error "ZONE must be 1, 2, or 3"
.endif
