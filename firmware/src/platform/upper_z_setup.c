#include "platform/upper_z_setup.h"
#include "platform/upper_f405.h"
#include <string.h>

#define REG(offset) (*(volatile uint32_t *)(0x40006800U+(offset)))
enum { CHECK=0x4b48435a, SET=0x5445535a, REPORT=0x5045525a };
enum { READ=0x33, WRITE=0x55, SAVE=0xaa, MASTER=7, ADDRESS=8 };
static uint64_t expires;
static uint32_t challenge, baseline, used, last_stage, tx_count, flags;
static bool locked;

static bool clean(void)
{
    return !upper.overrun && !upper.ignored && !(REG(0x18)&7) && !(REG(4)&3);
}

/* On this bus C610 feedback is periodic even when no commands are being
 * issued. Exclude only valid, stationary C610 slots from the DM counts. */
static bool c610(const upper_slot_t *s)
{
    if (s->id<0x201 || s->id>0x208 || s->dlc!=8 || s->data[0]>=32) return false;
    int rpm=(int16_t)(((uint16_t)s->data[2]<<8)|s->data[3]);
    return rpm>=-5 && rpm<=5;
}

static uint32_t other_rx(void)
{
    uint32_t result=upper.motor_rx;
    for (unsigned i=0;i<upper.used;++i)
        if (c610(&slots[i])) result-=slots[i].count;
    return result;
}

static void settle(unsigned us)
{
    uint64_t end=upper_time_us()+us;
    do { upper_service(); } while (upper_time_us()<end);
}

/* Bounded one-shot TX. All callers use literals. Never expose an arbitrary
 * CAN payload to the host. A missing TX acknowledgement ends the transaction. */
static bool exchange(unsigned address,unsigned op,unsigned reg,unsigned value,
                     unsigned expected_id,bool expect_silence)
{
    if (!clean() || !(REG(8)&(1U<<26))) return false;
    uint32_t old=other_rx(), counts[UPPER_SLOTS];
    for (unsigned i=0;i<UPPER_SLOTS;++i) counts[i]=slots[i].count;
    REG(8)=1;
    REG(0x184)=op==WRITE ? 8 : 4;
    REG(0x188)=address|(op<<16)|(reg<<24);
    REG(0x18c)=op==WRITE ? value : 0;
    ++tx_count;
    REG(0x180)=(0x7ffU<<21)|1U;
    uint64_t start=upper_time_us();
    while (!(REG(8)&1U)) {
        upper_service();
        if (upper_time_us()-start>=5000) { REG(8)=1U<<7; return false; }
    }
    if (!(REG(8)&2U)) return false;
    REG(8)=1;
    settle(op==SAVE ? 80000 : 25000);
    if (!clean()) return false;
    if (expect_silence) return other_rx()==old;
    /* Some revisions change ID before replying. A following independent read
     * of both IDs is mandatory even when the write has a matching echo. */
    if (op==WRITE && other_rx()==old) return true;
    if (other_rx()!=old+1) return false;
    for (unsigned i=0;i<upper.used;++i) {
        const upper_slot_t *s=&slots[i];
        if (c610(s) || counts[i]==s->count) continue;
        const uint8_t *d=s->data;
        if (op==SAVE) return s->id==18 && (s->dlc==4 || s->dlc==8) &&
                             !memcmp(d,"\x02\x00\xaa\x01",4);
        if (s->dlc!=8 || d[1] || d[3]!=reg) return false;
        uint32_t actual;
        memcpy(&actual,d+4,4);
        if (op==READ)
            return s->id==expected_id && d[0]==address && d[2]==READ && value==actual;
        if (actual!=value || (d[2]!=READ && d[2]!=WRITE)) return false;
        if (reg==MASTER && d[0]==1 && (s->id==0 || s->id==18)) { flags|=1; return true; }
        if (reg==ADDRESS && (d[0]==1 || d[0]==2) && s->id==18) { flags|=2; return true; }
        return false;
    }
    return false;
}

/* Ignore completed boot announcements only after a full quiet interval.
 * Never regard an old slot as a response to a new read. */
static bool silent(void)
{
    if (!clean()) return false;
    for (unsigned i=0;i<upper.used;++i)
        if (!c610(&slots[i]) && (slots[i].id!=0 || (uint32_t)(upper.ms-slots[i].ms)<1000)) return false;
    uint32_t count=other_rx();
    settle(50000);
    return clean() && count==other_rx();
}

static bool check_original(void)
{
    last_stage=1;
    if (!exchange(1,READ,MASTER,0,0,false)) return false;
    last_stage=2;
    if (!exchange(1,READ,ADDRESS,1,0,false)) return false;
    last_stage=3;
    return exchange(2,READ,ADDRESS,0,0,true);
}

static bool change_ids(void)
{
    if (!check_original()) return false;
    last_stage=4;
    if (!exchange(1,WRITE,MASTER,18,18,false)) return false;
    last_stage=5;
    if (!exchange(1,READ,MASTER,18,18,false)) return false;
    last_stage=6;
    if (!exchange(1,WRITE,ADDRESS,2,18,false)) return false;
    last_stage=7;
    if (!exchange(2,READ,ADDRESS,2,18,false)) return false;
    last_stage=8;
    if (!exchange(2,READ,MASTER,18,18,false)) return false;
    last_stage=9;
    if (!exchange(2,SAVE,1,0,18,false)) return false;
    flags|=4;
    last_stage=10;
    if (!exchange(2,READ,ADDRESS,2,18,false)) return false;
    last_stage=11;
    if (!exchange(2,READ,MASTER,18,18,false)) return false;
    last_stage=12;
    return true;
}

void upper_z_setup(uint32_t out[5],uint32_t op,uint32_t arg,uint32_t token)
{
    if (op==CHECK && !locked && !challenge && arg==0x00120002U && silent()) {
        if (check_original()) {
            uint64_t now=upper_time_us();
            challenge=((uint32_t)now^token^0x5a120002U)|1U;
            expires=now+2000000;
            baseline=other_rx();
            used=upper.used;
            out[0]=challenge;
        } else locked=true;
    } else if (op==SET && !locked && challenge && challenge==arg &&
               upper_time_us()<expires && other_rx()==baseline && upper.used==used) {
        locked=true;
        challenge=0;
        out[0]=change_ids();
    } else if (op==REPORT) {
        out[0]=last_stage==12;
    } else {
        locked=true;
        challenge=0;
    }
    out[1]=last_stage;
    out[2]=tx_count;
    out[3]=flags;
    out[4]=upper.motor_esr;
}
