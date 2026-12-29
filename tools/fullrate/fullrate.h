#pragma once
#include <stdint.h>
#include <stdbool.h>
#include <string.h>

// ID 0x5e0+unit: length + up to 63 bytes. 0x5f0+unit: continuation keyed by first_ms.
// ID 0x5e0+unit, DLC24: terminal counts. Payload starts with 0xf0.
enum { FR_DEPTH=256 };
unsigned full_encode(const uint16_t *,uint8_t *);
typedef struct {
    uint16_t data[44];  // first_ms, applied16, valid, 5x8 little-endian words
    uint8_t rows;
} FullBlock;
typedef struct {
    FullBlock queue[FR_DEPTH],part;
    uint32_t count,missed,gaps,last,peak;
    unsigned head,used;
    bool enabled,ending;
    uint8_t tail[32],tail_size;
} FullLog;
static inline void full_arm(FullLog *s,bool enable){
    s->enabled=enable;s->ending=false;s->tail_size=0;
    s->head=s->used=s->count=s->missed=s->gaps=s->peak=s->last=0;
    s->part.rows=0;
}
static inline void full_finish(FullLog *s){
    if(!s->part.rows)return;
    if(s->used==FR_DEPTH)s->missed+=s->part.rows;
    else{
        s->queue[(s->head+s->used)%FR_DEPTH]=s->part;
        if(++s->used>s->peak)s->peak=s->used;
    }
    s->part.rows=0;
}
static inline void full_sample(FullLog *s,uint32_t ms,uint32_t applied,
                               const int16_t currents[4],int16_t r1,int16_t r2,
                               const uint16_t angle[2],unsigned fresh,bool sent){
    if(s->count && ms-s->last!=1){s->gaps++;full_finish(s);}
    FullBlock *p=&s->part;
    if(!p->rows){
        memcpy(p->data,&ms,4);p->data[2]=(uint16_t)applied;
        p->data[3]=s->count?0:0x8000;
    }
    unsigned k=p->rows++;
    uint16_t *row=p->data+4+8*k;
    memcpy(row,currents,8);
    row[4]=r1;row[5]=r2;row[6]=angle[0];row[7]=angle[1];
    p->data[3]|=(fresh&3u)<<(2*k);
    if(sent)p->data[3]|=1u<<(10+k);
    s->last=ms;s->count++;
    if(p->rows==5)full_finish(s);
}
typedef bool (*FullSend)(void *,uint16_t,const void *,uint8_t);
static inline void full_poll(FullLog *s,unsigned id,FullSend tx){
    if(s->tail_size){
        if(tx(NULL,0x5f0+id,s->tail,s->tail_size))s->tail_size=0;
    }else if(s->used){
        const FullBlock *b=&s->queue[s->head];
        uint8_t tmp[105]={0};
        unsigned n;
        if(b->rows==5){
            n=full_encode(b->data,tmp+1);
            tmp[0]=n;
        }else{
            n=8+16*b->rows;
            memcpy(tmp+1,b->data,n);
            tmp[0]=128+b->rows;
        }
        // Zero any working bytes written by a codec that fell back to raw.
        if(n<63)memset(tmp+1+n,0,63-n);
        if(!tx(NULL,0x5e0+id,tmp,n<=31?32:n<=47?48:64))return;
        if(n>63){
            memset(s->tail,0,sizeof s->tail);
            memcpy(s->tail,b->data,4);
            memcpy(s->tail+4,tmp+64,n-63);
            s->tail_size=32;
        }
        s->head=(s->head+1)%FR_DEPTH;s->used--;
    }else if(s->ending){
        uint32_t end[6]={0xf0,s->count,s->last,s->missed,s->gaps,s->peak};
        if(tx(NULL,0x5e0+id,end,sizeof end))s->ending=false;
    }
}
