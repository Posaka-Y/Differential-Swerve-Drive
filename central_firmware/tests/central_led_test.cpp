#include "central_v3_app.h"
extern "C" {
#include "led_status.h"
}
#include <cassert>
#include <cstring>
#include <cmath>

using namespace dsd;
using namespace central;
using namespace host;

namespace {
uint32_t ms, themes, last_state, last_theme;
uint16_t seq;
Frame rx{};
LedStatus tape{};
LedDiag diag{};
uint8_t challenge[8];
bool pending, stop, tx_full, drop, silence;

size_t read_usb(uint8_t *data, size_t cap) {
    assert(rx.size<=cap);
    size_t n=rx.size;
    memcpy(data,rx.bytes,n);
    rx.size=0;
    return n;
}
bool write_usb(const uint8_t *data, size_t len) {
    Decoder d;
    Packet p;
    for (size_t i=0;i<len;i++) if (d.push(data[i],p)) {
        if (p.header.type==LED_DIAG) assert(p.read(diag));
        if (p.header.type==STATE_FAST) {
            StateFast s;
            assert(p.read(s) && !s.motor_en);
        }
        return true;
    }
    return false;
}
bool can1(uint16_t id, const uint8_t *data) {
    if (id==CAN1_UPPER_GOAL) return true;
    if (id==0x636) last_state=0; // the 50 ms deadline is per binding
    if (id==0x646) {
        assert(ms-last_state<50); // STATE always wins a collision
        if (tx_full) return false;
        ++themes;
        last_theme=ms;
        if (drop) return true; // queued but lost on the bus
    }
    if (id==0x606) {
        assert(!last_state || ms-last_state<=50);
        last_state=ms;
    }
    int accepted=led_receive(&tape,ms,42,id,data);
    assert(accepted);
    if (accepted==2) {
        memcpy(challenge,data,4);
        memcpy(challenge+4,&tape.challenge,4);
        pending=true;
    }
    return true;
}
float volts=NAN;
CentralApp app(7,{read_usb,write_usb,can1,
    [](uint16_t id,const void *,uint8_t){assert(id==V2_ESTOP);return true;},
    []{return !stop;},[](bool enable){assert(!enable);},nullptr,
    [](uint32_t,PowerDiag &d){ if (std::isfinite(volts)) {
        d.volts[0]=26;
        d.volts[1]=volts;
    } }});

template<class T> void send(Type type,const T &value) {
    assert(encode(type,++seq,&value,sizeof value,rx));
}
void advance(unsigned duration) {
    for (unsigned i=0;i<duration;i+=5) {
        ms+=5;
        const uint64_t us=uint64_t(ms)*1000;
        app.tick(us);
        if (pending) {
            app.can1_rx(us,0x696,challenge,8);
            pending=false;
        }
        led_tick(&tape,ms);
        if (tape.bound && !(ms%100) && !silence) {
            uint8_t data[8];
            led_status_bytes(&tape,data);
            app.can1_rx(us,0x686,data,8);
            const uint8_t ident[]={0xeb,6,0x17,0xa6,0,1,0,2};
            app.can1_rx(us,0x6a6,ident,8);
        }
    }
}
}

int main() {
    LedSafetyLink link;
    LedSafetyLink::Frame open;
    memset(open.data,0xff,8);
    assert(link.next(0,open) && open.id==0x626);
    assert(!open.data[5] && !open.data[6] && !open.data[7]);
    link.sent(0,open);
    link.receive(1,0x696,open.data,7);
    assert(!link.next(2,open));
    led_init(&tape,0);
    send(LED_THEME,LedTheme{1,1}); advance(5); // ignored until HELLO
    send(HELLO,Hello{}); advance(300);
    assert(tape.bound && tape.fresh && !tape.theme && !themes);
    assert(diag.build_tag==0xa61706eb && diag.display==15 && diag.link_flags==9);
    assert(diag.status_age_ms==5);
    tx_full=true;
    send(LED_THEME,LedTheme{1,1}); advance(40);
    assert(!themes && !tape.theme);
    tx_full=false;
    advance(160);
    assert(tape.theme && tape.theme_sequence==1 && !tape.rejects);
    assert(diag.requested==1 && diag.link_flags==0x19 && diag.state_seq>0);
    for (uint32_t i=2;i<=9;i++) {
        send(LED_THEME,LedTheme{i,1}); advance(200);
        assert(tape.theme && tape.fresh && ms-last_theme<=205);
    }
    assert(!tape.rejects && themes>=8 && themes<=10);
    drop=true;
    send(LED_THEME,LedTheme{10,0}); advance(50);
    assert(tape.theme);
    drop=false;
    advance(300);
    assert(!tape.theme && !diag.requested && diag.link_flags==9);
    send(LED_THEME,LedTheme{11,1}); advance(250);
    assert(tape.theme);
    send(LED_THEME,LedTheme{11,1}); advance(400); // replay cannot renew
    assert(!tape.theme && tape.fresh);
    send(LED_THEME,LedTheme{12,1}); advance(100);
    assert(tape.theme);
    send(HELLO,Hello{}); advance(100);
    assert(!tape.theme); // no opt-in inherited by a new host
    assert(tape.battery==255);
    volts=20; advance(150);
    assert(tape.battery==0);
    volts=22.6f; advance(150);
    assert(tape.battery==50);
    volts=25.2f; advance(150);
    assert(tape.battery==100);
    volts=NAN; advance(150);
    assert(tape.battery==255);
    CentralLed display;
    display.show_power_off=false;
    display.update(RtOutput{},true,false);
    assert(!display.link.power_off);
    send(LED_THEME,LedTheme{1,1}); advance(100);
    assert(tape.theme);
    stop=true;
    advance(10);
    assert(tape.active==12 && tape.theme);
    silence=true;
    advance(300);
    assert(diag.status_age_ms>=205 && diag.status_age_ms<500);
    advance(300);
    assert(diag.status_age_ms==UINT16_MAX);
    assert(!diag.link_flags && !diag.build_tag && !diag.session && diag.display==255);
    advance(400);
    assert(!tape.theme && !tape.fresh && tape.active==12);
    silence=false;
    advance(400);
    assert(tape.fresh && !tape.theme && tape.active==12 && diag.link_flags==11);
}
