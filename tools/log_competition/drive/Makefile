OUT=firmware/build/drive-codecs
SRC=tools/log_competition/drive/codec.c
ARM?=tmp/arm-toolchain/usr/bin/arm-none-eabi-
MODES=RAW FIRST SECOND RPM RICE FIXED
all: $(addprefix $(OUT)/,$(MODES))
$(OUT)/%: $(SRC) tools/log_competition/drive/Makefile
	mkdir -p $(OUT)
	$(CC) -Wall -Werror -O2 $(EXTRA) -DMODE=$* $< -o $@
	$(ARM)gcc -Os -mcpu=cortex-m4 -mthumb -ffreestanding -fstack-usage -DMCU -DMODE=$* -nostdlib -Wl,-Ttext=0x08040000,-e,encode $< -o $@.elf
	$(ARM)objcopy -O binary $@.elf $@.bin
