#include "led_status.h"
static uint16_t u16(const uint8_t *p) { return (uint16_t)(p[0] | (uint16_t)p[1]<<8); }
static uint32_t u32(const uint8_t *p) { return u16(p) | (uint32_t)u16(p+2)<<16; }
static unsigned duration(unsigned e) {
    switch(e) { case 1:return 500; case 5:return 250; case 6:return 900;
    case 14:return 5000; case 16:return 600; case 17:return 600; case 18:return 1500; default:return 0; }
}
static unsigned rank(unsigned e) {
    switch(e) { case 6:return 7; case 5:return 6; case 1:return 5;
    case 14:return 4; case 18:return 3; case 17:return 2; case 16:return 1; default:return 0; }
}
static uint8_t base(const LedStatus *s, uint32_t now) {
    if(s->estop) return 12;
    if(!s->fresh) return (s->timed_out || now-s->boot_at>=2000U) ? 11 : 3;
    static const uint8_t bits[]={1,2,3,4,5,6,7,8,11,9,10};
    static const uint8_t ids[]={10,8,11,9,7,13,4,15,15,3,2};
    for(unsigned i=0;i<sizeof bits;++i)
        if(s->flags&(1U<<bits[i])) return ids[i];
    return 0;
}
void led_init(LedStatus *s,uint32_t now) {
    /* Volatile byte stores keep this freestanding core independent of libc. */
    volatile uint8_t *p=(volatile uint8_t *)s;
    for(unsigned i=0;i<sizeof(*s);++i) p[i]=0;
    s->boot_at=now; s->battery=255; s->event=255; s->active=3;
}
void led_tick(LedStatus *s,uint32_t now) {
    if(!s->fresh && now-s->boot_at>=2000U) s->timed_out=1;
    if(s->pending && now-s->challenge_at>=200U) s->pending=0;
    if(s->bound && now-s->last_state>=LED_TIMEOUT) {
        s->bound=0; s->fresh=0; s->timed_out=1; s->event=255;  /* theme dropped below */
    }
    uint8_t b=base(s,now);
    if((b!=0 && b!=2) || (s->event!=255 && now-s->event_at>=duration(s->event))) s->event=255;
    s->active=s->event==255 ? b : s->event;
    if(s->theme && (!s->bound || now-s->theme_at>=LED_THEME_TIMEOUT)) s->theme=0;
}
int led_receive(LedStatus *s,uint32_t now,uint32_t entropy,uint16_t id,const uint8_t d[8]) {
    led_tick(s,now);
    if(id==0x626) {
        if(s->bound || !u16(d) || !u32(d) || d[4]!=1 || d[5] || d[6] || d[7]) goto reject;
        s->nonce=u32(d); s->challenge=entropy ^ now ^ 0x4C454431U;
        s->challenge_at=now; s->pending=1; return 2;
    }
    if(id==0x636) {
        if(!s->pending || u32(d)!=s->nonce || u32(d+4)!=s->challenge) goto reject;
        s->pending=0; s->bound=1; s->session=(uint16_t)s->nonce;
        s->sequence=0; s->event_sequence=0; s->event=255; s->last_state=now;
        s->theme=0; s->theme_sequence=0;
        return 3;
    }
    if(!s->bound || u16(d)!=s->session || !u16(d+2)) goto reject;
    if(id==0x606) {
        uint16_t seq=u16(d+2), flags=u16(d+4);
        if(seq<=s->sequence || (flags&0xF000U) || (d[6]>100 && d[6]!=255)) goto reject;
        if(flags&(1U<<6)) { if(d[7]>100 && d[7]!=255) goto reject; }
        else if(flags&(1U<<7)) { if(d[7]>5) goto reject; }
        else if(d[7]) goto reject;
        s->sequence=seq; s->flags=flags; s->battery=d[6]; s->detail=d[7];
        s->fresh=1; s->timed_out=0; s->last_state=now; s->estop=(flags&1U)!=0;
        led_tick(s,now); return 1;
    }
    if(id==0x646) {
        uint16_t seq=u16(d+2);
        if(!s->fresh || seq<=s->theme_sequence || (u32(d+4)&~1U)) goto reject;
        s->theme_sequence=seq; s->theme=d[4]; s->theme_at=now;
        return 1;
    }
    if(id==0x616) {
        uint16_t seq=u16(d+2);
        if(!s->fresh || seq<=s->event_sequence || !duration(d[4]) || d[5] || d[6] || d[7]) goto reject;
        s->event_sequence=seq; /* consumed even when masked; never queue */
        uint8_t b=base(s,now);
        if((b==0 || b==2) && (s->event==255 || rank(d[4])>rank(s->event))) {
            s->event=d[4]; s->event_at=now;
        }
        led_tick(s,now); return 1;
    }
reject:
    if(s->rejects<255) ++s->rejects;
    return 0;
}
void led_status_bytes(const LedStatus *s,uint8_t d[8]) {
    d[0]=1; d[1]=s->active; d[2]=(uint8_t)s->session; d[3]=(uint8_t)(s->session>>8);
    d[4]=(uint8_t)s->sequence; d[5]=(uint8_t)(s->sequence>>8);
    /* Bit 4 acknowledges the theme lease even when a higher priority display wins. */
    d[6]=(uint8_t)(s->fresh | s->estop<<1 | s->timed_out<<2 | s->bound<<3 | s->theme<<4);
    d[7]=s->rejects;
}
static unsigned triangle(uint32_t t,unsigned period) {
    unsigned x=t%period, half=period/2; return (x<half ? x : period-x)*255U/half;
}
static unsigned position(uint32_t t,unsigned period,int reverse) {
    unsigned p=(t%period)*LED_PIXELS/period; return reverse ? LED_PIXELS-1-p : p;
}
static unsigned bounce(uint32_t t,unsigned period) { return triangle(t,period)*(LED_PIXELS-1)/255; }
static void rainbow(uint32_t hue,unsigned *r,unsigned *g,unsigned *b) {
    unsigned h=hue%768;
    if(h<256) {*r=255-h;*g=h;*b=0;}
    else if(h<512) {*r=0;*g=511-h;*b=h-256;}
    else {*r=h-512;*g=0;*b=767-h;}
}
void led_pixel(const LedStatus *s,uint32_t now,unsigned pixel,uint8_t rgb[3]) {
    unsigned r=0,g=0,b=0, level=255, on=1, n=LED_PIXELS;
    uint32_t t=now, e=now-s->event_at;
    unsigned bar=s->battery==255 ? n : (n*s->battery+50)/100;
    if(pixel>=n) goto done;
    if(LED_REVERSE) pixel=n-1-pixel;
    /* ID 15 also shows UNHOMED (bit 8); only the power-off breathing is replaced. */
    if(s->theme && ((s->active==0 && s->battery==255) || (s->active==15 && s->flags==0x800))) {
        /* Christmas: red/green stripes (2 px) drifting one pixel per 512 ms, each pixel
         * twinkling white for 128 ms in a 2.048 s cycle at a pixel-dependent phase. Only the
         * ordinary displays (ready dot, power-off breathing) are replaced; every warning,
         * fault, stop, timeout, update and automatic display keeps its own renderer. */
        if(((pixel+(t>>9))&3U)<2U) r=255; else g=255;
        if(((t+pixel*733U)&2047U)<128U) r=g=b=255;
        goto limit;
    }
    switch(s->active) {
    case 0:
        if(s->battery==255) {r=g=b=50;on=pixel==n/2;}
        else {g=255;on=pixel<bar;} break;
    case 1:g=b=255;break;
    case 2:r=160;b=255;on=pixel==bounce(t,2000);break;
    case 3:b=255;on=pixel<=position(t,1500,0);break;
    case 4:
        r=g=b=255;
        switch(s->detail) {
        case 1:on=pixel==position(t,2000,1);break;
        case 2:on=pixel==position(t,2000,0);break;
        case 3:on=pixel==n/3+triangle(t,3000)*(n/3)/255;break;
        case 4:on=(pixel+n-position(t,2500,0))%3==0;break;
        case 5:on=(pixel+n-position(t,1500,0))%3!=0;break;
        default:on=pixel==bounce(t,3000);break;
        } break;
    case 5:g=255;break;
    case 6:r=255;g=180;on=e%300<150;break;
    case 7:r=255;g=64;on=pixel<(bar?bar:1);level=64+triangle(t,2000)*191/255;break;
    case 8:r=255;on=pixel<(bar?bar:1) && t%300<150;break;
    case 9:r=255;g=180;on=t%1000<500;break;
    case 10:r=255;g=t%500<250 ? 180 : 0;break;
    case 11:r=255;g=64;on=(pixel%2)==((t/500)%2);break;
    case 12:r=255;on=t%1000<100 || (t%1000>=200 && t%1000<300);break;
    case 13:b=255;on=s->detail==255 ? pixel==position(t,1000,0) : pixel<(n*s->detail+50)/100;break;
    case 14:rainbow(e*2+pixel*768/n,&r,&g,&b);level=e%500<100 ? 255 : 64;break;
    case 15:r=g=b=255;level=20+triangle(t,3000)*235/255;break;
    case 16:g=255;on=pixel==position(e,600,0);break;
    case 17:g=b=255;on=e%300<150;break;
    case 18:rainbow(e+pixel*768/n,&r,&g,&b);break;
    default:on=0;break;
    }
    if(!on) r=g=b=0;
limit:;
    unsigned sum=r+g+b;
    if(sum>LED_LIMIT) {r=r*LED_LIMIT/sum;g=g*LED_LIMIT/sum;b=b*LED_LIMIT/sum;}
    r=r*level/255;g=g*level/255;b=b*level/255;
done:rgb[0]=(uint8_t)r;rgb[1]=(uint8_t)g;rgb[2]=(uint8_t)b;
}
