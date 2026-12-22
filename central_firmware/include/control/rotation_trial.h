#pragma once
#include "control/central_rt_core.h"

namespace dsd::central {
// Optional commissioning profile. The normal operation controller retains
// power, PREPARE/COMMIT, operator freshness, emergency and stopping authority.
class RotationTrial {
public:
    enum Error : uint8_t {
        Cancelled=1, Unhealthy, MissedDeadline, SteerError, WheelError,
        Displacement, WrongYaw, ChangedPeer, InvalidCommand, StartFailed
    };
    bool select(const host::RotationSetup &,uint64_t now,uint64_t boot,const OperationOutputs &,
                const host::PeerDiag &,const RtInputs &);
    void rebind(const OperationOutputs &);
    bool selected() const { return status.nonce!=0; }
    bool allow_output() const { return !selected() || status.kind!=host::MotorCheck; }
    bool accept(const host::Packet &,uint64_t now);
    void check(uint64_t now,const OperationOutputs &,const host::PeerDiag &,RtInputs &);
    void apply(uint64_t now,const OperationOutputs &,const RtInputs &);
    const ModuleTarget &target(unsigned i) const { return targets[i]; }
    host::RotationStatus status{};
private:
    host::RotationSetup setup{};
    ModuleTarget targets[3]{};
    Pose2d origin{};
    uint64_t selected_at=0, ready_at=0, started_at=0, aligned_at=0, spin_at=0, input_at=0;
    uint64_t validated_epoch=0, validated_peers[4]{};
    uint32_t last_sample=0;
    float validated_angles[3]{};
    uint8_t validated=0;
    bool options=false, pressed=false, requested=false, finished=false, moving=false, hard_fault=false;
    void stop(Error e, bool hard=false);
};
}
