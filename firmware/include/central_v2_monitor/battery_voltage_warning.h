#pragma once

#include <cstdint>

struct BatteryVoltageThreshold {
    bool active = false;
    bool timing = false;
    uint32_t below_since = 0;

    void update(uint32_t now, int32_t mv, int32_t threshold)
    {
        if (mv <= 0) {
            active = false;
            timing = false;
        } else if (active) {
            if (mv >= threshold + 300) {
                active = false;
                timing = false;
            }
        } else if (mv > threshold) {
            timing = false;
        } else if (!timing) {
            timing = true;
            below_since = now;
        } else if (now - below_since >= 2000U) {
            active = true;
        }
    }
};
