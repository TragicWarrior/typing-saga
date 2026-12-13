.setcpu "6502"

.segment "LOADADDR"
        .word $8000

.segment "SPRITE"
        .incbin "gen/sprites.bin"
