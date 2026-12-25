#include "central_v3_app.h"
#include <math.h>
#include <string.h>

namespace dsd::central {
using namespace host;
namespace {
bool newer(uint32_t n, uint32_t old) { return n!=old && n-old<0x80000000u; }
constexpr float rad=.01745329252f;

int16_t command_ma(int16_t raw)
{
    // C620: 16384 counts = 20 A. Round symmetrically before saturating.
    const int ma=(raw*20000+(raw<0 ? -8192 : 8192))/16384;
    return ma>32767 ? 32767 : ma<-32767 ? -32767 : ma;
}
}

void CentralApp::hello(uint16_t n)
{
    alignas(8) Hello h{};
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
    if (op.state!=OperationState::Ready || !zero_targets ||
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
    alignas(8) Packet p;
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
#ifdef DSD_CAN_RELAY
            trace.requested=trace.active=0;
            trace.queue.clear();
            trace.detail=trace.pending=trace.burst=false;
            trace.drops=trace.retries=trace.late=trace.tx_peak=0;
            rotation.rebind(op);
            setup_blocked=false;
            session_input=false;
#endif
            alignas(8) Hello h;
            for (auto &n:nodes) n.feedback_pending=false;
            ++token;
            connected=p.read(h) && !h.role && h.constants_hash==DSD_ROBOT_CONSTANTS_HASH &&
                      core.bind_source(token,token);
            in.local_manual=connected && h.build_id==DevHost;
            if (connected) hello(p.header.seq);
        } else if (connected) {
#ifdef DSD_CAN_RELAY
            if (p.header.type==TRACE_ENABLE) {
                uint64_t expected=0;
                if (p.read(expected) && expected==boot && op.state==OperationState::Off &&
                    !op.prepare_requested && !op.motor_power_enable && !trace.active)
                    trace.detail=true;
                continue;
            }
            if (p.header.type==TRACE_FULL || p.header.type==TRACE_STARTS) {
                alignas(8) FullRequest q{};
                if (p.read(q) && q.boot==boot && q.epoch && q.epoch==op.epoch+1 &&
                    op.state==OperationState::Off && !op.prepare_requested &&
                    !op.motor_power_enable && !op.output_permitted && !setup_blocked &&
                    !service.unit && io.estop_ok() && !trace.requested && !trace.active) {
                    trace.requested=q.epoch;
                    trace.burst=p.header.type==TRACE_STARTS;
                }
                continue; // A reservation never forwards a mode or motion request.
            }
#endif
            if (p.header.type==POLARITY_SET) {
#ifdef DSD_CAN_RELAY
                if (setup_blocked || rotation.selected()) continue;
#endif
                alignas(8) Polarity q{};
                if (p.read(q) && set_polarity(us,q)) emit(POLARITY_ACK,++seq,q);
                continue;
            }
            if (in.local_manual && p.header.type!=TELEOP_INPUT && p.header.type!=TIME_SYNC) {
                alignas(8) ModeReq req{};
                if (p.header.type!=MODE_REQ || !p.read(req) || (req.action!=STOP && req.action!=CLEAR_FAULT)) continue;
            }
#ifdef DSD_CAN_RELAY
            if (p.header.type==ROTATION_SETUP) {
                alignas(8) RotationSetup setup{};
                if (session_input || setup_blocked || rotation.selected() || !p.read(setup) ||
                    !io.maintenance_ok || !io.maintenance_ok() || !odom_link_ok(us) ||
                    !rotation.select(setup,us,boot,op,peers.diag,in)) {
                    setup_blocked=true;
                    if (op.motor_power_enable || op.prepare_requested) failed=true;
                } else {
                    rotation_can1_loss_base=can1_rx_loss_events;
                    rotation_can3_loss_base=drive_link.rx_loss_events;
                    motion_seen=true;
                    emit(ROTATION_STATUS,++seq,rotation.status);
                }
                continue;
            }
            if (setup_blocked && p.header.type!=TIME_SYNC) {
                alignas(8) ModeReq req{};
                if (p.header.type!=MODE_REQ || !p.read(req) || req.action!=STOP) continue;
            }
            if (rotation.selected() && !rotation.accept(p,us)) continue;
            if (p.header.type!=TIME_SYNC && p.header.type!=LED_THEME) motion_seen=session_input=true;
#endif
            alignas(8) Frame reply;
            if (core.ingest(p,us,us,reply) && reply.size) io.usb_write(reply.bytes,reply.size);
        }
    }
#ifdef DSD_CAN_RELAY
    service_poll(us); // a queued CLOSE or unexpected command cancels unsent fragments first
#endif
}

#ifdef DSD_CAN_RELAY
void CentralApp::trace_tx(v3_tx_trace_t &r)
{
    if (!connected || service.unit || !(trace.detail || trace.active)) return;
    if (!r.reason) {
        if (r.elapsed<=trace.tx_peak) return;
        trace.tx_peak=r.elapsed;
    }
    r.peak=trace.tx_peak;
    trace.push(TRACE_TX,&r,sizeof r);
}

void CentralApp::trace_work(uint32_t duration)
{
    if (!trace.pending) return;
    trace.pending=false;
    auto &t=trace.tick;
    t.work_us=duration;
    if (!trace.active || ticks%4==1) {
        trace.push(TRACE_TICK,&t,sizeof t);
        return;
    }
    alignas(8) v3_short_trace_t q{};
    q.us=t.us; q.epoch=t.epoch; q.command=t.command;
    q.period_us=t.period_us>65535 ? 65535 : t.period_us;
    q.work_us=duration>65535 ? 65535 : duration;
    q.trace_drops=t.trace_drops; q.staged=t.staged; q.committed=t.committed;
    q.permitted=t.permitted; q.mask=t.mask;
    for (int i=0;i<3;i++) {
        const auto &w=t.wheel[i];
        q.wheel[i]={w.steer_mdeg,w.rate_mdeg_s,w.accel_mdeg_s2,w.rpm_milli,w.rpm_milli_s,
                    w.applied,w.measured_steer_mdeg,w.measured_rpm_milli};
    }
    trace.push(TRACE_SHORT,&q,sizeof q);
}

void CentralApp::poll_trace(uint64_t us, bool (*write_low_priority)(const uint8_t *,size_t))
{
    auto &q=trace.queue;
    if (!q.used || (q.used<180 && us-trace.last_flush<2000)) return;
    uint8_t raw[MaxPayload];
    const unsigned n=q.peek(raw,sizeof raw,true);
    if (!n) return;
    const bool group=n>2u+raw[1];
    Frame f;
    if (encode(group ? TRACE_GROUP : Type(raw[0]),uint16_t(seq+1),
               group ? raw : raw+2,group ? n : n-2,f) && write_low_priority(f.bytes,f.size)) {
        ++seq;
        q.consume(n);
        trace.last_flush=us;
    } else ++trace.retries;
}
#endif

void CentralApp::can3_rx(uint64_t us, uint16_t id, const void *data, uint8_t len)
{
#ifdef DSD_CAN_RELAY
    if (service.unit) { service_rx(us,true,id,data,len); return; }
    if ((id>=0x5e1 && id<=0x5e3 && (len==24 || len==32 || len==48 || len==64)) ||
        (id>=0x5f1 && id<=0x5f3 && len==32) ||
        (id>=0x5b1 && id<=0x5b3 && len==48) ||
        (id>=0x5a1 && id<=0x5a3 && len==64)) {
        if (!trace.active || trace.active!=op.epoch || !connected) return;
        alignas(8) v3_can_trace_t r;
        r.us=us; r.id=id; r.dlc=len;
        memcpy(r.data,data,len);
        trace.push(TRACE_CAN,&r,11+len);
        return;
    }
    if (id>UPD1_DRIVE_HELLO && id<=UPD1_DRIVE_HELLO+3) {
        drive_identity(us,id,data,len);
        return;
    }
#endif
    // Optional 16-byte Drive telemetry: two signed LE commands, then actual
    // currents, rotors and remote time. Freshness uses Central arrival time.
    if (id>V2_CURRENT && id<=V2_CURRENT+3 && len==sizeof(drive_v2_current_t)) {
        auto &n=nodes[id-V2_CURRENT-1];
        alignas(8) drive_v2_current_t frame;
        memcpy(&frame,data,sizeof frame);
        n.current_ma[0]=command_ma(frame.cmd_m1_raw);
        n.current_ma[1]=command_ma(frame.cmd_m2_raw);
        n.current_at=us;
        n.current_seen=true;
        // CURRENT has no boot/epoch or C620 freshness bits. Require a
        // matching, recent STATE from this powered session. Never promote
        // old feedback to a fresh sample just because DRIVE_STATE repeats.
        const auto &s=n.state;
        if (connected && op.motor_power_enable && n.expected_boot &&
            s.node_boot==n.expected_boot && s.central_boot==boot && s.epoch==op.epoch &&
            us-n.at<10000 && (s.flags&V2_MOTORS)==V2_MOTORS && (s.validity&30)==30 &&
            frame.rotor1<8192 && frame.rotor2<8192 &&
            (s.node_boot!=n.feedback.drive_boot || frame.time_us!=n.feedback.drive_us)) {
            n.feedback={us,s.node_boot,frame.time_us,{frame.cmd_m1_raw,frame.cmd_m2_raw},
                        {frame.act_m1_raw,frame.act_m2_raw},{frame.rotor1,frame.rotor2}};
            n.feedback_pending=true;
        }
        return;
    }
    if (id>V2_STATE && id<=V2_STATE+3 && len==sizeof(drive_v2_state_t)) {
        const unsigned i=id-V2_STATE-1;
        auto &n=nodes[i];
        alignas(8) drive_v2_state_t s;
        memcpy(&s,data,len);
        if (!s.node_boot || (s.node_boot==n.state.node_boot && !newer(s.sequence,n.state.sequence))) return;
        if (n.state.node_boot==s.node_boot)
            drive_link.sequence_gaps[i]+=s.sequence-n.state.sequence-1;
        if (n.expected_boot && s.node_boot!=n.expected_boot) failed=true;
        if (running && s.epoch==op.epoch && s.central_boot==boot && (s.validity&32)) {
            if (newer(s.applied_sequence,command)) failed=true;
            else if (s.applied_sequence==command) n.pending_since=0;
            else if (newer(s.applied_sequence,n.state.applied_sequence)) {
                // Outstanding lease starts at first unconfirmed COMMIT, never at status RX.
                uint32_t lag=command-s.applied_sequence;
                if (lag>10) failed=true;
                else n.pending_since=last_tick-(lag-1)*5000;
            }
        }
        n.state=s;
        n.at=us;
    } else if (id>V2_READY && id<=V2_READY+3 && len==sizeof(drive_v2_ready_t) && op.prepare_requested) {
        auto &n=nodes[id-V2_READY-1];
        alignas(8) drive_v2_ready_t r;
        memcpy(&r,data,len);
        auto &s=r.session;
        if (s.central_boot==boot && s.epoch==op.epoch && s.request==request &&
            s.node_boot==n.expected_boot && s.flags==1) n.ready=true;
    }
}

void CentralApp::record_odom_fault(uint64_t us, uint8_t cause, uint8_t quality)
{
    if (first_odom_fault.cause) return;
    auto age=[us](uint64_t at){return at && us-at<UINT32_MAX ? uint32_t(us-at) : UINT32_MAX;};
    first_odom_fault={us,us-last_wheels,age(yaw_at),age(imu_at),cause,yaw_seq,wheel_seq,flags,quality};
}

void CentralApp::can1_rx(uint64_t us, uint16_t id, const uint8_t *d, uint8_t len)
{
    if ((id==0x686 || id==0x696 || id==0x6a6) && len==8) {  // STATUS / CHALLENGE / IDENT
        led.link.receive(uint32_t(us/1000),id,d,len);
        return;
    }
#ifdef DSD_CAN_RELAY
    if (service.unit) { service_rx(us,false,id,d,len); return; }
    if (id==UPD1_ODOM_BOOT || id==UPD1_ODOM_IDENT) {
        odom_identity(us,id,d,len);
        return;
    }
#endif
    alignas(8) can1_payload_t p;
    if (!can1_decode(id,d,len,&p)) return;
    switch (id) {
    case CAN1_ODOM_TX_DIAG: {
        const auto &v=p.tx_diag;
#ifdef DSD_CAN_RELAY
        if (odom_identity_ok(us)) {
            peers.odom_link_at=us;
            losses.observe(us,peers.diag.boots[3],v.drops);
        }
#endif
        if (connected) emit(ODOM_LINK_DIAG,++seq,OdomLinkDiag{
            us,v.arbitration_lost,v.tx_errors,v.retries,v.drops,can1_rx_loss_events});
        break;
    }
#ifdef DSD_CAN_RELAY
    case CAN1_ODOM_TX_FAULT: {
        if (!odom_identity_ok(us)) break;
        const auto &v=p.tx_fault;
        const auto odom_loss_boot=peers.diag.boots[3];
        if (first_tx_fault.odom_boot!=odom_loss_boot) {
            first_tx_fault={us,odom_loss_boot,v.age_us,v.sequence,v.detail,v.tsr,v.esr,v.tec,v.rec};
        }
        break;
    }
#endif
    case CAN1_UPPER_STATE: {
        in.upper={true,p.state.z_01mm,p.state.r_01mm,p.state.theta_01deg,p.state.state_guard};
        upper_at=us;
        alignas(8) Frame f;
        if (connected && core.emit_upper_state(++seq,us,p.state,f)) io.usb_write(f.bytes,f.size);
        break;
    }
    case CAN1_ODOM_XY:
        xy_at=(p.xy.x_01mm==INT32_MIN || p.xy.y_01mm==INT32_MIN) ? 0 : us;
        break;
    case CAN1_ODOM_YAW:
        yaw_seq=p.yaw.seq;
        flags=xy_at>last_wheels && us-xy_at<10000 && p.yaw.yaw_mdeg!=INT32_MIN ? p.yaw.flags : 0;
        yaw_at=us;
        break;
    case CAN1_IMU_COMPACT:
        imu_loss.invalid_at=(p.imu.ax_mm_s2==INT16_MIN && p.imu.ay_mm_s2==INT16_MIN &&
                             p.imu.gz_001dps==INT16_MIN) ? us : 0;
        if (!bias.update(p.imu.ax_mm_s2,p.imu.ay_mm_s2,p.imu.gz_001dps,
                         yaw_at>last_wheels && us-yaw_at<15000 && (flags&CAN1_STATIONARY))) {
            imu_at=0;
            break;
        }
        sample.accel[0]=p.imu.ax_mm_s2*.001f-bias.rest[0];
        sample.accel[1]=p.imu.ay_mm_s2*.001f-bias.rest[1];
        sample.gz=p.imu.gz_001dps*(rad*.01f);
        imu_at=us;
        break;
    case CAN1_ODOM_WHEELS: {
        if (last_wheels && (p.wheels.seq==wheel_seq || uint8_t(p.wheels.seq-wheel_seq)>=128)) break;
        wheel_seq=p.wheels.seq;
        constexpr unsigned good=CAN1_VALID|CAN1_BIAS_OK;
        sample.odom_valid=yaw_at>last_wheels && us-yaw_at<15000 && wheel_seq==yaw_seq &&
                          (flags&p.wheels.quality&good)==good && p.wheels.j4_vel_mm_s!=INT16_MIN &&
                          p.wheels.j5_vel_mm_s!=INT16_MIN && p.wheels.j6_vel_mm_s!=INT16_MIN;
        // Never re-use a previous 100 Hz group's IMU after a lost frame.
        sample.imu_valid=imu_at>last_wheels && us-imu_at<15000;
        if (!last_wheels && !(sample.odom_valid && sample.imu_valid)) break; // cold bias
        sample.time_us=us;
        sample.j4=p.wheels.j4_vel_mm_s*.001f;
        sample.j5=p.wheels.j5_vel_mm_s*.001f;
        sample.j6=p.wheels.j6_vel_mm_s*.001f;
        sample.fk={};
        sample.fk_valid=true;
        const auto &config=geometry;
        for (int i=0;i<3;i++) {
            const auto &m=config.modules[i];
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
        // Two adjacent explicit stale reports with invalid wheel quality
        // already cover two 10 ms sensor windows. Keep generic CAN debounce.
        if (imu_loss.observe(us,last_wheels,wheel_seq,!(p.wheels.quality&CAN1_VALID)))
            fusion.gap();
        const auto &f=fusion.step(sample,core.running_trajectory());
        if (!sample.imu_valid || !sample.odom_valid || (f.degraded_flags&ESTIMATOR_FATAL)) {
            const uint8_t cause=(!sample.odom_valid ? 1:0) | (!sample.imu_valid ? 2:0) |
                (last_wheels && us-last_wheels>50000 ? 4:0);
            record_odom_fault(us,cause ? cause:8,p.wheels.quality);
        }
        last_wheels=us;
        in.pose=f.pose;
        in.twist=f.twist;
        in.degraded_flags=f.degraded_flags;
        alignas(8) ImuOdomRaw raw{};
        raw.time_us=us;
        raw.wheel_mps[0]=sample.j4; raw.wheel_mps[1]=sample.j5; raw.wheel_mps[2]=sample.j6;
        memcpy(raw.accel,sample.accel,sizeof raw.accel);
        raw.accel[0]+=bias.rest[0]; raw.accel[1]+=bias.rest[1];
        raw.gyro[2]=sample.gz;
        memcpy(raw.residual,f.residuals,sizeof raw.residual);
        raw.quality=p.wheels.quality;
        if (connected && sample.imu_valid && sample.odom_valid) emit(IMU_ODOM_RAW,++seq,raw);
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
    s.other_fault=failed || (last_tick && us-last_tick>10000);
    last_tick=us;
    if (us-upper_at>100000) in.upper.valid=false;  // UPPER_STATE is sent every 20 ms
    if (io.clock_ok && !io.clock_ok()) in.degraded_flags|=CLOCK_DEGRADED;
    else in.degraded_flags&=uint16_t(~CLOCK_DEGRADED);
    if (last_wheels && us-last_wheels>50000) {
        record_odom_fault(us,4,0);
        fusion.gap();
        in.degraded_flags|=ESTIMATOR_FATAL;
    }
    if (!op.motor_power_enable && !op.prepare_requested &&
        (op.state==OperationState::Off || (op.state==OperationState::Fault && core.clearing())) &&
        fusion.heal()) {
        in.degraded_flags &= CLOCK_DEGRADED;
        in.twist={};
        recovery.time_us=us;
        ++recovery.count;
        if (connected) emit(ODOM_RECOVERY,++seq,recovery);
    }
    s.odometry_ok=last_wheels && !(in.degraded_flags&ESTIMATOR_FATAL);
    s.drives_ok=s.motors_ready=true;
    bool ready=op.prepare_requested, quiet=op.state==OperationState::Stopping;
    for (int i=0;i<3;i++) {
        auto &n=nodes[i];
        const auto &d=n.state;
        bool valid=d.node_boot && us-n.at<30000 && (d.flags&V2_CAL) && (d.flags&V2_AMT) &&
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
                if (command>1) valid &= (d.flags&V2_OUTPUT) && (d.validity&32);
                if (n.pending_since && us-n.pending_since>=DSD_SAFETY_LIMITS_COMMIT_LEASE_MS*1000u)
                    valid=false;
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
    s.prepared_epoch=ready ? op.epoch : 0;
#ifdef DSD_CAN_RELAY
    peers.diag.time_us=us;
    peers.diag.matched=peer_mask(us);
    s.drives_ok &= (peers.diag.matched&7)==7;
    s.odometry_ok &= (peers.diag.matched&8)!=0 && odom_link_ok(us);
    if (rotation.selected()) {
        in.upper.valid=false;
        s.other_fault |= can1_rx_loss_events!=rotation_can1_loss_base ||
                         drive_link.rx_loss_events!=rotation_can3_loss_base;
        rotation.check(us,op,peers.diag,in);
    }
#endif
    still=quiet ? still+5 : 0;
    s.stop_confirmed=still>=100;
}

bool CentralApp::send_drive(uint16_t id,const void *p,uint8_t len)
{
    if (io.can3(id,p,len)) return true;
    tx_failed=true;
    return false;
}

bool CentralApp::drive(uint64_t us, const RtOutput &rt)
{
    bool permit=op.output_permitted;
#ifdef DSD_CAN_RELAY
    permit &= rotation.allow_output();
#endif
    if (op.start_accepted) {
        ++request;
        command=0;
        for (auto &n:nodes) {
            n.expected_boot=n.state.node_boot;
            n.ready=false;
            n.pending_since=0;
        }
        hello(++seq);
    }
    if (permit) {
        enabling=!running;
        ++command;
        for (int i=0;i<3;i++) {
            auto m=mount(i).to_local(rt.allocation.modules[i]);
#ifdef DSD_CAN_RELAY
            if (rotation.selected()) m=rotation.target(i);
#endif
            alignas(8) drive_v2_trajectory_t t{boot,op.epoch,command,5000,0,0,0,0,0,0};
            auto milli=[](float v)->int32_t {
                return fabsf(v)<2147483.f ? lroundf(v*1000) : INT32_MIN;
            };
            t.steer_mdeg=milli(m.steer_unwrapped_deg);
            t.steer_rate_mdeg_s=milli(m.steer_rate_deg_per_s);
            t.steer_accel_mdeg_s2=milli(rt.steer_accel_dps2[i]);
            t.wheel_rpm_milli=milli(m.wheel_rpm);
            t.wheel_accel_rpm_milli_s=milli(m.wheel_accel_rpm_per_s);
            if (enabling) {
                // The first permission and any retry must commit a stationary hold.
                t.steer_mdeg=nodes[i].state.steer_mdeg;
                t.steer_rate_mdeg_s=t.steer_accel_mdeg_s2=0;
                t.wheel_rpm_milli=t.wheel_accel_rpm_milli_s=0;
            }
            if (t.steer_mdeg==INT32_MIN || t.steer_rate_mdeg_s==INT32_MIN ||
                t.steer_accel_mdeg_s2==INT32_MIN || t.wheel_rpm_milli==INT32_MIN ||
                t.wheel_accel_rpm_milli_s==INT32_MIN) return false;
            if (!send_drive(V2_TRAJECTORY+1+i,&t,sizeof t)) return true; // no partial COMMIT
#ifdef DSD_CAN_RELAY
            if (trace.pending) {
                auto &w=trace.tick.wheel[i];
                w.steer_mdeg=t.steer_mdeg; w.rate_mdeg_s=t.steer_rate_mdeg_s;
                w.accel_mdeg_s2=t.steer_accel_mdeg_s2;
                w.rpm_milli=t.wheel_rpm_milli; w.rpm_milli_s=t.wheel_accel_rpm_milli_s;
                trace.tick.staged|=1u<<i;
            }
#endif
        }
        alignas(8) drive_v2_commit_t c{boot,op.epoch,command,uint32_t(us)};
        if (!send_drive(V2_COMMIT,&c,sizeof c)) return true;
#ifdef DSD_CAN_RELAY
        if (trace.pending) trace.tick.committed=1;
#endif
        for (auto &n:nodes) if (!n.pending_since) n.pending_since=us;
        if (running) return true;
    }
    for (int i=0;i<3;i++) {
        auto &n=nodes[i];
        if (!n.expected_boot || (op.prepare_requested && n.ready)) continue;
        alignas(8) drive_v2_request_t q{boot,op.epoch,n.expected_boot,request,uint32_t(permit)};
        if (op.prepare_requested || permit || !op.motor_power_enable) {
            uint16_t id=(op.prepare_requested ? V2_PREPARE : V2_PERMISSION)+i+1;
            if (!send_drive(id,&q,sizeof q)) return true;
            if (!op.prepare_requested && !op.motor_power_enable) n.expected_boot=0;
        }
    }
    running=permit;
    return true;
}

bool CentralApp::upper(const can1_upper_goal_t &goal)
{
    alignas(8) can1_payload_t p{};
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
    if (!(ticks%20)) {
        power.time_us=us;
        for (int i=0;i<2;i++) power.volts[i]=power.amps[i]=NAN;
        if (io.power) io.power(us/1000,power);
        float v=0;
        float volts[2];
        memcpy(volts,power.volts,sizeof volts);
        for (float x:volts) if (isfinite(x) && x>0 && (!v || x<v)) v=x;
        const long mv=lroundf(v*1000);
        // V2 bar spans 20.0 to 25.2 V, or 52 mV per percent.
        led.link.battery_level=!v ? 255 : mv<=20000 ? 0 : mv>=25200 ? 100 : (mv-20000)/52;
        low.update(us/1000,mv,21600);
        critical.update(us/1000,mv,21000);
        led.link.battery_low=low.active;
        led.link.battery_critical=critical.active;
    }
    const bool bus_fault=io.bus_off && io.bus_off();
    const bool missed=io.tx_complete && !io.tx_complete();
    if (enabling && missed) running=false;
    enabling=false;
    failed |= bus_fault;
#ifdef DSD_CAN_RELAY
    trace.pending=connected && !service.unit && (trace.detail || (trace.active && trace.active==op.epoch));
    if (trace.pending) {
        trace.tick={};
        trace.tick.us=us;
        trace.tick.period_us=last_tick ? uint32_t(us-last_tick) : 0;
        if (trace.tick.period_us>10000) ++trace.late;
    }
#endif
    inputs(us);
    in.safety.stop_requested |= critical.active;
    const bool powered=op.motor_power_enable;
    RtInputs body=in;
    if (sample.odom_valid && sample.imu_valid && body.safety.odometry_ok)
        body.pose=pose_at_tick(in,last_wheels,us);
    for (int i=0;i<3;i++) body.wheels[i]=mount(i).to_body(in.wheels[i]);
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
    tx_failed=false;
    const bool valid=!estop && !bus_fault && drive(us,rt);
#ifdef DSD_CAN_RELAY
    // Starting means PREPARE replies from all drives, still no output grant.
    if (!powered && op.state==OperationState::Starting && trace.requested==op.epoch) {
        trace.requested=0;
        uint8_t wire[20];
        memcpy(wire,&boot,8);
        memcpy(wire+8,&op.epoch,8);
        memcpy(wire+16,"FR01",4);
        if (valid && io.can3(0x5c0,wire,trace.burst ? 16 : sizeof wire)) trace.active=op.epoch;
        else ++trace.drops;
    }
#endif
    if (missed || tx_failed) { ++tx_losses; ++tx_bad; }
    else tx_bad=0;
    const bool loop_ok=in.safety.estop_ok && io.estop_ok();
    if (!valid || tx_bad>=3 || !loop_ok) {
        io.coil(false);
        uint8_t stop[8]{};
        io.can3(V2_ESTOP,stop,sizeof stop);
        upper({0,0,0,0,CAN1_ESTOP});
        if (!estop) {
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
    // Start only after the safety decision, before LED and USB serialization.
    if (io.poll_tx) io.poll_tx();
    const uint32_t ms=uint32_t(us/1000);
    led.update(rt,loop_ok,connected && core.led_theme(us));
#ifdef DSD_CAN_RELAY
    led.link.updating=service.writing;
#endif
    LedSafetyLink::Frame f;
    if (led.link.next(ms,f) && io.can1(f.id,f.data)) led.link.sent(ms,f);
    estop=false;
    if (connected && !(ticks%2)) emit(STATE_FAST,++seq,rt.state);
    if (connected && !(ticks%4)) {
        alignas(8) DriveState d{};
        d.time_us=us;
        alignas(8) MotorFeedback motors{};
        motors.time_us=us;
        bool have_feedback=false;
        for (int i=0;i<3;i++) {
            auto &n=nodes[i];
            if (n.feedback_pending && n.state.node_boot==n.feedback.drive_boot &&
                us-n.feedback.received_us<30000) {
                motors.units[i]=n.feedback;
                have_feedback=true;
            }
            n.feedback_pending=false;
            d.steer_deg[i]=in.wheels[i].steer_unwrapped_deg;
            d.wheel_rpm[i]=in.wheels[i].wheel_rpm;
            d.state[i]=nodes[i].state.flags;
            if (nodes[i].current_seen && us-nodes[i].current_at<100000) {
                d.currents[2*i]=nodes[i].current_ma[0];
                d.currents[2*i+1]=nodes[i].current_ma[1];
            }
            // Highest set bit wins (9 missing, 10 timeout, 11 bus).
            uint32_t errors=nodes[i].state.errors;
            if (errors) {
                d.reason[i]=1;
                for (unsigned bit=2;bit<32;bit++)
                    if (errors&(1u<<bit)) d.reason[i]=bit;
            }
        }
        if (have_feedback) emit(MOTOR_FEEDBACK,++seq,motors);
        emit(DRIVE_STATE,++seq,d);
    }
    if (connected && !(ticks%20)) {
#ifdef DSD_CAN_RELAY
        power.builds[0]=io.build_tag;
        for (int i=0;i<4;i++) power.builds[i+1]=peers.diag.tags[i];
        power.builds[5]=led.link.identity(ms);
#endif
        emit(LED_DIAG,++seq,led.diagnostics(us));
        power.usb_drops=usb_losses;
        power.can_drops=tx_losses+can1_rx_loss_events+drive_link.rx_loss_events;
        emit(POWER_DIAG,++seq,power);
    }
    if (connected && ticks%100==7) emit(CONTROL_DIAG,++seq,core.control_diag(us,gains_hash));
    if (connected && recovery.count && ticks%20==5)
        emit(ODOM_RECOVERY,++seq,recovery);
    if (connected && first_odom_fault.cause && ticks%200==3)
        emit(ODOM_FAULT,++seq,first_odom_fault);
#ifdef DSD_CAN_RELAY
    if (connected && !service.unit && first_tx_fault.odom_boot &&
        first_tx_fault.odom_boot==peers.diag.boots[3] && ticks%50==4)
        emit(ODOM_TX_FAULT,++seq,first_tx_fault);
    if (connected && !service.unit && ticks%20==1) emit(PEER_DIAG,++seq,peers.diag);
    if (connected && !service.unit && ticks%20==1) emit(DRIVE_LINK_DIAG,++seq,drive_link);
    if (connected && rotation.selected() && ticks%4==2) emit(ROTATION_STATUS,++seq,rotation.status);
#endif
#ifdef DSD_CAN_RELAY
    if (trace.pending) {
        auto &t=trace.tick;
        t.epoch=op.epoch; t.command=command; t.trace_drops=trace.drops;
        t.tx_losses=tx_losses; t.late_ticks=trace.late;
        t.vx=rt.command.vx_mps; t.vy=rt.command.vy_mps; t.yaw_rate=rt.command.omega_rad_per_s;
        t.permitted=op.output_permitted && rotation.allow_output(); t.mask=polarity_mask;
        for (int i=0;i<3;i++) {
            auto &w=t.wheel[i];
            const auto &v=nodes[i].state;
            w.sequence=v.sequence; w.applied=v.applied_sequence; w.sample_us=v.time_us; w.errors=v.errors;
            w.measured_steer_mdeg=v.steer_mdeg; w.measured_rate_mdeg_s=v.steer_rate_mdeg_s;
            w.measured_rpm_milli=v.wheel_rpm_milli;
        }
    }
    if (connected && !service.unit && (trace.active || trace.detail || trace.drops) && !(ticks%20)) {
        struct { uint64_t us; uint32_t used,peak,drops,retries,usb,reserved; }
            stats{us,trace.queue.used,trace.queue.peak,trace.drops,trace.retries,usb_losses,0};
        emit(TRACE_STATUS,++seq,stats);
        if (io.power_detail) {
            struct { uint64_t stamp; uint32_t values[12]; } detail{us,{}};
            io.power_detail(ms,detail.values);
            for (unsigned i=0;i<2;i++) {
                memcpy(&detail.values[6*i+4],&power.volts[i],4);
                memcpy(&detail.values[6*i+5],&power.amps[i],4);
            }
            trace.push(TRACE_POWER,&detail,sizeof detail);
        }
    }
#endif
    ++ticks;
    return rt;
}
}
