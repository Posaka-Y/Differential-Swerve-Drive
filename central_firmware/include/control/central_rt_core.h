#pragma once
#include "generated/control_gains.h"
#include "control/operation_controller.h"
#include "control/central_fusion.h"
#include "protocol/host_bin_v3.h"
#include "protocol/can1_compact_v2b.h"

namespace dsd { namespace central {
struct CentralFbConfig {
    float kp_xy, kp_yaw, max_corr_v_mps, max_corr_omega_rad_s;
    float kd_xy, kd_yaw, feedback_taper_mps;
};
constexpr CentralFbConfig trajectory_feedback{
    DSD_CONTROL_KP_XY, DSD_CONTROL_KP_YAW, DSD_CONTROL_MAX_CORR_V_MPS, DSD_CONTROL_MAX_CORR_OMEGA_RAD_S,
    DSD_CONTROL_KD_XY, DSD_CONTROL_KD_YAW, DSD_CONTROL_FEEDBACK_TAPER_MPS
};
constexpr CentralFbConfig yaw6_feedback{
    DSD_CONTROL_KP_XY, DSD_YAW6_KP_YAW, DSD_CONTROL_MAX_CORR_V_MPS, DSD_CONTROL_MAX_CORR_OMEGA_RAD_S,
    DSD_CONTROL_KD_XY, DSD_CONTROL_KD_YAW, DSD_CONTROL_FEEDBACK_TAPER_MPS
};
struct TrajectoryRef {
    Pose2d pose;
    Twist2d twist;
    TwistDerivative2d derivative;
    uint32_t chunk_seq;
};

class TrajectoryChunkQueue {
public:
    bool push(const host::TrajectoryChunk &chunk, uint64_t now_us);
    bool evaluate(uint64_t now_us, TrajectoryRef &ref) const;
    bool continuous_translation(uint64_t from, uint64_t to) const;
    void clear() { head_ = count_ = latest_ = 0; }
private:
    struct Entry { uint64_t start, end; host::Segment segment; uint32_t seq; };
    static constexpr unsigned capacity = 12;
    Entry entries_[capacity];
    unsigned head_ = 0, count_ = 0;
    uint32_t latest_ = 0;
    unsigned index(unsigned i) const { return (head_+i)%capacity; }
};

// Latest CAN1 UPPER_STATE, valid only while fresh.
struct UpperFeedback {
    bool valid = false;
    int16_t z_01mm = 0, r_01mm = 0, theta_01deg = 0;
    uint8_t state_guard = 0;
};
struct RtInputs {
    OperationInputs safety;
    Pose2d pose{};
    Twist2d twist{};
    ModuleFeedback wheels[kDriveModuleCount]{};
    uint16_t degraded_flags = 0;
    UpperFeedback upper{};
    // Echo of RtOutput::upper_hold_seq once a non-motion upper frame carrying it was sent.
    uint32_t upper_hold_ack = 0;
    bool local_manual = false;
};
// Advance a copy of the measured pose to the control timestamp. Never
// feed this projection back into fusion or extend the sensor watchdog.
Pose2d pose_at_tick(const RtInputs &in, uint64_t sample_us, uint64_t now_us);

// Before the near-stop taper and stationary hold.
Twist2d trajectory_correction(const CentralFbConfig &, const TrajectoryRef &, const RtInputs &);

struct RtOutput {
    OperationOutputs op;
    TrajectoryRef reference;
    Twist2d command;
    TwistDerivative2d derivative;
    CoordinatorOutput allocation;
    float steer_accel_dps2[kDriveModuleCount];
    host::StateFast state;
    can1_upper_goal_t upper;
    bool upper_motion;       // upper carries the operator's motion goal (upper mode)
    uint32_t upper_hold_seq; // drive stays blocked until RtInputs::upper_hold_ack matches
};

class CentralRtCore {
public:
    // Select only before a host binds. A session cannot change its horizon.
    bool set_preview_ms(unsigned ms) {
        if (source_ || (ms!=0 && ms!=20 && ms!=40)) return false;
        preview_us_=ms*1000;
        return true;
    }
    bool set_lead_ms(unsigned ms, bool map_feedback=false) {
        bool valid = ms==0 || ms==20 || ms==40 || ms==60 || ms==80;
#if defined(DSD_SIL_LOAD_SWEEP)
        valid = valid || ms==30; // Offline load sensitivity only.
#endif
        if (source_ || !valid) return false;
        lead_us_=ms*1000;
        map_feedback_=map_feedback;
        return true;
    }
    bool using_lead() const { return using_lead_; }
    bool running_trajectory() const { return mode_ == host::RUN_TRAJ && out_.op.state == OperationState::Running; }
    bool clearing() const { return action_ == host::CLEAR_FAULT; }
    host::ControlDiag control_diag(uint64_t us, uint32_t hash=DSD_CONTROL_GAINS_HASH) const {
        return {us, hash, fb_.kp_xy, fb_.kp_yaw, fb_.kd_xy, fb_.kd_yaw,
                fb_.max_corr_v_mps, fb_.max_corr_omega_rad_s, fb_.feedback_taper_mps};
    }
    explicit CentralRtCore(uint64_t boot, CentralFbConfig fb = {});
    CentralRtCore(uint64_t boot, CentralFbConfig fb, const CoordinatorConfig &geometry)
        : CentralRtCore(boot, fb) { config_ = geometry; }
    // Bind after transport identity/HELLO validation, discard previous stream.
    bool bind_source(uint64_t boot, uint64_t token);
    bool ingest(const host::Packet &packet, uint64_t rx_us, uint64_t tx_us, host::Frame &reply);
    bool led_theme(uint64_t now_us) const {
        return led_.theme && now_us-led_rx_ < 600000;
    }
    const RtOutput &step(uint64_t now_us, RtInputs in);
    bool emit_upper_state(uint16_t seq, uint64_t time_us, const can1_upper_state_t &s,
                          host::Frame &frame) const;
    bool emit_state_fast(uint16_t seq, host::Frame &frame) const {
        return host::encode(host::STATE_FAST, seq, &out_.state, sizeof(out_.state), frame);
    }
    bool reference_at(uint64_t time_us, TrajectoryRef &ref) const {
        return queue_.evaluate(time_us, ref);
    }
private:
    OperationController controller_;
    CentralFbConfig fb_;
    unsigned preview_us_=0, lead_us_=0;
    bool map_feedback_=false, using_lead_=false;
    Twist2d lead_delta_{}, fb_delta_{};
    TwistDerivative2d lead_acc_{};
    CoordinatorConfig config_ = default_coordinator_config();
    CoordinatorState ik_{};
    RtOutput out_{};
    TrajectoryChunkQueue queue_;
    host::TeleopInput input_{};
    host::LedTheme led_{};
    uint64_t led_rx_ = 0;
    uint64_t source_ = 0, token_ = 0, received_ = 0;
    uint64_t upper_rx_ = 0, still_since_ = 0;
    uint16_t upper_seq_ = 0;
    uint32_t hold_seq_ = 0;
    can1_upper_goal_t goal_{};
    bool stationary_hold_ = false;
    bool have_upper_ = false, upper_mode_ = false, still_ = false, r1_released_ = false;
    can1_upper_goal_t upper_hold(const UpperFeedback &) const;
    uint32_t request_ = 0;
    uint8_t pending_ = 0, action_ = 0, mode_ = 0;
    void decelerate();
};
} }
