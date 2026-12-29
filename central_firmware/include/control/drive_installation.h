#pragma once
#include "control/swerve_coordinator.h"
#include "generated/drive_installation.h"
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

// Zero points radially along the module axis. A 180 degree ambiguity
// changes wheel polarity only. Preserve unwrapped turns in both directions.
constexpr DriveInstallation radial_mount(float azimuth) {
    return {azimuth, -azimuth, 1.f};
}
constexpr DriveInstallation installed[kDriveModuleCount] = {
    radial_mount(DSD_INSTALLED_AZIMUTH_DEG_0),
    radial_mount(DSD_INSTALLED_AZIMUTH_DEG_1),
    radial_mount(DSD_INSTALLED_AZIMUTH_DEG_2),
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
