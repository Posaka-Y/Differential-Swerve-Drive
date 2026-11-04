#include "config/jig_zero.h"
void jig_zero_push(jig_zero_window_t *w,uint16_t raw,uint32_t t,bool valid){
    if(!valid||raw>=4096){w->count=0;w->next=0;return;}
    w->raw[w->next]=raw;w->at[w->next]=t;w->next=(w->next+1)%40;if(w->count<40)++w->count;
}
bool jig_zero_candidate(const jig_zero_window_t *w,uint32_t t,uint16_t *zero){
    if(w->count!=40)return false;
    unsigned newest=(w->next+39)%40;
    if(t-w->at[newest]>=20||t-w->at[w->next]<195)return false;
    int32_t anchor=w->raw[0],lo=0,hi=0,sum=0;
    for(unsigned i=0;i<40;++i){int32_t d=(w->raw[i]-anchor+4096)%4096;if(d>=2048)d-=4096;if(d<lo)lo=d;if(d>hi)hi=d;sum+=d;}
    if(hi-lo>2)return false;
    int32_t average=(sum+(sum>=0?20:-20))/40;*zero=(uint16_t)((anchor+average+4096)%4096);return true;
}
uint32_t jig_zero_selftest(void){
    jig_zero_window_t w={0};uint16_t z=0;
    for(unsigned i=0;i<40;++i)jig_zero_push(&w,100,i*5,true);
    if(!jig_zero_candidate(&w,195,&z)||z!=100)return 1;
    if(jig_zero_candidate(&w,215,&z))return 2;
    jig_zero_push(&w,105,200,true);if(jig_zero_candidate(&w,200,&z))return 4;
    w=(jig_zero_window_t){0};for(unsigned i=0;i<40;++i)jig_zero_push(&w,i%2?4095:0,i*5,true);
    if(!jig_zero_candidate(&w,195,&z)||(z!=4095&&z!=0))return 8;
    jig_zero_push(&w,0,200,false);if(jig_zero_candidate(&w,200,&z))return 16;
    return 0;
}
