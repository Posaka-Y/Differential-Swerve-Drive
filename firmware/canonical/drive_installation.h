#pragma once
#include "control/swerve_coordinator.h"
#include <math.h>

namespace dsd::central {
// Indexed by CAN ID minus one. Raw CAN/USB and the legacy rotation trial
// use jig angles. The coordinator and forward kinematics use base_link.
struct DriveInstallation {
    float position_deg, front_local_deg, wheel_sign;

    ModuleFeedback to_body(ModuleFeedback local) const {
        local.steer_unwrapped_deg -= front_local_deg;
        local.wheel_rpm *= wheel_sign;
        return local;
    }
    ModuleTarget to_local(ModuleTarget body) const {
        body.steer_unwrapped_deg += front_local_deg;
        body.wheel_rpm *= wheel_sign;
        body.wheel_accel_rpm_per_s *= wheel_sign;
        return body;
    }
};

constexpr DriveInstallation installed[kDriveModuleCount] = {
    {DSD_DRIVE_INSTALLATION_0_POSITION_DEG, DSD_DRIVE_INSTALLATION_0_FRONT_LOCAL_DEG,
     DSD_DRIVE_INSTALLATION_0_WHEEL_SIGN},
    {DSD_DRIVE_INSTALLATION_1_POSITION_DEG, DSD_DRIVE_INSTALLATION_1_FRONT_LOCAL_DEG,
     DSD_DRIVE_INSTALLATION_1_WHEEL_SIGN},
    {DSD_DRIVE_INSTALLATION_2_POSITION_DEG, DSD_DRIVE_INSTALLATION_2_FRONT_LOCAL_DEG,
     DSD_DRIVE_INSTALLATION_2_WHEEL_SIGN},
};

inline CoordinatorConfig installed_geometry() {
    auto config=default_coordinator_config();
    for (int i=0;i<kDriveModuleCount;i++) {
        const float azimuth=installed[i].position_deg*.01745329252f;
        config.modules[i].x_m=kProjectModuleRadiusM*cosf(azimuth);
        config.modules[i].y_m=kProjectModuleRadiusM*sinf(azimuth);
    }
    return config;
}
} // namespace dsd::central
