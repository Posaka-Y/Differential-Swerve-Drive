#pragma once
#include "drive_v3_app.h"
#include "rigid_body.h"

namespace sil {
// Symmetric rotor load from drive_v3_app_test::test_speed_step. The static
// threshold is a scenario input, not a measured property of all three wheels.
struct MotorPlant {
    double steer_deg=90, steer_mode=0, drive_mode=0, stiction=420;
    // Unit-specific load and shaft imbalance for the offline sensitivity sweep.
    double inertia=2.5, damping=2, rolling=190, shaft_gain[2]={1,1};
    // Optional static steering breakaway and applied load, in common-mode raw units.
    double steer_breakaway=0, steer_load=0;
    double turns[2]{}, history[6][2]{}, effort[2][2]{};
    drive_sample_t sample(unsigned ms);
    void advance(unsigned ms, int16_t m1, int16_t m2);
};

struct DrivePlant {
    drive_app_t drive[3]{};
    drive_v2_state_t state[3]{};
    drive_v2_current_t commands[3]{};
    MotorPlant modules[3]{};
    Wheels wheels{};
    Pose pose{};
    uint32_t sequence=0;
    DrivePlant();
    DrivePlant(const DrivePlant&)=delete;
    DrivePlant& operator=(const DrivePlant&)=delete;
    bool prepare(uint32_t ms, uint64_t epoch);
    bool commit(uint32_t ms, const dsd::central::ModuleTarget targets[3],
                const float acceleration[3]);
    void disable(uint32_t ms);
    bool tick(uint32_t ms);
};
}
