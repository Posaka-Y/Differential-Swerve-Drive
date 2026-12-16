/* General-purpose supervised Z drive firmware for rapid commissioning.
 * Accepts live target/parameter updates over J301 (UMN1/UPD1) at runtime
 * so speed, position, torque, and gain tuning need no re-flashing.
 * Motor bus: DM3519 ID 2 / reply 0x12 only, MIT mode (Kp=0, Kd + T_ff).
 * Positive Z is UP (decreasing DM 16-bit encoder count, negative DM torque). */
#include "platform/odom_update.h"
#include "platform/upper_f405.h"
#include "z_travel.h"
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

__attribute__((used, section(".update_marker"))) const uint8_t marker[16] = UPDATE_MARKER;

#define CAN2_REG(off) (*(volatile uint32_t *)(0x40006800U + (off)))
#define GPIOC_IDR     (*(volatile uint32_t *)0x40020810U)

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
    MODE_TORQUE = 1,
    MODE_VEL = 2,
    MODE_POS = 3,
};

enum {
    LOOP_US = 4000,
    TRACE_CAP = 2000,
    HARD_MAX_TORQUE_MNM = 4000,
    HARD_MAX_SPEED_MRAD = 32500,
    TIMEOUT_REG = 9,
    TIMEOUT_TICKS = 500, /* 25 ms */
};

/* Configurable runtime parameters (all updatable via ZPAR). */
typedef struct {
    int32_t mode;            /* 0: 1=torque, 2=vel, 3=pos */
    int32_t max_torque_mnm;  /* 1: 0..2500 */
    int32_t max_speed_mrad;  /* 2: 100..6000 */
    int32_t max_vel_01mm_s;  /* 3: 1..1000 (0.1 mm/s) */
    int32_t ff_up_mnm;       /* 4: -2500..2500 */
    int32_t kp_vel;          /* 5: mNm per (mm/s) */
    int32_t ki_vel;          /* 6: mNm per mm */
    int32_t kp_pos_01;       /* 7: 0.1 (mm/s)/mm */
    int32_t kd_code;         /* 8: 0..4095 */
    int32_t min_pos_01mm;    /* 9: -4000..4000 (0.1 mm) */
    int32_t max_pos_01mm;    /* 10: -4000..4000 (0.1 mm) */
    int32_t watchdog_ms;     /* 11: 50..1000 */
    int32_t limit_policy;    /* 12: 0=any limit aborts, 1=allow moving away */
    int32_t slew_mnm_s;      /* 13: 100..20000 mNm/s */
} ZParams;

static ZParams par = {
    .mode = MODE_POS,
    .max_torque_mnm = 1200,
    .max_speed_mrad = 3000,
    .max_vel_01mm_s = 150,
    .ff_up_mnm = 500,
    .kp_vel = 25,
    .ki_vel = 150,
    .kp_pos_01 = 30,
    .kd_code = 262,
    .min_pos_01mm = -350,
    .max_pos_01mm = 350,
    .watchdog_ms = 250,
    .limit_policy = 0,
    .slew_mnm_s = 4000,
};

typedef struct {
    float pmax, vmax, tmax;
    uint32_t mode, timeout;
    uint32_t faults, replies, disabled, halt_attempts;
} z_bus_t;

static z_bus_t bus;
static ZTravel travel;
static uint32_t state = ST_IDLE, reason = RSN_NONE;
static uint32_t session = 0, completed = 0;
static uint64_t next_tick = 0, watchdog_until = 0;
static uint8_t last_rx[8];
static int32_t target_raw = 0; /* MODE1: mNm, MODE2: 0.01 mm/s, MODE3: 0.01 mm */
static float vel_est_mm_s = 0.0f;
static float vel_integral_mnm = 0.0f;
static float cmd_torque_mnm = 0.0f;
static int16_t last_dm_vel_mrad = 0;
static int16_t last_dm_trq_mnm = 0;
static unsigned fb_miss = 0;

static int16_t trace[TRACE_CAP][4];
static uint32_t trace_head = 0, trace_count = 0;

static uint8_t queued_req[32];
static bool queued = false;

static void poll_uplink(void)
{
    if (!queued) queued = upper_receive(queued_req);
}

static uint16_t dm_pos(const uint8_t d[8]) { return (uint16_t)(((unsigned)d[1] << 8) | d[2]); }
static unsigned dm_vel(const uint8_t d[8]) { return ((unsigned)d[3] << 4) | (d[4] >> 4); }
static unsigned dm_trq(const uint8_t d[8]) { return ((d[4] & 15U) << 8) | d[5]; }
static float dm_signed(unsigned x, float peak) { return ((float)x * 2.0f / 4095.0f - 1.0f) * peak; }
static uint32_t z_limit_bits(void) { return ((GPIOC_IDR | upper.stable_high) >> 2) & 3U; } /* bit0=lower(PC2), bit1=upper(PC3) */

static bool can_bus_ok(void)
{
    return !upper.fault && !upper.ignored && !upper.overrun &&
           !upper.uplink_overrun && !(upper.uplink_esr & 7U) &&
           !(CAN2_REG(24) & 7U) && !(CAN2_REG(4) & 3U) && !upper.uplink_failed;
}

static bool can_exchange(uint32_t id, uint32_t lo, uint32_t hi, int reg, bool halt, unsigned wait_us, uint8_t reply[8])
{
    uint32_t prev[UPPER_SLOTS];
    const bool write = reg >= 0 && (uint8_t)(lo >> 16) == 0x55;
    upper_service();
    if (!halt && !can_bus_ok()) return false;
    for (unsigned i = 0; i < UPPER_SLOTS; ++i) prev[i] = slots[i].count;
    uint64_t start = upper_time_us();
    if (!(CAN2_REG(8) & (1U << 26))) {
        CAN2_REG(8) = 1U << 7;
        return false;
    }
    CAN2_REG(8) = 1U;
    CAN2_REG(0x184) = 8U;
    CAN2_REG(0x188) = lo;
    CAN2_REG(0x18c) = hi;
    CAN2_REG(0x180) = (id << 21) | 1U;
    bool sent = false;
    while (upper_time_us() - start < wait_us) {
        upper_service();
        poll_uplink();
        if (!halt && !can_bus_ok()) break;
        if (!sent) {
            uint32_t st = CAN2_REG(8);
            if (!(st & 1U)) continue;
            CAN2_REG(8) = 1U;
            if (!(st & 2U)) {
                ++bus.faults;
                return false;
            }
            sent = true;
        }
        for (unsigned i = 0; i < upper.used; ++i) {
            const upper_slot_t *s = &slots[i];
            if (s->count == prev[i]) continue;
            uint32_t inc = s->count - prev[i];
            prev[i] = s->count;
            if (s->id != 0x12) continue;
            if (s->dlc != 8 || inc != 1) {
                if (halt) continue;
                ++bus.faults;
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
            ++bus.replies;
            return true;
        }
    }
    if (!sent) CAN2_REG(8) = 1U << 7;
    if (write && sent && can_bus_ok()) return true;
    ++bus.faults;
    return false;
}

static bool z_halt(void)
{
    for (unsigned i = 0; i < 4; ++i) {
        ++bus.halt_attempts;
        if (can_exchange(2, 0xffffffffU, 0xfdffffffU, -1, true, 4000, last_rx) && last_rx[0] == 2) {
            bus.disabled = 1;
            return true;
        }
    }
    if (can_exchange(0x7ff, 0x00cc0002U, 0, -1, true, 4000, last_rx) && last_rx[0] == 2) {
        bus.disabled = 1;
        return true;
    }
    return false;
}

static void stop_drive(uint32_t new_state, uint32_t code)
{
    bool was_active = (state == ST_ACTIVE);
    state = new_state;
    reason = code;
    if (was_active) {
        if (!z_halt()) state = ST_STOP_UNKNOWN;
    }
}

static bool z_read_profile_and_timeout(void)
{
    const uint8_t regs[7] = {7, 8, 9, 10, 21, 22, 23};
    uint32_t words[7] = {0};
    for (unsigned i = 0; i < 7; ++i) {
        uint8_t d[8];
        if (!can_exchange(0x7ff, 0x00330002U | ((uint32_t)regs[i] << 24), 0, regs[i], false, 10000, d))
            return false;
        memcpy(&words[i], d + 4, 4);
        uint64_t t0 = upper_time_us();
        while (upper_time_us() - t0 < 2500) upper_service();
    }
    if (words[0] != 18 || words[1] != 2 || words[3] != 1) return false;
    bus.timeout = words[2];
    bus.mode = words[3];
    memcpy(&bus.pmax, words + 4, 4);
    memcpy(&bus.vmax, words + 5, 4);
    memcpy(&bus.tmax, words + 6, 4);
    if (bus.pmax != 12.5f || bus.vmax != 200.0f || bus.tmax != 10.0f) return false;

    if (bus.timeout != TIMEOUT_TICKS) {
        uint8_t d[8];
        uint32_t addr = 2U | ((uint32_t)TIMEOUT_REG << 24);
        if (!can_exchange(0x7ff, addr | 0x00550000U, TIMEOUT_TICKS, TIMEOUT_REG, false, 10000, d))
            return false;
        uint64_t t0 = upper_time_us();
        while (upper_time_us() - t0 < 10000) upper_service();
        if (!can_exchange(0x7ff, addr | 0x00330000U, 0, TIMEOUT_REG, false, 10000, d))
            return false;
        memcpy(&bus.timeout, d + 4, 4);
        if (bus.timeout != TIMEOUT_TICKS) return false;
    }
    return true;
}

static bool z_mit_torque(uint16_t p, int milli_nm, unsigned kd, uint8_t d[8])
{
    if (milli_nm > HARD_MAX_TORQUE_MNM) milli_nm = HARD_MAX_TORQUE_MNM;
    if (milli_nm < -HARD_MAX_TORQUE_MNM) milli_nm = -HARD_MAX_TORQUE_MNM;
    if (kd > 4095U) kd = 4095U;
    /* Upward positive -> negative DM torque. TMAX = 10.0 Nm = 10000 mNm. */
    int num = (10000 - milli_nm) * 4095 + 10000;
    unsigned code = (unsigned)(num / 20000);
    if (code > 4095U) code = 4095U;
    uint32_t lo = (p >> 8) | ((uint32_t)(p & 255U) << 8) | 0x00800000U;
    uint32_t hi = ((kd >> 4) << 8) | ((((kd & 15U) << 4) | (code >> 8)) << 16) | ((code & 255U) << 24);
    return can_exchange(2, lo, hi, -1, false, 2500, d);
}

static bool stationary(const uint8_t d[8])
{
    return d[0] == 2 &&
           fabsf(dm_signed(dm_vel(d), bus.vmax)) < 0.25f &&
           fabsf(dm_signed(dm_trq(d), bus.tmax)) < 0.25f &&
           d[6] >= 1 && d[6] < 55 && d[7] >= 1 && d[7] < 55;
}

static bool set_param(uint32_t arg)
{
    uint16_t id = (uint16_t)(arg >> 16);
    int16_t val = (int16_t)(arg & 0xFFFFU);
    switch (id) {
    case 0: if (val < 1 || val > 3) return false; par.mode = val; vel_integral_mnm = 0; return true;
    case 1: if (val < 0 || val > HARD_MAX_TORQUE_MNM) return false; par.max_torque_mnm = val; return true;
    case 2: if (val < 100 || val > HARD_MAX_SPEED_MRAD) return false; par.max_speed_mrad = val; return true;
    case 3: if (val < 1 || val > 6000) return false; par.max_vel_01mm_s = val; return true;
    case 4: if (val < -HARD_MAX_TORQUE_MNM || val > HARD_MAX_TORQUE_MNM) return false; par.ff_up_mnm = val; return true;
    case 5: if (val < 0 || val > 2000) return false; par.kp_vel = val; return true;
    case 6: if (val < 0 || val > 5000) return false; par.ki_vel = val; return true;
    case 7: if (val < 0 || val > 1000) return false; par.kp_pos_01 = val; return true;
    case 8: if (val < 0 || val > 4095) return false; par.kd_code = val; return true;
    case 9: if (val < -4000 || val > 4000) return false; par.min_pos_01mm = val; return true;
    case 10: if (val < -4000 || val > 4000) return false; par.max_pos_01mm = val; return true;
    case 11: if (val < 50 || val > 1000) return false; par.watchdog_ms = val; return true;
    case 12: if (val < 0 || val > 1) return false; par.limit_policy = val; return true;
    case 13: if (val < 100 || val > 30000) return false; par.slew_mnm_s = val; return true;
    default: return false;
    }
}

static void run_control_step(uint64_t now)
{
    uint32_t lim = z_limit_bits();
    if (!can_bus_ok()) { stop_drive(ST_ABORTED, RSN_CAN); return; }
    if (par.limit_policy == 0 && lim != 0) { stop_drive(ST_ABORTED, RSN_LIMIT); return; }
    if (now >= watchdog_until) { stop_drive(ST_ABORTED, RSN_WATCHDOG); return; }

    float height_mm = z_travel_mm(&travel);
    float min_mm = par.min_pos_01mm * 0.1f;
    float max_mm = par.max_pos_01mm * 0.1f;
    if (height_mm < min_mm - 2.0f || height_mm > max_mm + 2.0f) {
        stop_drive(ST_ABORTED, RSN_SOFT_LIMIT);
        return;
    }

    float dt = LOOP_US * 1e-6f;
    float desired_mnm = 0.0f;
    float tmax = (float)par.max_torque_mnm;

    if (par.mode == MODE_TORQUE) {
        desired_mnm = (float)target_raw;
        if ((lim & 2U) && desired_mnm > 0.0f) desired_mnm = 0.0f;
        if ((lim & 1U) && desired_mnm < 0.0f) desired_mnm = 0.0f;
    } else {
        float v_ref = 0.0f;
        if (par.mode == MODE_VEL) {
            v_ref = target_raw * 0.01f;
        } else { /* MODE_POS */
            float z_ref = target_raw * 0.01f;
            if (z_ref < min_mm) z_ref = min_mm;
            if (z_ref > max_mm) z_ref = max_mm;
            float err_mm = z_ref - height_mm;
            v_ref = err_mm * (par.kp_pos_01 * 0.1f);
            float vmax = par.max_vel_01mm_s * 0.1f;
            if (v_ref > vmax) v_ref = vmax;
            if (v_ref < -vmax) v_ref = -vmax;
        }
        if ((lim & 2U) && v_ref > 0.0f) v_ref = 0.0f;
        if ((lim & 1U) && v_ref < 0.0f) v_ref = 0.0f;

        float v_err = v_ref - vel_est_mm_s;
        float i_cand = vel_integral_mnm + (float)par.ki_vel * v_err * dt;
        float raw_out = (float)par.ff_up_mnm + i_cand + (float)par.kp_vel * v_err;
        if (raw_out > tmax) {
            if (v_err < 0.0f) vel_integral_mnm = i_cand;
            desired_mnm = tmax;
        } else if (raw_out < -tmax) {
            if (v_err > 0.0f) vel_integral_mnm = i_cand;
            desired_mnm = -tmax;
        } else {
            vel_integral_mnm = i_cand;
            desired_mnm = raw_out;
        }
    }

    if (desired_mnm > tmax) desired_mnm = tmax;
    if (desired_mnm < -tmax) desired_mnm = -tmax;

    /* Slew-rate limit torque to keep mechanical shock low while still responsive. */
    float max_step = (float)par.slew_mnm_s * dt;
    if (desired_mnm > cmd_torque_mnm + max_step) cmd_torque_mnm += max_step;
    else if (desired_mnm < cmd_torque_mnm - max_step) cmd_torque_mnm -= max_step;
    else cmd_torque_mnm = desired_mnm;

    int send_mnm = (int)(cmd_torque_mnm >= 0.0f ? cmd_torque_mnm + 0.5f : cmd_torque_mnm - 0.5f);
    if (!z_mit_torque(dm_pos(last_rx), send_mnm, (unsigned)par.kd_code, last_rx)) {
        if (++fb_miss >= 3U || !can_bus_ok()) stop_drive(ST_ABORTED, RSN_FEEDBACK);
        return;
    }
    fb_miss = 0;

    uint64_t rx_now = upper_time_us();
    if (last_rx[0] != 0x12 && !(last_rx[0] == 2 && completed < 3)) {
        stop_drive(ST_ABORTED, RSN_FEEDBACK);
        return;
    }
    if (last_rx[6] >= 55 || last_rx[7] >= 55 || !last_rx[6] || !last_rx[7]) {
        stop_drive(ST_ABORTED, RSN_HEAT);
        return;
    }

    float prev_mm = z_travel_mm(&travel);
    uint32_t dt_us = (uint32_t)rx_now - travel.stamp_us;
    if (!z_travel_update(&travel, dm_pos(last_rx), (uint32_t)rx_now) || dt_us < 1000 || dt_us > 15000) {
        stop_drive(ST_ABORTED, RSN_FEEDBACK);
        return;
    }
    float new_mm = z_travel_mm(&travel);
    float inst_vel = (new_mm - prev_mm) / (dt_us * 1e-6f);
    vel_est_mm_s += 0.4f * (inst_vel - vel_est_mm_s);

    int dm_v_mrad = (int)(dm_signed(dm_vel(last_rx), bus.vmax) * 1000.0f);
    int dm_t_mnm = (int)(dm_signed(dm_trq(last_rx), bus.tmax) * 1000.0f);
    last_dm_vel_mrad = (int16_t)dm_v_mrad;
    last_dm_trq_mnm = (int16_t)dm_t_mnm;

    /* Record into ring buffer. */
    trace[trace_head][0] = (int16_t)send_mnm;
    trace[trace_head][1] = (int16_t)dm_pos(last_rx);
    trace[trace_head][2] = last_dm_vel_mrad;
    trace[trace_head][3] = last_dm_trq_mnm;
    trace_head = (trace_head + 1U) % TRACE_CAP;
    if (trace_count < TRACE_CAP) ++trace_count;
    ++completed;

    int abs_v = dm_v_mrad < 0 ? -dm_v_mrad : dm_v_mrad;
    int abs_t = dm_t_mnm < 0 ? -dm_t_mnm : dm_t_mnm;
    if (abs_v > par.max_speed_mrad) { stop_drive(ST_ABORTED, RSN_SPEED); return; }
    if (abs_t > par.max_torque_mnm + 400) { stop_drive(ST_ABORTED, RSN_LOAD); return; }
}

static void service(void)
{
    upper_service();
    if (state != ST_ACTIVE) return;
    uint64_t now = upper_time_us();
    if (now >= watchdog_until) { stop_drive(ST_ABORTED, RSN_WATCHDOG); return; }
    if (now < next_tick) return;
    next_tick = now + LOOP_US;
    run_control_step(now);
}

static void handle_cmd(const uint8_t req[32])
{
    uint32_t token, arg;
    memcpy(&token, req + 4, 4);
    memcpy(&arg, req + 8, 4);
    if (!token || memcmp(req + 28, "UPD1", 4) || memcmp(req + 12, ODOM_UID, 12)) return;
    bool valid = !memcmp(req + 24, "ZP01", 4);

    if (valid && !memcmp(req, "ZOFF", 4)) {
        if (state == ST_ACTIVE) stop_drive(ST_DONE, RSN_NONE);
        else if (state == ST_READY) state = ST_IDLE;
        uint32_t w[5] = {state, reason, completed, (uint32_t)travel.up_counts, bus.disabled | (bus.halt_attempts << 8)};
        uint8_t resp[35] = {0};
        memcpy(resp, "UMN1", 4); memcpy(resp + 4, req + 4, 4); memcpy(resp + 8, req, 4);
        memcpy(resp + 12, w, 20);
        upper_reply(resp);
        return;
    }

    if (state != ST_ACTIVE && update_boot_request(req, ODOM_UID)) {
        if (state != ST_STOP_UNKNOWN) odom_reset();
        return;
    }

    uint32_t w[5] = {0};
    uint8_t resp[35] = {0};

    if (valid && !memcmp(req, "ZCMD", 4)) {
        if (state == ST_ACTIVE && token == session) {
            target_raw = (int32_t)arg;
            watchdog_until = upper_time_us() + (uint64_t)par.watchdog_ms * 1000ULL;
        }
        int16_t est_v_01 = (int16_t)(vel_est_mm_s * 10.0f);
        int16_t cmd_t = (int16_t)cmd_torque_mnm;
        w[0] = (state & 0xFFU) | ((reason & 0xFFU) << 8) | ((z_limit_bits() & 0xFFU) << 16) | ((uint32_t)last_rx[0] << 24);
        w[1] = (uint32_t)travel.up_counts;
        w[2] = ((uint32_t)(uint16_t)last_dm_vel_mrad) | ((uint32_t)(uint16_t)last_dm_trq_mnm << 16);
        w[3] = ((uint32_t)(uint16_t)cmd_t) | ((uint32_t)(uint16_t)est_v_01 << 16);
        w[4] = completed;
    } else if (valid && !memcmp(req, "ZPAR", 4)) {
        bool ok = set_param(arg);
        w[0] = ok ? 1U : 0U;
        w[1] = arg;
        w[2] = state;
        w[3] = (uint32_t)par.mode;
        w[4] = (uint32_t)par.max_torque_mnm;
    } else if (valid && !memcmp(req, "ZPRE", 4) && state != ST_ACTIVE) {
        reason = RSN_NONE;
        if (!can_bus_ok()) reason = RSN_CAN;
        else if (par.limit_policy == 0 && z_limit_bits() != 0) reason = RSN_LIMIT;
        else if (!z_read_profile_and_timeout()) reason = RSN_PROFILE;
        else if (!can_exchange(2, 0xffffffffU, 0xfdffffffU, -1, false, 10000, last_rx) || !stationary(last_rx))
            reason = RSN_STATIONARY;
        state = (reason == RSN_NONE) ? ST_READY : ST_ABORTED;
        w[0] = state; w[1] = reason; w[2] = bus.mode; w[3] = bus.timeout; w[4] = dm_pos(last_rx);
    } else if (valid && !memcmp(req, "ZENA", 4) && state == ST_READY) {
        if (!can_bus_ok()) { state = ST_ABORTED; reason = RSN_CAN; }
        else if (par.limit_policy == 0 && z_limit_bits() != 0) { state = ST_ABORTED; reason = RSN_LIMIT; }
        else if (!can_exchange(2, 0xffffffffU, 0xfdffffffU, -1, false, 10000, last_rx) || !stationary(last_rx)) {
            state = ST_ABORTED; reason = RSN_STATIONARY;
        } else {
            uint64_t now = upper_time_us();
            memset(&travel, 0, sizeof(travel));
            z_travel_update(&travel, dm_pos(last_rx), (uint32_t)now);
            vel_est_mm_s = 0.0f;
            vel_integral_mnm = 0.0f;
            cmd_torque_mnm = 0.0f;
            target_raw = 0;
            completed = 0;
            fb_miss = 0;
            trace_head = 0;
            trace_count = 0;
            bus.disabled = 0;
            bus.halt_attempts = 0;
            session = token;
            if (!can_exchange(2, 0xffffffffU, 0xfcffffffU, -1, false, 4000, last_rx)) {
                state = ST_ABORTED;
                reason = RSN_ENABLE;
                z_halt();
            } else {
                uint64_t t_en = upper_time_us();
                memset(&travel, 0, sizeof(travel));
                z_travel_update(&travel, dm_pos(last_rx), (uint32_t)t_en);
                state = ST_ACTIVE;
                reason = RSN_NONE;
                next_tick = t_en + LOOP_US;
                watchdog_until = t_en + (uint64_t)par.watchdog_ms * 1000ULL;
            }
        }
        w[0] = state; w[1] = reason; w[2] = dm_pos(last_rx); w[3] = z_limit_bits(); w[4] = session;
    } else if (valid && !memcmp(req, "ZOBS", 4)) {
        w[0] = state; w[1] = reason; w[2] = completed;
        w[3] = (uint32_t)travel.up_counts;
        w[4] = trace_count | (bus.disabled << 16) | (z_limit_bits() << 24);
    } else if (valid && !memcmp(req, "ZTRC", 4) && state != ST_ACTIVE && arg < trace_count && !(arg & 1U)) {
        uint32_t start_idx = (trace_count == TRACE_CAP) ? trace_head : 0U;
        uint32_t i0 = (start_idx + arg) % TRACE_CAP;
        uint32_t i1 = (start_idx + arg + 1U) % TRACE_CAP;
        w[0] = arg;
        memcpy(&w[1], trace[i0], 8);
        if (arg + 1U < trace_count) memcpy(&w[3], trace[i1], 8);
    } else if (!memcmp(req, "PING", 4)) {
        w[0] = upper.tag; w[1] = upper.ms; memcpy(w + 2, ODOM_UID, 12);
    } else if (!memcmp(req, "STAT", 4)) {
        w[0] = upper.ms; w[1] = upper.motor_rx; w[2] = upper.motor_esr; w[3] = upper.overrun;
        w[4] = upper.used | (upper.raw_high << 8) | (upper.stable_high << 16);
    } else if (!memcmp(req, "DIAG", 4)) {
        w[0] = upper.uplink_esr; w[1] = upper.uplink_overrun; w[2] = upper.uplink_failed;
        w[3] = upper.ignored; w[4] = bus.faults;
    } else if (!memcmp(req, "SLOT", 4) && arg < upper.used && arg < UPPER_SLOTS) {
        const upper_slot_t *s = &slots[arg];
        w[0] = s->id | (s->dlc << 16); w[1] = s->count; w[2] = s->ms;
        memcpy(w + 3, s->data, 8);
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
        service();
        poll_uplink();
        if (queued) {
            uint8_t req[32];
            memcpy(req, queued_req, sizeof(req));
            queued = false;
            handle_cmd(req);
        }
    }
}
