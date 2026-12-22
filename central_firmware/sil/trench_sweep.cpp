// Stage 1: deterministic moving-reference comparison, no ROS or device interface.
// Input is a sequence of 3-segment host packets, exactly one every 20 ms.
#include "brake_lead.h"
#include "drive_plant.h"
#include "tire_contact.h"
#include "identified_response.h"
#include "control/drive_installation.h"
#include <cmath>
#include <cstdlib>
#include <iostream>
#include <stdexcept>
#include <vector>

using namespace dsd::central;
using XY = std::complex<double>;
using Chunk = dsd::host::TrajectoryChunk;

static void trial(const std::vector<Chunk> &chunks, double inertia, unsigned phase, double lead, bool adaptive, const double *model, const sil::TireConfig *contact)
{
    sil::Chassis chassis;
    XY rolling{};
    double contact_error=0;
    sil::DrivePlant plant;
    plant.pose.yaw=chunks.front().segments[0].yaw;
    if (!model) for (auto &m : plant.modules) m.inertia = inertia;
    sil::IdentifiedResponse response;
    if (model) response.reset(plant.wheels,model);
    else if (!plant.prepare(0,1)) throw std::runtime_error("prepare");
    const auto geometry = installed_geometry();
    TrajectoryChunkQueue queue{};
    CoordinatorState ik{};
    RtInputs in{}, held{};
    Twist2d actual{};
    uint64_t stamp=0;
    double timing=0, projected=0;
    TrajectoryRef ref{};
    double peak=0, end=0, yaw=0, speed=0, braking=0, allocation=0, tracking=0;
    double first_limit=-1;
    unsigned samples=0;
    for (unsigned ms=0; ms<chunks.size()*20; ++ms) {
        const uint64_t now=ms*1000ULL;
        if (ms%20==0 && !queue.push(chunks[ms/20],now)) throw std::runtime_error("chunk");
        const auto &p=plant.pose;
        if (!stamp || ms%10==phase) {
            held.pose={float(p.x),float(p.y),float(p.yaw)};
            held.twist=actual;
            stamp=now+1; // Zero is reserved for a missing sample.
        }
        if (ms%5==0) {
            if (!queue.evaluate(now,ref)) throw std::runtime_error("missing reference");
            in.pose=pose_at_tick(held,stamp,now+1);
            in.twist=held.twist;
            timing=std::max(timing,std::hypot(p.x-held.pose.x,p.y-held.pose.y));
            projected=std::max(projected,std::hypot(p.x-in.pose.x,p.y-in.pose.y));
            end=std::hypot(p.x-ref.pose.x,p.y-ref.pose.y);
            peak=std::max(peak,end);
            yaw=std::max(yaw,std::abs(std::remainder(p.yaw-ref.pose.yaw,2*sil::pi))*sil::deg);
            if (peak>.060 || yaw>5 || std::hypot(in.pose.x-ref.pose.x,in.pose.y-ref.pose.y)>.060
                || std::abs(std::remainder(in.pose.yaw-ref.pose.yaw,2*sil::pi))*sil::deg>5) {
                first_limit=ms*.001;
                break;
            }
            auto corr=trajectory_correction(trajectory_feedback,ref,in);
            const auto v=sil::brake_velocity(ref,lead,adaptive ? &in.twist : nullptr);
            Twist2d cmd{float(v.real()+corr.vx_mps),float(v.imag()+corr.vy_mps),corr.omega_rad_per_s};
            CoordinatorOutput out{};
            for (int i=0;i<3;++i) {
                auto w=plant.wheels[i];
                in.wheels[i]=installed[i].to_body({float(w.angle_deg),float(w.rpm),true});
            }
            if (!coordinate_twist(geometry,cmd,ref.derivative,in.wheels,&ik,&out,.005f))
                throw std::runtime_error("allocation");
            ModuleTarget local[3]{};
            sil::Wheels target{};
            for (int i=0;i<3;++i) {
                auto m=out.modules[i];
                local[i]=installed[i].to_local(m);
                target[i]={m.steer_unwrapped_deg,m.wheel_rpm};
            }
            float steer_accel[3]{};
            if (model) response.command(plant.wheels,local);
            else if (!plant.commit(ms,local,steer_accel)) throw std::runtime_error("commit");
            sil::Pose step{};
            sil::integrate(step,target,geometry);
            XY allocated(step.x/sil::dt,step.y/sil::dt);
            XY measured(actual.vx_mps,actual.vy_mps);
            allocation+=std::norm(allocated-XY(cmd.vx_mps,cmd.vy_mps));
            tracking+=std::norm((contact ? rolling : measured)-allocated);
            contact_error+=std::norm(measured-rolling);
            ++samples;
            double error=std::abs(std::abs(measured)-std::hypot(ref.twist.vx_mps,ref.twist.vy_mps));
            speed=std::max(speed,error);
            if (ref.twist.vx_mps*ref.derivative.ax_mps2+ref.twist.vy_mps*ref.derivative.ay_mps2<0)
                braking=std::max(braking,error);
        }
        if (model) response.sample(ms,plant.wheels);
        else if (!plant.tick(ms)) throw std::runtime_error("drive fault");
        sil::Wheels wheels{};
        for (int i=0;i<3;++i)
            wheels[i]={plant.wheels[i].angle_deg+installed[i].position_deg,plant.wheels[i].rpm};
        if (!contact) sil::integrate(plant.pose,wheels,geometry);
        sil::Pose delta{};
        sil::integrate(delta,wheels,geometry);
        rolling=XY(delta.x,delta.y)/sil::dt;
        if (contact) {
            chassis.step(plant.pose,wheels,geometry,*contact);
            actual={float(chassis.vx),float(chassis.vy),float(chassis.omega)};
        } else actual={float(delta.x/sil::dt),float(delta.y/sil::dt),float(delta.yaw/sil::dt)};
    }
    std::cout<<inertia<<' '<<lead*1000<<' '<<peak*1000<<' '<<end*1000<<' '<<yaw<<' '
             <<speed<<' '<<braking<<' '<<std::sqrt(allocation/samples)<<' '
             <<std::sqrt(tracking/samples)<<' '<<first_limit<<' '<<adaptive<<' '<<phase<<' '<<timing*1000<<' '<<projected*1000;
    if (contact) std::cout<<' '<<std::sqrt(contact_error/samples)<<' '<<chassis.max_slip<<' '<<chassis.limited;
    std::cout<<'\n';
}

int main(int argc, char **argv)
{
    double params[31];
    if (argc!=1 && argc!=25 && argc!=32) return 2;
    const bool identified=argc>=25;
    if (identified) for (int i=0;i<argc-1;++i) {
        char *end=nullptr;
        params[i]=std::strtod(argv[i+1],&end);
        if (end==argv[i+1] || *end || !std::isfinite(params[i])) return 2;
    }
    sil::TireConfig cfg;
    if (argc==32) {
        cfg={params[24],params[25],params[26],params[27],params[28],params[29],params[30]};
        try { cfg.validate(); } catch (const std::invalid_argument &) { return 2; }
    }
    const auto *contact=argc==32 ? &cfg : nullptr;
    std::vector<Chunk> chunks;
    Chunk c{};
    while (std::cin.read(reinterpret_cast<char*>(&c),sizeof c)) {
        if (c.segment_count!=3 || c.t0_us!=chunks.size()*20000ULL || c.epoch!=1) return 2;
        chunks.push_back(c);
    }
    if (std::cin.gcount() || chunks.empty()) return 2;
    std::cout<<"inertia lead_ms peak_mm end_mm yaw_deg speed_error brake_error alloc_rms track_rms limit_s adaptive phase_ms held_mm projected_mm";
    if (contact) std::cout<<" contact_rms max_slip_mps limited_wheel_ms";
    std::cout<<'\n';
    const std::vector<double> loads=identified ? std::vector<double>{0} : std::vector<double>{2.5,5.,8.,12.};
    const double *model=identified ? params : nullptr;
    for (double load : loads) for (unsigned phase : {0u,1u,4u}) {
        for (double lead : {0.,.02,.04,.06,.1}) trial(chunks,load,phase,lead,false,model,contact);
        trial(chunks,load,phase,.1,true,model,contact);
    }
}
