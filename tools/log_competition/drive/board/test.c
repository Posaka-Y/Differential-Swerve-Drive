#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <assert.h>
#include <stdio.h>
typedef struct {unsigned errors,estop,id;struct {int good_ms;} motor[2];} drive_app_t;
static bool drive_update_idle(const drive_app_t *a){return a->id==1;}
static unsigned ms_now;
static unsigned clock_micros(void){return ms_now*1000;}
static unsigned clock_millis(void){return ms_now;}
static struct {int TXBRP;} bus;
#define FDCAN1 (&bus)
#define BURST_DATA 0x5b0
static bool send(void *ctx,int id,uint8_t *p,int len){
    assert(!ctx && id==0x5b1 && len==48);
    if(p[4]!=254)fwrite(p,1,len,stdout);
    return true;
}
#include "eval.h"
int main(void){
    drive_app_t a={.id=1};
    started=true;
    for(ms_now=1;ms_now<90000 && !done;ms_now++)measure(ms_now,clock_micros(),1000,&a);
    assert(done && next_part==2175);
}
