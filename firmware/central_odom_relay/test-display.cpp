#include "led_indicator.h"
#include "update_display.h"
#include <cassert>
#include <cstdio>
#include <initializer_list>
extern "C" {
#include "platform/fdcan_fd_bench.h"
#include "led_status.h"
}

static fdcan_frame_t tx;
static LedStatus led;
static uint32_t now = 0;
static uint8_t request[32] = {};

extern "C" bool fdcan_send(fdcan_bus_t bus, const fdcan_frame_t *f)
{
    assert(bus == FDCAN_BUS_CENTRAL_V2_UPPER && !f->fd && f->dlc == 8);
    tx = *f;
    return true;
}

static void step(bool loop = true, bool enable = false, battery_warning_t battery = BATTERY_WARNING_NORMAL)
{
    bool fresh;
    uint8_t active, d[8];
    now += 50;
    tx = {};
    led_indicator_poll(now, loop, enable, false, false, 62, battery, &fresh, &active);
    assert(tx.id);
    int result = led_receive(&led, now, 1234, tx.id, tx.data);
    assert(result);
    if (result == 2) {
        memcpy(d, &led.nonce, 4);
        memcpy(d + 4, &led.challenge, 4);
        led_indicator_receive(now, 0x696, d);
    } else if (result == 1) {
        led_status_bytes(&led, d);
        led_indicator_receive(now, 0x686, d);
        assert(bool(led.flags & 64) || led.detail == 0);
    }
}

static const uint8_t *packet(const char *op, uint32_t arg, uint32_t token = 42)
{
    memcpy(request, op, 4);
    memcpy(request + 4, &token, 4);
    memcpy(request + 8, &arg, 4);
    memcpy(request + 28, "UPD1", 4);
    return request;
}

static unsigned pixels()
{
    unsigned result = 0;
    for (unsigned i=0; i<64; ++i) {
        uint8_t rgb[3] = {};
        led_pixel(&led, now, i, rgb);
        assert(!rgb[0] && !rgb[1] && (rgb[2] == 0 || (i < LED_PIXELS && rgb[2] == LED_LIMIT)));
        result += !!rgb[2];
    }
    return result;
}

int main()
{
    led_init(&led, now);
    step(); step(); step();
    assert(led.bound && led.fresh && led.active == 15);
    for (unsigned node : {1U, 2U, 3U, 4U, 6U}) {
        packet("DATA", 0);
        memcpy(request + 28, "PRM1", 4);
        led_indicator_update(now, node, request);
        step(); assert(led.active == 15);
        led_indicator_update(now, node, packet("INFO", 0));
        step(); assert(led.active == 13 && led.detail == 255 && pixels() == 1);
        led_indicator_update(now, node, packet(node == 6 ? "WAVE" : "BOOT", 0));
        led_indicator_update(now, node, packet("BEGN", 1024));
        for (unsigned off = 0; off < 1024; off += 16) {
            led_indicator_update(now, node, packet("DATA", off));
            if (off == 496) {
                step(); assert(led.active == 13 && led.detail == 50 && pixels() == 6);
                led_indicator_update(now, node, packet("DATA", off));
                led_indicator_update(now, node, packet("DATA", 768));
                led_indicator_update(now, node, packet("RUN!", 1024, 17));
                step(); assert(led.detail == 50 && pixels() == 6);
            }
        }
        step(); assert(led.detail == 100 && pixels() == 12);
        led_indicator_update(now, node, packet("DONE", 1024));
        for (unsigned i=0; i<121; ++i) step();
        assert(led.active == 13 && led.detail == 255 && pixels() == 1);
        led_indicator_update(now, node, packet("RUN!", 1024));
        step(); assert(led.active == 15);
    }
    led_indicator_update(now, 6, packet("INFO", 0));
    step(true, false, BATTERY_WARNING_CRITICAL); assert(led.active == 8);
    step(true, false, BATTERY_WARNING_LOW); assert(led.active == 9);
    step(); assert(led.active == 13);
    led_indicator_update(0, 0, nullptr);
    step(); assert(led.active == 15);
    led_indicator_update(now, 4, packet("INFO", 0));
    for (unsigned i=0; i<23; ++i) step();
    assert(led.active == 13);
    step(); assert(led.active == 15);
    led_indicator_update(now, 3, packet("INFO", 0));
    step(true, true); assert(led.active == 0);
    step(); assert(led.active == 15);
    led_indicator_update(now, 2, packet("INFO", 0));
    step(false); assert(led.active == 12);
    step(); assert(led.active == 12);
    led_tick(&led, now + 500); assert(led.active == 12 && !led.bound);

    UpdateDisplay d;
    d.sent(1, 5, packet("INFO", 0)); assert(!d.active(2));
    d.sent(2, 4, packet("INFO", 0, 0)); assert(!d.active(3));
    d.sent(3, 6, packet("BEGN", 8193)); assert(!d.active(4));
    d.sent(4, 2, packet("JUNK", 0)); assert(!d.active(5));
    d.sent(0xffffff00, 1, packet("INFO", 0));
    assert(d.active(943) && !d.active(944));
    puts("J301 ID1/2/3 + J401 ODOM/LED: handshake, flow, bar, DONE, RUN, stop, timeout, rollover, priority OK");
}
