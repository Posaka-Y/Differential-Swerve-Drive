#include "config/jig_save.h"
void jig_save_cancel(jig_save_t *s) { s->armed=false; }
uint8_t jig_save_arm(jig_save_t *s,uint32_t now,bool permitted,uint16_t candidate) {
    /* Never extend an existing ARM window with a duplicate. */
    if(!permitted||s->consumed||s->armed||candidate>=4096) {
        s->armed=false;return 1;
    }
    s->armed=true;s->armed_at=now;s->candidate=candidate;s->motion_locked=true;
    return 0;
}
uint8_t jig_save_commit(jig_save_t *s,uint32_t now,bool permitted,uint16_t candidate) {
    bool armed=s->armed;s->armed=false;
    if(!permitted||s->consumed||candidate>=4096)return 1;
    int32_t delta=(candidate-s->candidate+4096)%4096;if(delta>=2048)delta-=4096;
    if(!armed||now-s->armed_at>=500||delta>1||delta<-1)return 2;
    s->consumed=true;return 0;
}
