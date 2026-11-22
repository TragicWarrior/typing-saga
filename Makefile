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

$(GEN)/sprite.bin: tools/gen_sprite.py | $(GEN)
	$(PYTHON) tools/gen_sprite.py

$(GEN)/screen.bin $(GEN)/color.bin $(GEN)/keys.inc &: tools/gen_screen.py tools/keys.py tools/glyphs.py tools/consts.py $(SRC)/constants.inc | $(GEN)
	$(PYTHON) tools/gen_screen.py

$(BUILD):
	mkdir -p $(BUILD)

$(BUILD)/main.o: $(SRC)/main.s $(SRC)/screen.s $(SRC)/keyboard.s $(SRC)/mouse.s $(SRC)/ui.s $(SRC)/constants.inc $(GEN)/font.bin $(GEN)/sprite.bin $(GEN)/screen.bin $(GEN)/color.bin $(GEN)/keys.inc | $(BUILD)
	$(CA65) --cpu 6502 -g -I $(SRC) -o $@ $(SRC)/main.s

$(BUILD)/main.prg: $(BUILD)/main.o main.cfg
	$(LD65) -C main.cfg -o $@ -m $(BUILD)/main.map -Ln $(BUILD)/main.lbl $<

$(BUILD)/main.exo: $(BUILD)/main.prg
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

$(BUILD)/typingsaga.d64: $(BUILD)/boot.prg $(BUILD)/main.exo
	rm -f $@
	$(C1541) -format "typing saga,ts" d64 $@ \
	  -write $(BUILD)/boot.prg "typing saga" \
	  -write $(BUILD)/main.exo "main" >/dev/null

run: $(BUILD)/typingsaga.d64
	./play.sh

test: $(BUILD)/typingsaga.d64 $(BUILD)/main.lbl
	VICE_PORT=$${VICE_PORT:-6610} $(PYTHON) tools/vicetest.py $(BUILD)/typingsaga.d64 $(BUILD)/main.lbl

clean:
	rm -rf $(BUILD) $(GEN)
