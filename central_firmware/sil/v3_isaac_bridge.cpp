// SIL only. All joint inputs/outputs use field_lab order and physical signs.
#include "control/central_rt_core.h"
#include "drive_v3_app.h"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <new>

namespace {
using namespace dsd::central;
namespace host = dsd::host;
constexpr float front[] = {-60, 60, 0}, sign[] = {1, -1, -1};
constexpr uint64_t boot = 1, preroll = 30000;
static_assert(sizeof(drive_v2_trajectory_t) == 48 && sizeof(drive_v2_commit_t) == 24);

CoordinatorConfig geometry(const float *angles) {
    auto cfg = default_coordinator_config();
    for (int i = 0; i < 3; ++i) {
        float r = angles[i] * (3.14159265f / 180);
        cfg.modules[i].x_m = kProjectModuleRadiusM * std::cos(r);
        cfg.modules[i].y_m = kProjectModuleRadiusM * std::sin(r);
    }
    return cfg;
}

struct Sim {
    CentralRtCore core;
    RtInputs in{};
    drive_app_t drive[3]{};
    float ff, cap;
    uint64_t epoch = 0;
    uint32_t sequence = 0, packet = 0;
    bool sampled = false, project_pose = false;
    unsigned lag_ms = 0;
    Sim(const float *angles, CentralFbConfig fb, float gain, float limit)
        : core(boot, fb, geometry(angles)), ff(gain), cap(limit) {}

    bool send(uint64_t now, host::Type type, const void *payload, size_t size) {
        host::Frame frame, reply;
        host::Decoder decoder;
        host::Packet p;
        if (!host::encode(type, ++packet, payload, size, frame)) return false;
        for (size_t i = 0; i < frame.size; ++i)
            if (decoder.push(frame.bytes[i], p)) return core.ingest(p, now, now, reply);
        return false;
    }

    bool pad(uint64_t now) {
        host::TeleopInput input{packet+1, 0, host::Connected | host::Neutral | host::R1, 0, 0, 0};
        return send(now, host::TELEOP_INPUT, &input, sizeof input);
    }

    bool mode(uint64_t now, host::Action action) {
        host::ModeReq req{action, packet+1};
        return send(now, host::MODE_REQ, &req, sizeof req);
    }

    bool commit(uint64_t now, const RtOutput &out) {
        const uint32_t ms = now / 1000;
        drive_v2_commit_t c{boot, epoch, ++sequence, uint32_t(now)};
        float peak = cap;
        for (const auto &m : out.allocation.modules) {
            peak = std::max(peak, std::abs(m.wheel_rpm));
            peak = std::max(peak, std::abs(m.wheel_rpm + .005f*m.wheel_accel_rpm_per_s));
        }
        const auto milli = [](float v) { return int32_t(std::lround(v*1000)); };
        for (int i = 0; i < 3; ++i) {
            const auto &m = out.allocation.modules[i];
            const float k = sign[i] * (cap/peak);
            drive_v2_trajectory_t t{boot, epoch, sequence, 5000,
                milli(m.steer_unwrapped_deg + front[i]), milli(m.steer_rate_deg_per_s),
                milli(out.steer_accel_dps2[i]), milli(k*m.wheel_rpm),
                milli(k*m.wheel_accel_rpm_per_s), 0};
            drive_rx(&drive[i], ms, V2_TRAJECTORY+i+1, &t, sizeof t);
            if (!drive[i].pending)
                std::fprintf(stderr, "V3 rejected module %d at %u ms: steer %d, rate %d, accel %d, "
                             "rpm %d, accel %d (milli units)\n", i+1, ms, t.steer_mdeg,
                             t.steer_rate_mdeg_s, t.steer_accel_mdeg_s2, t.wheel_rpm_milli,
                             t.wheel_accel_rpm_milli_s);
        }
        for (auto &d : drive) {
            drive_rx(&d, ms, V2_COMMIT, &c, sizeof c);
            if (!d.committed || d.active.sequence != sequence) return false;
        }
        return true;
    }
};
} // namespace

extern "C" {
void *v3_sim_create(const float angles[3], float xy, float yaw, float v, float w,
                    float kd_xy, float kd_yaw, float taper, float ff, float cap) {
    if (!angles || !(taper > 0) || !(cap > 0 && cap <= 1400)) return nullptr;
    for (float x : {xy, yaw, v, w, kd_xy, kd_yaw, taper, ff, angles[0], angles[1], angles[2]})
        if (!std::isfinite(x)) return nullptr;
    return new (std::nothrow) Sim(angles, {xy, yaw, v, w, kd_xy, kd_yaw, taper}, ff, cap);
}

int v3_sim_configure_feedback(void *ctx, unsigned preview_ms, unsigned lag_ms) {
    if (!ctx || lag_ms > 20 || lag_ms % 10) return 0;
    auto &s = *static_cast<Sim *>(ctx);
    if (!s.core.set_preview_ms(preview_ms)) return 0;
    s.project_pose = true;
    s.lag_ms = lag_ms;
    return 1;
}

int v3_sim_configure_lead(void *ctx, unsigned ms, int map_feedback) {
    return ctx && static_cast<Sim *>(ctx)->core.set_lead_ms(ms,map_feedback);
}

// Opt-in Lab controls after arming. Match the WheelLoad gain knots.
int v3_lab_gains(void *ctx, float steer_ff, float steer_p) {
    if (!ctx || !(steer_ff>=.8f && steer_ff<=1 && steer_p>=.8f && steer_p<=1.2f)) return 0;
    for (auto &d : static_cast<Sim *>(ctx)->drive) {
        d.controller.config.steer_accel_ff_current_per_mode_rpm_per_s=steer_ff;
        d.controller.config.steer_decel_ff_current_per_mode_rpm_per_s=steer_ff;
        for (auto &k : d.controller.steer_gain_knots) {
            k.accel_ff_gain=k.decel_ff_gain=steer_ff;
            k.mode_kp*=steer_p;
        }
    }
    return 1;
}

int v3_lab_errors(void *ctx, uint64_t us, double *errors) {
    auto &s=*static_cast<Sim *>(ctx);
    TrajectoryRef r{};
    if (!s.core.reference_at(us+preroll,r)) return 0;
    errors[0]=std::abs(std::remainder(s.in.pose.yaw-r.pose.yaw,2*M_PI))*180/M_PI;
    errors[1]=1000*std::hypot(s.in.pose.x-r.pose.x,s.in.pose.y-r.pose.y);
    for (int i=0;i<3;++i) errors[i+2]=s.drive[i].active.steer_mdeg*.001;
    return 1;
}

void v3_sim_destroy(void *ctx) { delete static_cast<Sim *>(ctx); }

int v3_sim_arm_and_seed(void *ctx, uint64_t now, const float steer[3]) {
    auto &s = *static_cast<Sim *>(ctx);
    if (!s.core.bind_source(2, 1)) return 0;
    auto &safety = s.in.safety;
    safety.estop_ok = safety.configuration_ok = safety.drives_ok = safety.odometry_ok = true;
    for (int i = 0; i < 3; ++i) s.in.wheels[i] = {steer[i]-front[i], 0, true};
    if (!s.pad(now) || s.core.step(now, s.in).op.state != OperationState::Off) return 0;
    now += 5000;
    if (!s.mode(now, host::ARM)) return 0;
    const auto &op = s.core.step(now, s.in).op;
    if (!op.prepare_requested) return 0;
    s.epoch = op.epoch;
    drive_io_t io{nullptr, [](void *, uint16_t, const void *, uint8_t) { return true; },
                  [](void *, int16_t, int16_t) { return true; }};
    for (int i = 0; i < 3; ++i) {
        auto &d = s.drive[i];
        drive_init(&d, io, i+1, i+10);
        drive_v2_request_t q{boot, s.epoch, d.session.node_boot, 1, 0};
        drive_rx(&d, now/1000, V2_PREPARE+d.id, &q, sizeof q);
        if (!d.prepared) return 0;
    }
    safety.prepared_epoch = s.epoch;
    if (s.core.step(now+5000, s.in).op.state != OperationState::Starting) return 0;
    safety.motors_ready = true;
    s.core.step(now+10000, s.in);
    now += 15000;
    if (!s.pad(now)) return 0;
    const auto &ready = s.core.step(now, s.in);
    if (ready.op.state != OperationState::Ready || !s.commit(now, ready)) return 0;
    for (auto &d : s.drive) {
        drive_sample_t m{steer[d.id-1], 0, 0, true, true, true, {}};
        drive_tick(&d, now/1000, m);
        auto q = d.session;
        q.flags = 1;
        drive_rx(&d, now/1000, V2_PERMISSION+d.id, &q, sizeof q);
        drive_tick(&d, now/1000+1, m);
        if (!d.permitted) return 0;
    }
    // A stationary chunk covers startup until the first scheduled USB packet takes over.
    now += 5000;
    host::TrajectoryChunk hold{1, s.epoch, now, 1, {}};
    hold.segments[0].duration_us = 60000;
    if (!s.send(now, host::TRAJECTORY_CHUNK, &hold, hold.size()) || !s.mode(now, host::RUN_TRAJ))
        return 0;
    const auto &run = s.core.step(now, s.in);
    if (run.op.state != OperationState::Running || !s.commit(now, run)) return 0;
    for (auto &d : s.drive)
        drive_tick(&d, now/1000, {steer[d.id-1], 0, 0, true, true, true, {}});
    return 1;
}

// Per segment: duration in us, then x/vx/ax/jx, y/vy/ay/jy, yaw/omega/alpha in SI.
int v3_sim_push_chunk(void *ctx, uint64_t rx, uint32_t seq, uint64_t t0, const float *data, int n) {
    auto &s = *static_cast<Sim *>(ctx);
    if (!data || n < 1 || n > 3 || !seq) return 0;
    host::TrajectoryChunk c{seq+1, s.epoch, t0+preroll, uint8_t(n), {}};
    for (int i = 0; i < n; ++i, data += 12) {
        if (!(data[0] >= 1 && data[0] <= 150000)) return 0;
        c.segments[i] = {uint32_t(data[0]), data[1], data[2], data[3], data[4], data[5],
                         data[6], data[7], data[8], data[9], data[10], data[11]};
    }
    return s.send(rx+preroll, host::TRAJECTORY_CHUNK, &c, c.size());
}

// Optional held CAN feedback for the central IK only. Rotor control always sees the live sample.
void v3_sim_wheel_sample(void *ctx, const float steer[3], const float wheel[3]) {
    auto &s = *static_cast<Sim *>(ctx);
    for (int i = 0; i < 3; ++i) s.in.wheels[i] = {steer[i]-front[i], sign[i]*wheel[i], true};
    s.sampled = true;
}

int v3_sim_step_1ms(void *ctx, uint64_t now, float x, float y, float yaw, float vx, float vy, float w,
                    const float steer[3], const float a[3], const float b[3], int16_t currents[6], float cmd[3]) {
    auto &s = *static_cast<Sim *>(ctx);
    now += preroll;
    if (now % 5000 == 0) {
        s.in.pose = {x, y, yaw};
        s.in.twist = {vx, vy, w};
        if (s.project_pose) {
            const auto age = std::min<uint64_t>(now-preroll, (now-preroll)%10000 + s.lag_ms*1000);
            s.in.pose = pose_at_tick(s.in, now-age, now);
        }
        if (!s.sampled) {
            for (int i = 0; i < 3; ++i)
                s.in.wheels[i] = {steer[i]-front[i], sign[i]*(a[i]-b[i])*DSD_DRIVE_DRIVE_RATIO/38, true};
        }
        if (!s.pad(now)) return 0;
        const auto &out = s.core.step(now, s.in);
        if (out.op.state != OperationState::Running || !s.commit(now, out)) return 0;
    }
    for (auto &d : s.drive) {
        int i = d.id-1;
        d.drive_accel_ff_gain = 2.0f * s.ff;
        drive_tick(&d, now/1000, {steer[i], int16_t(std::lround(a[i])), int16_t(std::lround(b[i])),
                                  true, true, true, {}});
        if (!d.permitted) {
            std::fprintf(stderr, "V3 inhibit module %d at %u ms: errors %u, steer %.2f, target %.2f\n",
                         d.id, d.last_ms, d.errors, steer[i], d.active.steer_mdeg*.001f);
            return 0;
        }
        currents[2*i] = d.output.motor1_current;
        currents[2*i+1] = d.output.motor2_current;
        cmd[i] = d.active.wheel_rpm_milli*.001f;
    }
    return 1;
}
}

// Planar bench uses exactly the same transport, operation and Drive path.
// Its identified response replaces the motor plant. Currents are diagnostic only.
#include "identified_response.h"
#include "tire_contact.h"
namespace {
struct Planar {
    sil::IdentifiedResponse response;
    sil::Chassis chassis;
    sil::TireConfig tires;
    sil::Pose pose{};
    sil::Wheels wheels{};
    CoordinatorConfig config;
    double gain;
    double residual_scale=0, unit1_scale=1;
    float rate[3]{};
};
}

extern "C" void *planar_create(const double *p, double gain) {
    try {
        Planar b{};
        const float angles[] = {60, -60, 180};
        b.config = geometry(angles);
        b.gain = gain;
        for (int i=0;i<3;i++) b.wheels[i].angle_deg = i==2 ? 270 : 90;
        b.response.reset(b.wheels,p);
        b.tires = {p[24],p[25],p[26],p[27],p[28],p[29],p[30]};
        b.tires.validate();
        return new Planar(b);
    } catch (...) { return nullptr; }
}
extern "C" void planar_destroy(Planar *b) { delete b; }

// Optional offline residual fit. Module 2 indexes the steering branch,
// not necessarily the physical source of the disturbance.
extern "C" void planar_directional(Planar *b, const double *p, const float *seed,
                                   double residual_scale, double unit1_scale) {
    b->residual_scale=residual_scale;
    b->unit1_scale=unit1_scale;
    for (int i=0;i<3;i++) b->wheels[i].angle_deg=seed[i];
    b->response.reset(b->wheels,p);
}

static void directional_residual(Planar *b, sil::Wheels &w) {
    const double a=w[1].angle_deg/sil::deg, c=std::cos(a), s=std::sin(a);
    const double scale=sil::pi*b->config.modules[1].wheel_radius_m/30;
    const double m=w[1].rpm*scale/b->gain*b->residual_scale;
    const double yaw=m*(-.017667-.049094*c+.068341*(c*c-s*s)+.068866*s-.010107*2*c*s);
    const double cross=m*(-.000121+.012671*c-.001876*(c*c-s*s)+.018429*s-.002440*2*c*s);
    for (int i=0;i<3;i++) {
        const auto &g=b->config.modules[i];
        const double angle=w[i].angle_deg/sil::deg;
        const double x=w[i].rpm*scale*std::cos(angle)-s*cross-g.y_m*yaw;
        const double y=w[i].rpm*scale*std::sin(angle)+c*cross+g.x_m*yaw;
        w[i]={std::atan2(y,x)*sil::deg,std::hypot(x,y)/scale};
    }
}

extern "C" int planar_tick(Planar *b, void *ctx, uint64_t now, const double *u, double *y) {
    auto &s = *static_cast<Sim *>(ctx);
    auto &c = b->chassis;
    float steer[3], a[3], d[3], cmd[3];
    int16_t currents[6];
    double peak=0, rate=0, acc=0;
    for (unsigned ms=0;ms<5;ms++) {
        for (int i=0;i<3;i++) {
            const auto &w=b->wheels[i];
            steer[i]=w.angle_deg;
            const double v=w.rpm/DSD_DRIVE_DRIVE_RATIO;
            const double sv=b->rate[i]/6/DSD_DRIVE_STEER_RATIO;
            a[i]=19*(sv+v);
            d[i]=19*(sv-v);
        }
        if (!v3_sim_step_1ms(ctx,now+ms*1000,u[0],u[1],u[2],u[3],u[4],u[5],
                            steer,a,d,currents,cmd)) return 0;
        for (auto x:currents) peak=std::max(peak,std::abs(double(x)));
        if (!ms) {
            ModuleTarget m[3]{};
            for (int i=0;i<3;i++) {
                const auto &t=s.drive[i].active;
                m[i].steer_unwrapped_deg=t.steer_mdeg*.001f;
                m[i].steer_rate_deg_per_s=t.steer_rate_mdeg_s*.001f;
                m[i].wheel_rpm=t.wheel_rpm_milli*.001f;
                m[i].wheel_accel_rpm_per_s=t.wheel_accel_rpm_milli_s*.001f;
                rate=std::max(rate,std::abs(t.steer_rate_mdeg_s*.001));
                acc=std::max(acc,std::abs(t.steer_accel_mdeg_s2*.001));
            }
            b->response.command(b->wheels,m);
        }
        sil::Wheels actual{};
        b->response.sample(ms,b->wheels);
        for (int i=0;i<3;i++) {
            const auto &w=b->wheels[i];
            b->rate[i]=(w.angle_deg-steer[i])*1000;
            actual[i]={w.angle_deg-front[i],w.rpm*sign[i]*b->gain};
        }
        if (b->residual_scale) {
            actual[0].rpm*=b->unit1_scale;
            directional_residual(b,actual);
        }
        c.step(b->pose,actual,b->config,b->tires);
    }
    y[0]=b->pose.x; y[1]=b->pose.y; y[2]=b->pose.yaw;
    y[3]=c.vx; y[4]=c.vy; y[5]=c.omega;
    y[6]=peak; y[7]=rate; y[8]=acc;
    TrajectoryRef r{};
    if (!s.core.reference_at(now+preroll,r)) return 0;
    y[9]=r.pose.x; y[10]=r.pose.y; y[11]=r.pose.yaw;
    y[12]=s.in.pose.x; y[13]=s.in.pose.y;
    y[18]=s.core.using_lead();
    for (int j=0;j<4;j++) y[14+j]=s.core.reference_at(now+preroll+20000*(j+1),r);
    return 1;
}

#include "wheel_load.h"
extern "C" {
sil::WheelLoad *load_create(const double *q, const double *angle) {
    const float angles[]={60,-60,180};
    auto *b=new sil::WheelLoad(geometry(angles),q,angle);
    if (b->start()) return b;
    delete b;
    return nullptr;
}
// Integrate the COM. Closed-loop callers must transform pose and twist back to base_link.
int load_steer_ff(sil::WheelLoad *b, double scale) {
    if (!b || !(scale>=.8 && scale<=1)) return 0;
    for (auto &d : b->p.drive) {
        d.controller.config.steer_accel_ff_current_per_mode_rpm_per_s=scale;
        d.controller.config.steer_decel_ff_current_per_mode_rpm_per_s=scale;
        for (auto &k : d.controller.steer_gain_knots) {
            k.accel_ff_gain=scale;
            k.decel_ff_gain=scale;
        }
    }
    return 1;
}

int load_sensitivity(sil::WheelLoad *b, const double *q) {
    if (!b || !q || !(q[12]>=.8 && q[12]<=1.2)) return 0;
    b->play=q[0];
    b->steer_friction*=q[1];
    b->tire.lateral=q[2];
    b->tire.relaxation_s=q[3];
    for (int i=0;i<3;++i) {
        b->toe[i]=q[4+i];
        b->radius_error[i]=q[7+i];
        for (auto &k : b->p.drive[i].controller.steer_gain_knots) k.mode_kp*=q[12];
    }
    b->volts=q[10];
    b->free_rpm=q[11];
    try { b->tire.validate(); } catch (const std::invalid_argument &) { return 0; }
    return 1;
}

int load_mass(sil::WheelLoad *b, double mass, double izz, double x, double y) {
    if (!b || !std::isfinite(mass) || !std::isfinite(izz) || !(mass>0 && izz>0)) return 0;
    const float angles[]={60,-60,180};
    auto cfg=geometry(angles);
    auto tire=b->tire;
    tire.mass=mass;
    tire.izz=izz;
    for (int i=0;i<3;i++) {
        auto &g=cfg.modules[i];
        const double ratio=1+2*(x*g.x_m+y*g.y_m)/(g.x_m*g.x_m+g.y_m*g.y_m);
        if (!(ratio>0 && ratio<3)) return 0;
        tire.normal_ratio[i]=ratio;
        g.x_m-=x;
        g.y_m-=y;
    }
    try { tire.validate(); }
    catch (const std::invalid_argument &) { return 0; }
    b->geometry=cfg;
    b->tire=tire;
    return 1;
}

void load_destroy(sil::WheelLoad *b) { delete b; }

int load_replay(sil::WheelLoad *b, int count, const double *commands, double *out) {
    for (int i=0;i<count;i++)
        if (!b->step(1+5*i,commands+15*i,out+15*i*sil::WheelLoad::columns)) return i;
    return count;
}

int load_tick(sil::WheelLoad *b, void *ctx, uint64_t us, const double *u, double *y, double *out) {
    auto &s=*static_cast<Sim *>(ctx);
    float steer[3], wheel[3];
    for (int i=0;i<3;i++) {
        const auto &m=b->p.modules[i];
        steer[i]=m.steer_deg;
        wheel[i]=m.drive_mode*DSD_DRIVE_DRIVE_RATIO;
    }
    v3_sim_wheel_sample(ctx,steer,wheel);
    const auto now=us+preroll;
    s.in.pose={float(u[0]),float(u[1]),float(u[2])};
    s.in.twist={float(u[3]),float(u[4]),float(u[5])};
    s.in.pose=pose_at_tick(s.in,now-us%10000,now);
    if (!s.pad(now)) return 0;
    const auto &rt=s.core.step(now,s.in);
    if (rt.op.state!=OperationState::Running || !s.commit(now,rt)) return 0;
    double commands[15];
    for (int i=0;i<3;i++) {
        const auto &t=s.drive[i].active;
        const double x[]={t.steer_mdeg*.001,t.steer_rate_mdeg_s*.001,t.steer_accel_mdeg_s2*.001,
                          t.wheel_rpm_milli*.001,t.wheel_accel_rpm_milli_s*.001};
        std::copy_n(x,5,commands+5*i);
    }
    if (!b->step(1+us/1000,commands,out)) return 0;
    y[6]=1;
    for (int i=0;i<3;i++)
        for (int k=1;k<5;k++)
            if (commands[5*i+k]!=0) y[6]=0;
    y[0]=b->p.pose.x; y[1]=b->p.pose.y; y[2]=b->p.pose.yaw;
    y[3]=b->body.vx; y[4]=b->body.vy; y[5]=b->body.omega;
    TrajectoryRef r{};
    if (!s.core.reference_at(now,r)) return 0;
    y[9]=r.pose.x; y[10]=r.pose.y; y[11]=r.pose.yaw;
    y[12]=s.in.pose.x; y[13]=s.in.pose.y;
    y[18]=s.core.using_lead();
    return 1;
}
}
