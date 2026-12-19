#include "central_v3_app.h"
#include <math.h>
#include <string.h>

namespace dsd::central {
using namespace host;
namespace {
bool newer(uint32_t n, uint32_t old) { return n!=old && n-old<0x80000000u; }
constexpr float rad=.01745329252f;
}

void CentralApp::hello(uint16_t n)
{
    Hello h{};
    h.role=1;
#ifdef DSD_CAN_RELAY
    h.build_id=io.build_tag;
#endif
    h.central_boot_id=boot;
    h.control_epoch=op.epoch;
    emit(HELLO,n,h);
}

// RAM only. Never change the sign of a live target, including during braking.
// A stale retry from an earlier power cycle cannot authorize a new mask.
bool CentralApp::set_polarity(uint64_t us, const Polarity &q)
{
    if (!in.safety.local_manual || op.state!=OperationState::Ready || !zero_targets ||
        !op.output_permitted || !op.input_fresh || estop || failed || !io.estop_ok() ||
        q.boot!=boot || q.epoch!=op.epoch || q.mask>7 || q.state_us<=polarity_stamp ||
        q.state_us>us || us-q.state_us>=100000) return false;
    for (const auto &n:nodes) {
        const auto &d=n.state;
        if (us-n.at>=30000 || d.errors || d.central_boot!=boot || d.epoch!=op.epoch ||
            (d.flags&(V2_MOTORS|V2_OUTPUT))!=(V2_MOTORS|V2_OUTPUT) ||
            (d.validity&30)!=30 || fabsf(float(d.wheel_rpm_milli))>3000) return false;
    }
    polarity_stamp=q.state_us;
    polarity_mask=q.mask;
    return true;
}

void CentralApp::read_host(uint64_t us)
{
    uint8_t bytes[2*MaxFrame];
    size_t count=io.usb_read(bytes,sizeof bytes);
    Packet p;
    for (size_t i=0;i<count;i++) {
        if (!decoder.push(bytes[i],p) || p.header.flags) continue;
#ifdef DSD_CAN_RELAY
        if (p.header.type==CAN_MAINT) {
            service_host(us,p);
            continue;
        }
        // Never turn an in-flight maintenance session into a controller session.
        if (service.unit) {
            service_end();
            continue;
        }
#endif
        if (p.header.type==HELLO) {
            Hello h;
            if (!p.read(h) || h.role || h.constants_hash!=DSD_ROBOT_CONSTANTS_HASH) {
                ++rejected;
                continue;
            }
#ifdef DSD_CAN_RELAY
            rotation.rebind(op);
            setup_blocked=false;
            session_input=false;
#endif
            ++token;
            connected=core.bind_source(token,token);
            in.safety.local_manual=h.build_id==DevHost;
            if (connected) hello(p.header.seq);
        } else if (connected) {
            if (p.header.type==POLARITY_SET) {
                Polarity q{};
                if (p.read(q) && set_polarity(us,q)) emit(POLARITY_ACK,++seq,q);
                else ++rejected;
                continue;
            }
            if (in.safety.local_manual && p.header.type!=TELEOP_INPUT && p.header.type!=TIME_SYNC) {
                ModeReq req{};
                if (p.header.type!=MODE_REQ || !p.read(req) || req.action!=STOP) continue;
            }
#ifdef DSD_CAN_RELAY
            if (p.header.type==ROTATION_SETUP) {
                RotationSetup setup{};
                if (session_input || setup_blocked || rotation.selected() || !p.read(setup) ||
                    !io.maintenance_ok || !io.maintenance_ok() || !odom_identity_ok(us) ||
                    !rotation.select(setup,us,boot,op,peers.diag,in)) {
                    setup_blocked=true;
                    if (op.motor_power_enable || op.prepare_requested) failed=true;
                } else {
                    session_input=true;
                    emit(ROTATION_STATUS,++seq,rotation.status);
                }
                continue;
            }
            if (setup_blocked && p.header.type!=TIME_SYNC) {
                ModeReq req{};
                if (p.header.type!=MODE_REQ || !p.read(req) || req.action!=STOP) continue;
            }
            if (rotation.selected() && !rotation.accept(p,us)) continue;
            if (p.header.type!=TIME_SYNC && p.header.type!=LED_THEME) session_input=true;
#endif
            Frame reply;
            if (core.ingest(p,us,us,reply) && reply.size) io.usb_write(reply.bytes,reply.size);
        }
    }
#ifdef DSD_CAN_RELAY
    service_poll(us); // a queued CLOSE or unexpected command cancels unsent fragments first
#endif
}

void CentralApp::can3_rx(uint64_t us, uint16_t id, const void *data, uint8_t len)
{
#ifdef DSD_CAN_RELAY
    if (service.unit) { service_rx(us,true,id,data,len); return; }
    if (id>UPD1_DRIVE_HELLO && id<=UPD1_DRIVE_HELLO+3) {
        drive_identity(us,id,data,len);
        return;
    }
#endif
    if (id>V2_STATE && id<=V2_STATE+3 && len==sizeof(drive_v2_state_t)) {
        const unsigned i=id-V2_STATE-1;
        auto &n=nodes[i];
        drive_v2_state_t s;
        memcpy(&s,data,len);
        if (!s.node_boot || (s.node_boot==n.state.node_boot && !newer(s.sequence,n.state.sequence))) {
            ++rejected;
            return;
        }
        if (n.expected_boot && s.node_boot!=n.expected_boot) { failed=true; return; }
        if (op.motor_power_enable && (s.epoch!=op.epoch || s.central_boot!=boot)) {
            ++rejected;
            return;
        }
        if (running && (s.validity&32) && newer(s.applied_sequence,command)) { ++rejected; return; }
        if (running && n.at && loss_stage(LOSS_STATE,(us-n.at)/1000)==LINK_STOP) failed=true;
        if (n.state.node_boot==s.node_boot)
            drive_link.sequence_gaps[i]+=s.sequence-n.state.sequence-1;
        if (running && (s.validity&32)) {
            if (n.pending_since && loss_stage(LOSS_APPLIED,(us-n.pending_since)/1000)==LINK_STOP)
                failed=true;
            if (s.flags&V2_OUTPUT) n.output=true;
            if (s.applied_sequence==command) n.pending_since=0;
            else if (newer(s.applied_sequence,n.state.applied_sequence)) {
                // Outstanding lease starts at first unconfirmed COMMIT, never at status RX.
                uint32_t lag=command-s.applied_sequence;
                if (loss_stage(LOSS_APPLIED,lag*5u)==LINK_STOP) failed=true;
                else n.pending_since=last_tick-(lag-1)*5000;
            }
        }
        n.state=s;
        n.at=us;
    } else if (id>V2_READY && id<=V2_READY+3 && len==sizeof(drive_v2_ready_t) && op.prepare_requested) {
        auto &n=nodes[id-V2_READY-1];
        drive_v2_ready_t r;
        memcpy(&r,data,len);
        auto &s=r.session;
        if (s.central_boot==boot && s.epoch==op.epoch && s.request==request &&
            s.node_boot==n.expected_boot && s.flags==1) n.ready=true;
    }
}

void CentralApp::record_odom_fault(uint64_t us, uint8_t cause, uint8_t quality)
{
#ifdef DSD_CAN_RELAY
    active_cause |= cause;
    good_since=0;
#endif
    if (first_odom_fault.cause) return;
    auto age=[us](uint64_t at){return at && us-at<UINT32_MAX ? uint32_t(us-at) : UINT32_MAX;};
    first_odom_fault={us,us-last_wheels,age(yaw_at),age(imu_at),cause,yaw_seq,wheel_seq,flags,quality};
}

#ifdef DSD_CAN_RELAY
bool CentralApp::recovery_allowed(uint64_t us) const
{
    return active_cause && !(active_cause&~7u) && op.state==OperationState::Off &&
           !op.prepare_requested && !op.motor_power_enable && io.maintenance_ok &&
           io.maintenance_ok() && !(in.degraded_flags&CLOCK_DEGRADED) &&
           (!io.clock_ok || io.clock_ok()) && odom_identity_ok(us);
}

void CentralApp::observe_recovery(uint64_t us, uint8_t previous, uint8_t quality)
{
    if (!recovery_allowed(us) || !sample.odom_valid || !sample.imu_valid ||
        ((flags|quality)&CAN1_DEGRADED)) {
        good_since=0;
        return;
    }
    if (!good_since || uint8_t(wheel_seq-previous)!=1 || us-last_wheels>20000)
        good_since=us;
    if (us-good_since<1000000) return;

    // The last qualifying group seeds the new origin. Keep the boot, control
    // epoch, first fault and replay counters intact.
    fusion=CentralFusion{};
    core.reset_pose_origin();
    if (rotation.selected()) setup_blocked=true;
    rotation=RotationTrial{};
    active_cause=0;
    good_since=0;
    recovery.time_us=us;
    ++recovery.count;
    if (connected) emit(ODOM_RECOVERY,++seq,recovery);
}
#endif

void CentralApp::can1_rx(uint64_t us, uint16_t id, const uint8_t *d, uint8_t len)
{
    if ((id==0x686 || id==0x696 || id==0x6a6) && len==8) {  // STATUS / CHALLENGE / IDENT
        led.link.receive(uint32_t(us/1000),id,d);
        return;
    }
#ifdef DSD_CAN_RELAY
    if (service.unit) { service_rx(us,false,id,d,len); return; }
    if (id==UPD1_ODOM_BOOT || id==UPD1_ODOM_IDENT) {
        odom_identity(us,id,d,len);
        return;
    }
#endif
    can1_payload_t p;
    if (!can1_decode(id,d,len,&p)) return;
    switch (id) {
    case CAN1_ODOM_TX_DIAG: {
        const auto &v=p.tx_diag;
        if (connected) emit(ODOM_LINK_DIAG,++seq,OdomLinkDiag{
            us,v.arbitration_lost,v.tx_errors,v.retries,v.drops,can1_rx_loss_events});
        break;
    }
#ifdef DSD_CAN_RELAY
    case CAN1_ODOM_TX_FAULT: {
        if (!odom_identity_ok(us)) break;
        const auto &v=p.tx_fault;
        const auto odom_boot=peers.diag.boots[3];
        if (first_tx_fault.odom_boot!=odom_boot) {
            first_tx_fault={us,odom_boot,v.age_us,v.sequence,v.detail,v.tsr,v.esr,v.tec,v.rec};
        }
        break;
    }
#endif
    case CAN1_UPPER_STATE: {
        in.upper={true,p.state.z_01mm,p.state.r_01mm,p.state.theta_01deg,p.state.state_guard};
        upper_at=us;
        Frame f;
        if (connected && core.emit_upper_state(++seq,us,p.state,f)) io.usb_write(f.bytes,f.size);
        break;
    }
    case CAN1_ODOM_XY:
        xy_at=(p.xy.x_01mm==INT32_MIN || p.xy.y_01mm==INT32_MIN) ? 0 : us;
        break;
    case CAN1_ODOM_YAW:
        if (group_at && (uint8_t(p.yaw.seq-wheel_seq)>=128 || p.yaw.seq==wheel_seq)) {
            ++rejected;
            break;
        }
        yaw_seq=p.yaw.seq;
        yaw_stamp=p.yaw.t_ms_low16;
        flags=p.yaw.yaw_mdeg!=INT32_MIN ? p.yaw.flags : 0;
        yaw_at=us;
        break;
    case CAN1_IMU_COMPACT:
        imu_stamp=p.imu.t_ms_low16;
        if (p.imu.ax_mm_s2==INT16_MIN || p.imu.ay_mm_s2==INT16_MIN ||
            p.imu.gz_001dps==INT16_MIN) { imu_at=0; break; }
        if (yaw_at>group_at && (flags&CAN1_STATIONARY)) {
            rest[0]=p.imu.ax_mm_s2*.001f;
            rest[1]=p.imu.ay_mm_s2*.001f;
        }
        sample.accel[0]=p.imu.ax_mm_s2*.001f-rest[0];
        sample.accel[1]=p.imu.ay_mm_s2*.001f-rest[1];
        sample.gz=p.imu.gz_001dps*(rad*.01f);
        imu_at=us;
        break;
    case CAN1_ODOM_WHEELS: {
        const auto previous=wheel_seq;
        if (group_at && (p.wheels.seq==previous || uint8_t(p.wheels.seq-previous)>=128)) {
#ifdef DSD_CAN_RELAY
            good_since=0;
#endif
            ++rejected;
            break;
        }
        if (group_at) odom_gaps+=uint8_t(p.wheels.seq-previous)-1;
        wheel_seq=p.wheels.seq;
        constexpr unsigned good=CAN1_VALID|CAN1_BIAS_OK;
        sample.odom_valid=yaw_at>group_at && us-yaw_at<7000 && wheel_seq==yaw_seq &&
                          (flags&p.wheels.quality&good)==good && p.wheels.j4_vel_mm_s!=INT16_MIN &&
                          p.wheels.j5_vel_mm_s!=INT16_MIN && p.wheels.j6_vel_mm_s!=INT16_MIN;
        // Never re-use a previous 100 Hz group's IMU after a lost frame.
        sample.imu_valid=imu_at>group_at && us-imu_at<7000 &&
                         uint16_t(imu_stamp-yaw_stamp+2)<=6;
        if (xy_at<=group_at || us-xy_at>=10000) ++xy_gaps;
        group_at=us;
        if (!sample.odom_valid || !sample.imu_valid) {
            ++odom_gaps;
#ifdef DSD_CAN_RELAY
            good_since=0;
#endif
            break; // Neither advance the last-good clock nor feed a partial sample to fusion.
        }
        sample.missing_interval=last_wheels && us-last_wheels>=15000;
        sample.time_us=us;
        sample.j4=p.wheels.j4_vel_mm_s*.001f;
        sample.j5=p.wheels.j5_vel_mm_s*.001f;
        sample.j6=p.wheels.j6_vel_mm_s*.001f;
        sample.fk={};
        sample.fk_valid=true;
        for (int i=0;i<3;i++) {
            const auto &m=geometry.modules[i];
            const auto &s=nodes[i].state;
            sample.fk_valid &= us-nodes[i].at<30000 && (s.validity&5)==5;
            const auto body=mount(i).to_body({s.steer_mdeg*.001f,s.wheel_rpm_milli*.001f,true});
            float v=body.wheel_rpm*m.wheel_radius_m*6*rad;
            float angle=body.steer_unwrapped_deg*rad;
            float x=v*cosf(angle), y=v*sinf(angle);
            sample.fk.vx_mps+=x/3;
            sample.fk.vy_mps+=y/3;
            sample.fk.omega_rad_per_s+=(m.x_m*y-m.y_m*x)/(3*kProjectModuleRadiusM*kProjectModuleRadiusM);
        }
        const uint8_t cause=last_wheels && loss_stage(LOSS_ODOM_GROUP,(us-last_wheels)/1000)==LINK_STOP ? 4:0;
        if (cause) record_odom_fault(us,cause,p.wheels.quality);
#ifdef DSD_CAN_RELAY
        if (active_cause) observe_recovery(us,previous,p.wheels.quality);
#endif
        const auto &f=fusion.step(sample);
        // A previously latched fusion returns fatal on every subsequent
        // sample. Only a new unexplained fatal is a residual fault.
        if ((f.degraded_flags&ESTIMATOR_FATAL) && !cause && !(in.degraded_flags&ESTIMATOR_FATAL))
            record_odom_fault(us,8,p.wheels.quality);
        last_wheels=us;
        in.pose=f.pose;
        in.twist=f.twist;
        in.degraded_flags=f.degraded_flags;
        ImuOdomRaw raw{};
        raw.time_us=us;
        raw.wheel_mps[0]=sample.j4; raw.wheel_mps[1]=sample.j5; raw.wheel_mps[2]=sample.j6;
        memcpy(raw.accel,sample.accel,sizeof raw.accel);
        raw.accel[0]+=rest[0]; raw.accel[1]+=rest[1];
        raw.gyro[2]=sample.gz;
        memcpy(raw.residual,f.residuals,sizeof raw.residual);
        raw.quality=p.wheels.quality;
        if (connected) emit(IMU_ODOM_RAW,++seq,raw);
        break;
    }
    }
}

void CentralApp::inputs(uint64_t us)
{
    auto &s=in.safety;
    s.stop_requested=false;
    s.configuration_ok=connected && boot;
    s.estop_ok=!estop;
    in.link=LINK_OK;
    if (last_tick) {
        if (us-last_tick>10000) ++late_ticks;
        observe(LOSS_CENTRAL_TICK,us-last_tick);
    }
    s.other_fault=failed || in.link==LINK_STOP;
    if (op.output_permitted && tx_good) observe(LOSS_CAN3_TX,us-tx_good);
    last_tick=us;
    if (s.local_manual || us-upper_at>100000) in.upper.valid=false;  // UPPER_STATE is sent every 20 ms
    if (io.clock_ok && !io.clock_ok()) in.degraded_flags|=CLOCK_DEGRADED;
    else in.degraded_flags&=uint16_t(~CLOCK_DEGRADED);
    if (last_wheels && !s.local_manual) observe(LOSS_ODOM_GROUP,us-last_wheels);
    if (last_wheels && loss_stage(LOSS_ODOM_GROUP,(us-last_wheels)/1000)==LINK_STOP) {
        record_odom_fault(us,4,0);
        in.degraded_flags|=ESTIMATOR_FATAL;
    }
    s.odometry_ok=last_wheels && !(in.degraded_flags&ESTIMATOR_FATAL);
    s.drives_ok=s.motors_ready=true;
    bool ready=op.prepare_requested, quiet=op.state==OperationState::Stopping;
    for (int i=0;i<3;i++) {
        auto &n=nodes[i];
        const auto &d=n.state;
        if (n.at) observe(LOSS_STATE,us-n.at);
        bool valid=d.node_boot && loss_stage(LOSS_STATE,(us-n.at)/1000)!=LINK_STOP && (d.flags&V2_CAL) && (d.flags&V2_AMT) &&
                   (d.validity&1) && d.steer_mdeg!=INT32_MIN;
        bool motors=(d.flags&V2_MOTORS)==V2_MOTORS && (d.validity&30)==30 &&
                    d.wheel_rpm_milli!=INT32_MIN && d.steer_rate_mdeg_s!=INT32_MIN;
#ifdef DSD_CAN_RELAY
        if (rotation.selected()) {
            if (!op.motor_power_enable && !op.prepare_requested &&
                rotation.status.phase==host::AwaitStart)
                valid &= !(d.flags&(V2_MOTORS|V2_OUTPUT|V2_MISSING|V2_STOPPED)) && !d.errors;
            if (!rotation.allow_output() && (d.flags&V2_OUTPUT)) valid=false;
            if (op.output_permitted && motors && !rotation.allow_output())
                valid &= fabsf(float(d.steer_rate_mdeg_s))<6000;
        }
#endif
        if (op.motor_power_enable) {
            valid &= d.central_boot==boot && d.epoch==op.epoch && !d.errors && !(d.flags&V2_STOPPED);
            if (running) {
                if (n.output) valid &= (d.flags&V2_OUTPUT) && (d.validity&32);
                if (d.flags&V2_MISSING) observe(LOSS_APPLIED,loss_limits[LOSS_APPLIED].brake_ms*1000u);
                if (n.pending_since) observe(LOSS_APPLIED,us-n.pending_since);
            }
        }
        in.wheels[i]={d.steer_mdeg*.001f,motors ? d.wheel_rpm_milli*.001f : 0,valid};
        s.drives_ok &= valid;
        s.motors_ready &= motors;
        ready &= n.ready && d.central_boot==boot && d.epoch==op.epoch && !d.errors;
        float quiet_rpm=12;
#ifdef DSD_CAN_RELAY
        if (rotation.selected()) quiet_rpm=3;
#endif
        quiet &= motors && us-n.at<10000 && fabsf(in.wheels[i].wheel_rpm)<=quiet_rpm &&
                 fabsf(float(d.steer_rate_mdeg_s))<6000;
    }
    starting_outputs=op.output_permitted && command && !(nodes[0].output && nodes[1].output && nodes[2].output);
    if (starting_outputs && us-permit_since>=loss_limits[LOSS_APPLIED].stop_ms*1000u) s.other_fault=true;
    if (starting_outputs && in.link<LINK_BRAKE) in.link=LINK_BRAKE;
    s.prepared_epoch=ready && in.link==LINK_OK ? op.epoch : 0;
#ifdef DSD_CAN_RELAY
    if (good_since && !recovery_allowed(us)) good_since=0;
    peers.diag.time_us=us;
    peers.diag.matched=peer_mask(us);
    s.drives_ok &= (peers.diag.matched&7)==7;
    s.odometry_ok &= (peers.diag.matched&8)!=0;
    if (rotation.selected()) {
        in.upper.valid=false;

        rotation.check(us,op,peers.diag,in);
    }
#endif
    if (s.local_manual) s.odometry_ok=true;
    still=quiet ? still+5 : 0;
    s.stop_confirmed=still>=100;
}

bool CentralApp::drive(uint64_t us, const RtOutput &rt)
{
    bool permit=op.output_permitted;
    bool check_only=false;
#ifdef DSD_CAN_RELAY
    check_only=!rotation.allow_output();
    permit &= !check_only;
#endif
    if (op.start_accepted) {
        ++request;
        command=0;
        tx_good=0;
        for (auto &n:nodes) {
            n.expected_boot=n.state.node_boot;
            n.ready=n.output=false;
            n.pending_since=0;
        }
        hello(++seq);
    }
    if (permit) {
        if (!command) tx_good=permit_since=us;
        ++command;
        for (int i=0;i<3;i++) {
            auto m=mount(i).to_local(rt.allocation.modules[i]);
#ifdef DSD_CAN_RELAY
            if (rotation.selected()) m=rotation.target(i);
#endif
            drive_v2_trajectory_t t{boot,op.epoch,command,5000,0,0,0,0,0,0};
            auto milli=[](float v)->int32_t {
                return fabsf(v)<2147483.f ? lroundf(v*1000) : INT32_MIN;
            };
            t.steer_mdeg=milli(m.steer_unwrapped_deg);
            t.steer_rate_mdeg_s=milli(m.steer_rate_deg_per_s);
            t.steer_accel_mdeg_s2=milli(rt.steer_accel_dps2[i]);
            t.wheel_rpm_milli=milli(m.wheel_rpm);
            t.wheel_accel_rpm_milli_s=milli(m.wheel_accel_rpm_per_s);
            if (starting_outputs) {
                t.steer_mdeg=milli(in.wheels[i].steer_unwrapped_deg);
                t.steer_rate_mdeg_s=t.steer_accel_mdeg_s2=t.wheel_rpm_milli=t.wheel_accel_rpm_milli_s=0;
            }
            if (t.steer_mdeg==INT32_MIN || t.steer_rate_mdeg_s==INT32_MIN ||
                t.steer_accel_mdeg_s2==INT32_MIN || t.wheel_rpm_milli==INT32_MIN ||
                t.wheel_accel_rpm_milli_s==INT32_MIN)
                return false;
            if (!io.can3(V2_TRAJECTORY+1+i,&t,sizeof t)) {
                ++tx_losses;
                return io.estop_ok(); // skip COMMIT for the whole group
            }
        }
        drive_v2_commit_t c{boot,op.epoch,command,uint32_t(us)};
        if (!io.can3(V2_COMMIT,&c,sizeof c)) {
            ++tx_losses;
            return io.estop_ok();
        }
        tx_good=us;
        for (auto &n:nodes) if (!n.pending_since) n.pending_since=us;
        if (running && !starting_outputs) return true;
    }
    for (int i=0;i<3;i++) {
        auto &n=nodes[i];
        if (!n.expected_boot || (op.prepare_requested && n.ready)) continue;
        drive_v2_request_t q{boot,op.epoch,n.expected_boot,request,uint32_t(permit)};
        // MotorCheck never commits. Once READY has qualified power-on,
        // DISABLE the prepared session before its 2 s watchdog can expire.
        // Keep expected_boot and the epoch checks throughout observation.
        if (op.prepare_requested || permit || !op.motor_power_enable || (check_only && n.ready)) {
            uint16_t id=(op.prepare_requested ? V2_PREPARE : V2_PERMISSION)+i+1;
            if (!io.can3(id,&q,sizeof q)) {
                ++tx_losses;
                if (!io.estop_ok()) return false;
                if (!op.motor_power_enable && !op.prepare_requested) n.expected_boot=0;
                continue;
            }
            if (!op.prepare_requested) {
                n.ready=false;
                if (!op.motor_power_enable) n.expected_boot=0;
            }
        }
    }
    running=permit;
    return true;
}

bool CentralApp::upper(const can1_upper_goal_t &goal)
{
    can1_payload_t p{};
    p.goal=goal;
    uint8_t data[8];
    if (!can1_encode(CAN1_UPPER_GOAL,&p,data) || !io.can1(CAN1_UPPER_GOAL,data)) return false;
    sent_upper=goal;
    return true;
}

void CentralApp::poll_estop()
{
    if (!io.estop_ok()) {
        io.coil(false);
        estop=true;
    }
}

const RtOutput &CentralApp::tick(uint64_t us)
{
    poll_estop();
    read_host(us);
    inputs(us);
    const bool powered=op.motor_power_enable;
    RtInputs body=in;
    for (int i=0;i<kDriveModuleCount;i++)
        body.wheels[i]=mount(i).to_body(in.wheels[i]);
    const auto &rt=core.step(us,body);
    op=rt.op;
    if (!op.motor_power_enable) polarity_mask=0;
    zero_targets=op.state==OperationState::Ready;
    for (const auto &m:rt.allocation.modules)
        zero_targets &= m.wheel_rpm==0 && m.wheel_accel_rpm_per_s==0;
#ifdef DSD_CAN_RELAY
    if (rotation.selected()) rotation.apply(us,op,in);
#endif
    io.coil(op.motor_power_enable && !estop);
    if (estop || !drive(us,rt)) {
        io.coil(false);
        uint8_t stop[8]{};
        io.can3(V2_ESTOP,stop,sizeof stop);
        upper({0,0,0,0,CAN1_ESTOP});
        if (!estop) {
            in.safety.other_fault=true;
            body.safety.other_fault=true;
            op=core.step(us,body).op;
        }
        failed=false;
        running=false;
        for (auto &n:nodes) n.expected_boot=0;
    } else {
        failed=false;
        // Send at once on any change (mode switch), else every 20 ms. Drive stays blocked in the
        // core until a non-motion frame carrying the current hold sequence was accepted by CAN1.
        const bool changed=memcmp(&rt.upper,&sent_upper,sizeof sent_upper)!=0;
        if ((changed || !(ticks%4) || (powered && !op.motor_power_enable)) && upper(rt.upper) &&
            !rt.upper_motion) in.upper_hold_ack=rt.upper_hold_seq;
    }
    const uint32_t ms=uint32_t(us/1000);
    led.update(rt,in.safety.estop_ok,connected && core.led_theme(us));
#ifdef DSD_CAN_RELAY
    led.link.updating=service.writing;
#endif
    LedSafetyLink::Frame f;
    if (led.link.next(ms,f) && io.can1(f.id,f.data)) led.link.sent(ms,f);
    estop=false;
    if (connected && !(ticks%2)) emit(STATE_FAST,++seq,rt.state);
    if (connected && !(ticks%4)) {
        DriveState d{};
        d.time_us=us;
        for (int i=0;i<3;i++) {
            d.steer_deg[i]=in.wheels[i].steer_unwrapped_deg;
            d.wheel_rpm[i]=in.wheels[i].wheel_rpm;
            d.state[i]=nodes[i].state.flags;
            d.reason[i]=nodes[i].state.errors!=0;
        }
        emit(DRIVE_STATE,++seq,d);
    }
    if (connected && !(ticks%20)) emit(LED_DIAG,++seq,led.diagnostics(us));
    if (connected && first_odom_fault.cause && ticks%200==3)
        emit(ODOM_FAULT,++seq,first_odom_fault);
#ifdef DSD_CAN_RELAY
    if (connected && !service.unit && recovery.count && ticks%20==5)
        emit(ODOM_RECOVERY,++seq,recovery);
    if (connected && !service.unit && first_tx_fault.odom_boot &&
        first_tx_fault.odom_boot==peers.diag.boots[3] && ticks%50==4)
        emit(ODOM_TX_FAULT,++seq,first_tx_fault);
    if (connected && !service.unit && ticks%20==1) emit(PEER_DIAG,++seq,peers.diag);
    if (connected && !service.unit && ticks%20==1) emit(DRIVE_LINK_DIAG,++seq,drive_link);
    if (connected && rotation.selected() && ticks%4==2) emit(ROTATION_STATUS,++seq,rotation.status);
#endif
    ++ticks;
    return rt;
}
}
