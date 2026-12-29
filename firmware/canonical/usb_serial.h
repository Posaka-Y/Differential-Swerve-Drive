// USB iSerialNumber from the STM32 96-bit unique ID, so the mini PC can name the
// central port (/dev/serial/by-id, udev ATTRS{serial}) without a per-board setting.
#ifndef DSD_USB_SERIAL_H
#define DSD_USB_SERIAL_H

#include <stdint.h>

enum { USB_SERIAL_CHARS = 24 };

// out[0] is the string-descriptor header; out[1..24] are uppercase hex digits of
// uid[0], uid[1], uid[2], each most significant nibble first.
static inline void usb_serial_descriptor(const uint32_t uid[3], uint16_t out[1 + USB_SERIAL_CHARS])
{
    static const char hex[] = "0123456789ABCDEF";
    out[0] = (uint16_t)((0x03u << 8) | (2u + 2u * USB_SERIAL_CHARS));
    for (unsigned i = 0; i < USB_SERIAL_CHARS; ++i)
        out[1 + i] = (uint16_t)hex[(uid[i / 8] >> (28u - 4u * (i % 8))) & 0xFu];
}

#endif
