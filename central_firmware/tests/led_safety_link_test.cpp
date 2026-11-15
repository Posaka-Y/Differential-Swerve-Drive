#include "control/led_safety_link.h"
#include "control/coil_bench.h"
#include "control/fault_input.h"
#include <cassert>
#include <cstdint>
#include <cstdio>
static void connect(LedSafetyLink &link,uint32_t now) {
    LedSafetyLink::Frame open;assert(link.next(now,open)&&open.id==0x626);link.sent(now,open);
    uint8_t challenge[8]={};for(int i=0;i<4;++i)challenge[i]=open.data[i];challenge[4]=42;
    link.receive(now+1,0x696,challenge);
    LedSafetyLink::Frame bind;assert(link.next(now+1,bind)&&bind.id==0x636);link.sent(now+1,bind);
}
int main() {
    assert(!usb_fault_qualified(true,999,0,0));
    assert(usb_fault_qualified(true,1000,0,0));
    assert(!usb_fault_qualified(false,1001,0,14));
    assert(usb_fault_qualified(false,1001,0,1000));
    assert(!usb_fault_qualified(true,498,UINT32_MAX-500,14));
    assert(usb_fault_qualified(true,499,UINT32_MAX-500,14));
    LedSafetyLink link;link.observe(false,false);assert(link.estop_latched);
    link.observe(true,false);assert(link.estop_latched); // release never clears
    connect(link,0);
    LedSafetyLink::Frame state;assert(link.next(2,state)&&state.id==0x606&&state.data[4]==1);
    link.sent(2,state);
    uint8_t status[8]={1,12,state.data[0],state.data[1],1,0,11,0};
    link.receive(3,0x686,status);assert(link.fresh(3)&&link.active_display==12);
    link.observe(true,true);assert(!link.estop_latched);
    LedSafetyLink::Frame clear;assert(link.next(4,clear)&&clear.data[4]==0);link.sent(4,clear);
    link.observe(false,true);assert(link.estop_latched); // input dominates arm
    LedSafetyLink::Frame trip;assert(link.next(5,trip)&&trip.data[4]==1);link.sent(5,trip);
    LedSafetyLink::Frame retry;assert(!link.next(503,retry)); // lost status: stop TX to expire old session
    assert(!link.fresh(503));assert(!link.next(1102,retry));
    assert(link.next(1103,retry)&&retry.id==0x626);
    assert(link.estop_latched);
    LedSafetyLink central;
    central.observe(true,true);assert(!central.estop_latched);
    central.observe(true,false,true);assert(central.estop_latched);
    central.observe(true,false);assert(central.estop_latched);
    central.observe(true,true);assert(!central.estop_latched);
    LedSafetyLink rollover;connect(rollover,UINT32_MAX-100);
    LedSafetyLink::Frame r;assert(rollover.next(UINT32_MAX-98,r));rollover.sent(UINT32_MAX-98,r);
    assert(!rollover.next(401,r)); // wrap-safe 500ms timeout, not stale revival
    LedSafetyLink power; power.observe(true,true); power.power_off=true; connect(power,0);
    LedSafetyLink::Frame pf;assert(power.next(2,pf)&&pf.data[4]==0&&pf.data[5]==8);power.sent(2,pf);
    power.power_off=false;assert(power.next(3,pf)&&pf.data[4]==0&&pf.data[5]==0);power.sent(3,pf);
    power.power_off=true;power.observe(false,false);assert(power.next(4,pf)&&pf.data[4]==1&&pf.data[5]==8);
    CoilBench gate(150);assert(!gate.update(0,true,true,true,false,false));
    gate.heartbeat(100);assert(gate.update(100,true,true,true,true,false));
    assert(gate.update(249,true,true,true,false,false));
    assert(!gate.update(250,true,true,true,false,false)&&gate.reason==2);
    gate.heartbeat(251);assert(!gate.update(251,true,true,true,true,false));
    CoilBench stop(150);stop.update(0,true,true,true,false,false);stop.heartbeat(100);
    assert(stop.update(100,true,true,true,true,false));
    assert(!stop.update(101,false,true,true,false,false));
    stop.heartbeat(300);assert(!stop.update(300,true,true,true,true,false));
    CoilBench long_run(150,300000);
    long_run.update(0,true,true,true,false,false);long_run.heartbeat(100);
    assert(long_run.update(100,true,true,true,true,false));
    long_run.heartbeat(10100);assert(long_run.update(10100,true,true,true,false,false));
    long_run.heartbeat(300099);assert(long_run.update(300099,true,true,true,false,false));
    long_run.heartbeat(300100);assert(!long_run.update(300100,true,true,true,false,false));
    assert(long_run.reason==3);
    std::puts("LED safety latch/release/explicit arm/status loss/wrap + coil150ms/ESTOP no-rearm PASS");
}
