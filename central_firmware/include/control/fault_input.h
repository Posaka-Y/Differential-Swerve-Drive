#pragma once
#include <stdint.h>
// USB eFuse already protects hardware. Qualify its advisory input only;
// the physical ESTOP and external-5V fault inputs bypass this filter.
static inline bool usb_fault_qualified(bool low,uint32_t now_us,uint32_t low_since_us,uint32_t max_completed_low_us) {
    return (low && uint32_t(now_us-low_since_us)>=1000U) || max_completed_low_us>=1000U;
}
