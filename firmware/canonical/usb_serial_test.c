#include "usb_serial.h"
#include <assert.h>

int main(void)
{
    const uint32_t uid[3] = {0x00400031u, 0x3133510Au, 0xDEADBEEFu};
    uint16_t d[1 + USB_SERIAL_CHARS];
    usb_serial_descriptor(uid, d);
    assert(d[0] == 0x0332);  // STRING, 50 bytes
    const char *want = "004000313133510ADEADBEEF";
    for (unsigned i = 0; i < USB_SERIAL_CHARS; ++i) assert(d[1 + i] == (uint16_t)want[i]);
    return 0;
}
