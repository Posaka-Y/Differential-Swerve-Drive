// Isolated ID1 test. A recorded block never enters drive_tick or a motor command.
#include "fixture.h"
unsigned first_encode(const uint16_t *,uint8_t *);
unsigned rpm_encode(const uint16_t *,uint8_t *);
enum { N=362, REPS=10, PHASE=N*5*REPS };
typedef struct {
    uint32_t count, total, peak, longest_tick, longest_period, shortest_period;
    uint32_t late, skipped, repeat_diff, sum_work;
} Report;
static Report report[3];
static uint8_t saved[2][N][89];
static uint32_t tick, next_part, last_ms;
static bool started, done;
static void measure(uint32_t ms,uint32_t start,uint32_t period,const drive_app_t *a){
    if(!started || done)return;
    if(!drive_update_idle(a) || a->errors || a->estop || a->id!=1 || a->motor[0].good_ms || a->motor[1].good_ms){
        done=true;return;
    }
    if(tick<3*PHASE){
        unsigned mode=tick/PHASE;
        Report *r=&report[mode];
        if(last_ms && ms-last_ms!=1)r->skipped++;
        last_ms=ms;
        if(!r->shortest_period || period<r->shortest_period)r->shortest_period=period;
        if(period>r->longest_period)r->longest_period=period;
        if(tick%5==0){
            unsigned i=tick/5%N;
            uint8_t buf[104];
            uint32_t before=clock_micros();
            unsigned n=0;
            if(mode==1)n=first_encode(fixture[i],buf);
            if(mode==2)n=rpm_encode(fixture[i],buf);
            uint32_t elapsed=clock_micros()-before;
            r->count++;r->total+=elapsed;
            if(elapsed>r->peak)r->peak=elapsed;
            if(mode){
                uint8_t *dst=saved[mode-1][i];
                if(n>88 || !n){done=true;return;}
                if(tick%PHASE<5*N){dst[0]=n;memcpy(dst+1,buf,n);}
                else if(dst[0]!=n || memcmp(dst+1,buf,n))r->repeat_diff++;
            }
        }
        uint32_t work=clock_micros()-start;
        r->sum_work+=work;
        if(work>r->longest_tick)r->longest_tick=work;
        if(clock_millis()!=ms)r->late++;
        tick++;
    }
    // DEV7 passes these opaque 48-byte records only in trace mode.
    // Drain after the timed phases. Never compete with a pending transfer.
    if(ms%10!=3 || FDCAN1->TXBRP)return;
    uint8_t frame[48]={'D','C','B','1'};
    if(tick<3*PHASE){
        if(ms%100!=3)return;
        frame[4]=0xfe;
        memcpy(frame+8,&tick,4);
    }else if(next_part<3){
        frame[4]=next_part;
        memcpy(frame+8,&report[next_part],sizeof(Report));
    }else{
        unsigned part=next_part-3, m=part/(3*N), i=(part/3)%N, off=(part%3)*40;
        const uint8_t *p=saved[m][i];
        frame[4]=3+m;
        frame[5]=off;
        frame[6]=i;frame[7]=i>>8;
        memcpy(frame+8,p+off,off==80?9:40);
    }
    if(send(NULL,BURST_DATA+1,frame,sizeof frame) && tick>=3*PHASE){
        next_part++;
        if(next_part==3+6*N)done=true;
    }
}
