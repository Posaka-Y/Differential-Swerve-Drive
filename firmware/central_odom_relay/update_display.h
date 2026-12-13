#pragma once
#include <stdint.h>
#include <string.h>

// Display-only observation of requests already enqueued on the selected bus.
// No transfer, routing or power decision depends on this state.
struct UpdateDisplay {
    uint32_t start = 0, timeout = 0, token = 0, size = 0, next = 0;
    unsigned target = 0;
    uint8_t detail = 255;

    void clear() { target = 0; size = next = 0; detail = 255; }
    bool active(uint32_t now) {
        if (now - start >= timeout) clear();
        return target != 0;
    }
    void sent(uint32_t now, unsigned node, const uint8_t *p) {
        if (!(node == 1 || node == 2 || node == 3 || node == 4 || node == 6) ||
            memcmp(p + 28, "UPD1", 4)) return;
        uint32_t session, arg;
        memcpy(&session, p + 4, 4);
        memcpy(&arg, p + 8, 4);
        if (!session) return;
        const bool same = active(now) && target == node && token == session;
        const bool begin = !memcmp(p, "BEGN", 4);
        uint32_t lease = 1200;
        if (begin || !memcmp(p, "BOOT", 4) || !memcmp(p, "WAVE", 4) ||
            (!memcmp(p, "INFO", 4) && !arg)) {
            if (begin ? (arg < 530 || arg > (node == 6 ? 8192U : 65536U)) : arg != 0) return;
            if (!same || (begin && size != arg)) clear();
            target = node;
            token = session;
            if (begin) size = arg;
        } else if (!same) {
            return;
        } else if (!memcmp(p, "DATA", 4)) {
            // Count only contiguous bytes sent. A duplicate must not move the bar.
            if (!size || arg >= size || (arg & 15) || arg > next) return;
            if (arg == next) {
                next = arg + 16 < size ? arg + 16 : size;
                // Keep at least one of the twelve segments visible from the start.
                const unsigned pct = next * 100 / size;
                detail = pct < 5 ? 5 : pct;
            }
        } else if (!memcmp(p, "DONE", 4) && size && next == size && arg == size) {
            // Flash readback is still pending. A moving light is not a success cue.
            detail = 255;
            lease = 6500;
        } else {
            if (!memcmp(p, "RUN!", 4) && size && arg == size) clear();
            return;
        }
        start = now;
        timeout = lease;
    }
};
