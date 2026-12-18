#pragma once
#include "control/operation_controller.h"
#include "control/central_fusion.h"
#include "protocol/host_bin_v3.h"
#include "protocol/can1_compact_v2b.h"

namespace dsd { namespace central {
struct CentralFbConfig { float kp_xy, kp_yaw, max_corr_v_mps, max_corr_omega_rad_s; };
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
    void clear() { head_ = count_ = latest_ = 0; }
private:
    struct Entry { uint64_t start, end; host::Segment segment; uint32_t seq; };
    static constexpr unsigned capacity = 12;
    Entry entries_[capacity];
    unsigned head_ = 0, count_ = 0;
    uint32_t latest_ = 0;
    unsigned index(unsigned i) const { return (head_+i)%capacity; }
};

struct RtInputs {
    OperationInputs safety;
    Pose2d pose{};
    Twist2d twist{};
    ModuleFeedback wheels[kDriveModuleCount]{};
    uint16_t degraded_flags = 0;
};
struct RtOutput {
    OperationOutputs op;
    TrajectoryRef reference;
    Twist2d command;
    TwistDerivative2d derivative;
    CoordinatorOutput allocation;
    float steer_accel_dps2[kDriveModuleCount];
    host::StateFast state;
    can1_upper_goal_t upper;
};

class CentralRtCore {
public:
    explicit CentralRtCore(uint64_t boot, CentralFbConfig fb = {});
    CentralRtCore(uint64_t boot, CentralFbConfig fb, const CoordinatorConfig &geometry)
        : CentralRtCore(boot, fb) { config_ = geometry; }
    // Bind after transport identity/HELLO validation, discard previous stream.
    bool bind_source(uint64_t boot, uint64_t token);
    bool ingest(const host::Packet &packet, uint64_t rx_us, uint64_t tx_us, host::Frame &reply);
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
    CoordinatorConfig config_ = default_coordinator_config();
    CoordinatorState ik_{};
    RtOutput out_{};
    TrajectoryChunkQueue queue_;
    host::TeleopInput input_{};
    uint64_t source_ = 0, token_ = 0, received_ = 0;
    uint64_t upper_rx_ = 0;
    uint16_t upper_seq_ = 0;
    bool have_upper_ = false;
    uint32_t request_ = 0;
    uint8_t action_ = 0, mode_ = 0;
    void decelerate();
};
} }
