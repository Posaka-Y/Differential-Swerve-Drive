#include "platform/upper_z_setup.h"
#include "platform/upper_f405.h"
#include <string.h>

#define REG(offset) (*(volatile uint32_t *)(0x40006800U+(offset)))
enum { CHECK=0x4b48435a, SET=0x5445535a, REPORT=0x5045525a };
enum { READ=0x33, WRITE=0x55, SAVE=0xaa, MASTER=7, ADDRESS=8 };
static uint64_t expires;
static uint32_t challenge, last_stage, tx_count, flags;
static bool locked;

static bool clean(void)
{
    return !upper.overrun && !upper.ignored && !(REG(0x18)&7) && !(REG(4)&3);
}

/* On this bus C610 feedback is periodic even when no commands are being
 * issued. Exclude only valid, stationary C610 slots from the DM counts. */
static bool c610(const upper_slot_t *s)
{
    if (s->id!=0x201 || s->dlc!=8 || s->data[0]>=32) return false;
    int rpm=(int16_t)(((uint16_t)s->data[2]<<8)|s->data[3]);
    return rpm>=-5 && rpm<=5;
}

/* C610 ID 1 can elicit one DM status per 0x201. Inspect each FIFO sample
 * immediately so the next status cannot overwrite a parameter response. */
static bool disabled(const upper_slot_t *s)
{
    unsigned speed=((unsigned)s->data[3]<<4)|(s->data[4]>>4);
    return (s->id==0 || s->id==18) && s->dlc==8 &&
           s->data[0]==1 && speed>=2040 && speed<=2055;
}

typedef struct {
    uint32_t rx,counts[UPPER_SLOTS];
    unsigned replies;
    upper_slot_t response;
} window_t;

static void begin(window_t *w)
{
    w->rx=upper.motor_rx;
    w->replies=0;
    for (unsigned i=0;i<UPPER_SLOTS;++i) w->counts[i]=slots[i].count;
}

static bool sample(window_t *w)
{
    upper_service(); /* at most one CAN2 FIFO entry */
    if (!clean()) return false;
    if (w->rx==upper.motor_rx) return true;
    if (++w->rx!=upper.motor_rx) return false;
    for (unsigned i=0;i<upper.used;++i) {
        const upper_slot_t *s=&slots[i];
        if (s->count==w->counts[i]) continue;
        if (s->count!=++w->counts[i]) return false;
        if (c610(s) || disabled(s)) return true;
        if (++w->replies!=1) return false;
        w->response=*s;
        return true;
    }
    return false;
}

static bool collect(window_t *w, unsigned us)
{
    uint64_t end=upper_time_us()+us;
    do { if (!sample(w)) return false; } while (upper_time_us()<end);
    return true;
}

static bool exchange(unsigned address,unsigned op,unsigned reg,unsigned value,
                     unsigned expected_id,bool expect_silence)
{
    if (!clean() || !(REG(8)&(1U<<26))) return false;
    window_t w={0};
    begin(&w);
    /* In one-shot mode
     * only an explicit arbitration loss is retriable, never an ACK failure. */
    for (unsigned tries=0;;++tries) {
        REG(8)=1;
        REG(0x184)=op==WRITE ? 8 : 4;
        REG(0x188)=address|(op<<16)|(reg<<24);
        REG(0x18c)=op==WRITE ? value : 0;
        REG(0x180)=(0x7ffU<<21)|1U;
        uint64_t start=upper_time_us();
        while (!(REG(8)&1U)) {
            if (!sample(&w) || upper_time_us()-start>=5000) { REG(8)=1U<<7; return false; }
        }
        uint32_t result=REG(8)&15U;
        REG(8)=1;
        if (result==3U) break;
        if (result!=5U || tries>=3 || !collect(&w,350) || w.replies) return false;
    }
    ++tx_count;
    if (!collect(&w,op==SAVE ? 80000 : 25000)) return false;
    if (expect_silence) return !w.replies;
    if (!w.replies) return op==WRITE; /* independent register read must follow */
    const upper_slot_t *s=&w.response;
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

static bool compatible(void)
{
    if (!clean()) return false;
    for (unsigned i=0;i<upper.used;++i)
        if (!c610(&slots[i]) && !disabled(&slots[i]) &&
            (slots[i].id!=0 || (uint32_t)(upper.ms-slots[i].ms)<1000)) return false;
    window_t w={0};
    begin(&w);
    return collect(&w,50000) && w.replies==0;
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
    if (op==CHECK && !locked && !challenge && arg==0x00120002U && compatible()) {
        if (check_original()) {
            uint64_t now=upper_time_us();
            challenge=((uint32_t)now^token^0x5a120002U)|1U;
            expires=now+2000000;
            out[0]=challenge;
        } else locked=true;
    } else if (op==SET && !locked && challenge && challenge==arg &&
               upper_time_us()<expires) {
        locked=true;
        challenge=0;
        window_t w={0};
        begin(&w);
        if (collect(&w,30000) && !w.replies) out[0]=change_ids();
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
