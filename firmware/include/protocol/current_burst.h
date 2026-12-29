#pragma once
#include <stdint.h>
#include <stdbool.h>
#include <string.h>

// Optional diagnostic protocol. One block covers five consecutive drive ticks.
// No timestamps are inferred across a missed tick; partial blocks are closed
// with the corresponding validity bits clear.
enum { BURST_ARM=0x5c0, BURST_DATA=0x5b0, BURST_PRE=20, BURST_POST=161,
       BURST_QUEUE=128, BURST_BATCH=5 };
typedef struct {
    uint32_t first_ms;
    uint16_t first_applied;
    // bits 2*k+{0,1}: fresh feedback; 10+k: current enqueued; 15: trigger block.
    uint16_t valid;
    int16_t row[BURST_BATCH][4];  // command1, command2, feedback1, feedback2
} current_block_t;
typedef struct { uint64_t central_boot, epoch; } burst_arm_t;
typedef struct {
    burst_arm_t arm;
    current_block_t partial, pre[BURST_PRE], fifo[BURST_QUEUE];
    uint32_t missed, discontinuities, triggers;
    uint16_t head, size;
    uint8_t fill, pre_head, pre_count, remaining, quiet;
    bool active;
} current_burst_t;
#ifdef __cplusplus
static_assert(sizeof(current_block_t)==48 && sizeof(burst_arm_t)==16, "current ABI");
#else
_Static_assert(sizeof(current_block_t)==48 && sizeof(burst_arm_t)==16, "current ABI");
#endif

static inline void burst_arm(current_burst_t *b, const uint8_t *wire) {
    burst_arm_t arm;
    memcpy(&arm,wire,sizeof arm);
    if (!arm.central_boot || !arm.epoch) return;
    b->arm=arm;
    b->active=false;
    b->missed=b->discontinuities=b->triggers=0;
    b->pre_head=b->pre_count=b->fill=b->remaining=0;
    b->quiet=100;
    b->head=b->size=0;
}
static inline void burst_push(current_burst_t *b,const current_block_t *block) {
    if (b->size==BURST_QUEUE) { ++b->missed; return; }
    b->fifo[(b->head+b->size)%BURST_QUEUE]=*block;
    ++b->size;
}

static inline void burst_finish(current_burst_t *b) {
    if (b->remaining) {
        burst_push(b,&b->partial);
        --b->remaining;
    } else {
        b->pre[b->pre_head]=b->partial;
        b->pre_head=(b->pre_head+1)%BURST_PRE;
        if (b->pre_count<BURST_PRE) ++b->pre_count;
    }
    b->fill=0;
}

static inline void burst_sample(current_burst_t *b, uint32_t ms, uint32_t applied,
                                bool moving, const int16_t values[4], unsigned fresh, bool sent) {
    if (b->fill && ms-b->partial.first_ms!=b->fill) {
        ++b->discontinuities;
        // Preserve nominal spacing with invalid slots, never overlap two blocks.
        const uint32_t gap=ms-b->partial.first_ms;
        if (gap>b->fill && gap<BURST_BATCH) b->fill=(uint8_t)gap;
        else burst_finish(b);
    }
    if (!b->fill) {
        memset(&b->partial,0,sizeof b->partial);
        b->partial.first_ms=ms;
        b->partial.first_applied=(uint16_t)applied;
    }
    if (moving && b->quiet>=100 && !b->remaining) {
        ++b->triggers;
        b->partial.valid|=0x8000u;
        // Fixed upper bound: 20 small structs, never allocate, never wait on CAN.
        for (unsigned i=0;i<b->pre_count;i++)
            burst_push(b,&b->pre[(b->pre_head+BURST_PRE-b->pre_count+i)%BURST_PRE]);
        b->pre_count=0;
        b->remaining=BURST_POST;
    }
    if (moving) b->quiet=0;
    else if (b->quiet<100) ++b->quiet;
    const unsigned k=b->fill++;
    memcpy(b->partial.row[k],values,8);
    b->partial.valid|=(uint16_t)((fresh&3u)<<(2*k));
    if (sent) b->partial.valid|=(uint16_t)(1u<<(10+k));
    if (b->fill==BURST_BATCH) burst_finish(b);
}
