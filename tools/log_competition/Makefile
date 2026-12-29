OUT ?= .local/log_competition
SRC := tools/log_competition/bench.cpp
METHODS := raw delta bitpack xorvar mask rle rice lz4 hybrid mixed
all: $(addprefix $(OUT)/,$(METHODS))
$(OUT)/%: $(SRC) tools/log_competition/Makefile
	mkdir -p $(OUT)
	$(CXX) -std=c++17 -O2 $(EXTRA) -Wall -Wextra -fstack-usage -DMETHOD=$* $< -o $@ -l:liblz4.so.1
