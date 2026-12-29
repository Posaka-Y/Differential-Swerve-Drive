// Compile the verified 5-row first-difference codec as a regular translation unit.
#define MCU
#define MODE FIRST
#define encode full_encode
#include "../../tools/log_competition/drive/codec.c"
