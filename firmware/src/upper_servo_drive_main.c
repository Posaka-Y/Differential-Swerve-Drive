/* General-purpose supervised J601 (PA8 / TIM1_CH1) servo drive firmware.
 * Accepts live target pulse width (500..2500 us) and slew rate over J301
 * (UMN1/UPD1) at runtime so gripper open/close/hold endpoints can be tuned
 * and locked without re-flashing. */
#include "platform/odom_update.h"
#include "platform/upper_f405.h"
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

__attribute__((used, section(".update_marker"))) const uint8_t marker[16] = UPDATE_MARKER;

#define REG(a)  (*(volatile uint32_t *)(a))
#define TIM1(o) REG(0x40010000U + (o))
#define GPIOA(o) REG(0x40020000U + (o))
#define RCC(o)  REG(0x40023800U + (o))

enum {
    ST_IDLE = 0,
    ST_ACTIVE = 1,
    ST_STOPPED = 2,
    ST_FAULT = 3,
};

enum {
    HARD_MIN_US = 500,
    HARD_MAX_US = 2500,
    FRAME_US = 10000, /* 100 Hz */
};

static uint32_t state = ST_IDLE;
static uint32_t session = 0, frames = 0;
static uint32_t min_us = 500, max_us = 2500, slew_us = 15, watchdog_ms = 5000;
static uint32_t cur_us = 1500, target_us = 1500;
static uint64_t next_frame_us = 0, watchdog_until = 0;

static bool pwm_busy(void) { return (TIM1(0) & 1U) != 0; }
static bool pin_high(void) { return (GPIOA(0x10) & (1U << 8)) != 0; }

static bool pwm_prepare(void)
{
    if ((RCC(8) & 0xe0fcU) != 8U || ((GPIOA(0) >> 16) & 3U) || pin_high()) return false;
    RCC(0x44) |= 1U;
    (void)RCC(0x44);
    RCC(0x24) |= 1U;
    RCC(0x24) &= ~1U;
    TIM1(0) = 8U;                      /* one-pulse, up counter */
    TIM1(0x28) = 47U;                  /* 1 MHz */
    TIM1(0x2c) = 9999U;                /* 10 ms frame */
    TIM1(0x30) = 0U;
    TIM1(0x34) = 8500U;
    TIM1(0x18) = 7U << 4;              /* PWM2: low at CNT=0, high for last us */
    TIM1(0x14) = 1U;
    TIM1(0x10) = 0U;
    TIM1(0x20) = 1U;                   /* CC1E */
    TIM1(0x44) = 1U << 15;             /* MOE */
    GPIOA(0x24) = (GPIOA(0x24) & ~15U) | 1U; /* PA8 AF1 */
    GPIOA(4) &= ~(1U << 8);
    GPIOA(12) = (GPIOA(12) & ~(3U << 16)) | (2U << 16);
    GPIOA(0) = (GPIOA(0) & ~(3U << 16)) | (2U << 16);
    return !pwm_busy() && !pin_high() && TIM1(0x24) == 0U;
}

static bool pwm_fire(uint32_t us)
{
    if (us < HARD_MIN_US || us > HARD_MAX_US || pwm_busy() || pin_high() || TIM1(0x24) != 0U) return false;
    TIM1(0x34) = 10000U - us;
    TIM1(0x10) = 0U;
    TIM1(0) = 9U;
    return pwm_busy();
}

static void pwm_release(void)
{
    uint64_t lim = upper_time_us() + 11000ULL;
    while (pwm_busy() && upper_time_us() < lim) {}
    if (RCC(0x44) & 1U) {
        TIM1(0x44) = 0U;
        TIM1(0) = 0U;
        TIM1(0x20) = 0U;
    }
    GPIOA(0) &= ~(3U << 16);
    GPIOA(12) = (GPIOA(12) & ~(3U << 16)) | (2U << 16);
    GPIOA(0x24) &= ~15U;
    RCC(0x44) &= ~1U;
}

static void stop_servo(uint32_t new_state)
{
    if (state == ST_ACTIVE) pwm_release();
    state = new_state;
}

static void service(void)
{
    upper_service();
    if (state != ST_ACTIVE) return;
    uint64_t now = upper_time_us();
    if (now >= watchdog_until) { stop_servo(ST_STOPPED); return; }
    if (pwm_busy() || now < next_frame_us) return;
    next_frame_us = now + FRAME_US;

    uint32_t goal = target_us;
    if (goal < min_us) goal = min_us;
    if (goal > max_us) goal = max_us;
    if (goal > cur_us + slew_us) cur_us += slew_us;
    else if (goal + slew_us < cur_us) cur_us -= slew_us;
    else cur_us = goal;

    if (!pwm_fire(cur_us)) { stop_servo(ST_FAULT); return; }
    ++frames;
}

static bool set_param(uint32_t arg)
{
    uint16_t id = (uint16_t)(arg >> 16);
    uint16_t val = (uint16_t)(arg & 0xFFFFU);
    switch (id) {
    case 0: if (val < 1 || val > 2000) return false; slew_us = val; return true;
    case 1: if (val < HARD_MIN_US || val > max_us) return false; min_us = val; return true;
    case 2: if (val < min_us || val > HARD_MAX_US) return false; max_us = val; return true;
    case 3: if (val < 200 || val > 30000) return false; watchdog_ms = val; return true;
    default: return false;
    }
}

static void handle_cmd(const uint8_t req[32])
{
    uint32_t token, arg;
    memcpy(&token, req + 4, 4);
    memcpy(&arg, req + 8, 4);
    if (!token || memcmp(req + 28, "UPD1", 4) || memcmp(req + 12, ODOM_UID, 12)) return;
    bool valid = !memcmp(req + 24, "SV01", 4);

    if (valid && !memcmp(req, "SOFF", 4)) {
        stop_servo(ST_STOPPED);
        uint32_t w[5] = {state, cur_us, target_us, frames, pin_high() ? 1U : 0U};
        uint8_t resp[35] = {0};
        memcpy(resp, "UMN1", 4); memcpy(resp + 4, req + 4, 4); memcpy(resp + 8, req, 4);
        memcpy(resp + 12, w, 20);
        upper_reply(resp);
        return;
    }

    if (state != ST_ACTIVE && update_boot_request(req, ODOM_UID)) {
        odom_reset();
        return;
    }

    uint32_t w[5] = {0};
    uint8_t resp[35] = {0};

    if (valid && !memcmp(req, "SCMD", 4)) {
        if (state == ST_ACTIVE && token == session) {
            if (arg >= HARD_MIN_US && arg <= HARD_MAX_US) target_us = arg;
            watchdog_until = upper_time_us() + (uint64_t)watchdog_ms * 1000ULL;
        }
        w[0] = state; w[1] = cur_us; w[2] = target_us; w[3] = frames; w[4] = pin_high() ? 1U : 0U;
    } else if (valid && !memcmp(req, "SPAR", 4)) {
        bool ok = set_param(arg);
        w[0] = ok ? 1U : 0U; w[1] = slew_us; w[2] = min_us; w[3] = max_us; w[4] = watchdog_ms;
    } else if (valid && !memcmp(req, "SENA", 4) && state != ST_ACTIVE) {
        uint32_t init_us = (arg >= HARD_MIN_US && arg <= HARD_MAX_US) ? arg : 1500U;
        if (init_us < min_us) init_us = min_us;
        if (init_us > max_us) init_us = max_us;
        if (!pwm_prepare()) {
            state = ST_FAULT;
        } else {
            cur_us = target_us = init_us;
            frames = 0;
            session = token;
            uint64_t now = upper_time_us();
            next_frame_us = now;
            watchdog_until = now + (uint64_t)watchdog_ms * 1000ULL;
            state = ST_ACTIVE;
        }
        w[0] = state; w[1] = cur_us; w[2] = min_us; w[3] = max_us; w[4] = session;
    } else if (!memcmp(req, "PING", 4)) {
        w[0] = upper.tag; w[1] = upper.ms; memcpy(w + 2, ODOM_UID, 12);
    } else if (!memcmp(req, "STAT", 4)) {
        w[0] = upper.ms; w[1] = upper.motor_rx; w[2] = upper.motor_esr; w[3] = upper.overrun;
        w[4] = upper.used | (upper.raw_high << 8) | (upper.stable_high << 16);
    } else if (!memcmp(req, "DIAG", 4)) {
        w[0] = upper.uplink_esr; w[1] = upper.uplink_overrun; w[2] = upper.uplink_failed;
        w[3] = upper.ignored; w[4] = frames;
    } else {
        return;
    }

    memcpy(resp, "UMN1", 4);
    memcpy(resp + 4, req + 4, 4);
    memcpy(resp + 8, req, 4);
    memcpy(resp + 12, w, 20);
    upper_reply(resp);
}

int main(void)
{
    upper_hw_init();
    for (;;) {
        uint8_t req[32];
        service();
        if (!upper_receive(req)) continue;
        handle_cmd(req);
    }
}
