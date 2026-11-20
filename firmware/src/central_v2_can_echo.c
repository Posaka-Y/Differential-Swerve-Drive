/* Central V2 CAN1 (J301) and CAN2 (J401). Bench only. */
#include "platform/clock.h"
#include "platform/central_v2_matek_probe.h"
#include "platform/fdcan.h"
#include "platform/gpio.h"

enum {
    REQUEST_ID = 0x7A0U,
    REPLY_ID = 0x7A1U,
    I2C_REQUEST_ID = 0x7A2U,
    I2C_REPLY_ID = 0x7A3U,
};

/* Diagnostic packets can read only the TI identification registers. */
static void reply_matek_id(fdcan_bus_t bus, fdcan_frame_t *frame)
{
    const uint8_t port = frame->data[3];
    const uint8_t address = frame->data[4];
    const uint8_t reg = frame->data[5];
    if (frame->data[0] != 'I' || frame->data[1] != '2' || frame->data[2] != 'C' ||
        (port != 3U && port != 4U) ||
        (address != 0x41U && address != 0x44U && address != 0x45U) ||
        (reg != 0x3EU && reg != 0x3FU)) {
        return;
    }

    frame->id = I2C_REPLY_ID;
    frame->data[0] = port;
    frame->data[1] = address;
    frame->data[2] = reg;
    frame->data[4] = 0U;
    frame->data[5] = 0U;
    frame->data[3] = (uint8_t)central_v2_matek_read_id(port, address, reg, &frame->data[4]);
    (void)fdcan_send(bus, frame);
}

static void echo_request(fdcan_bus_t bus)
{
    fdcan_frame_t frame;
    if (!fdcan_receive(bus, &frame) || frame.extended || frame.remote ||
        frame.dlc != sizeof(frame.data)) {
        return;
    }
    if (frame.id == I2C_REQUEST_ID) {
        reply_matek_id(bus, &frame);
        return;
    }
    if (frame.id != REQUEST_ID || frame.data[0] != 'C' || frame.data[1] != 'V' ||
        frame.data[2] != '2' || frame.data[3] != '?') {
        return;
    }

    frame.id = REPLY_ID;
    frame.data[3] = '!';
    (void)fdcan_send(bus, &frame);
}

int main(void)
{
    clock_init();
    board_io_init();

    /* The shared driver names this FDCAN2 pin mapping after the drive board. */
    const fdcan_bus_t can1 = FDCAN_BUS_C620;
    const fdcan_bus_t can2 = FDCAN_BUS_CENTRAL_V2_UPPER;
    if (!fdcan_init(can1, FDCAN_MODE_NORMAL) || !fdcan_init(can2, FDCAN_MODE_NORMAL)) {
        for (;;) {
            clock_delay_ms(1000U);
        }
    }

    central_v2_matek_probe_init();
    status_led_write(true);
    for (;;) {
        echo_request(can1);
        echo_request(can2);
        clock_delay_ms(1U);
    }
}
