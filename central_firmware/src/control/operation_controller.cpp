#include "control/operation_controller.h"
#include <stdint.h>

namespace dsd { namespace central {

OperationController::OperationController(uint64_t boot, OperationConfig config)
    : config_(config), boot_(boot), config_valid_(boot != 0 &&
      config.input_timeout_ms > 0 && config.input_timeout_ms < 0x80000000u &&
      config.startup_timeout_ms > 0 && config.startup_timeout_ms < 0x80000000u &&
      config.stopping_timeout_ms > 0 && config.stopping_timeout_ms < 0x80000000u) {}

bool OperationController::bind_source(uint64_t source, uint64_t token) {
    if (!source || !token || token <= token_) return false;
    source_changed_ = token_ != 0;
    source_ = source; token_ = token; sequence_ = 0;
    have_sample_ = false; expired_ = false; options_released_ = false;
    r1_ready_ = false; sample_ = OperatorSample();
    return true;
}

void OperationController::stop(uint32_t now, OperationReason reason) {
    options_released_ = false; r1_ready_ = false;
    if (state_ == OperationState::Stopping) return; // No deadline extension.
    reason_ = reason;
    if (state_ == OperationState::Ready || state_ == OperationState::Running) {
        state_ = OperationState::Stopping; stop_at_ = now;
    } else {
        state_ = OperationState::Off; preparing_ = false;
    }
}

OperationOutputs OperationController::step(uint32_t now, const OperationInputs &in) {
    OperationOutputs out;
    if (have_step_ && now - last_step_ >= 0x80000000u) {
        config_valid_ = false; reason_ = OperationReason::ClockInvalid;
    }
    last_step_ = now; have_step_ = true;
    if (have_sample_ && now - sample_at_ >= config_.input_timeout_ms) expired_ = true;
    const bool was_expired = expired_;
    bool new_sample = false;
    // Timeout consumes the old edge. Only a newer neutral release in Off
    // may establish a new edge on the same connection.
    if (expired_) {
        options_released_ = false;
        if (token_ && in.input.source_boot == source_ && in.input.connection_token == token_ &&
            in.input.sequence > sequence_) {
            const bool released = in.input.connected && in.input.axes_neutral &&
                !in.input.options && !in.input.circle && in.input.age_ms < config_.input_timeout_ms;
            if (released && !preparing_ && (state_ == OperationState::Off ||
                (state_ == OperationState::Fault && in.clear_fault))) expired_ = false;
            else sequence_ = in.input.sequence; // consume samples received while stopping
        }
    }
    if (!expired_ && token_ && in.input.source_boot == source_ &&
        in.input.connection_token == token_ && in.input.sequence > sequence_) {
        sequence_ = in.input.sequence; sample_ = in.input; have_sample_ = true;
        sample_at_ = now - in.input.age_ms; new_sample = true;
        if (!sample_.connected || in.input.age_ms >= config_.input_timeout_ms)
            expired_ = true;
    }
    const bool fresh = have_sample_ && !expired_;
    const bool energized = state_ == OperationState::Starting ||
        state_ == OperationState::Ready || state_ == OperationState::Running ||
        state_ == OperationState::Stopping;
    OperationReason fault = OperationReason::None;
    if (!config_valid_) fault = reason_ == OperationReason::ClockInvalid ? reason_ : OperationReason::Configuration;
    else if (!in.estop_ok) fault = OperationReason::Estop;
    else if (!in.configuration_ok || in.other_fault) fault = OperationReason::Configuration;
    else if (!in.drives_ok) fault = OperationReason::DriveLost;
    else if (!in.odometry_ok) fault = OperationReason::SensorLost;
    else if ((state_ == OperationState::Ready || state_ == OperationState::Running ||
              state_ == OperationState::Stopping) && !in.motors_ready)
        fault = OperationReason::DriveLost;

    const bool blocked = fault != OperationReason::None;
    // Stop semantics only, not certified safety functions. Hard faults
    // remove power immediately (STO intent). Operator/input stops ramp to
    // standstill then remove power (SS1). Ready holds with power (SS2 intent).
    if (blocked) {
        if (energized || preparing_ || state_ == OperationState::Fault ||
            !config_valid_ || !in.estop_ok) {
            state_ = OperationState::Fault; reason_ = fault;
        }
        preparing_ = false; options_released_ = false; r1_ready_ = false;
    } else if (state_ == OperationState::Fault) {
        if (in.clear_fault) {
            state_ = OperationState::Off;
            reason_ = OperationReason::None;
        }
        // Only a new neutral release at clearance can arm the next V3 edge.
        // A cached sample from before or during Fault cannot cross the boundary.
        options_released_ = !in.options_start && in.clear_fault && new_sample && fresh &&
                            sample_.axes_neutral && !sample_.options && !sample_.circle;
        new_sample = false; // Recovery observation is not a start event.
    }

    if (!blocked && state_ != OperationState::Fault) {
        if (source_changed_) stop(now, OperationReason::SourceChanged);
        if ((!fresh || was_expired) && (energized || preparing_))
            stop(now, OperationReason::InputLost);
        if (in.stop_requested || (fresh && sample_.circle)) stop(now, OperationReason::StopRequested);

        const bool can_start = fresh && sample_.axes_neutral && !sample_.circle &&
            state_ == OperationState::Off && !preparing_;
        if ((new_sample || in.arm_requested) && !in.stop_requested && state_ != OperationState::Stopping) {
            const bool press = options_released_ && (in.arm_requested || (in.options_start && sample_.options));
            // Consume early/held presses; release only arms while all checks pass.
            options_released_ = can_start && !sample_.options && !in.arm_requested;
            if (press && !sample_.circle) {
                if (can_start && epoch_ != UINT64_MAX) {
                    ++epoch_; preparing_ = true; start_at_ = now;
                    reason_ = OperationReason::None; out.start_accepted = true;
                    readiness_seen_ = false; r1_ready_ = false;
                } else out.start_rejected = true;
            }
        }
        if (preparing_ || state_ == OperationState::Starting) {
            if (now - start_at_ >= config_.startup_timeout_ms) {
                preparing_ = false; state_ = OperationState::Off;
                reason_ = OperationReason::StartTimeout; options_released_ = false;
            } else if (preparing_ && in.prepared_epoch == epoch_) {
                preparing_ = false; state_ = OperationState::Starting;
                readiness_seen_ = false;
            } else if (state_ == OperationState::Starting) {
                if (!in.motors_ready) readiness_seen_ = false;
                else if (!readiness_seen_) {
                    readiness_seen_ = true; readiness_sequence_ = sequence_;
                } else if (new_sample && sequence_ > readiness_sequence_ && sample_.axes_neutral) {
                    state_ = OperationState::Ready; readiness_sequence_ = sequence_;
                    r1_ready_ = sample_.r1;
                }
            }
        } else if (state_ == OperationState::Ready || state_ == OperationState::Running) {
            if (!sample_.r1) r1_ready_ = false;
            if (new_sample && sample_.r1 && sample_.axes_neutral) r1_ready_ = true;
            if (in.trajectory_enabled && sample_.axes_neutral && sample_.r1 && r1_ready_)
                state_ = OperationState::Running;
            else if (!in.teleop_enabled || !sample_.r1 || sample_.axes_neutral || !r1_ready_)
                state_ = OperationState::Ready;
            else if (new_sample && sequence_ > readiness_sequence_) state_ = OperationState::Running;
        } else if (state_ == OperationState::Stopping) {
            options_released_ = false;
            if (in.stop_confirmed || now - stop_at_ >= config_.stopping_timeout_ms) {
                if (!in.stop_confirmed) reason_ = OperationReason::StopTimeout;
                state_ = OperationState::Off;
            }
        }
    }
    source_changed_ = false;
    out.state = state_; out.reason = reason_; out.central_boot = boot_; out.epoch = epoch_;
    out.prepare_requested = preparing_; out.input_fresh = fresh;
    out.motor_power_enable = state_ == OperationState::Starting ||
        state_ == OperationState::Ready || state_ == OperationState::Running ||
        state_ == OperationState::Stopping;
    out.output_permitted = state_ == OperationState::Ready ||
        state_ == OperationState::Running || state_ == OperationState::Stopping;
    out.track_operator = state_ == OperationState::Running;
    out.hold_steer_and_decelerate = out.output_permitted && !out.track_operator;
    return out;
}

} } // namespace dsd::central
