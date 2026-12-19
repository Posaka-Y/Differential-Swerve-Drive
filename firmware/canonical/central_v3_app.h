#pragma once
#include "control/central_rt_core.h"
#include "drive_installation.h"
#include "control/central_led.h"
#include "protocol/drive_v2.h"
#ifdef DSD_CAN_RELAY
#include "control/rotation_trial.h"
#include "protocol/upd1.h"
#endif

namespace dsd::central {
struct CentralIO {
    size_t (*usb_read)(uint8_t *, size_t);
    bool (*usb_write)(const uint8_t *, size_t); // whole frame or drop
    bool (*can1)(uint16_t, const uint8_t *);
    bool (*can3)(uint16_t, const void *, uint8_t); // true only after TX complete
    bool (*estop_ok)();
    void (*coil)(bool);
    bool (*clock_ok)() = nullptr; // false after the crystal failed (CSS)
#ifdef DSD_CAN_RELAY
    bool (*maintenance_ok)() = nullptr; // both coil ODR and pin low, stop loop and clock OK
    uint32_t build_tag = 0;
    bool (*maintenance_tx)(bool drive, uint16_t id, const uint8_t *data, uint8_t len) = nullptr;
#endif
};

class CentralApp {
public:
    CentralApp(uint64_t boot, CentralIO io) : io(io), boot(boot), core(boot,{},geometry) {}
    void can1_rx(uint64_t us, uint16_t id, const uint8_t *, uint8_t len);
    void can1_rx_lost(uint32_t count=1) { can1_rx_loss_events+=count; }
    void can3_rx_lost(uint32_t count=1) { drive_link.rx_loss_events+=count; }
    void can3_rx(uint64_t us, uint16_t id, const void *, uint8_t len);
    void bus_off(bool drive_bus) {
        if (!drive_bus && in.safety.local_manual) return;
        failed=true;
        io.coil(false);
    }
    void poll_estop();
    // Between ticks: read the host with the arrival time, so TIME_SYNC carries exact stamps.
    void poll_host(uint64_t us) { read_host(us); }
    const RtOutput &tick(uint64_t us); // 200 Hz
private:
    CentralIO io;
    uint32_t odom_gaps=0, xy_gaps=0, rejected=0, late_ticks=0, tx_losses=0;
    uint64_t group_at=0, tx_good=0, permit_since=0;
    uint16_t imu_stamp=0, yaw_stamp=0;
    bool starting_outputs=false;
    void observe(loss_route_t r, uint64_t age_us) {
        auto phase=loss_stage(r,age_us/1000);
        if (phase>in.link) in.link=phase;
    }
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
    CentralFusion fusion;
    host::Decoder decoder;
    RtInputs in{};
    OperationOutputs op{};
    struct Node {
        drive_v2_state_t state{};
        uint64_t at=0, expected_boot=0, pending_since=0;
        bool ready=false, output=false;
    } nodes[3];
    FusionInput sample{};
    float rest[2]{};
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
    host::OdomFault first_odom_fault{};
    uint32_t can1_rx_loss_events=0;
    host::DriveLinkDiag drive_link{};
    void record_odom_fault(uint64_t us, uint8_t cause, uint8_t quality);
#ifdef DSD_CAN_RELAY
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
    RotationTrial rotation;
    bool setup_blocked=false, session_input=false;
    struct Peers {
        host::PeerDiag diag{};
        uint64_t seen[4]{}, odom_boot_at=0;
    } peers;
    // First loss is evidence only, scoped to the sender boot.
    host::OdomTxFault first_tx_fault{};
    friend struct FusionFaultInjection;
    host::OdomRecovery recovery{};
    uint64_t good_since=0;
    uint8_t active_cause=0;
    bool recovery_allowed(uint64_t) const;
    void observe_recovery(uint64_t, uint8_t, uint8_t);
    bool odom_identity_ok(uint64_t) const;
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
        if (host::encode(type,n,&v,sizeof v,f)) io.usb_write(f.bytes,f.size);
    }
};
}
