/* General-purpose supervised R-axis drive firmware (C610 ID 1 / M2006).
 * 1 kHz control loop over bxCAN2 (TX 0x200, RX 0x201), runtime parameters
 * and live targets over J301 (UMN1/UPD1). Supports sign & limit swap at
 * runtime so direction discovery, tuning, manual stick, and homing need no
 * re-flashing. */
#include "platform/odom_update.h"
#include "platform/upper_f405.h"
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
};

enum {
    RSN_NONE = 0,
    RSN_LIMIT = 1,
    RSN_CAN = 2,
    RSN_RX_STALE = 3,
    RSN_STATIONARY = 4,
    RSN_SPEED = 5,
    RSN_LOAD = 6,
    RSN_WATCHDOG = 7,
    RSN_SOFT_LIMIT = 8,
};

enum {
    MODE_CURRENT = 1,
    MODE_VEL = 2,
    MODE_POS = 3,
};

enum {
    LOOP_US = 1000,            /* 1 kHz C610 loop */
    HARD_MAX_CURRENT_MA = 6000,
    HARD_MAX_ROTOR_RPM = 16000,
    RX_STALE_US = 30000,       /* 30 ms without 0x201 -> abort */
};

/* M2006 36:1, 18.0 mm/rad -> 113.0973355 mm/rev / (8192 * 36) = 0.0003835243 mm/count */
#define MM_PER_ROTOR_COUNT (0.00038352431f)
/* 1 rotor rpm -> (1/36) rev/min -> (2*pi/60)*(18.0/36) = 0.0523598776 mm/s */
#define MM_S_PER_ROTOR_RPM (0.0523598776f)

typedef struct {
    int32_t mode;            /* 0: 1=current(mA), 2=vel(0.01mm/s), 3=pos(0.01mm) */
    int32_t max_current_ma;  /* 1: 0..6000 */
    int32_t max_rotor_rpm;   /* 2: 200..16000 */
    int32_t max_vel_01mm_s;  /* 3: 1..6000 (0.1 mm/s) */
    int32_t ff_ma;           /* 4: -6000..6000 */
    int32_t kp_vel;          /* 5: mA per (mm/s) * 10 (0.1 mA/(mm/s)) */
    int32_t ki_vel;          /* 6: mA per mm */
    int32_t kp_pos_01;       /* 7: 0.1 (mm/s)/mm */
    int32_t min_pos_01mm;    /* 8: -5000..5000 (0.1 mm) */
    int32_t max_pos_01mm;    /* 9: -5000..5000 (0.1 mm) */
    int32_t watchdog_ms;     /* 10: 50..1000 */
    int32_t limit_policy;    /* 11: 0=abort on any limit, 1=allow moving away */
    int32_t slew_ma_s;       /* 12: 500..30000 mA/s */
    int32_t dir_sign;        /* 13: +1 or -1 */
    int32_t limit_swap;      /* 14: 0=(PC4=min,PC5=max), 1=(PC5=min,PC4=max) */
} RParams;

static RParams par = {
    .mode = MODE_CURRENT,
    .max_current_ma = 2000,
    .max_rotor_rpm = 8000,
    .max_vel_01mm_s = 1000,
    .ff_ma = 0,
    .kp_vel = 150,           /* 15.0 mA/(mm/s) */
    .ki_vel = 80,            /* 80 mA/mm */
    .kp_pos_01 = 40,         /* 4.0 (mm/s)/mm */
    .min_pos_01mm = -4000,
    .max_pos_01mm = 4000,
    .watchdog_ms = 600,
    .limit_policy = 1,
    .slew_ma_s = 15000,
    .dir_sign = 1,
    .limit_swap = 0,
};

static uint32_t state = ST_IDLE, reason = RSN_NONE;
static uint32_t session = 0, completed = 0, tx_faults = 0;
static uint64_t next_tick = 0, watchdog_until = 0, last_rx_us = 0;

static bool enc_init = false;
static uint16_t last_raw_angle = 0;
static uint32_t last_slot_count = 0;
static int32_t rotor_counts = 0; /* signed in joint positive (extend) direction */
static int16_t last_rotor_rpm = 0;
static int16_t last_cur_ma = 0;

static int32_t target_raw = 0;
static float vel_integral_ma = 0.0f;
static float cmd_current_ma = 0.0f;

static uint8_t queued_req[32];
static bool queued = false;

static void poll_uplink(void)
{
    if (!queued) queued = upper_receive(queued_req);
}

static uint32_t r_limit_bits(void)
{
    uint32_t raw = ((GPIOC_IDR | upper.stable_high) >> 4) & 3U; /* bit0=PC4(J505), bit1=PC5(J506) */
    if (par.limit_swap) {
        return ((raw & 1U) << 1) | ((raw >> 1) & 1U);
    }
    return raw; /* bit0=MIN(retract), bit1=MAX(extend) */
}

static bool can_bus_ok(void)
{
    return !upper.fault && !upper.ignored && !upper.overrun &&
           !upper.uplink_overrun && !(upper.uplink_esr & 7U) &&
           !(CAN2_REG(24) & 7U) && !(CAN2_REG(4) & 3U) && !upper.uplink_failed;
}

static bool send_c610_ma(int16_t ma)
{
    if (ma > HARD_MAX_CURRENT_MA) ma = HARD_MAX_CURRENT_MA;
    if (ma < -HARD_MAX_CURRENT_MA) ma = -HARD_MAX_CURRENT_MA;
    if (!(CAN2_REG(8) & (1U << 26))) {
        CAN2_REG(8) = 1U << 7;
        ++tx_faults;
        return false;
    }
    uint16_t u = (uint16_t)ma;
    /* Big-endian int16 in bytes 0..1 of standard ID 0x200, DLC 8 */
    uint32_t lo = ((uint32_t)(u >> 8)) | ((uint32_t)(u & 0xFFU) << 8);
    CAN2_REG(8) = 1U;
    CAN2_REG(0x184) = 8U;
    CAN2_REG(0x188) = lo;
    CAN2_REG(0x18c) = 0U;
    CAN2_REG(0x180) = (0x200U << 21) | 1U;
    return true;
}

static void halt_c610(void)
{
    for (unsigned i = 0; i < 4; ++i) {
        send_c610_ma(0);
        uint64_t t0 = upper_time_us();
        while (upper_time_us() - t0 < 500) upper_service();
    }
    cmd_current_ma = 0.0f;
    vel_integral_ma = 0.0f;
}

static void stop_drive(uint32_t new_state, uint32_t code)
{
    bool was_active = (state == ST_ACTIVE);
    state = new_state;
    reason = code;
    if (was_active) halt_c610();
}

static bool poll_c610_feedback(uint64_t now)
{
    for (unsigned i = 0; i < upper.used && i < UPPER_SLOTS; ++i) {
        const upper_slot_t *s = &slots[i];
        if (s->id != 0x201U || s->dlc != 8) continue;
        if (s->count == last_slot_count && enc_init) return false;
        last_slot_count = s->count;
        uint16_t raw = (uint16_t)(((unsigned)s->data[0] << 8) | s->data[1]);
        int16_t rpm = (int16_t)(((uint16_t)s->data[2] << 8) | s->data[3]);
        int16_t cur = (int16_t)(((uint16_t)s->data[4] << 8) | s->data[5]);
        if (enc_init) {
            int diff = (int)raw - (int)last_raw_angle;
            if (diff > 4096) diff -= 8192;
            if (diff < -4096) diff += 8192;
            rotor_counts += par.dir_sign * diff;
        } else {
            enc_init = true;
        }
        last_raw_angle = raw;
        last_rotor_rpm = rpm;
        last_cur_ma = cur;
        last_rx_us = now;
        return true;
    }
    return false;
}

static bool set_param(uint32_t arg)
{
    uint16_t id = (uint16_t)(arg >> 16);
    int16_t val = (int16_t)(arg & 0xFFFFU);
    switch (id) {
    case 0: if (val < 1 || val > 3) return false; par.mode = val; vel_integral_ma = 0; return true;
    case 1: if (val < 0 || val > HARD_MAX_CURRENT_MA) return false; par.max_current_ma = val; return true;
    case 2: if (val < 200 || val > HARD_MAX_ROTOR_RPM) return false; par.max_rotor_rpm = val; return true;
    case 3: if (val < 1 || val > 6000) return false; par.max_vel_01mm_s = val; return true;
    case 4: if (val < -HARD_MAX_CURRENT_MA || val > HARD_MAX_CURRENT_MA) return false; par.ff_ma = val; return true;
    case 5: if (val < 0 || val > 20000) return false; par.kp_vel = val; return true;
    case 6: if (val < 0 || val > 20000) return false; par.ki_vel = val; return true;
    case 7: if (val < 0 || val > 2000) return false; par.kp_pos_01 = val; return true;
    case 8: if (val < -5000 || val > 5000) return false; par.min_pos_01mm = val; return true;
    case 9: if (val < -5000 || val > 5000) return false; par.max_pos_01mm = val; return true;
    case 10: if (val < 50 || val > 1000) return false; par.watchdog_ms = val; return true;
    case 11: if (val < 0 || val > 1) return false; par.limit_policy = val; return true;
    case 12: if (val < 500 || val > 30000) return false; par.slew_ma_s = val; return true;
    case 13: if (val != 1 && val != -1) return false; par.dir_sign = val; return true;
    case 14: if (val != 0 && val != 1) return false; par.limit_swap = val; return true;
    default: return false;
    }
}

static void run_control_step(uint64_t now)
{
    if (!can_bus_ok()) { stop_drive(ST_ABORTED, RSN_CAN); return; }
    if (now >= watchdog_until) { stop_drive(ST_ABORTED, RSN_WATCHDOG); return; }
    if (!enc_init || (now - last_rx_us) > RX_STALE_US) {
        stop_drive(ST_ABORTED, RSN_RX_STALE);
        return;
    }

    int abs_rpm = last_rotor_rpm < 0 ? -last_rotor_rpm : last_rotor_rpm;
    if (abs_rpm > par.max_rotor_rpm) { stop_drive(ST_ABORTED, RSN_SPEED); return; }

    uint32_t lim = r_limit_bits();
    if (par.limit_policy == 0 && lim != 0) { stop_drive(ST_ABORTED, RSN_LIMIT); return; }

    float pos_mm = (float)rotor_counts * MM_PER_ROTOR_COUNT;
    float vel_mm_s = (float)(par.dir_sign * last_rotor_rpm) * MM_S_PER_ROTOR_RPM;
    float min_mm = par.min_pos_01mm * 0.1f;
    float max_mm = par.max_pos_01mm * 0.1f;
    if (pos_mm < min_mm - 5.0f || pos_mm > max_mm + 5.0f) {
        stop_drive(ST_ABORTED, RSN_SOFT_LIMIT);
        return;
    }

    float dt = LOOP_US * 1e-6f;
    float imax = (float)par.max_current_ma;
    float desired_ma = 0.0f;

    if (par.mode == MODE_CURRENT) {
        desired_ma = (float)target_raw;
        if ((lim & 2U) && desired_ma > 0.0f) desired_ma = 0.0f;
        if ((lim & 1U) && desired_ma < 0.0f) desired_ma = 0.0f;
    } else {
        float v_ref = 0.0f;
        if (par.mode == MODE_VEL) {
            v_ref = target_raw * 0.01f;
        } else { /* MODE_POS */
            float r_ref = target_raw * 0.01f;
            if (r_ref < min_mm) r_ref = min_mm;
            if (r_ref > max_mm) r_ref = max_mm;
            v_ref = (r_ref - pos_mm) * (par.kp_pos_01 * 0.1f);
            float vmax = par.max_vel_01mm_s * 0.1f;
            if (v_ref > vmax) v_ref = vmax;
            if (v_ref < -vmax) v_ref = -vmax;
        }
        if ((lim & 2U) && v_ref > 0.0f) v_ref = 0.0f;
        if ((lim & 1U) && v_ref < 0.0f) v_ref = 0.0f;

        float v_err = v_ref - vel_mm_s;
        float i_cand = vel_integral_ma + (float)par.ki_vel * v_err * dt;
        float raw_out = (float)par.ff_ma + i_cand + (par.kp_vel * 0.1f) * v_err;
        if (raw_out > imax) {
            if (v_err < 0.0f) vel_integral_ma = i_cand;
            desired_ma = imax;
        } else if (raw_out < -imax) {
            if (v_err > 0.0f) vel_integral_ma = i_cand;
            desired_ma = -imax;
        } else {
            vel_integral_ma = i_cand;
            desired_ma = raw_out;
        }
    }

    if (desired_ma > imax) desired_ma = imax;
    if (desired_ma < -imax) desired_ma = -imax;

    float max_step = (float)par.slew_ma_s * dt;
    if (desired_ma > cmd_current_ma + max_step) cmd_current_ma += max_step;
    else if (desired_ma < cmd_current_ma - max_step) cmd_current_ma -= max_step;
    else cmd_current_ma = desired_ma;

    int16_t motor_ma = (int16_t)(par.dir_sign * (int)(cmd_current_ma >= 0.0f ? cmd_current_ma + 0.5f : cmd_current_ma - 0.5f));
    send_c610_ma(motor_ma);
    ++completed;
}

static void service(void)
{
    upper_service();
    uint64_t now = upper_time_us();
    poll_c610_feedback(now);
    if (state != ST_ACTIVE) return;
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
    bool valid = !memcmp(req + 24, "RP01", 4);

    if (valid && !memcmp(req, "ROFF", 4)) {
        if (state == ST_ACTIVE) stop_drive(ST_DONE, RSN_NONE);
        else if (state == ST_READY) state = ST_IDLE;
        uint32_t w[5] = {state, reason, completed, (uint32_t)rotor_counts, r_limit_bits() | (tx_faults << 8)};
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

    if (valid && !memcmp(req, "RCMD", 4)) {
        if (state == ST_ACTIVE && token == session) {
            target_raw = (int32_t)arg;
            watchdog_until = upper_time_us() + (uint64_t)par.watchdog_ms * 1000ULL;
        }
        int16_t cmd_ma_i16 = (int16_t)cmd_current_ma;
        int16_t vel_01 = (int16_t)((float)(par.dir_sign * last_rotor_rpm) * MM_S_PER_ROTOR_RPM * 10.0f);
        w[0] = (state & 0xFFU) | ((reason & 0xFFU) << 8) | ((r_limit_bits() & 0xFFU) << 16) | ((((GPIOC_IDR >> 4) & 3U)) << 24);
        w[1] = (uint32_t)rotor_counts;
        w[2] = ((uint32_t)(uint16_t)last_rotor_rpm) | ((uint32_t)(uint16_t)last_cur_ma << 16);
        w[3] = ((uint32_t)(uint16_t)cmd_ma_i16) | ((uint32_t)(uint16_t)vel_01 << 16);
        w[4] = completed;
    } else if (valid && !memcmp(req, "RPAR", 4)) {
        bool ok = set_param(arg);
        w[0] = ok ? 1U : 0U;
        w[1] = arg;
        w[2] = state;
        w[3] = (uint32_t)par.mode;
        w[4] = (uint32_t)par.max_current_ma;
    } else if (valid && !memcmp(req, "RPRE", 4) && state != ST_ACTIVE) {
        reason = RSN_NONE;
        uint64_t now = upper_time_us();
        poll_c610_feedback(now);
        if (!can_bus_ok()) reason = RSN_CAN;
        else if (!enc_init || (now - last_rx_us) > 200000ULL) reason = RSN_RX_STALE;
        else if (par.limit_policy == 0 && r_limit_bits() != 0) reason = RSN_LIMIT;
        else if (last_rotor_rpm > 50 || last_rotor_rpm < -50) reason = RSN_STATIONARY;
        state = (reason == RSN_NONE) ? ST_READY : ST_ABORTED;
        w[0] = state; w[1] = reason; w[2] = last_raw_angle; w[3] = r_limit_bits(); w[4] = (GPIOC_IDR >> 4) & 3U;
    } else if (valid && !memcmp(req, "RENA", 4) && state == ST_READY) {
        uint64_t now = upper_time_us();
        poll_c610_feedback(now);
        if (!can_bus_ok()) { state = ST_ABORTED; reason = RSN_CAN; }
        else if (!enc_init || (now - last_rx_us) > 50000ULL) { state = ST_ABORTED; reason = RSN_RX_STALE; }
        else {
            rotor_counts = 0;
            vel_integral_ma = 0.0f;
            cmd_current_ma = 0.0f;
            target_raw = 0;
            completed = 0;
            session = token;
            state = ST_ACTIVE;
            reason = RSN_NONE;
            next_tick = now + LOOP_US;
            watchdog_until = now + (uint64_t)par.watchdog_ms * 1000ULL;
        }
        w[0] = state; w[1] = reason; w[2] = last_raw_angle; w[3] = r_limit_bits(); w[4] = session;
    } else if (!memcmp(req, "PING", 4)) {
        w[0] = upper.tag; w[1] = upper.ms; memcpy(w + 2, ODOM_UID, 12);
    } else if (!memcmp(req, "STAT", 4)) {
        w[0] = upper.ms; w[1] = upper.motor_rx; w[2] = upper.motor_esr; w[3] = upper.overrun;
        w[4] = upper.used | (upper.raw_high << 8) | (upper.stable_high << 16);
    } else if (!memcmp(req, "DIAG", 4)) {
        w[0] = upper.uplink_esr; w[1] = upper.uplink_overrun; w[2] = upper.uplink_failed;
        w[3] = upper.ignored; w[4] = tx_faults;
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
