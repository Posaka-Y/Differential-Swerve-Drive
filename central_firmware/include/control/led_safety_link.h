#pragma once
#include <stdint.h>

// Diagnostic led-bench/1 master. No drive-control or power-enable API.
class LedSafetyLink {
public:
    struct Frame { uint16_t id=0; uint8_t data[8]={}; };
    bool estop_latched=true, status_seen=false; // explicit arm clears boot/previous-stop indication
    uint8_t active_display=255;
    uint8_t battery_level=255;
    bool battery_low=false, battery_critical=false;
    bool automatic=false; // Automatic test indication.
    bool major_error=false;
    bool warning=false;   // Automatic test stopped abnormally.
    bool updating=false;
    uint8_t update_detail=255;
    bool power_off=false; // LED v1 dev.4+: OFF command, not contact feedback
    bool theme=false; // default off, refreshed separately from the safety state
    uint16_t confirmed_state=0;
    uint8_t link_flags=0, rejects=0;
    uint32_t build_tag=0;
    uint32_t received=0, reconnects=0;
    void observe(bool loop_ok, bool explicit_arm, bool central_stop=false) {
        if(!loop_ok||central_stop) estop_latched=true;
        else if(explicit_arm) estop_latched=false;
    }
    bool next(uint32_t now, Frame &f) {
        if((stage==1 || stage==2) && now-open_at>=200) reset(now,300);
        if(stage==3 && now-last_status>=500) reset(now,600);
        if(stage==0) {
            if(waiting && now-wait_at<wait_ms)return false;
            if(nonce==UINT32_MAX)return false;
            uint32_t n=nonce+1;if(!(n&0xffff)) {if(n==UINT32_MAX)return false;++n;}
            f=Frame{};f.id=0x626;put32(f.data,n);f.data[4]=1;return true;
        }
        if(stage==2) {f.id=0x636;put32(f.data,nonce);put32(f.data+4,challenge);return true;}
        if(stage==3 && (!sequence || stateFlags()!=sent_flags || now-last_tx>=50)) {
            if(sequence==65535){reset(now,600);return false;}
            f.id=0x606;put16(f.data,uint16_t(nonce));put16(f.data+2,sequence+1);
            put16(f.data+4,stateFlags());f.data[6]=battery_level;
            f.data[7]=updating ? update_detail : 0;
            return true;
        }
        // Always service BIND and STATE first. A missed OFF retries while STATUS still says ON.
        if(fresh(now) && theme_seq!=UINT16_MAX && (theme!=sent_theme ||
           ((theme || (link_flags&16)) && now-theme_tx>=200))) {
            f.id=0x646;put16(f.data,session());put16(f.data+2,theme_seq+1);
            put32(f.data+4,theme);
            return true;
        }
        return false;
    }
    void sent(uint32_t now,const Frame &f) {
        if(f.id==0x626) {nonce=get32(f.data);open_at=now;stage=1;waiting=false;}
        else if(f.id==0x636) {
            stage=3;sequence=confirmed_state=theme_seq=0;last_status=now;
            status_seen=sent_theme=false;link_flags=rejects=0;build_tag=0;
        }
        else if(f.id==0x606) {sequence=get16(f.data+2);last_tx=now;sent_flags=get16(f.data+4);}
        else if(f.id==0x646) {theme_seq=get16(f.data+2);theme_tx=now;sent_theme=f.data[4]!=0;}
    }
    void receive(uint32_t now,uint16_t id,const uint8_t *p,uint8_t dlc=8) {
        if(!p || dlc!=8)return;
        if(id==0x696 && stage==1 && now-open_at<200 && get32(p)==nonce) {
            challenge=get32(p+4);stage=2;
        } else if(id==0x686 && stage==3 && p[0]==1 && get16(p+2)==uint16_t(nonce) &&
                  get16(p+4)>confirmed_state && get16(p+4)<=sequence && (p[6]&9)==9) {
            last_status=now;status_seen=true;active_display=p[1];++received;
            confirmed_state=get16(p+4);link_flags=p[6];rejects=p[7];
        } else if(id==0x6a6 && fresh(now) && get32(p+4)==0x02000100U) {
            build_tag=get32(p);ident_at=now;
        }
    }
    bool fresh(uint32_t now) const {return stage==3 && status_seen && now-last_status<500;}
    uint16_t status_age_ms(uint32_t now) const {return fresh(now) ? uint16_t(now-last_status) : UINT16_MAX;}
    uint16_t session() const {return uint16_t(nonce);}
    uint32_t identity(uint32_t now) const {return fresh(now) && now-ident_at<1500 ? build_tag : 0;}
private:
    uint8_t stage=0;
    uint16_t theme_seq=0;
    uint32_t theme_tx=0,ident_at=0;
    bool sent_theme=false;
    uint16_t sequence=0;
    uint32_t nonce=0,challenge=0,open_at=0,last_status=0,last_tx=0,wait_at=0,wait_ms=0;
    uint16_t sent_flags=0;
    bool waiting=false;
    uint16_t stateFlags() const {
        return (estop_latched?1U:0U)|(major_error?0x2U:0U)|(battery_critical?0x4U:0U)|(warning?0x10U:0U)|
               (battery_low?0x20U:0U)|(updating?0x40U:0U)|(automatic?0x400U:0U)|(power_off?0x800U:0U);
    }
    void reset(uint32_t now,uint32_t delay) {stage=0;status_seen=false;waiting=true;wait_at=now;wait_ms=delay;++reconnects;}
    static uint16_t get16(const uint8_t *p){return uint16_t(p[0])|(uint16_t(p[1])<<8);}
    static uint32_t get32(const uint8_t *p){return get16(p)|(uint32_t(get16(p+2))<<16);}
    static void put16(uint8_t *p,uint16_t n){p[0]=uint8_t(n);p[1]=uint8_t(n>>8);}
    static void put32(uint8_t *p,uint32_t n){put16(p,uint16_t(n));put16(p+2,uint16_t(n>>16));}
};
