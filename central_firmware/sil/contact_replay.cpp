// Input: 1 ms rows of body-frame angle (degrees) and signed wheel rpm for each unit.
#include "tire_contact.h"
#include "control/drive_installation.h"
#include <iostream>
#include <iomanip>

int main() {
    sil::TireConfig cfg;
    if (!(std::cin>>cfg.mass>>cfg.izz>>cfg.mu>>cfg.longitudinal>>cfg.lateral>>cfg.low_speed>>cfg.brake_scale)) return 2;
    try { cfg.validate(); } catch (const std::invalid_argument &) { return 2; }
    const auto geometry=dsd::central::installed_geometry();
    sil::Chassis body;
    sil::Pose pose{};
    std::cout<<std::setprecision(12);
    sil::Wheels w{};
    while (std::cin>>std::ws && !std::cin.eof()) {
        for (auto &wheel : w)
            if (!(std::cin>>wheel.angle_deg>>wheel.rpm)) return 2;
        body.step(pose,w,geometry,cfg);
        std::cout<<body.vx<<' '<<body.vy<<' '<<body.omega<<' '<<body.limited<<'\n';
    }
}
