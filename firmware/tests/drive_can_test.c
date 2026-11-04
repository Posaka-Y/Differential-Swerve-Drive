#include "protocol/drive_can.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static drive_can_frame_t trajectory(uint32_t seq) {
    drive_can_frame_t f;
    drive_trajectory_t v={seq,5000,-1000,6000,-12000,123456,-789,0};
    assert(drive_encode_trajectory(1,&v,&f)); return f;
}
static drive_can_frame_t commit(uint32_t seq) {
    drive_can_frame_t f; drive_encode_commit(seq,123456,&f); return f;
}
static void codec(void) {
    drive_can_frame_t f=trajectory(0x12345678);
    const uint8_t golden[32]={0x78,0x56,0x34,0x12,0x88,0x13,0,0,
        0x18,0xfc,0xff,0xff,0x70,0x17,0,0,0x20,0xd1,0xff,0xff,
        0x40,0xe2,1,0,0xeb,0xfc,0xff,0xff,0,0,0,0};
    assert(f.id==0x131 && f.length==32 && f.fd && f.brs);
    assert(memcmp(f.data,golden,32)==0);
    drive_trajectory_t v;
    assert(drive_decode_trajectory(1,&f,&v)); assert(v.steer_mdeg==-1000 && v.wheel_accel_rpm_milli_s==-789);
    assert(!drive_decode_trajectory(2,&f,&v));
    f.length=31; assert(!drive_decode_trajectory(1,&f,&v)); f.length=32;
    f.fd=false; assert(!drive_decode_trajectory(1,&f,&v)); f.fd=true;
    f.brs=false; assert(!drive_decode_trajectory(1,&f,&v)); f.brs=true;
    f.remote=true; assert(!drive_decode_trajectory(1,&f,&v)); f.remote=false;
    f.extended=true; assert(!drive_decode_trajectory(1,&f,&v)); f.extended=false;
    f.data[28]=1; assert(!drive_decode_trajectory(1,&f,&v)); f.data[28]=0;
    memset(f.data+4,0,4); assert(!drive_decode_trajectory(1,&f,&v));
    v=(drive_trajectory_t){0}; v.duration_us=200001;
    assert(!drive_encode_trajectory(1,&v,&f)); v.duration_us=5000;
    assert(!drive_encode_trajectory(0,&v,&f)); assert(!drive_encode_trajectory(4,&v,&f));
    v.steer_mdeg=INT32_MIN; v.steer_rate_mdeg_s=INT32_MAX;
    assert(drive_encode_trajectory(3,&v,&f)); assert(drive_decode_trajectory(3,&f,&v));
    assert(v.steer_mdeg==INT32_MIN && v.steer_rate_mdeg_s==INT32_MAX);
    f=commit(0x12345678); assert(f.id==0x20 && f.length==8 && f.data[4]==0x40 && f.data[5]==0xe2);
}
static void status(void) {
    drive_status_t v={0}, d={0}; drive_can_frame_t f;
    v.sequence=0x12345678; v.unit_time_us=0x01020304; v.steer_mdeg=-1000;
    v.steer_rpm_milli=INT32_MIN; v.motor1_rpm_milli=INT32_MAX;
    v.steer_current=INT16_MIN; v.drive_current=INT16_MAX;
    v.steer_integral=-2; v.drive_integral=3; v.bus_voltage_mv=0xffff;
    v.max_temperature_c=0xff; v.planned_scale=250; v.hard_scale=255;
    v.status_flags=0x1008; v.error_flags=0x200;
    assert(drive_encode_status(2,&v,&f));
    assert(f.id==0x1b2 && f.length==48 && f.data[28]==0 && f.data[29]==0x80);
    assert(f.data[32]==0xfe && f.data[33]==0xff && f.data[41]==0);
    assert(f.data[42]==8 && f.data[43]==0x10 && f.data[44]==0 && f.data[45]==2);
    assert(drive_decode_status(2,&f,&d));
    assert(d.steer_current==INT16_MIN && d.drive_current==INT16_MAX && d.steer_integral==-2);
    assert(d.steer_rpm_milli==INT32_MIN && d.motor1_rpm_milli==INT32_MAX);
    f.length=8; assert(!drive_decode_status(2,&f,&d)); f.length=48;
    f.data[41]=1; assert(!drive_decode_status(2,&f,&d)); f.data[41]=0;
    f.data[39]=251; assert(!drive_decode_status(2,&f,&d));
}
static void receiver(void) {
    drive_receiver_t r; drive_receiver_init(&r,1);
    drive_can_frame_t f=trajectory(1), c=commit(1);
    assert(drive_receiver_accept(&r,&f,100)==DRIVE_STAGED && !r.active_valid);
    assert(drive_receiver_accept(&r,&f,200)==DRIVE_REJECTED && r.pending_rx_us==100);
    assert(drive_receiver_accept(&r,&c,300)==DRIVE_COMMITTED && r.active_valid);
    assert(r.active.sequence==1 && r.applied_at_us==300 && r.controller_time_us==123456);
    assert(drive_receiver_accept(&r,&c,400)==DRIVE_REJECTED && r.applied_at_us==300);
    c=commit(2); assert(drive_receiver_accept(&r,&c,500)==DRIVE_MISSING);
    assert(r.trajectory_missing && r.active.sequence==1 && r.active_rx_us==100);
    f=trajectory(2); assert(drive_receiver_accept(&r,&f,600)==DRIVE_REJECTED);
    f=trajectory(3); assert(drive_receiver_accept(&r,&f,700)==DRIVE_STAGED);
    c=commit(3); assert(drive_receiver_accept(&r,&c,800)==DRIVE_COMMITTED && !r.trajectory_missing);
    drive_receiver_poll(&r,200699); assert(r.active_valid);
    drive_receiver_poll(&r,200700); assert(!r.active_valid);
    assert(drive_receiver_accept(&r,&f,200701)==DRIVE_REJECTED);
    assert(drive_receiver_accept(&r,&c,200702)==DRIVE_REJECTED);
    f=trajectory(4); assert(drive_receiver_accept(&r,&f,300000)==DRIVE_STAGED);
    c=commit(4); assert(drive_receiver_accept(&r,&c,500000)==DRIVE_MISSING && !r.active_valid);
    f=trajectory(5); assert(drive_receiver_accept(&r,&f,600000)==DRIVE_STAGED);
    c=commit(5); c.length=7; assert(drive_receiver_accept(&r,&c,600001)==DRIVE_REJECTED);
    c.id=0x10; c.length=0; c.fd=false; c.brs=false;
    assert(drive_receiver_accept(&r,&c,600002)==DRIVE_STOPPED);
    assert(!r.pending_valid && !r.active_valid && r.estop_latched);
    f=trajectory(6); assert(drive_receiver_accept(&r,&f,600003)==DRIVE_REJECTED);
    drive_receiver_init(&r,0); assert(drive_receiver_accept(&r,&f,0)==DRIVE_REJECTED);
}
static void wraps(void) {
    assert(drive_sequence_newer(0,UINT32_MAX)); assert(!drive_sequence_newer(UINT32_MAX,0));
    assert(!drive_sequence_newer(0x80000000,0)); assert(!drive_sequence_newer(42,42));
    drive_receiver_t r; drive_receiver_init(&r,1);
    drive_can_frame_t f=trajectory(UINT32_MAX),c=commit(UINT32_MAX);
    assert(drive_receiver_accept(&r,&f,UINT32_MAX-100)==DRIVE_STAGED);
    assert(drive_receiver_accept(&r,&c,0)==DRIVE_COMMITTED);
    drive_receiver_poll(&r,199898); assert(r.active_valid);
    drive_receiver_poll(&r,199899); assert(!r.active_valid);
    f=trajectory(0); c=commit(0);
    assert(drive_receiver_accept(&r,&f,200000)==DRIVE_STAGED);
    assert(drive_receiver_accept(&r,&c,200001)==DRIVE_COMMITTED);
}
static void tracker(void) {
    drive_status_tracker_t t; drive_status_tracker_init(&t);
    drive_status_t v={0}; drive_can_frame_t f;
    assert(!drive_status_tracker_fresh(&t,0));
    v.unit_time_us=UINT32_MAX-100; assert(drive_encode_status(1,&v,&f));
    assert(drive_status_tracker_accept(&t,1,&f,UINT32_MAX-100));
    assert(drive_status_tracker_fresh(&t,0));
    assert(!drive_status_tracker_accept(&t,1,&f,100));
    assert(t.received_at_us==UINT32_MAX-100 && !t.restart_required);
    v.unit_time_us=0; assert(drive_encode_status(1,&v,&f));
    assert(drive_status_tracker_accept(&t,1,&f,200));
    assert(t.received_count==2);
    assert(drive_status_tracker_fresh(&t,200199));
    assert(!drive_status_tracker_fresh(&t,200200));
    assert(t.timed_out);
    /* A whole uint32 clock revolution cannot revive expired data. */
    assert(!drive_status_tracker_fresh(&t,200));
    v.unit_time_us=5000; assert(drive_encode_status(1,&v,&f));
    f.length=8; assert(!drive_status_tracker_accept(&t,1,&f,201000)); f.length=48;
    assert(!drive_status_tracker_fresh(&t,201000));
    assert(!drive_status_tracker_accept(&t,1,&f,201001));
    drive_status_tracker_init(&t);
    assert(drive_status_tracker_accept(&t,1,&f,201001));
    v.unit_time_us=1000; assert(drive_encode_status(1,&v,&f));
    assert(!drive_status_tracker_accept(&t,1,&f,202000));
    assert(t.restart_required && !drive_status_tracker_fresh(&t,202001));
    v.unit_time_us=6000; assert(drive_encode_status(1,&v,&f));
    assert(!drive_status_tracker_accept(&t,1,&f,203000));
}
int main(void) {
    codec(); status(); receiver(); wraps(); tracker(); puts("drive_can: codec, validation, commit, replay, timeout, ESTOP, wrap, central freshness PASS");
    return 0;
}
