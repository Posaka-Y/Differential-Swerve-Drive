#pragma once
#include <stdint.h>

// USB-side two-phase request guard. CAN payloads remain the boot-bound JG1 RPC.
class JigCalibration {
public:
    enum Phase { Idle, AwaitArm, Armed, AwaitSave, Done, Failed } phase=Idle;
    uint8_t unit=0;
    uint64_t boot=0, token=0;
    uint32_t at=0;
    bool locked=false; // blocks motor-power ARM for the remainder of this central boot
    uint64_t attempted_boot[3]={};
    void cancel() { if(phase==AwaitArm||phase==Armed||phase==AwaitSave)phase=Failed; }
    void poll(uint32_t now,bool safe) {
        if(!safe||((phase==AwaitArm||phase==Armed||phase==AwaitSave)&&now-at>=400))cancel();
    }
    bool arm(uint32_t now,uint8_t id,uint64_t nodeBoot,uint64_t request,bool safe) {
        if(!safe||id<1||id>3||!nodeBoot||!request||attempted_boot[id-1]==nodeBoot||
           phase==AwaitArm||phase==Armed||phase==AwaitSave)return false;
        attempted_boot[id-1]=nodeBoot; // uncertain replies never permit another attempt this boot
        unit=id;boot=nodeBoot;token=request;at=now;phase=AwaitArm;locked=true;return true;
    }
    bool commit(uint32_t now,uint8_t id,uint64_t nodeBoot,uint64_t request,bool safe) {
        poll(now,safe);
        if(phase!=Armed||id!=unit||nodeBoot!=boot||request!=token)return false;
        phase=AwaitSave;return true; // never retry COMMIT, including after a lost reply
    }
    void result(uint8_t id,uint8_t flags,uint8_t code) {
        if(id!=unit)return;
        if(phase==AwaitArm)phase=code==0&&(flags&8)?Armed:Failed;
        else if(phase==AwaitSave)phase=code==0&&(flags&1)&&(flags&16)&&!(flags&6)?Done:Failed;
    }
};
