#include "tire_contact.h"
#include "control/drive_installation.h"
#include <cassert>

int main() {
    const auto g=dsd::central::installed_geometry();
    sil::TireConfig cfg;
    cfg.validate();
    sil::Chassis body;
    sil::Pose pose{};
    sil::Wheels w{};
    body.step(pose,w,g,cfg);
    assert(!body.vx && !body.vy && !body.omega);
    for (auto &m:w) m.rpm=30/(sil::pi*g.modules[0].wheel_radius_m);
    body.step(pose,w,g,cfg);
    assert(std::abs(body.vx-cfg.mu*9.81*sil::dt)<1e-8 && body.limited==3);
    for (int i=0;i<1000;++i) body.step(pose,w,g,cfg);
    assert(std::abs(body.vx-1)<1e-5 && std::abs(body.omega)<1e-5);
    for (auto &m:w) m.rpm=0;
    body.step(pose,w,g,cfg);
    assert(body.vx>.99 && body.vx<1);
    body.vy=.5;
    for (int i=0;i<1000;++i) body.step(pose,w,g,cfg);
    assert(std::hypot(body.vx,body.vy)<1e-6);
    // Reversing steer and wheel polarity together preserves world traction.
    sil::Chassis a,b;
    sil::Pose pa{},pb{};
    pa.yaw=pb.yaw=sil::pi/2;
    for (auto &m:w) m.rpm=60;
    a.step(pa,w,g,cfg);
    for (auto &m:w) m={180.,-60.};
    b.step(pb,w,g,cfg);
    assert(pa.y>0 && std::abs(pa.x)<1e-10 && std::abs(pa.y-pb.y)<1e-10);
    sil::Chassis heavy, light;
    for (int i=0;i<3;++i) w[i]={dsd::central::installed[i].position_deg+90.,200.};
    light.step(pose,w,g,cfg);
    cfg.izz*=2;
    heavy.step(pose,w,g,cfg);
    assert(light.omega>0 && std::abs(light.omega-2*heavy.omega)<1e-7);
    assert(std::hypot(light.vx,light.vy)<1e-7);
}
