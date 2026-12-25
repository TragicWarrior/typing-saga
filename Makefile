# Typing Saga — stage 1 build
#
#   make          build/typingsaga.d64
#   make run      ./play.sh
#   make test     headless VICE checks (Xvfb, no window)
#   make clean
#
# Needs cc65 (ca65/ld65), VICE (x64sc, c1541), exomizer 3 (zlib license,
# packs MAIN) and Python 3. The system ca65 is used on purpose.

CA65    := /usr/bin/ca65
LD65    := /usr/bin/ld65
C1541   := c1541
EXOMIZER := exomizer
PYTHON  := python3

SRC     := src
GEN     := $(SRC)/gen
BUILD   := build

.PHONY: all run test clean

all: $(BUILD)/typingsaga.d64

$(GEN):
	mkdir -p $(GEN) $(BUILD)

$(GEN)/font.bin: tools/gen_font.py tools/glyphs.py | $(GEN)
	$(PYTHON) tools/gen_font.py

$(GEN)/sprite.bin $(GEN)/traveller.bin $(GEN)/floppy.bin $(GEN)/rabbit.bin $(GEN)/sprites.bin &: tools/gen_sprite.py tools/gen_mapart.py tools/glyphs.py | $(GEN)
	$(PYTHON) tools/gen_sprite.py

$(GEN)/zone1.bin $(GEN)/zone2.bin $(GEN)/zone3.bin $(GEN)/zone4.bin $(GEN)/zone5.bin $(GEN)/zone1.chr $(GEN)/zone2.chr $(GEN)/zone3.chr $(GEN)/zone4.chr $(GEN)/zone5.chr $(GEN)/stops.inc &: tools/gen_map.py tools/gen_mapart.py tools/gen_lessons.py tools/gen_words.py tools/glyphs.py tools/keys.py data/words.txt maps/zone1.txt maps/zone2.txt maps/zone3.txt maps/zone4.txt maps/zone5.txt | $(GEN)
	$(PYTHON) tools/gen_map.py

$(GEN)/screen.bin $(GEN)/color.bin $(GEN)/keys.inc &: tools/gen_screen.py tools/keys.py tools/glyphs.py tools/consts.py $(SRC)/constants.inc | $(GEN)
	$(PYTHON) tools/gen_screen.py

$(GEN)/color_rle.inc: $(GEN)/color.bin tools/pack_color.py | $(GEN)
	$(PYTHON) tools/pack_color.py

$(GEN)/metwords.inc: tools/gen_words.py data/words.txt | $(GEN)
	$(PYTHON) tools/gen_words.py

$(BUILD):
	mkdir -p $(BUILD)

$(BUILD)/main.o: $(SRC)/main.s $(SRC)/screen.s $(SRC)/keyboard.s $(SRC)/mouse.s $(SRC)/ui.s $(SRC)/map.s $(SRC)/lesson.s $(SRC)/meteor.s $(SRC)/teacher.s $(SRC)/student.s $(SRC)/sound.s $(SRC)/music.s $(SRC)/print.s $(SRC)/constants.inc $(GEN)/font.bin $(GEN)/screen.bin $(GEN)/color_rle.inc $(GEN)/keys.inc $(GEN)/metwords.inc $(GEN)/stops.inc | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -o $@ $(SRC)/main.s

$(BUILD)/zone1.o: $(SRC)/zone.s $(SRC)/constants.inc $(GEN)/zone1.bin map.cfg | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -D ZONE=1 -o $@ $(SRC)/zone.s

$(BUILD)/zone2.o: $(SRC)/zone.s $(SRC)/constants.inc $(GEN)/zone2.bin map.cfg | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -D ZONE=2 -o $@ $(SRC)/zone.s

$(BUILD)/zone3.o: $(SRC)/zone.s $(SRC)/constants.inc $(GEN)/zone3.bin map.cfg | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -D ZONE=3 -o $@ $(SRC)/zone.s

$(BUILD)/zone4.o: $(SRC)/zone.s $(SRC)/constants.inc $(GEN)/zone4.bin map.cfg | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -D ZONE=4 -o $@ $(SRC)/zone.s

$(BUILD)/zone5.o: $(SRC)/zone.s $(SRC)/constants.inc $(GEN)/zone5.bin map.cfg | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -D ZONE=5 -o $@ $(SRC)/zone.s

$(BUILD)/zone1.prg: $(BUILD)/zone1.o map.cfg
	$(LD65) -C map.cfg -o $@ $<

$(BUILD)/zone2.prg: $(BUILD)/zone2.o map.cfg
	$(LD65) -C map.cfg -o $@ $<

$(BUILD)/zone3.prg: $(BUILD)/zone3.o map.cfg
	$(LD65) -C map.cfg -o $@ $<

$(BUILD)/zone4.prg: $(BUILD)/zone4.o map.cfg
	$(LD65) -C map.cfg -o $@ $<

$(BUILD)/zone5.prg: $(BUILD)/zone5.o map.cfg
	$(LD65) -C map.cfg -o $@ $<

$(BUILD)/zone1.exo: $(BUILD)/zone1.prg
	$(EXOMIZER) mem -q $< -o $@

$(BUILD)/zone2.exo: $(BUILD)/zone2.prg
	$(EXOMIZER) mem -q $< -o $@

$(BUILD)/zone3.exo: $(BUILD)/zone3.prg
	$(EXOMIZER) mem -q $< -o $@

$(BUILD)/zone4.exo: $(BUILD)/zone4.prg
	$(EXOMIZER) mem -q $< -o $@

$(BUILD)/zone5.exo: $(BUILD)/zone5.prg
	$(EXOMIZER) mem -q $< -o $@

$(BUILD)/sprites.o: $(SRC)/sprites.s $(GEN)/sprites.bin sprites.cfg | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -o $@ $(SRC)/sprites.s

$(BUILD)/sprites.prg: $(BUILD)/sprites.o sprites.cfg
	$(LD65) -C sprites.cfg -o $@ $<

$(BUILD)/sprites.exo: $(BUILD)/sprites.prg
	$(EXOMIZER) mem -q $< -o $@

$(BUILD)/chr1.o: $(SRC)/charset.s $(SRC)/constants.inc $(GEN)/zone1.chr chr.cfg | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -D ZONE=1 -o $@ $(SRC)/charset.s

$(BUILD)/chr2.o: $(SRC)/charset.s $(SRC)/constants.inc $(GEN)/zone2.chr chr.cfg | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -D ZONE=2 -o $@ $(SRC)/charset.s

$(BUILD)/chr3.o: $(SRC)/charset.s $(SRC)/constants.inc $(GEN)/zone3.chr chr.cfg | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -D ZONE=3 -o $@ $(SRC)/charset.s

$(BUILD)/chr4.o: $(SRC)/charset.s $(SRC)/constants.inc $(GEN)/zone4.chr chr.cfg | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -D ZONE=4 -o $@ $(SRC)/charset.s

$(BUILD)/chr5.o: $(SRC)/charset.s $(SRC)/constants.inc $(GEN)/zone5.chr chr.cfg | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -D ZONE=5 -o $@ $(SRC)/charset.s

$(BUILD)/chr1.prg: $(BUILD)/chr1.o chr.cfg
	$(LD65) -C chr.cfg -o $@ $<

$(BUILD)/chr2.prg: $(BUILD)/chr2.o chr.cfg
	$(LD65) -C chr.cfg -o $@ $<

$(BUILD)/chr3.prg: $(BUILD)/chr3.o chr.cfg
	$(LD65) -C chr.cfg -o $@ $<

$(BUILD)/chr4.prg: $(BUILD)/chr4.o chr.cfg
	$(LD65) -C chr.cfg -o $@ $<

$(BUILD)/chr5.prg: $(BUILD)/chr5.o chr.cfg
	$(LD65) -C chr.cfg -o $@ $<

$(BUILD)/chr1.exo: $(BUILD)/chr1.prg
	$(EXOMIZER) mem -q $< -o $@

$(BUILD)/chr2.exo: $(BUILD)/chr2.prg
	$(EXOMIZER) mem -q $< -o $@

$(BUILD)/chr3.exo: $(BUILD)/chr3.prg
	$(EXOMIZER) mem -q $< -o $@

$(BUILD)/chr4.exo: $(BUILD)/chr4.prg
	$(EXOMIZER) mem -q $< -o $@

$(BUILD)/chr5.exo: $(BUILD)/chr5.prg
	$(EXOMIZER) mem -q $< -o $@

$(BUILD)/main.prg $(BUILD)/teach.prg &: $(BUILD)/main.o main.cfg
	$(LD65) -C main.cfg -o $(BUILD)/main.prg -m $(BUILD)/main.map -Ln $(BUILD)/main.lbl $<

$(BUILD)/main.exo: $(BUILD)/main.prg
	$(EXOMIZER) mem -q $< -o $@

$(BUILD)/teach.exo: $(BUILD)/teach.prg
	$(EXOMIZER) mem -q $< -o $@

$(GEN)/pack.inc: $(BUILD)/main.exo tools/pack_info.py $(SRC)/constants.inc | $(GEN)
	$(PYTHON) tools/pack_info.py $< $@

$(BUILD)/exodecrunch.o: $(SRC)/exo/exodecrunch.s | $(BUILD)
	$(CA65) --cpu 6502X -g -o $@ $<

$(BUILD)/loader.o: $(SRC)/loader.s $(SRC)/constants.inc $(GEN)/pack.inc | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -o $@ $(SRC)/loader.s

$(BUILD)/loader.prg: $(BUILD)/loader.o $(BUILD)/exodecrunch.o loader.cfg
	$(LD65) -C loader.cfg -o $@ -m $(BUILD)/loader.map -Ln $(BUILD)/loader.lbl $(BUILD)/loader.o $(BUILD)/exodecrunch.o

$(BUILD)/loader.bin: $(BUILD)/loader.prg
	tail -c +3 $< > $@

$(BUILD)/boot.o: $(SRC)/boot.s $(SRC)/constants.inc $(BUILD)/loader.bin | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -o $@ $(SRC)/boot.s

$(BUILD)/boot.prg: $(BUILD)/boot.o boot.cfg
	$(LD65) -C boot.cfg -o $@ -m $(BUILD)/boot.map -Ln $(BUILD)/boot.lbl $<

$(BUILD)/typingsaga.d64: $(BUILD)/boot.prg $(BUILD)/main.exo $(BUILD)/zone1.exo $(BUILD)/zone2.exo $(BUILD)/zone3.exo $(BUILD)/zone4.exo $(BUILD)/zone5.exo $(BUILD)/chr1.exo $(BUILD)/chr2.exo $(BUILD)/chr3.exo $(BUILD)/chr4.exo $(BUILD)/chr5.exo $(BUILD)/teach.exo $(BUILD)/sprites.exo
	rm -f $@
	$(C1541) -format "typing saga,ts" d64 $@ \
	  -write $(BUILD)/boot.prg "typing saga" \
	  -write $(BUILD)/main.exo "main" \
	  -write $(BUILD)/zone1.exo "zone1" \
	  -write $(BUILD)/zone2.exo "zone2" \
	  -write $(BUILD)/zone3.exo "zone3" \
	  -write $(BUILD)/zone4.exo "zone4" \
	  -write $(BUILD)/zone5.exo "zone5" \
	  -write $(BUILD)/chr1.exo "z1chr" \
	  -write $(BUILD)/chr2.exo "z2chr" \
	  -write $(BUILD)/chr3.exo "z3chr" \
	  -write $(BUILD)/chr4.exo "z4chr" \
	  -write $(BUILD)/chr5.exo "z5chr" \
	  -write $(BUILD)/teach.exo "teach" \
	  -write $(BUILD)/sprites.exo "sprit" >/dev/null

run: $(BUILD)/typingsaga.d64
	./play.sh

test: $(BUILD)/typingsaga.d64 $(BUILD)/main.lbl
	VICE_PORT=$${VICE_PORT:-6610} $(PYTHON) tools/vicetest.py $(BUILD)/typingsaga.d64 $(BUILD)/main.lbl

clean:
	rm -rf $(BUILD) $(GEN)
