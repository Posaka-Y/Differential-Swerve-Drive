#include "led_status.h"
#include <assert.h>
#include <stdio.h>
static void put16(uint8_t *d,unsigned x){d[0]=(uint8_t)x;d[1]=(uint8_t)(x>>8);}
static void put32(uint8_t *d,uint32_t x){put16(d,x);put16(d+2,x>>16);}
static void bind(LedStatus *s,uint32_t now) {
    uint8_t d[8]={0};put32(d,0x12345678);d[4]=1;
    assert(led_receive(s,now,0xFFFF0000,0x626,d)==2);
    put32(d+4,s->challenge);assert(led_receive(s,now+1,0,0x636,d)==3);
}
static int state(LedStatus *s,uint32_t now,unsigned seq,unsigned flags,unsigned battery,unsigned detail){
    uint8_t d[8]={0};put16(d,s->session);put16(d+2,seq);put16(d+4,flags);d[6]=(uint8_t)battery;d[7]=(uint8_t)detail;
    return led_receive(s,now,0,0x606,d);
}
static int event(LedStatus *s,uint32_t now,unsigned seq,unsigned id){
    uint8_t d[8]={0};put16(d,s->session);put16(d+2,seq);d[4]=(uint8_t)id;return led_receive(s,now,0,0x616,d);
}
static int theme(LedStatus *s,uint32_t now,unsigned seq,unsigned v){
    uint8_t d[8]={0};put16(d,s->session);put16(d+2,seq);d[4]=(uint8_t)v;return led_receive(s,now,0,0x646,d);
}
/* Rendering of the current state with the theme on equals the plain renderer. */
static int same_as_plain(LedStatus *s,uint32_t t){
    uint8_t keep=s->theme,a[3],b[3];int same=1;
    for(unsigned p=0;p<LED_PIXELS;++p){
        s->theme=0;led_pixel(s,t,p,a);s->theme=keep;led_pixel(s,t,p,b);
        same&=a[0]==b[0]&&a[1]==b[1]&&a[2]==b[2];
    }
    return same;
}
static void xmas_test(void){
    LedStatus s;led_init(&s,0);bind(&s,100);
    assert(!theme(&s,101,1,1)); /* require a fresh STATE */
    assert(state(&s,102,1,0,255,0)&&s.active==0);
    uint8_t wire[8]={0};put16(wire,s.session);put16(wire+2,1);wire[4]=1;
    for(unsigned i=5;i<8;i++){
        wire[i]=1;assert(!led_receive(&s,102,0,0x646,wire));wire[i]=0;
    }
    wire[0]^=1;assert(!led_receive(&s,102,0,0x646,wire));
    assert(!theme(&s,102,0,1));
    assert(theme(&s,103,1,1)&&s.theme==1);
    led_status_bytes(&s,wire);assert(wire[6]==0x19);
    /* Ready: every pixel lit red or green (or white sparkle), within LED_LIMIT. */
    unsigned red=0,green=0,white=0;
    for(unsigned t=200;t<5000;t+=20)for(unsigned p=0;p<LED_PIXELS;++p){
        if(t%400==0 && !p) assert(state(&s,t,1+t/20,0,255,0) && theme(&s,t,1+t/20,1)); /* refreshed */
        uint8_t c[3];led_pixel(&s,t,p,c);
        assert(c[0]+c[1]+c[2]>0 && (unsigned)c[0]+c[1]+c[2]<=LED_LIMIT);
        if(c[0]&&c[1]&&c[2])++white;else if(c[0])++red;else if(c[1])++green;
    }
    assert(red && green && white && white<red/4);
    /* Stripes move. */
    uint8_t a[3],b[3];led_pixel(&s,1000,0,a);led_pixel(&s,1800,0,b);assert(a[0]!=b[0]||a[1]!=b[1]);
    /* Power-off breathing is replaced too. */
    unsigned seq=1000;
    assert(state(&s,5000,seq++,1U<<11,255,0)&&s.active==15&&!same_as_plain(&s,5000));
    /* Every warning / stop / fault / update / automatic display wins and looks unchanged. */
    const unsigned bits[]={0,1,2,3,4,5,6,7,8,9,10};  /* bit 8 UNHOMED shares ID 15: stays plain */
    for(unsigned i=0;i<11;++i){
        assert(theme(&s,5000+i,seq,1));
        assert(state(&s,5000+i,seq++,1U<<bits[i],50,bits[i]==7?1:0));
        assert(s.active!=0 && (s.active!=15 || bits[i]==8));
        for(unsigned t=0;t<3000;t+=50) assert(same_as_plain(&s,5000+i+t));
    }
    assert(state(&s,5050,seq++,0x900,255,0)&&same_as_plain(&s,5050)); /* off + unhomed */
    assert(state(&s,5051,seq++,0,42,0)&&same_as_plain(&s,5051)); /* measured charge */
    /* Events (e.g. rainbow) keep their renderer. */
    assert(state(&s,5100,seq++,0,255,0)&&event(&s,5101,1,14)&&s.active==14&&same_as_plain(&s,5200));
    /* No refresh for 1 s: back to normal. Invalid and replayed frames are rejected. */
    assert(state(&s,5300,seq++,0,255,0)&&theme(&s,5300,seq,1));
    assert(!theme(&s,5301,seq,1));                 /* replay */
    assert(!theme(&s,5302,seq+1,2));               /* unknown theme */
    assert(state(&s,5700,seq++,0,255,0)&&state(&s,6100,seq++,0,255,0)); /* status keeps flowing */
    led_tick(&s,6299);assert(s.theme==1);led_tick(&s,6300);assert(s.theme==0&&s.bound);
    led_status_bytes(&s,wire);assert(wire[6]==9);
    /* Theme 0 turns it off at once; unbound or a new binding clears it. */
    assert(state(&s,6300,seq++,0,255,0)&&theme(&s,6301,seq+5,1)&&theme(&s,6302,seq+6,0)&&!s.theme);
    assert(theme(&s,6303,seq+7,1));led_tick(&s,6900);assert(!s.bound&&!s.theme); /* link lost */
    bind(&s,6904);assert(!s.theme&&!s.theme_sequence);
    LedStatus u;led_init(&u,0);assert(!theme(&u,10,1,1)&&!u.theme); /* not bound */
    const uint32_t t=UINT32_MAX-250U;
    bind(&u,t-3);assert(state(&u,t-1,1,0,255,0)&&theme(&u,t,1,1));
    assert(state(&u,t+400,2,0,255,0)&&state(&u,t+800,3,0,255,0));
    assert(!theme(&u,t+999,1,1)&&u.theme);
    led_tick(&u,t+1000);assert(u.bound&&!u.theme);
    assert(theme(&u,t+1200,2,1));led_tick(&u,t+1300);assert(!u.bound&&!u.theme);
}
int main(void){
    xmas_test();
    LedStatus s;led_init(&s,0);led_tick(&s,1999);assert(s.active==3);led_tick(&s,2000);assert(s.active==11);
    led_tick(&s,0);assert(s.active==11); /* boot timeout stays latched across clock wrap */
    uint8_t handshake[8]={1,2,3,4,1,0,0,0};
    assert(led_receive(&s,2000,123,0x626,handshake)==2);
    put32(handshake+4,s.challenge);
    assert(!led_receive(&s,2200,123,0x636,handshake)); /* expiry includes equality */
    led_init(&s,0);bind(&s,2100);assert(state(&s,2102,1,0,75,0));assert(s.active==0);
    assert(event(&s,2110,1,14));assert(s.active==14);
    assert(!event(&s,2120,1,14));assert(s.event_at==2110);
    assert(state(&s,2130,2,1U<<4,75,0));assert(s.active==9 && s.event==255);
    assert(state(&s,2140,3,0,75,0));assert(s.active==0);
    assert(event(&s,2150,2,5));led_tick(&s,2399);assert(s.active==5);led_tick(&s,2400);assert(s.active==0);
    assert(!state(&s,2401,3,1,75,0));assert(!s.estop);
    assert(!state(&s,2402,4,0x8000,75,0));assert(s.sequence==3);
    assert(!state(&s,2403,4,0,101,0));assert(s.sequence==3);
    assert(state(&s,2404,4,1,75,0));assert(s.active==12);
    led_tick(&s,2903);assert(s.fresh);led_tick(&s,2904);assert(!s.bound && !s.fresh && s.active==12);
    assert(!state(&s,2905,5,0,75,0));assert(s.active==12);
    bind(&s,2910);assert(s.active==12);assert(state(&s,2912,1,0,75,0));assert(s.active==0);
    led_tick(&s,3412);assert(s.active==11);
    /* event alone never extends freshness; a discarded event is consumed. */
    bind(&s,3500);assert(state(&s,3502,1,1U<<7,75,0));assert(event(&s,3510,1,14));assert(s.active==4);
    assert(state(&s,3520,2,0,75,0));assert(!event(&s,3521,1,14));assert(s.active==0);
    assert(event(&s,3900,2,14));led_tick(&s,4020);assert(s.active==11);
    /* all defined bit priorities */
    bind(&s,4100);unsigned ids[]={12,10,8,11,9,7,13,4,15,3,2};
    for(unsigned i=0;i<11;++i){assert(state(&s,4110+i,i+1,0x7FFU&~((1U<<i)-1),50,0));assert(s.active==ids[i]);}
    /* OFF is white breathing; ESTOP and higher priority faults dominate. */
    assert(state(&s,4130,12,1U<<11,255,0));assert(s.active==15);
    assert(event(&s,4131,1,14));assert(s.active==15);
    assert(state(&s,4132,13,(1U<<11)|1,255,0));assert(s.active==12);
    assert(state(&s,4133,14,(1U<<11)|(1U<<1),255,0));assert(s.active==10);
    assert(state(&s,4134,15,(1U<<11)|(1U<<10),255,0));assert(s.active==15);
    assert(state(&s,4135,16,0,255,0));assert(s.active==0);
    led_tick(&s,4635);assert(s.active==11);
    /* wrap-safe timeout */
    led_init(&s,0xFFFFFF00U);bind(&s,0xFFFFFF10U);assert(state(&s,0xFFFFFF12U,1,0,50,0));
    led_tick(&s,0xFFFFFF12U+499U);assert(s.fresh);led_tick(&s,0xFFFFFF12U+500U);assert(!s.fresh);
    /* Rendering bounds and off-tail; exercise all ids, target variants and battery states. */
    for(unsigned id=0;id<19;++id)for(unsigned detail=0;detail<6;++detail)for(unsigned bat=0;bat<3;++bat){
        s.active=(uint8_t)id;s.detail=(uint8_t)detail;s.battery=bat==0?0:bat==1?100:255;s.event_at=0;
        for(unsigned t=0;t<6000;t+=25)for(unsigned p=0;p<64;++p){uint8_t rgb[3];led_pixel(&s,t,p,rgb);
            assert((unsigned)rgb[0]+rgb[1]+rgb[2]<=LED_LIMIT);if(p>=LED_PIXELS)assert(!(rgb[0]|rgb[1]|rgb[2]));}
    }
    s.active=11;
    for(unsigned p=0;p<LED_PIXELS;++p){
        uint8_t a[3],b[3];led_pixel(&s,0,p,a);led_pixel(&s,500,p,b);
        assert((a[0]>0)==(p%2==0));assert((b[0]>0)==(p%2==1));
        assert((a[0]>0)!=(b[0]>0));
    }
    puts("led_status: PASS (priority, invalid/replay, timeout/wrap, latch, events, 19 renderers, alternating blocks, christmas theme)");return 0;
}
