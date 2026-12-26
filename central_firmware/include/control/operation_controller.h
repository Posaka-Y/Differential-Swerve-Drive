#pragma once
#include "generated/robot_constants.h"

namespace dsd { namespace central {

enum class OperationState { Off, Starting, Ready, Running, Stopping, Fault };
enum class OperationReason {
    None, StopRequested, InputLost, SourceChanged, DriveLost, SensorLost,
    Estop, Configuration, StartTimeout, StopTimeout, ClockInvalid
};

// Host/SIL defaults only; an adapter must supply validated machine settings.
struct OperationConfig {
    uint32_t input_timeout_ms = DSD_SAFETY_LIMITS_TELEOP_TIMEOUT_MS;
    uint32_t startup_timeout_ms = 4000;
    uint32_t stopping_timeout_ms = 1000;
    // Opt-in for V3 recovery trials. Do not reuse a release observed before Fault.
    bool require_release_on_clear = false;
};
struct OperatorSample {
    uint64_t source_boot = 0, connection_token = 0, sequence = 0;
    uint32_t age_ms = 0; // Accumulated upstream age, never reset at a relay.
    bool connected = false, options = false, circle = false, r1 = false;
    bool axes_neutral = false; // Before deadman/trigger scaling.
};
struct OperationInputs {
    OperatorSample input;
    bool estop_ok = false, drives_ok = false, odometry_ok = false;
    bool configuration_ok = false, other_fault = false;
    // Adapter validates ALL node boots/central boot/request IDs before setting
    // this epoch. Merely receiving a CAN ACK does not establish readiness.
    uint64_t prepared_epoch = 0;
    bool motors_ready = false;
    // Fresh per-wheel/profile stop confirmation, never a cached SETTLED bit.
    bool stop_confirmed = false;
    // Legacy adapters start on Options. V3 pairs a release with an explicit
    // one-shot request and selects the motion source only after readiness.
    bool options_start = true, arm_requested = false, stop_requested = false;
    bool clear_fault = true, teleop_enabled = true, trajectory_enabled = false;
};
struct OperationOutputs {
    OperationState state = OperationState::Off;
    OperationReason reason = OperationReason::None;
    uint64_t central_boot = 0, epoch = 0;
    bool prepare_requested = false, motor_power_enable = false;
    bool output_permitted = false, track_operator = false;
    bool hold_steer_and_decelerate = false;
    bool start_accepted = false, start_rejected = false;
    bool input_fresh = false;
};

// Pure policy shared by MCU/SIL. Call step at least once per timeout and less
// than 2^31 ms apart. No GPIO/CAN/OS clock access. The adapter owns trajectory
// ramps and freezes the LAST TARGET (not measured angle) on hold/deceleration.
class OperationController {
public:
    explicit OperationController(uint64_t central_boot,
                                 OperationConfig config = OperationConfig());
    // Central-issued token must increase even when the source boot changes.
    // Binding never powers on. Reconnect during motion requests a latched stop.
    bool bind_source(uint64_t source_boot, uint64_t connection_token);
    OperationOutputs step(uint32_t now_ms, const OperationInputs &input);
private:
    void stop(uint32_t now_ms, OperationReason reason);
    OperationConfig config_;
    uint64_t boot_, epoch_ = 0, source_ = 0, token_ = 0, sequence_ = 0;
    uint64_t readiness_sequence_ = 0;
    uint32_t last_step_ = 0, sample_at_ = 0, start_at_ = 0, stop_at_ = 0;
    OperationState state_ = OperationState::Off;
    OperationReason reason_ = OperationReason::None;
    OperatorSample sample_;
    bool config_valid_, have_step_ = false, have_sample_ = false;
    bool expired_ = true, preparing_ = false, options_released_ = false;
    bool r1_ready_ = false, readiness_seen_ = false, source_changed_ = false;
};

} } // namespace dsd::central
