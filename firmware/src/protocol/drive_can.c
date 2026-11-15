#include "protocol/drive_can.h"

static uint32_t get32(const uint8_t *p) {
    return (uint32_t)p[0] | (uint32_t)p[1]<<8 | (uint32_t)p[2]<<16 | (uint32_t)p[3]<<24;
}
static uint16_t get16(const uint8_t *p) { return (uint16_t)((uint16_t)p[0] | (uint16_t)p[1]<<8); }
/* Avoid implementation-defined unsigned->signed conversion for negative wire values. */
static int32_t signed32(uint32_t x) { return x <= INT32_MAX ? (int32_t)x : -1 - (int32_t)(UINT32_MAX-x); }
static int16_t signed16(uint16_t x) { return x <= INT16_MAX ? (int16_t)x : (int16_t)(-1 - (int32_t)(UINT16_MAX-x)); }
static void put32(uint8_t *p, uint32_t v) { for (unsigned i=0;i<4;++i) p[i]=(uint8_t)(v>>(8*i)); }
static void put16(uint8_t *p, uint16_t v) { p[0]=(uint8_t)v; p[1]=(uint8_t)(v>>8); }
static void header(drive_can_frame_t *f, uint32_t id, uint8_t length) {
    f->id=id; f->length=length; f->extended=false; f->remote=false; f->fd=true; f->brs=true;
    for (unsigned i=0;i<64;++i) f->data[i]=0;
}
static bool valid_frame(const drive_can_frame_t *f, uint32_t id, uint8_t length) {
    return f && f->id==id && f->length==length && !f->extended && !f->remote && f->fd && f->brs;
}
bool drive_unit_id_valid(uint8_t id) { return id>=1 && id<=3; }
bool drive_sequence_newer(uint32_t a, uint32_t b) { uint32_t d=a-b; return d!=0 && d<0x80000000u; }
static bool valid_trajectory(const drive_trajectory_t *v) {
    return v && v->duration_us>0 && v->duration_us<=DRIVE_TIMEOUT_US && v->flags_reserved==0;
}
bool drive_encode_trajectory(uint8_t id, const drive_trajectory_t *v, drive_can_frame_t *f) {
    if (!f || !drive_unit_id_valid(id) || !valid_trajectory(v)) return false;
    header(f, DRIVE_TRAJECTORY_BASE+id,32);
    put32(f->data,v->sequence); put32(f->data+4,v->duration_us);
    put32(f->data+8,(uint32_t)v->steer_mdeg); put32(f->data+12,(uint32_t)v->steer_rate_mdeg_s);
    put32(f->data+16,(uint32_t)v->steer_accel_mdeg_s2); put32(f->data+20,(uint32_t)v->wheel_rpm_milli);
    put32(f->data+24,(uint32_t)v->wheel_accel_rpm_milli_s);
    return true;
}
bool drive_decode_trajectory(uint8_t id, const drive_can_frame_t *f, drive_trajectory_t *v) {
    if (!v || !drive_unit_id_valid(id) || !valid_frame(f,DRIVE_TRAJECTORY_BASE+id,32)) return false;
    drive_trajectory_t decoded;
    decoded.sequence=get32(f->data); decoded.duration_us=get32(f->data+4);
    decoded.steer_mdeg=signed32(get32(f->data+8)); decoded.steer_rate_mdeg_s=signed32(get32(f->data+12));
    decoded.steer_accel_mdeg_s2=signed32(get32(f->data+16)); decoded.wheel_rpm_milli=signed32(get32(f->data+20));
    decoded.wheel_accel_rpm_milli_s=signed32(get32(f->data+24)); decoded.flags_reserved=get32(f->data+28);
    if (!valid_trajectory(&decoded)) return false;
    *v=decoded; return true;
}
void drive_encode_commit(uint32_t seq, uint32_t time, drive_can_frame_t *f) {
    if (!f) return;
    header(f,DRIVE_COMMIT_ID,8); put32(f->data,seq); put32(f->data+4,time);
}
static bool valid_scale(uint8_t value) { return value<=250 || value==255; }
bool drive_encode_status(uint8_t id, const drive_status_t *v, drive_can_frame_t *f) {
    if (!v || !f || !drive_unit_id_valid(id) || !valid_scale(v->planned_scale) || !valid_scale(v->hard_scale)) return false;
    header(f,DRIVE_STATUS_BASE+id,48);
    put32(f->data,v->sequence); put32(f->data+4,v->unit_time_us);
    put32(f->data+8,(uint32_t)v->steer_mdeg); put32(f->data+12,(uint32_t)v->steer_rpm_milli);
    put32(f->data+16,(uint32_t)v->wheel_rpm_milli); put32(f->data+20,(uint32_t)v->motor1_rpm_milli);
    put32(f->data+24,(uint32_t)v->motor2_rpm_milli);
    put16(f->data+28,(uint16_t)v->steer_current); put16(f->data+30,(uint16_t)v->drive_current);
    put16(f->data+32,(uint16_t)v->steer_integral); put16(f->data+34,(uint16_t)v->drive_integral);
    put16(f->data+36,v->bus_voltage_mv); f->data[38]=v->max_temperature_c;
    f->data[39]=v->planned_scale; f->data[40]=v->hard_scale;
    put16(f->data+42,v->status_flags); put32(f->data+44,v->error_flags); return true;
}
bool drive_decode_status(uint8_t id, const drive_can_frame_t *f, drive_status_t *v) {
    if (!v || !drive_unit_id_valid(id) || !valid_frame(f,DRIVE_STATUS_BASE+id,48) ||
        f->data[41]!=0 || !valid_scale(f->data[39]) || !valid_scale(f->data[40])) return false;
    v->sequence=get32(f->data); v->unit_time_us=get32(f->data+4);
    v->steer_mdeg=signed32(get32(f->data+8)); v->steer_rpm_milli=signed32(get32(f->data+12));
    v->wheel_rpm_milli=signed32(get32(f->data+16)); v->motor1_rpm_milli=signed32(get32(f->data+20));
    v->motor2_rpm_milli=signed32(get32(f->data+24));
    v->steer_current=signed16(get16(f->data+28)); v->drive_current=signed16(get16(f->data+30));
    v->steer_integral=signed16(get16(f->data+32)); v->drive_integral=signed16(get16(f->data+34));
    v->bus_voltage_mv=get16(f->data+36); v->max_temperature_c=f->data[38];
    v->planned_scale=f->data[39]; v->hard_scale=f->data[40];
    v->status_flags=get16(f->data+42); v->error_flags=get32(f->data+44); return true;
}
void drive_receiver_init(drive_receiver_t *r, uint8_t id) {
    volatile unsigned char *bytes=(volatile unsigned char *)r;
    for (unsigned i=0;i<sizeof(*r);++i) bytes[i]=0;
    r->unit_id=id;
}

void drive_status_tracker_init(drive_status_tracker_t *t) {
    volatile unsigned char *bytes=(volatile unsigned char *)t;
    for (unsigned i=0;i<sizeof(*t);++i) bytes[i]=0;
}
bool drive_status_tracker_accept(drive_status_tracker_t *t, uint8_t id,
                                const drive_can_frame_t *f, uint32_t now) {
    drive_status_tracker_poll(t,now);
    drive_status_t v;
    if (!drive_decode_status(id,f,&v) || t->restart_required || t->timed_out) { ++t->rejected_count; return false; }
    if (t->seen && !drive_sequence_newer(v.unit_time_us,t->value.unit_time_us)) {
        if (v.unit_time_us!=t->value.unit_time_us) t->restart_required=true;
        ++t->rejected_count; return false;
    }
    t->value=v; t->seen=true; t->received_at_us=now; ++t->received_count; return true;
}
void drive_status_tracker_poll(drive_status_tracker_t *t, uint32_t now) {
    if (t->seen && now-t->received_at_us>=DRIVE_TIMEOUT_US) t->timed_out=true;
}
bool drive_status_tracker_fresh(drive_status_tracker_t *t, uint32_t now) {
    drive_status_tracker_poll(t,now);
    return t->seen && !t->restart_required && !t->timed_out;
}
void drive_receiver_poll(drive_receiver_t *r, uint32_t now) {
    if (r->pending_valid && now-r->pending_rx_us>=DRIVE_TIMEOUT_US) r->pending_valid=false;
    if (r->active_valid && now-r->active_rx_us>=DRIVE_TIMEOUT_US) r->active_valid=false;
}
drive_rx_result_t drive_receiver_accept(drive_receiver_t *r, const drive_can_frame_t *f, uint32_t now) {
    drive_receiver_poll(r,now);
    if (!f || !drive_unit_id_valid(r->unit_id)) return DRIVE_REJECTED;
    /* Fail-safe ESTOP accepts standard non-remote frames of any legal length,
     * including classic CAN; payload is intentionally ignored. */
    if (f->id==DRIVE_ESTOP_ID && !f->extended && !f->remote &&
        f->length<=64 && (f->fd || f->length<=8)) {
        r->estop_latched=true; r->pending_valid=false; r->active_valid=false; return DRIVE_STOPPED;
    }
    const uint32_t trajectory_id = (uint32_t)DRIVE_TRAJECTORY_BASE + r->unit_id;
    if (f->id!=trajectory_id && f->id!=(uint32_t)DRIVE_COMMIT_ID) return DRIVE_IGNORED;
    if (r->estop_latched) return DRIVE_REJECTED;
    if (f->id==trajectory_id) {
        drive_trajectory_t v;
        if (!drive_decode_trajectory(r->unit_id,f,&v) ||
            (r->have_staged_sequence && !drive_sequence_newer(v.sequence,r->staged_sequence)) ||
            (r->have_commit_sequence && !drive_sequence_newer(v.sequence,r->commit_sequence))) return DRIVE_REJECTED;
        r->pending=v; r->pending_valid=true; r->pending_rx_us=now;
        r->staged_sequence=v.sequence; r->have_staged_sequence=true; return DRIVE_STAGED;
    }
    if (!valid_frame(f,DRIVE_COMMIT_ID,8)) return DRIVE_REJECTED;
    uint32_t seq=get32(f->data);
    if (r->have_commit_sequence && !drive_sequence_newer(seq,r->commit_sequence)) return DRIVE_REJECTED;
    r->commit_sequence=seq; r->have_commit_sequence=true;
    if (!r->pending_valid || r->pending.sequence!=seq) {
        r->trajectory_missing=true;
        if (r->pending_valid && !drive_sequence_newer(r->pending.sequence,seq)) r->pending_valid=false;
        return DRIVE_MISSING;
    }
    r->active=r->pending; r->active_valid=true; r->active_rx_us=r->pending_rx_us;
    r->pending_valid=false; r->trajectory_missing=false;
    r->applied_at_us=now; r->controller_time_us=get32(f->data+4); return DRIVE_COMMITTED;
}
