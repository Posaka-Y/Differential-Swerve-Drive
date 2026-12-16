/* Unified supervised upper-body drive firmware: Z (DM3519 ID 2, 250 Hz),
 * R (M2006+C610 ID 1, 1 kHz), and J601 gripper servo (PA8 TIM1_CH1, 100 Hz).
 *
 * CAN2 TX mailbox split prevents any bus contention:
 *   - Z (DM3519): Mailbox 0 (TI0R @ 0x180, TSR bit 26)
 *   - R (C610):   Mailbox 1 (TI1R @ 0x190, TSR bit 27)
 * RX uses independent per-ID slots in upper_f405.c (0x12 for DM, 0x201 for C610).
 *
 * Locked servo endpoints (2026-12-16, DS3225 180 deg):
 *   - OPEN  = 500 us  (0 deg)
 *   - CLOSE = 1600 us (99 deg)
 *   - Slew  = 25 us / 10 ms (~0.44 s full throw)
 */
#include "platform/odom_update.h"
#include "platform/upper_f405.h"
#include "z_travel.h"
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

__attribute__((used, section(".update_marker"))) const uint8_t marker[16] = UPDATE_MARKER;

#define REG(a)        (*(volatile uint32_t *)(a))
#define CAN2_REG(off) REG(0x40006800U + (off))
#define TIM1(off)     REG(0x40010000U + (off))
#define GPIOA(off)    REG(0x40020000U + (off))
#define GPIOC_IDR     REG(0x40020810U)
#define RCC(off)      REG(0x40023800U + (off))

enum {
    ST_IDLE = 0,
    ST_READY = 1,
    ST_ACTIVE = 2,
    ST_DONE = 3,
    ST_ABORTED = 4,
    ST_STOP_UNKNOWN = 5,
};

enum {
    RSN_NONE = 0,
    RSN_LIMIT = 1,
    RSN_CAN = 2,
    RSN_PROFILE = 3,
    RSN_STATIONARY = 4,
    RSN_ENABLE = 5,
    RSN_FEEDBACK = 6,
    RSN_SPEED = 7,
    RSN_LOAD = 8,
    RSN_HEAT = 9,
    RSN_WATCHDOG = 10,
    RSN_SOFT_LIMIT = 11,
    RSN_USER_OFF = 12,
};

enum {
    MODE_EFFORT = 1, /* Z: mNm, R: mA */
    MODE_VEL = 2,    /* 0.01 mm/s */
    MODE_POS = 3,    /* 0.01 mm */
};

/* --- Z-axis constants & state --- */
enum {
    Z_LOOP_US = 4000,
    Z_HARD_MAX_TORQUE_MNM = 4000,
    Z_HARD_MAX_SPEED_MRAD = 32500,
    Z_TIMEOUT_REG = 9,
    Z_TIMEOUT_TICKS = 500, /* 25 ms */
};

typedef struct {
    int32_t mode;            /* 0 */
    int32_t max_torque_mnm;  /* 1 */
    int32_t max_speed_mrad;  /* 2 */
    int32_t max_vel_01mm_s;  /* 3 */
    int32_t ff_up_mnm;       /* 4: gravity compensation */
    int32_t kp_vel;          /* 5: mNm per (mm/s) */
    int32_t ki_vel;          /* 6: mNm per mm */
    int32_t kp_pos_01;       /* 7: 0.1 (mm/s)/mm */
    int32_t kd_code;         /* 8: 0..4095 */
    int32_t min_pos_01mm;    /* 9 */
    int32_t max_pos_01mm;    /* 10 */
    int32_t watchdog_ms;     /* 11 */
    int32_t limit_policy;    /* 12 */
    int32_t slew_mnm_s;      /* 13 */
    int32_t coulomb_mnm;     /* 14: Coulomb friction FF */
} ZParams;

static ZParams zpar = {
    .mode = MODE_VEL,
    .max_torque_mnm = 2000,
    .max_speed_mrad = 28000,
    .max_vel_01mm_s = 3500,
    .ff_up_mnm = 340,
    .kp_vel = 18,
    .ki_vel = 60,
    .kp_pos_01 = 40,
    .kd_code = 200,
    .min_pos_01mm = -4000,
    .max_pos_01mm = 4000,
    .watchdog_ms = 600,
    .limit_policy = 1,
    .slew_mnm_s = 12000,
    .coulomb_mnm = 200,
};

static struct {
    float pmax, vmax, tmax;
    uint32_t mode, timeout, faults, replies, disabled, halt_attempts;
    ZTravel travel;
    uint32_t state, reason, session, completed;
    uint64_t next_tick, watchdog_until;
    uint32_t last_slot_count;
    uint8_t last_rx[8];
    int32_t target_raw;
    uint64_t last_fb_us;
    float vel_est_mm_s, vel_integral_mnm, cmd_torque_mnm;
    int16_t last_dm_vel_mrad, last_dm_trq_mnm;
    unsigned fb_miss;
    bool fb_seen_this_tick;
} zst;

/* --- R-axis constants & state --- */
enum {
    R_LOOP_US = 1000,
    R_HARD_MAX_CURRENT_MA = 6000,
    R_HARD_MAX_ROTOR_RPM = 16000,
    R_RX_STALE_US = 10000,
};

#define MM_PER_ROTOR_COUNT (0.00038352431f)
#define MM_S_PER_ROTOR_RPM (0.0523598776f)

typedef struct {
    int32_t mode;            /* 0 */
    int32_t max_current_ma;  /* 1 */
    int32_t max_rotor_rpm;   /* 2 */
    int32_t max_vel_01mm_s;  /* 3 */
    int32_t ff_ma;           /* 4 */
    int32_t kp_vel;          /* 5: 0.1 mA/(mm/s) */
    int32_t ki_vel;          /* 6: mA/mm */
    int32_t kp_pos_01;       /* 7: 0.1 (mm/s)/mm */
    int32_t min_pos_01mm;    /* 8 */
    int32_t max_pos_01mm;    /* 9 */
    int32_t watchdog_ms;     /* 10 */
    int32_t limit_policy;    /* 11 */
    int32_t slew_ma_s;       /* 12 */
    int32_t dir_sign;        /* 13 */
    int32_t limit_swap;      /* 14 */
    int32_t coulomb_ma;      /* 15: Coulomb friction FF */
} RParams;

static RParams rpar = {
    .mode = MODE_VEL,
    .max_current_ma = 3000,
    .max_rotor_rpm = 11000,
    .max_vel_01mm_s = 3500,
    .ff_ma = 0,
    .kp_vel = 100,
    .ki_vel = 25,
    .kp_pos_01 = 50,
    .min_pos_01mm = -4000,
    .max_pos_01mm = 4000,
    .watchdog_ms = 600,
    .limit_policy = 1,
    .slew_ma_s = 20000,
    .dir_sign = -1,
    .limit_swap = 0,
    .coulomb_ma = 380,
};

static struct {
    uint32_t state, reason, session, completed, tx_faults;
    uint64_t next_tick, watchdog_until, last_rx_us;
    bool enc_init;
    uint16_t last_raw_angle;
    uint32_t last_slot_count;
    int32_t rotor_counts;
    int16_t last_rotor_rpm, last_cur_ma;
    int32_t target_raw;
    float vel_integral_ma, cmd_current_ma;
} rst;

/* --- Servo (J601 / PA8 / TIM1_CH1) constants & state --- */
enum {
    S_HARD_MIN_US = 500,
    S_HARD_MAX_US = 1600, /* Locked mechanical close ceiling (2026-12-16) */
    S_DEFAULT_OPEN_US = 500,
    S_DEFAULT_CLOSE_US = 1600,
    S_FRAME_US = 10000, /* 100 Hz */
};

static struct {
    uint32_t state, session, frames;
    uint32_t min_us, max_us, slew_us, watchdog_ms;
    uint32_t open_us, close_us;
    uint32_t cur_us, target_us;
    uint64_t next_frame_us, watchdog_until;
    bool releasing;
    uint32_t release_target_state;
} sst = {
    .state = ST_IDLE,
    .min_us = S_DEFAULT_OPEN_US,
    .max_us = S_DEFAULT_CLOSE_US,
    .slew_us = 25,
    .watchdog_ms = 2000,
    .open_us = S_DEFAULT_OPEN_US,
    .close_us = S_DEFAULT_CLOSE_US,
    .cur_us = S_DEFAULT_OPEN_US,
    .target_us = S_DEFAULT_OPEN_US,
};

/* --- Uplink queue --- */
static uint8_t queued_req[32];
static bool queued = false;

static void poll_uplink(void)
{
    if (!queued) queued = upper_receive(queued_req);
}

static bool can_bus_ok(void)
{
    return !upper.fault && !upper.ignored && !upper.overrun &&
           !upper.uplink_overrun && !(upper.uplink_esr & 7U) &&
           !(CAN2_REG(24) & 7U) && !(CAN2_REG(4) & 3U) && !upper.uplink_failed;
}

/* ==================== SERVO (PA8 / TIM1_CH1) ==================== */
static bool pwm_busy(void) { return (TIM1(0) & 1U) != 0; }
static bool pin_high(void) { return (GPIOA(0x10) & (1U << 8)) != 0; }

static void pwm_release_now(void)
{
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

static bool pwm_prepare(void)
{
    if ((RCC(8) & 0xe0fcU) != 8U || ((GPIOA(0) >> 16) & 3U) || pin_high()) return false;
    RCC(0x44) |= 1U;
    (void)RCC(0x44);
    RCC(0x24) |= 1U;
    RCC(0x24) &= ~1U;
    TIM1(0) = 8U;
    TIM1(0x28) = 47U;
    TIM1(0x2c) = 9999U;
    TIM1(0x30) = 0U;
    TIM1(0x34) = 8500U;
    TIM1(0x18) = 7U << 4;
    TIM1(0x14) = 1U;
    TIM1(0x10) = 0U;
    TIM1(0x20) = 1U;
    TIM1(0x44) = 1U << 15;
    GPIOA(0x24) = (GPIOA(0x24) & ~15U) | 1U;
    GPIOA(4) &= ~(1U << 8);
    GPIOA(12) = (GPIOA(12) & ~(3U << 16)) | (2U << 16);
    GPIOA(0) = (GPIOA(0) & ~(3U << 16)) | (2U << 16);
    if (pwm_busy() || pin_high() || TIM1(0x24) != 0U) {
        pwm_release_now();
        return false;
    }
    return true;
}

static bool pwm_fire(uint32_t us)
{
    if (us < S_HARD_MIN_US || us > S_HARD_MAX_US || pwm_busy() || pin_high() || TIM1(0x24) != 0U) return false;
    TIM1(0x34) = 10000U - us;
    TIM1(0x10) = 0U;
    TIM1(0) = 9U;
    return pwm_busy();
}

static void s_stop(uint32_t new_state)
{
    if (sst.state == ST_ACTIVE || sst.releasing) {
        if (!pwm_busy()) {
            pwm_release_now();
            sst.releasing = false;
            sst.state = new_state;
        } else {
            /* Nonblocking deferred release so 1 kHz CAN2 RX never overflows. */
            sst.releasing = true;
            sst.release_target_state = new_state;
        }
    } else {
        sst.state = new_state;
    }
}

static void s_service(uint64_t now)
{
    if (sst.releasing) {
        if (!pwm_busy()) {
            pwm_release_now();
            sst.releasing = false;
            sst.state = sst.release_target_state;
        }
        return;
    }
    if (sst.state != ST_ACTIVE) return;
    if (now >= sst.watchdog_until) { s_stop(ST_DONE); return; }
    if (pwm_busy() || now < sst.next_frame_us) return;
    sst.next_frame_us = now + S_FRAME_US;

    uint32_t goal = sst.target_us;
    if (goal < sst.min_us) goal = sst.min_us;
    if (goal > sst.max_us) goal = sst.max_us;
    if (goal > sst.cur_us + sst.slew_us) sst.cur_us += sst.slew_us;
    else if (goal + sst.slew_us < sst.cur_us) sst.cur_us -= sst.slew_us;
    else sst.cur_us = goal;

    if (!pwm_fire(sst.cur_us)) { s_stop(ST_ABORTED); return; }
    ++sst.frames;
}

/* ==================== R-AXIS (C610 ID 1, Mailbox 1) ==================== */
static uint32_t r_limit_bits(void)
{
    uint32_t raw = ((GPIOC_IDR | upper.stable_high) >> 4) & 3U; /* bit0=PC4, bit1=PC5 */
    if (rpar.limit_swap) return ((raw & 1U) << 1) | ((raw >> 1) & 1U);
    return raw;
}

static bool send_c610_ma(int16_t ma)
{
    if (ma > R_HARD_MAX_CURRENT_MA) ma = R_HARD_MAX_CURRENT_MA;
    if (ma < -R_HARD_MAX_CURRENT_MA) ma = -R_HARD_MAX_CURRENT_MA;
    if (!(CAN2_REG(8) & (1U << 27))) { /* TME1 */
        CAN2_REG(8) = 1U << 15;        /* ABRQ1 */
        ++rst.tx_faults;
        return false;
    }
    uint16_t u = (uint16_t)ma;
    uint32_t lo = ((uint32_t)(u >> 8)) | ((uint32_t)(u & 0xFFU) << 8);
    CAN2_REG(8) = 1U << 8; /* RQCP1 clear */
    CAN2_REG(0x194) = 8U;
    CAN2_REG(0x198) = lo;
    CAN2_REG(0x19c) = 0U;
    CAN2_REG(0x190) = (0x200U << 21) | 1U;
    return true;
}

static bool r_halt(void)
{
    bool confirmed = false;
    for (unsigned i = 0; i < 4; ++i) {
        if (!send_c610_ma(0)) continue;
        uint64_t t0 = upper_time_us();
        while (upper_time_us() - t0 < 1500) {
            upper_service();
            uint32_t tsr = CAN2_REG(8);
            if (tsr & (1U << 8)) { /* RQCP1 */
                CAN2_REG(8) = 1U << 8;
                if (tsr & (1U << 9)) { /* TXOK1 */
                    confirmed = true;
                }
                break;
            }
        }
        if (confirmed) break;
    }
    rst.cmd_current_ma = 0.0f;
    rst.vel_integral_ma = 0.0f;
    return confirmed;
}

static void r_stop(uint32_t new_state, uint32_t code)
{
    bool need_halt = (rst.state == ST_ACTIVE || rst.state == ST_STOP_UNKNOWN);
    rst.state = new_state;
    rst.reason = code;
    if (need_halt && !r_halt()) rst.state = ST_STOP_UNKNOWN;
}

static bool poll_c610_feedback(uint64_t now)
{
    for (unsigned i = 0; i < upper.used && i < UPPER_SLOTS; ++i) {
        const upper_slot_t *s = &slots[i];
        if (s->id != 0x201U || s->dlc != 8) continue;
        if (s->count == rst.last_slot_count && rst.enc_init) return false;
        rst.last_slot_count = s->count;
        uint16_t raw = (uint16_t)(((unsigned)s->data[0] << 8) | s->data[1]);
        int16_t rpm = (int16_t)(((uint16_t)s->data[2] << 8) | s->data[3]);
        int16_t cur = (int16_t)(((uint16_t)s->data[4] << 8) | s->data[5]);
        if (rst.enc_init) {
            uint64_t gap_us = now - rst.last_rx_us;
            int abs_rpm = rst.last_rotor_rpm < 0 ? -rst.last_rotor_rpm : rst.last_rotor_rpm;
            if (rst.state == ST_ACTIVE && abs_rpm > 3000 && gap_us > 4000ULL) {
                r_stop(ST_ABORTED, RSN_FEEDBACK);
                return true;
            }
            int diff = (int)raw - (int)rst.last_raw_angle;
            if (diff > 4096) diff -= 8192;
            if (diff < -4096) diff += 8192;
            rst.rotor_counts += rpar.dir_sign * diff;
        } else {
            rst.enc_init = true;
        }
        rst.last_raw_angle = raw;
        rst.last_rotor_rpm = rpm;
        rst.last_cur_ma = cur;
        rst.last_rx_us = now;
        return true;
    }
    return false;
}

static void r_control_step(uint64_t now)
{
    uint32_t lim = r_limit_bits();
    if (!can_bus_ok()) { r_stop(ST_ABORTED, RSN_CAN); return; }
    if (!rst.enc_init || (now - rst.last_rx_us) > R_RX_STALE_US) { r_stop(ST_ABORTED, RSN_FEEDBACK); return; }
    if (rpar.limit_policy == 0 && lim != 0) { r_stop(ST_ABORTED, RSN_LIMIT); return; }
    if (now >= rst.watchdog_until) { r_stop(ST_ABORTED, RSN_WATCHDOG); return; }

    int abs_rpm = rst.last_rotor_rpm < 0 ? -rst.last_rotor_rpm : rst.last_rotor_rpm;
    if (abs_rpm > rpar.max_rotor_rpm) { r_stop(ST_ABORTED, RSN_SPEED); return; }

    float pos_mm = (float)rst.rotor_counts * MM_PER_ROTOR_COUNT;
    float vel_mm_s = (float)(rpar.dir_sign * rst.last_rotor_rpm) * MM_S_PER_ROTOR_RPM;
    float min_mm = rpar.min_pos_01mm * 0.1f;
    float max_mm = rpar.max_pos_01mm * 0.1f;
    if (pos_mm < min_mm - 3.0f || pos_mm > max_mm + 3.0f) { r_stop(ST_ABORTED, RSN_SOFT_LIMIT); return; }

    float dt = R_LOOP_US * 1e-6f;
    float desired_ma = 0.0f;
    float imax = (float)rpar.max_current_ma;

    if (rpar.mode == MODE_EFFORT) {
        desired_ma = (float)rst.target_raw;
        if ((lim & 2U) && desired_ma > 0.0f) desired_ma = 0.0f;
        if ((lim & 1U) && desired_ma < 0.0f) desired_ma = 0.0f;
    } else {
        float v_ref = 0.0f;
        bool in_deadband = false;
        float vmax = rpar.max_vel_01mm_s * 0.1f;
        if (rpar.mode == MODE_VEL) {
            v_ref = rst.target_raw * 0.01f;
            if (v_ref > vmax) v_ref = vmax;
            if (v_ref < -vmax) v_ref = -vmax;
        } else {
            float ref = rst.target_raw * 0.01f;
            if (ref < min_mm) ref = min_mm;
            if (ref > max_mm) ref = max_mm;
            float err = ref - pos_mm;
            if (fabsf(err) < 0.25f && fabsf(vel_mm_s) < 6.0f) {
                v_ref = 0.0f;
                in_deadband = true;
            } else {
                v_ref = err * (rpar.kp_pos_01 * 0.1f);
                if (v_ref > vmax) v_ref = vmax;
                if (v_ref < -vmax) v_ref = -vmax;
            }
        }
        if ((lim & 2U) && v_ref > 0.0f) { v_ref = 0.0f; if (rst.vel_integral_ma > 0.0f) rst.vel_integral_ma = 0.0f; }
        if ((lim & 1U) && v_ref < 0.0f) { v_ref = 0.0f; if (rst.vel_integral_ma < 0.0f) rst.vel_integral_ma = 0.0f; }

        if (in_deadband) {
            rst.vel_integral_ma *= 0.95f;
            desired_ma = (float)rpar.ff_ma + rst.vel_integral_ma;
        } else {
            float coulomb = 0.0f;
            if (v_ref > 2.0f) coulomb = (float)rpar.coulomb_ma;
            else if (v_ref < -2.0f) coulomb = -(float)rpar.coulomb_ma;
            float v_err = v_ref - vel_mm_s;
            float i_cand = rst.vel_integral_ma + (float)rpar.ki_vel * v_err * dt;
            float raw_out = (float)rpar.ff_ma + coulomb + i_cand + (rpar.kp_vel * 0.1f) * v_err;
            if (raw_out > imax) {
                if (v_err < 0.0f) rst.vel_integral_ma = i_cand;
                desired_ma = imax;
            } else if (raw_out < -imax) {
                if (v_err > 0.0f) rst.vel_integral_ma = i_cand;
                desired_ma = -imax;
            } else {
                rst.vel_integral_ma = i_cand;
                desired_ma = raw_out;
            }
        }
    }

    if (desired_ma > imax) desired_ma = imax;
    if (desired_ma < -imax) desired_ma = -imax;
    float max_step = (float)rpar.slew_ma_s * dt;
    float dcur = desired_ma - rst.cmd_current_ma;
    if (dcur > max_step) dcur = max_step;
    if (dcur < -max_step) dcur = -max_step;
    rst.cmd_current_ma += dcur;
    /* Immediate final directional clamp on active limit switches. */
    if ((lim & 2U) && rst.cmd_current_ma > 0.0f) { rst.cmd_current_ma = 0.0f; rst.vel_integral_ma = 0.0f; }
    if ((lim & 1U) && rst.cmd_current_ma < 0.0f) { rst.cmd_current_ma = 0.0f; rst.vel_integral_ma = 0.0f; }

    int32_t motor_ma = (int32_t)lroundf(rst.cmd_current_ma * (float)rpar.dir_sign);
    if (!send_c610_ma((int16_t)motor_ma)) { r_stop(ST_ABORTED, RSN_CAN); return; }
    ++rst.completed;
}

/* ==================== Z-AXIS (DM3519 ID 2, Mailbox 0) ==================== */
static uint16_t dm_pos(const uint8_t d[8]) { return (uint16_t)(((unsigned)d[1] << 8) | d[2]); }
static unsigned dm_vel(const uint8_t d[8]) { return ((unsigned)d[3] << 4) | (d[4] >> 4); }
static unsigned dm_trq(const uint8_t d[8]) { return ((d[4] & 15U) << 8) | d[5]; }
static float dm_signed(unsigned x, float peak) { return ((float)x * 2.0f / 4095.0f - 1.0f) * peak; }
static uint32_t z_limit_bits(void) { return ((GPIOC_IDR | upper.stable_high) >> 2) & 3U; }

static bool z_send_mb0(uint32_t id, uint32_t lo, uint32_t hi)
{
    if (!(CAN2_REG(8) & (1U << 26))) { /* TME0 */
        CAN2_REG(8) = 1U << 7;         /* ABRQ0 */
        ++zst.faults;
        return false;
    }
    CAN2_REG(8) = 1U; /* RQCP0 clear */
    CAN2_REG(0x184) = 8U;
    CAN2_REG(0x188) = lo;
    CAN2_REG(0x18c) = hi;
    CAN2_REG(0x180) = (id << 21) | 1U;
    return true;
}

static bool z_can_exchange(uint32_t id, uint32_t lo, uint32_t hi, int reg, bool halt, unsigned wait_us, uint8_t reply[8])
{
    uint32_t prev[UPPER_SLOTS];
    const bool write = reg >= 0 && (uint8_t)(lo >> 16) == 0x55;
    upper_service();
    if (!halt && !can_bus_ok()) return false;
    for (unsigned i = 0; i < UPPER_SLOTS; ++i) prev[i] = slots[i].count;
    uint64_t start = upper_time_us();
    if (!z_send_mb0(id, lo, hi)) return false;
    bool sent = false;
    while (upper_time_us() - start < wait_us) {
        uint64_t now = upper_time_us();
        upper_service();
        poll_uplink();
        poll_c610_feedback(now);
        s_service(now);
        if (!halt && !can_bus_ok()) break;
        if (!sent) {
            uint32_t st = CAN2_REG(8);
            if (!(st & 1U)) continue;
            CAN2_REG(8) = 1U;
            if (!(st & 2U)) { ++zst.faults; return false; }
            sent = true;
        }
        for (unsigned i = 0; i < upper.used; ++i) {
            const upper_slot_t *s = &slots[i];
            if (s->count == prev[i]) continue;
            uint32_t inc = s->count - prev[i];
            prev[i] = s->count;
            if (s->id != 0x12U) continue;
            if (s->dlc != 8 || inc != 1) {
                if (halt) continue;
                ++zst.faults;
                return false;
            }
            const uint8_t *d = s->data;
            if (reg >= 0) {
                if (d[0] != 2 || d[1] || (d[2] != 0x33 && !(write && d[2] == 0x55)) || d[3] != (unsigned)reg)
                    return false;
                if (write) {
                    uint32_t echoed;
                    memcpy(&echoed, d + 4, 4);
                    if (echoed != hi) return false;
                }
            } else if ((d[0] & 15U) != 2 || (!d[1] && (d[2] == 0x33 || d[2] == 0x55))) {
                if (halt) continue;
                return false;
            }
            memcpy(reply, d, 8);
            zst.last_slot_count = s->count;
            ++zst.replies;
            return true;
        }
    }
    if (!sent) CAN2_REG(8) = 1U << 7;
    if (write && sent && can_bus_ok()) return true;
    ++zst.faults;
    return false;
}

static bool z_halt(void)
{
    for (unsigned i = 0; i < 4; ++i) {
        ++zst.halt_attempts;
        if (z_can_exchange(2, 0xffffffffU, 0xfdffffffU, -1, true, 4000, zst.last_rx) && zst.last_rx[0] == 2) {
            zst.disabled = 1;
            return true;
        }
    }
    if (z_can_exchange(0x7ff, 0x00cc0002U, 0, -1, true, 4000, zst.last_rx) && zst.last_rx[0] == 2) {
        zst.disabled = 1;
        return true;
    }
    return false;
}

static void z_stop(uint32_t new_state, uint32_t code)
{
    bool need_halt = (zst.state == ST_ACTIVE || zst.state == ST_STOP_UNKNOWN);
    zst.state = new_state;
    zst.reason = code;
    if (need_halt) {
        if (!z_halt()) zst.state = ST_STOP_UNKNOWN;
    }
}

static bool z_read_profile_and_timeout(void)
{
    const uint8_t regs[7] = {7, 8, 9, 10, 21, 22, 23};
    uint32_t words[7] = {0};
    for (unsigned i = 0; i < 7; ++i) {
        uint8_t d[8];
        if (!z_can_exchange(0x7ff, 0x00330002U | ((uint32_t)regs[i] << 24), 0, regs[i], false, 10000, d))
            return false;
        memcpy(&words[i], d + 4, 4);
        uint64_t t0 = upper_time_us();
        while (upper_time_us() - t0 < 2500) { upper_service(); poll_c610_feedback(upper_time_us()); }
    }
    if (words[0] != 18 || words[1] != 2 || words[3] != 1) return false;
    zst.timeout = words[2];
    zst.mode = words[3];
    memcpy(&zst.pmax, words + 4, 4);
    memcpy(&zst.vmax, words + 5, 4);
    memcpy(&zst.tmax, words + 6, 4);
    if (zst.pmax != 12.5f || zst.vmax != 200.0f || zst.tmax != 10.0f) return false;

    if (zst.timeout != Z_TIMEOUT_TICKS) {
        uint8_t d[8];
        uint32_t addr = 2U | ((uint32_t)Z_TIMEOUT_REG << 24);
        if (!z_can_exchange(0x7ff, addr | 0x00550000U, Z_TIMEOUT_TICKS, Z_TIMEOUT_REG, false, 10000, d))
            return false;
        uint64_t t0 = upper_time_us();
        while (upper_time_us() - t0 < 10000) { upper_service(); poll_c610_feedback(upper_time_us()); }
        if (!z_can_exchange(0x7ff, addr | 0x00330000U, 0, Z_TIMEOUT_REG, false, 10000, d))
            return false;
        memcpy(&zst.timeout, d + 4, 4);
        if (zst.timeout != Z_TIMEOUT_TICKS) return false;
    }
    return true;
}

static bool z_stationary(const uint8_t d[8])
{
    return (d[0] & 15U) == 2 &&
           fabsf(dm_signed(dm_vel(d), zst.vmax)) < 1.0f &&
           fabsf(dm_signed(dm_trq(d), zst.tmax)) < 1.0f &&
           d[6] < 75 && d[7] < 75;
}

static bool poll_dm_feedback(void)
{
    for (unsigned i = 0; i < upper.used && i < UPPER_SLOTS; ++i) {
        const upper_slot_t *s = &slots[i];
        if (s->id != 0x12U || s->dlc != 8) continue;
        if (s->count == zst.last_slot_count) return false;
        zst.last_slot_count = s->count;
        const uint8_t *d = s->data;
        if ((d[0] & 15U) != 2 || (!d[1] && (d[2] == 0x33 || d[2] == 0x55))) return false;
        memcpy(zst.last_rx, d, 8);
        ++zst.replies;
        zst.fb_seen_this_tick = true;
        zst.fb_miss = 0;
        if (zst.state == ST_ACTIVE) {
            if ((d[0] >> 4) != 1U) { z_stop(ST_ABORTED, RSN_FEEDBACK); return true; }
            if (d[6] >= 75 || d[7] >= 75) { z_stop(ST_ABORTED, RSN_HEAT); return true; }
            float v_rad = dm_signed(dm_vel(d), zst.vmax);
            float t_nm = dm_signed(dm_trq(d), zst.tmax);
            float v_abs = fabsf(v_rad) * 1000.0f;
            float t_abs = fabsf(t_nm) * 1000.0f;
            zst.last_dm_vel_mrad = (int16_t)lroundf(v_rad * 1000.0f);
            zst.last_dm_trq_mnm = (int16_t)lroundf(t_nm * 1000.0f);
            if (v_abs > (float)zpar.max_speed_mrad) { z_stop(ST_ABORTED, RSN_SPEED); return true; }
            if (t_abs > (float)zpar.max_torque_mnm + 500.0f) { z_stop(ST_ABORTED, RSN_LOAD); return true; }

            uint64_t fb_now = upper_time_us();
            float prev_mm = z_travel_mm(&zst.travel);
            if (!z_travel_update(&zst.travel, dm_pos(d), (uint32_t)fb_now)) {
                z_stop(ST_ABORTED, RSN_FEEDBACK);
                return true;
            }
            float new_mm = z_travel_mm(&zst.travel);
            float dt_s = (zst.last_fb_us > 0 && fb_now > zst.last_fb_us)
                             ? (float)(fb_now - zst.last_fb_us) * 1e-6f
                             : (Z_LOOP_US * 1e-6f);
            if (dt_s < 0.0005f) dt_s = Z_LOOP_US * 1e-6f;
            zst.last_fb_us = fb_now;
            float v_raw = (new_mm - prev_mm) / dt_s;
            zst.vel_est_mm_s = 0.6f * zst.vel_est_mm_s + 0.4f * v_raw;
        }
        return true;
    }
    return false;
}

static void z_control_step(uint64_t now)
{
    uint32_t lim = z_limit_bits();
    if (!can_bus_ok()) { z_stop(ST_ABORTED, RSN_CAN); return; }
    if (zpar.limit_policy == 0 && lim != 0) { z_stop(ST_ABORTED, RSN_LIMIT); return; }
    if (now >= zst.watchdog_until) { z_stop(ST_ABORTED, RSN_WATCHDOG); return; }

    if (zst.completed > 0 && !zst.fb_seen_this_tick) {
        ++zst.fb_miss;
        if (zst.fb_miss >= 3) { z_stop(ST_ABORTED, RSN_FEEDBACK); return; }
    }
    zst.fb_seen_this_tick = false;

    float height_mm = z_travel_mm(&zst.travel);
    float min_mm = zpar.min_pos_01mm * 0.1f;
    float max_mm = zpar.max_pos_01mm * 0.1f;
    if (height_mm < min_mm - 2.0f || height_mm > max_mm + 2.0f) { z_stop(ST_ABORTED, RSN_SOFT_LIMIT); return; }

    float dt = Z_LOOP_US * 1e-6f;
    float desired_mnm = 0.0f;
    float tmax = (float)zpar.max_torque_mnm;

    if (zpar.mode == MODE_EFFORT) {
        desired_mnm = (float)zst.target_raw;
        if ((lim & 2U) && desired_mnm > 0.0f) desired_mnm = 0.0f;
        if ((lim & 1U) && desired_mnm < 0.0f) desired_mnm = 0.0f;
    } else {
        float v_ref = 0.0f;
        bool in_deadband = false;
        float vmax = zpar.max_vel_01mm_s * 0.1f;
        if (zpar.mode == MODE_VEL) {
            v_ref = zst.target_raw * 0.01f;
            if (v_ref > vmax) v_ref = vmax;
            if (v_ref < -vmax) v_ref = -vmax;
        } else {
            float z_ref = zst.target_raw * 0.01f;
            if (z_ref < min_mm) z_ref = min_mm;
            if (z_ref > max_mm) z_ref = max_mm;
            float err = z_ref - height_mm;
            if (fabsf(err) < 0.25f && fabsf(zst.vel_est_mm_s) < 5.0f) {
                v_ref = 0.0f;
                in_deadband = true;
            } else {
                v_ref = err * (zpar.kp_pos_01 * 0.1f);
                if (v_ref > vmax) v_ref = vmax;
                if (v_ref < -vmax) v_ref = -vmax;
            }
        }
        if ((lim & 2U) && v_ref > 0.0f) { v_ref = 0.0f; if (zst.vel_integral_mnm > 0.0f) zst.vel_integral_mnm = 0.0f; }
        if ((lim & 1U) && v_ref < 0.0f) { v_ref = 0.0f; if (zst.vel_integral_mnm < 0.0f) zst.vel_integral_mnm = 0.0f; }

        if (in_deadband) {
            zst.vel_integral_mnm *= 0.98f;
            desired_mnm = (float)zpar.ff_up_mnm + zst.vel_integral_mnm;
        } else {
            float coulomb = 0.0f;
            if (v_ref > 2.0f) coulomb = (float)zpar.coulomb_mnm;
            else if (v_ref < -2.0f) coulomb = -(float)zpar.coulomb_mnm;
            float v_err = v_ref - zst.vel_est_mm_s;
            float i_cand = zst.vel_integral_mnm + (float)zpar.ki_vel * v_err * dt;
            float raw_out = (float)zpar.ff_up_mnm + coulomb + i_cand + (float)zpar.kp_vel * v_err;
            if (raw_out > tmax) {
                if (v_err < 0.0f) zst.vel_integral_mnm = i_cand;
                desired_mnm = tmax;
            } else if (raw_out < -tmax) {
                if (v_err > 0.0f) zst.vel_integral_mnm = i_cand;
                desired_mnm = -tmax;
            } else {
                zst.vel_integral_mnm = i_cand;
                desired_mnm = raw_out;
            }
        }
    }

    if (desired_mnm > tmax) desired_mnm = tmax;
    if (desired_mnm < -tmax) desired_mnm = -tmax;
    float max_step = (float)zpar.slew_mnm_s * dt;
    float dtrq = desired_mnm - zst.cmd_torque_mnm;
    if (dtrq > max_step) dtrq = max_step;
    if (dtrq < -max_step) dtrq = -max_step;
    zst.cmd_torque_mnm += dtrq;
    /* Immediate final directional clamp on active limit switches (preserve gravity hold at upper). */
    if ((lim & 2U) && zst.cmd_torque_mnm > (float)zpar.ff_up_mnm) {
        zst.cmd_torque_mnm = (float)zpar.ff_up_mnm;
        if (zst.vel_integral_mnm > 0.0f) zst.vel_integral_mnm = 0.0f;
    }
    if ((lim & 1U) && zst.cmd_torque_mnm < 0.0f) {
        zst.cmd_torque_mnm = 0.0f;
        if (zst.vel_integral_mnm < 0.0f) zst.vel_integral_mnm = 0.0f;
    }

    int milli_nm = (int)lroundf(zst.cmd_torque_mnm);
    if (milli_nm > Z_HARD_MAX_TORQUE_MNM) milli_nm = Z_HARD_MAX_TORQUE_MNM;
    if (milli_nm < -Z_HARD_MAX_TORQUE_MNM) milli_nm = -Z_HARD_MAX_TORQUE_MNM;
    unsigned kd = (unsigned)zpar.kd_code;
    if (kd > 4095U) kd = 4095U;
    uint16_t p = dm_pos(zst.last_rx);
    int num = (10000 - milli_nm) * 4095 + 10000;
    unsigned code = (unsigned)(num / 20000);
    if (code > 4095U) code = 4095U;
    uint32_t lo = (p >> 8) | ((uint32_t)(p & 255U) << 8) | 0x00800000U;
    uint32_t hi = ((kd >> 4) << 8) | ((((kd & 15U) << 4) | (code >> 8)) << 16) | ((code & 255U) << 24);
    if (!z_send_mb0(2, lo, hi)) { z_stop(ST_ABORTED, RSN_CAN); return; }
    ++zst.completed;
}

/* ==================== PARAMETER SETTERS ==================== */
static bool set_z_param(uint32_t arg)
{
    uint16_t id = (uint16_t)(arg >> 16);
    int16_t val = (int16_t)(arg & 0xFFFFU);
    switch (id) {
    case 0: if (val < 1 || val > 3) return false; zpar.mode = val; zst.vel_integral_mnm = 0; return true;
    case 1: if (val < 0 || val > Z_HARD_MAX_TORQUE_MNM) return false; zpar.max_torque_mnm = val; return true;
    case 2: if (val < 100 || val > Z_HARD_MAX_SPEED_MRAD) return false; zpar.max_speed_mrad = val; return true;
    case 3: if (val < 1 || val > 6000) return false; zpar.max_vel_01mm_s = val; return true;
    case 4: if (val < -Z_HARD_MAX_TORQUE_MNM || val > Z_HARD_MAX_TORQUE_MNM) return false; zpar.ff_up_mnm = val; return true;
    case 5: if (val < 0 || val > 2000) return false; zpar.kp_vel = val; return true;
    case 6: if (val < 0 || val > 5000) return false; zpar.ki_vel = val; return true;
    case 7: if (val < 0 || val > 1000) return false; zpar.kp_pos_01 = val; return true;
    case 8: if (val < 0 || val > 4095) return false; zpar.kd_code = val; return true;
    case 9: if (val < -4000 || val > 4000) return false; zpar.min_pos_01mm = val; return true;
    case 10: if (val < -4000 || val > 4000) return false; zpar.max_pos_01mm = val; return true;
    case 11: if (val < 50 || val > 2000) return false; zpar.watchdog_ms = val; return true;
    case 12: if (val < 0 || val > 1) return false; zpar.limit_policy = val; return true;
    case 13: if (val < 100 || val > 30000) return false; zpar.slew_mnm_s = val; return true;
    case 14: if (val < 0 || val > 1500) return false; zpar.coulomb_mnm = val; return true;
    default: return false;
    }
}

static bool set_r_param(uint32_t arg)
{
    uint16_t id = (uint16_t)(arg >> 16);
    int16_t val = (int16_t)(arg & 0xFFFFU);
    switch (id) {
    case 0: if (val < 1 || val > 3) return false; rpar.mode = val; rst.vel_integral_ma = 0; return true;
    case 1: if (val < 0 || val > R_HARD_MAX_CURRENT_MA) return false; rpar.max_current_ma = val; return true;
    case 2: if (val < 200 || val > R_HARD_MAX_ROTOR_RPM) return false; rpar.max_rotor_rpm = val; return true;
    case 3: if (val < 1 || val > 6000) return false; rpar.max_vel_01mm_s = val; return true;
    case 4: if (val < -R_HARD_MAX_CURRENT_MA || val > R_HARD_MAX_CURRENT_MA) return false; rpar.ff_ma = val; return true;
    case 5: if (val < 0 || val > 20000) return false; rpar.kp_vel = val; return true;
    case 6: if (val < 0 || val > 20000) return false; rpar.ki_vel = val; return true;
    case 7: if (val < 0 || val > 2000) return false; rpar.kp_pos_01 = val; return true;
    case 8: if (val < -5000 || val > 5000) return false; rpar.min_pos_01mm = val; return true;
    case 9: if (val < -5000 || val > 5000) return false; rpar.max_pos_01mm = val; return true;
    case 10: if (val < 50 || val > 2000) return false; rpar.watchdog_ms = val; return true;
    case 11: if (val < 0 || val > 1) return false; rpar.limit_policy = val; return true;
    case 12: if (val < 500 || val > 30000) return false; rpar.slew_ma_s = val; return true;
    case 13: if (val != 1 && val != -1) return false; rpar.dir_sign = val; return true;
    case 14: if (val != 0 && val != 1) return false; rpar.limit_swap = val; return true;
    case 15: if (val < 0 || val > 2000) return false; rpar.coulomb_ma = val; return true;
    default: return false;
    }
}

static bool set_s_param(uint32_t arg)
{
    uint16_t id = (uint16_t)(arg >> 16);
    uint16_t val = (uint16_t)(arg & 0xFFFFU);
    switch (id) {
    case 0: if (val < 1 || val > 2000) return false; sst.slew_us = val; return true;
    case 1: if (val < S_HARD_MIN_US || val > sst.max_us) return false; sst.min_us = val; return true;
    case 2: if (val < sst.min_us || val > S_HARD_MAX_US) return false; sst.max_us = val; return true;
    case 3: if (val < 200 || val > 30000) return false; sst.watchdog_ms = val; return true;
    case 4: if (val < S_HARD_MIN_US || val > S_HARD_MAX_US) return false; sst.open_us = val; return true;
    case 5: if (val < S_HARD_MIN_US || val > S_HARD_MAX_US) return false; sst.close_us = val; return true;
    default: return false;
    }
}

/* ==================== MAIN SERVICE & COMMAND HANDLER ==================== */
static void service_all(void)
{
    uint64_t now = upper_time_us();
    upper_service();
    poll_c610_feedback(now);
    poll_dm_feedback();
    s_service(now);

    if (rst.state == ST_ACTIVE && now >= rst.next_tick) {
        rst.next_tick = now + R_LOOP_US;
        r_control_step(now);
    }
    if (zst.state == ST_ACTIVE && now >= zst.next_tick) {
        zst.next_tick = now + Z_LOOP_US;
        z_control_step(now);
    }
}

static void reply_words(const uint8_t req[32], const uint32_t w[5])
{
    uint8_t resp[35] = {0};
    memcpy(resp, "UMN1", 4);
    memcpy(resp + 4, req + 4, 4);
    memcpy(resp + 8, req, 4);
    memcpy(resp + 12, w, 20);
    upper_reply(resp);
}

static bool any_active(void)
{
    return zst.state == ST_ACTIVE || rst.state == ST_ACTIVE || sst.state == ST_ACTIVE || sst.releasing;
}

static void handle_cmd(const uint8_t req[32])
{
    uint32_t token, arg;
    memcpy(&token, req + 4, 4);
    memcpy(&arg, req + 8, 4);
    if (!token || memcmp(req + 28, "UPD1", 4) || memcmp(req + 12, ODOM_UID, 12)) return;
    bool valid = !memcmp(req + 24, "RZ01", 4);

    if (valid && (!memcmp(req, "RZS0", 4) || !memcmp(req, "RZS1", 4))) {
        /* Combined 1-packet control + telemetry for low-latency 3-axis manual/auto control.
         * arg low 16 bits  = Z target (signed int16, 0.1 mm/s in MODE_VEL, 0.1 mm in MODE_POS)
         * arg high 16 bits = R target (signed int16, 0.1 mm/s in MODE_VEL, 0.1 mm in MODE_POS)
         * op[3] == '0' -> Servo OPEN, '1' -> Servo CLOSE. */
        uint64_t now_us = upper_time_us();
        int16_t z_val = (int16_t)(arg & 0xFFFFU);
        int16_t r_val = (int16_t)((arg >> 16) & 0xFFFFU);
        if (zst.state == ST_ACTIVE) {
            zst.target_raw = (int32_t)z_val * 10; /* 0.1 -> 0.01 unit */
            zst.watchdog_until = now_us + (uint64_t)zpar.watchdog_ms * 1000ULL;
        }
        if (rst.state == ST_ACTIVE) {
            rst.target_raw = (int32_t)r_val * 10; /* 0.1 -> 0.01 unit */
            rst.watchdog_until = now_us + (uint64_t)rpar.watchdog_ms * 1000ULL;
        }
        if (sst.state == ST_ACTIVE) {
            sst.target_us = (req[3] == '1') ? sst.close_us : sst.open_us;
            sst.watchdog_until = now_us + (uint64_t)sst.watchdog_ms * 1000ULL;
        }
        float r_pos_mm = (float)rst.rotor_counts * MM_PER_ROTOR_COUNT;
        float r_vel_mm_s = (float)(rpar.dir_sign * rst.last_rotor_rpm) * MM_S_PER_ROTOR_RPM;
        int16_t zv = (int16_t)lroundf(zst.vel_est_mm_s * 10.0f);
        int16_t rv = (int16_t)lroundf(r_vel_mm_s * 10.0f);
        uint32_t w[5];
        w[0] = (zst.state & 0xFU) | ((rst.state & 0xFU) << 4) | ((sst.state & 0xFU) << 8) |
               ((z_limit_bits() & 3U) << 12) | ((r_limit_bits() & 3U) << 14) |
               ((sst.cur_us & 0xFFFFU) << 16);
        w[1] = (uint32_t)((int32_t)lroundf(z_travel_mm(&zst.travel) * 100.0f));
        w[2] = (uint32_t)((int32_t)lroundf(r_pos_mm * 100.0f));
        w[3] = ((uint32_t)(uint16_t)zv) | (((uint32_t)(uint16_t)rv) << 16);
        w[4] = ((uint32_t)(uint16_t)zst.last_dm_trq_mnm) | (((uint32_t)(uint16_t)rst.last_cur_ma) << 16);
        reply_words(req, w);
        return;
    }

    if (valid && !memcmp(req, "STOP", 4)) {
        z_stop(ST_DONE, RSN_NONE);
        r_stop(ST_DONE, RSN_NONE);
        s_stop(ST_DONE);
        uint32_t w[5] = {zst.state, rst.state, sst.state, zst.completed, rst.completed};
        reply_words(req, w);
        return;
    }

    if (!any_active() && update_boot_request(req, ODOM_UID)) {
        odom_reset();
        return;
    }

    uint32_t w[5] = {0};

    /* --- Z commands --- */
    if (valid && !memcmp(req, "ZOFF", 4)) {
        z_stop(ST_DONE, RSN_NONE);
        w[0] = zst.state; w[1] = zst.reason; w[2] = zst.completed;
        w[3] = (uint32_t)lroundf(z_travel_mm(&zst.travel) * 100.0f);
        w[4] = z_limit_bits();
        reply_words(req, w);
        return;
    }
    if (valid && !memcmp(req, "ZPAR", 4)) {
        w[0] = set_z_param(arg) ? 1U : 0U;
        w[1] = (uint32_t)zpar.mode; w[2] = (uint32_t)zpar.max_torque_mnm;
        w[3] = (uint32_t)zpar.max_vel_01mm_s; w[4] = (uint32_t)zpar.coulomb_mnm;
        reply_words(req, w);
        return;
    }
    if (valid && !memcmp(req, "ZENA", 4) && zst.state != ST_ACTIVE) {
        uint8_t d[8] = {0};
        zst.reason = RSN_NONE;
        zst.completed = 0;
        zst.fb_miss = 0;
        zst.fb_seen_this_tick = false;
        zst.last_fb_us = 0;
        zst.vel_est_mm_s = 0.0f;
        zst.vel_integral_mnm = 0.0f;
        zst.cmd_torque_mnm = 0.0f;
        zst.target_raw = (int32_t)arg;
        zst.disabled = 0;
        if (rst.state == ST_ACTIVE) {
            /* Enable Z before R so Z register probing never suspends active 1 kHz R control. */
            zst.state = ST_ABORTED; zst.reason = RSN_ENABLE;
        } else if (zpar.limit_policy == 0 && z_limit_bits() != 0) {
            zst.state = ST_ABORTED; zst.reason = RSN_LIMIT;
        } else if (!can_bus_ok()) {
            zst.state = ST_ABORTED; zst.reason = RSN_CAN;
        } else if (!z_read_profile_and_timeout()) {
            zst.state = ST_ABORTED; zst.reason = RSN_PROFILE;
        } else if (!z_can_exchange(2, 0xffffffffU, 0xfdffffffU, -1, false, 10000, d) || !z_stationary(d)) {
            zst.state = ST_ABORTED; zst.reason = RSN_STATIONARY;
        } else {
            uint64_t t_init = upper_time_us();
            memset(&zst.travel, 0, sizeof(zst.travel));
            z_travel_update(&zst.travel, dm_pos(d), (uint32_t)t_init);
            zst.last_fb_us = t_init;
            if (!z_can_exchange(2, 0xffffffffU, 0xfcffffffU, -1, false, 4000, zst.last_rx) || zst.last_rx[0] != 0x12) {
                zst.state = z_halt() ? ST_ABORTED : ST_STOP_UNKNOWN;
                zst.reason = RSN_ENABLE;
            } else {
                zst.session = token;
                uint64_t now = upper_time_us();
                zst.next_tick = now;
                zst.watchdog_until = now + (uint64_t)zpar.watchdog_ms * 1000ULL;
                zst.state = ST_ACTIVE;
            }
        }
        w[0] = zst.state; w[1] = zst.reason; w[2] = zst.session;
        w[3] = (uint32_t)lroundf(z_travel_mm(&zst.travel) * 100.0f);
        w[4] = z_limit_bits();
        reply_words(req, w);
        return;
    }
    if (valid && !memcmp(req, "ZCMD", 4)) {
        if (zst.state == ST_ACTIVE && token == zst.session) {
            zst.target_raw = (int32_t)arg;
            zst.watchdog_until = upper_time_us() + (uint64_t)zpar.watchdog_ms * 1000ULL;
        }
        w[0] = zst.state; w[1] = zst.reason;
        w[2] = (uint32_t)lroundf(z_travel_mm(&zst.travel) * 100.0f);
        w[3] = (uint32_t)((int32_t)lroundf(zst.vel_est_mm_s * 10.0f));
        w[4] = (uint32_t)((uint16_t)zst.last_dm_trq_mnm) | (z_limit_bits() << 16);
        reply_words(req, w);
        return;
    }
    if (valid && !memcmp(req, "ZSTA", 4)) {
        w[0] = zst.state | (zst.reason << 8) | (z_limit_bits() << 16);
        w[1] = (uint32_t)((int32_t)lroundf(z_travel_mm(&zst.travel) * 100.0f));
        w[2] = (uint32_t)((int32_t)lroundf(zst.vel_est_mm_s * 10.0f));
        w[3] = (uint32_t)((uint16_t)zst.last_dm_trq_mnm) | ((uint32_t)((uint16_t)(int16_t)lroundf(zst.cmd_torque_mnm)) << 16);
        w[4] = zst.completed;
        reply_words(req, w);
        return;
    }

    /* --- R commands --- */
    if (valid && !memcmp(req, "ROFF", 4)) {
        r_stop(ST_DONE, RSN_NONE);
        w[0] = rst.state; w[1] = rst.reason; w[2] = rst.completed;
        w[3] = (uint32_t)lroundf((float)rst.rotor_counts * MM_PER_ROTOR_COUNT * 100.0f);
        w[4] = r_limit_bits();
        reply_words(req, w);
        return;
    }
    if (valid && !memcmp(req, "RPAR", 4)) {
        w[0] = set_r_param(arg) ? 1U : 0U;
        w[1] = (uint32_t)rpar.mode; w[2] = (uint32_t)rpar.max_current_ma;
        w[3] = (uint32_t)rpar.max_vel_01mm_s; w[4] = (uint32_t)rpar.coulomb_ma;
        reply_words(req, w);
        return;
    }
    if (valid && !memcmp(req, "RENA", 4) && rst.state != ST_ACTIVE) {
        uint64_t now = upper_time_us();
        poll_c610_feedback(now);
        rst.reason = RSN_NONE;
        rst.completed = 0;
        rst.vel_integral_ma = 0.0f;
        rst.cmd_current_ma = 0.0f;
        rst.target_raw = (int32_t)arg;
        rst.rotor_counts = 0;
        if (rpar.limit_policy == 0 && r_limit_bits() != 0) {
            rst.state = ST_ABORTED; rst.reason = RSN_LIMIT;
        } else if (!can_bus_ok()) {
            rst.state = ST_ABORTED; rst.reason = RSN_CAN;
        } else if (!rst.enc_init || (now - rst.last_rx_us) > R_RX_STALE_US) {
            rst.state = ST_ABORTED; rst.reason = RSN_FEEDBACK;
        } else if ((rst.last_rotor_rpm < 0 ? -rst.last_rotor_rpm : rst.last_rotor_rpm) > 200) {
            rst.state = ST_ABORTED; rst.reason = RSN_STATIONARY;
        } else {
            rst.session = token;
            rst.next_tick = now;
            rst.watchdog_until = now + (uint64_t)rpar.watchdog_ms * 1000ULL;
            rst.state = ST_ACTIVE;
        }
        w[0] = rst.state; w[1] = rst.reason; w[2] = rst.session;
        w[3] = (uint32_t)rst.last_raw_angle; w[4] = r_limit_bits();
        reply_words(req, w);
        return;
    }
    if (valid && !memcmp(req, "RCMD", 4)) {
        if (rst.state == ST_ACTIVE && token == rst.session) {
            rst.target_raw = (int32_t)arg;
            rst.watchdog_until = upper_time_us() + (uint64_t)rpar.watchdog_ms * 1000ULL;
        }
        float pos_mm = (float)rst.rotor_counts * MM_PER_ROTOR_COUNT;
        float vel_mm_s = (float)(rpar.dir_sign * rst.last_rotor_rpm) * MM_S_PER_ROTOR_RPM;
        w[0] = rst.state; w[1] = rst.reason;
        w[2] = (uint32_t)((int32_t)lroundf(pos_mm * 100.0f));
        w[3] = (uint32_t)((int32_t)lroundf(vel_mm_s * 10.0f));
        w[4] = (uint32_t)((uint16_t)rst.last_cur_ma) | (r_limit_bits() << 16);
        reply_words(req, w);
        return;
    }
    if (valid && !memcmp(req, "RSTA", 4)) {
        float pos_mm = (float)rst.rotor_counts * MM_PER_ROTOR_COUNT;
        float vel_mm_s = (float)(rpar.dir_sign * rst.last_rotor_rpm) * MM_S_PER_ROTOR_RPM;
        w[0] = rst.state | (rst.reason << 8) | (r_limit_bits() << 16);
        w[1] = (uint32_t)((int32_t)lroundf(pos_mm * 100.0f));
        w[2] = (uint32_t)((int32_t)lroundf(vel_mm_s * 10.0f));
        w[3] = (uint32_t)((uint16_t)rst.last_cur_ma) | ((uint32_t)((uint16_t)(int16_t)lroundf(rst.cmd_current_ma)) << 16);
        w[4] = rst.completed;
        reply_words(req, w);
        return;
    }

    /* --- Servo commands --- */
    if (valid && !memcmp(req, "SOFF", 4)) {
        s_stop(ST_DONE);
        w[0] = sst.state; w[1] = sst.cur_us; w[2] = sst.target_us; w[3] = sst.frames; w[4] = pin_high() ? 1U : 0U;
        reply_words(req, w);
        return;
    }
    if (valid && !memcmp(req, "SPAR", 4)) {
        w[0] = set_s_param(arg) ? 1U : 0U;
        w[1] = sst.slew_us; w[2] = sst.min_us; w[3] = sst.max_us; w[4] = sst.watchdog_ms;
        reply_words(req, w);
        return;
    }
    if (valid && !memcmp(req, "SENA", 4) && sst.state != ST_ACTIVE && !sst.releasing) {
        uint32_t init_us;
        if (arg == 0) init_us = sst.open_us;
        else if (arg == 1) init_us = sst.close_us;
        else if (arg >= S_HARD_MIN_US && arg <= S_HARD_MAX_US) init_us = arg;
        else init_us = sst.open_us;
        if (init_us < sst.min_us) init_us = sst.min_us;
        if (init_us > sst.max_us) init_us = sst.max_us;
        if (!pwm_prepare()) {
            sst.state = ST_ABORTED;
        } else {
            sst.cur_us = sst.target_us = init_us;
            sst.frames = 0;
            sst.session = token;
            uint64_t now = upper_time_us();
            sst.next_frame_us = now;
            sst.watchdog_until = now + (uint64_t)sst.watchdog_ms * 1000ULL;
            sst.state = ST_ACTIVE;
        }
        w[0] = sst.state; w[1] = sst.cur_us; w[2] = sst.open_us; w[3] = sst.close_us; w[4] = sst.session;
        reply_words(req, w);
        return;
    }
    if (valid && !memcmp(req, "SCMD", 4)) {
        if (sst.state == ST_ACTIVE && token == sst.session) {
            if (arg == 0) sst.target_us = sst.open_us;
            else if (arg == 1) sst.target_us = sst.close_us;
            else if (arg >= S_HARD_MIN_US && arg <= S_HARD_MAX_US) sst.target_us = arg;
            sst.watchdog_until = upper_time_us() + (uint64_t)sst.watchdog_ms * 1000ULL;
        }
        w[0] = sst.state; w[1] = sst.cur_us; w[2] = sst.target_us; w[3] = sst.frames; w[4] = pin_high() ? 1U : 0U;
        reply_words(req, w);
        return;
    }

    /* --- Standard housekeeping --- */
    if (!memcmp(req, "PING", 4)) {
        w[0] = upper.tag; w[1] = upper.ms; memcpy(w + 2, ODOM_UID, 12);
    } else if (!memcmp(req, "STAT", 4)) {
        w[0] = upper.ms; w[1] = upper.motor_rx; w[2] = upper.motor_esr; w[3] = upper.overrun;
        w[4] = upper.used | (upper.raw_high << 8) | (upper.stable_high << 16);
    } else if (!memcmp(req, "DIAG", 4)) {
        w[0] = upper.uplink_esr; w[1] = upper.uplink_overrun; w[2] = upper.uplink_failed;
        w[3] = upper.ignored; w[4] = zst.faults + rst.tx_faults;
    } else {
        return;
    }
    reply_words(req, w);
}

int main(void)
{
    upper_hw_init();
    for (;;) {
        service_all();
        uint8_t req[32];
        if (queued) {
            memcpy(req, queued_req, 32);
            queued = false;
        } else if (!upper_receive(req)) {
            continue;
        }
        handle_cmd(req);
    }
}
