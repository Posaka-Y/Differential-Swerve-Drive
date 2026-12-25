#pragma once
#include "control/drive_installation.h"
#include "monitor/battery_measurement.h"
#include "control/central_rt_core.h"
#include "control/central_led.h"
#include "protocol/drive_v2.h"
#ifdef DSD_CAN_RELAY
#include "control/rotation_trial.h"
#include "protocol/upd1.h"
#include "protocol/v3_trace.h"
#include "trace_ring.h"
#endif

namespace dsd::central {
// Keep normal polling jitter from accumulating into the 200 Hz phase.
// Rebase on a late tick instead of issuing back-to-back motor commands.
constexpr uint64_t next_control_us(uint64_t due, uint64_t now) {
    return (due && now-due <= 250 ? due : now) + 5000;
}

struct StationaryBias {
    float rest[2]{};
    bool update(int16_t ax,int16_t ay,int16_t gz,bool stationary) {
        if (ax==INT16_MIN || ay==INT16_MIN || gz==INT16_MIN) return false;
        if (stationary) {
            rest[0]=.9f*rest[0]+ax*.0001f;
            rest[1]=.9f*rest[1]+ay*.0001f;
        }
        return true;
    }
};

// Config 8 sends an explicit all-INT16_MIN IMU frame when it has no
// fresh sample. Do not count a missing CAN frame as a sensor declaration.
struct ImuLoss {
    uint64_t invalid_at=0;
    uint8_t previous=0;
    bool consecutive=false;

    bool observe(uint64_t now, uint64_t last, uint8_t seq, bool invalid_quality) {
        const bool missing=last && invalid_quality && invalid_at>last &&
                           invalid_at<=now && now-invalid_at<15000;
        const bool trip=missing && consecutive && uint8_t(seq-previous)==1;
        previous=seq;
        consecutive=missing;
        invalid_at=0;
        return trip;
    }
};

struct OdomDropWindow {
    uint64_t boot=0, changed=0;
    uint16_t drops=0;
    void observe(uint64_t us,uint64_t generation,uint16_t value) {
        if (boot!=generation) changed=0; // first count is history
        else if (drops!=value) changed=us;
        boot=generation;
        drops=value;
    }
    bool healthy(uint64_t us,uint64_t generation) const {
        return boot==generation && drops!=UINT16_MAX && (!changed || us-changed>=1000000);
    }
};
struct CentralIO {
    size_t (*usb_read)(uint8_t *, size_t);
    bool (*usb_write)(const uint8_t *, size_t); // whole frame or drop
    bool (*can1)(uint16_t, const uint8_t *);
    bool (*can3)(uint16_t, const void *, uint8_t); // accepted for ordered transmission
    bool (*estop_ok)();
    void (*coil)(bool);
    bool (*clock_ok)() = nullptr; // false after the crystal failed (CSS)
#ifdef DSD_CAN_RELAY
    bool (*maintenance_ok)() = nullptr; // both coil ODR and pin low, stop loop and clock OK
    uint32_t build_tag = 0;
    bool (*maintenance_tx)(bool drive, uint16_t id, const uint8_t *data, uint8_t len) = nullptr;
    uint32_t drive_tag=0, odom_tag=0;
#endif
    void (*power)(uint32_t,host::PowerDiag &)=nullptr;
    bool (*tx_complete)()=nullptr;
    bool (*bus_off)()=nullptr;
    void (*power_detail)(uint32_t,uint32_t*)=nullptr;
    void (*poll_tx)()=nullptr;
};

class CentralApp {
public:
#if DSD_YAW6
    static_assert(DSD_TRAJECTORY_LEAD_MS==40 && DSD_TRAJECTORY_PREVIEW_MS==40);
    static constexpr auto feedback = yaw6_feedback;
    static constexpr auto gains_hash = DSD_YAW6_GAINS_HASH;
#else
    static constexpr auto feedback = trajectory_feedback;
    static constexpr auto gains_hash = DSD_CONTROL_GAINS_HASH;
#endif
    CentralApp(uint64_t boot, CentralIO io) : io(io), boot(boot), core(boot,feedback,geometry) {
#ifdef DSD_TRAJECTORY_PREVIEW_MS
        constexpr unsigned horizon=DSD_TRAJECTORY_PREVIEW_MS;
        static_assert(horizon==20 || horizon==40);
        core.set_preview_ms(horizon);
#ifdef DSD_TRAJECTORY_LEAD_MS
        static_assert(DSD_TRAJECTORY_LEAD_MS==40 && horizon==40);
        core.set_lead_ms(DSD_TRAJECTORY_LEAD_MS,true);
#endif
#endif
    }
    void can1_rx(uint64_t us, uint16_t id, const uint8_t *, uint8_t len);
    void can1_rx_lost(uint32_t count=1) { can1_rx_loss_events+=count; }
    void can3_rx_lost(uint32_t count=1) { drive_link.rx_loss_events+=count; }
    void can3_rx(uint64_t us, uint16_t id, const void *, uint8_t len);
    void poll_estop();
#ifdef DSD_CAN_RELAY
    void trace_tx(v3_tx_trace_t &);
    void trace_work(uint32_t duration);
    void poll_trace(uint64_t us, bool (*write_low_priority)(const uint8_t *,size_t));
#endif
    // Between ticks: read the host with the arrival time, so TIME_SYNC carries exact stamps.
    void poll_host(uint64_t us) { read_host(us); }
    const RtOutput &tick(uint64_t us); // 200 Hz
private:
    CentralIO io;
    uint64_t boot, token=0, last_wheels=0, imu_at=0, xy_at=0, yaw_at=0, last_tick=0, upper_at=0;
    const CoordinatorConfig geometry=installed_geometry();
    CentralRtCore core;
    uint8_t polarity_mask=0;
    uint64_t polarity_stamp=0;
    bool zero_targets=false;
    DriveInstallation mount(unsigned i) const {
        DriveInstallation m=installed[i];
        if (polarity_mask & (1u<<i)) m.wheel_sign=-m.wheel_sign;
        return m;
    }
    bool set_polarity(uint64_t us, const host::Polarity &request);
    alignas(8) host::OdomRecovery recovery{};
    alignas(8) host::PowerDiag power{};
    BatteryVoltageThreshold low{},critical{};
    uint32_t tx_losses=0, usb_losses=0;
    unsigned tx_bad=0;
    bool tx_failed=false, enabling=false;
    bool send_drive(uint16_t id,const void *p,uint8_t len);

    ImuLoss imu_loss;
    CentralFusion fusion{FusionConfig::j4_bridge()};
    host::Decoder decoder;
    RtInputs in{};
    OperationOutputs op{};
    struct Node {
        drive_v2_state_t state{};
        uint64_t at=0, expected_boot=0, pending_since=0;
        uint64_t current_at=0;
        int16_t current_ma[2]{};
        alignas(8) host::MotorSample feedback{};
        bool feedback_pending=false;
        bool current_seen=false;
        bool ready=false;
    } nodes[3];
    FusionInput sample{};
    StationaryBias bias;
    uint16_t seq=0, still=0;
    uint32_t command=0, request=0, ticks=0;
    uint8_t yaw_seq=0, wheel_seq=0, flags=0;
    bool connected=false, estop=false, failed=false, running=false;
    void hello(uint16_t);
    void read_host(uint64_t);
    bool drive(uint64_t, const RtOutput &);
    void inputs(uint64_t);
    bool upper(const can1_upper_goal_t &);
    CentralLed led;
    alignas(8) host::OdomFault first_odom_fault{};
    uint32_t can1_rx_loss_events=0;
    alignas(8) host::DriveLinkDiag drive_link{};
    void record_odom_fault(uint64_t us, uint8_t cause, uint8_t quality);
#ifdef DSD_CAN_RELAY
    struct Trace {
        TraceRing<16384> queue{};
        alignas(8) v3_tick_trace_t tick{};
        uint64_t requested=0, active=0, last_flush=0;
        uint32_t drops=0, retries=0, late=0, tx_peak=0;
        bool detail=false, burst=false, pending=false;
        void push(uint8_t type,const void *data,unsigned n) {
            if (!queue.push(type,data,n)) ++drops;
        }
    } trace;
    struct Service {
        uint64_t last=0, pending_since=0;
        uint32_t key=0, request=0;
        uint8_t unit=0, part=0, tx[35]{};
        upd1_rx_t rx{};
        uint64_t pose_started=0, pose_sent=0;
        uint16_t pose_sequence=0;
        uint8_t pose_part=0, pose[68]{};
        bool writing=false;
    } service;
    bool motion_seen=false;
    RotationTrial rotation;
    uint32_t rotation_can1_loss_base=0, rotation_can3_loss_base=0;
    bool setup_blocked=false, session_input=false;
    struct Peers {
        alignas(8) host::PeerDiag diag{};
        uint64_t seen[4]{}, odom_boot_at=0, odom_link_at=0;
    } peers;
    // Keep evidence through HELLO and read-only maintenance. A new sender
    // generation needs its own IDENT, BOOT and counter report.
    alignas(8) host::OdomTxFault first_tx_fault{};
    OdomDropWindow losses;
    bool odom_identity_ok(uint64_t) const;
    bool odom_link_ok(uint64_t) const;
    void drive_identity(uint64_t,uint16_t,const void *,uint8_t);
    void odom_identity(uint64_t,uint16_t,const uint8_t *,uint8_t);
    uint8_t peer_mask(uint64_t);
    void service_end();
    bool service_allowed() const;
    void service_poll(uint64_t us);
    void service_legacy_pose(uint64_t us,const uint8_t *frame);
    void service_host(uint64_t us,const host::Packet &);
    void service_rx(uint64_t us,bool drive_bus,uint16_t id,const void *data,uint8_t len);
    void service_event(uint64_t us,uint16_t id,const void *data,uint8_t len);
#endif
    can1_upper_goal_t sent_upper{};
    template<class T> void emit(host::Type type, uint16_t n, const T &v) {
        host::Frame f;
        if (host::encode(type,n,&v,sizeof v,f) && !io.usb_write(f.bytes,f.size)) ++usb_losses;
    }
};
}
