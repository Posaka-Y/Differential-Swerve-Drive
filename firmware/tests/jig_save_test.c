#include <assert.h>
#include <stdio.h>
#include "config/jig_save.h"
#include "config/jig_zero.h"
int main(void) {
    assert(jig_zero_selftest()==0);
    jig_save_t s={0};
    assert(jig_save_commit(&s,0,true,0)==2);
    assert(jig_save_arm(&s,0,false,100)==1&&!s.motion_locked);
    assert(jig_save_arm(&s,10,true,4095)==0&&s.motion_locked);
    assert(jig_save_commit(&s,509,true,0)==0&&s.consumed);
    assert(jig_save_commit(&s,510,true,0)==1);
    assert(jig_save_arm(&s,511,true,0)==1);
    s=(jig_save_t){0};assert(!jig_save_arm(&s,0,true,100));
    assert(jig_save_commit(&s,500,true,100)==2&&!s.consumed);
    assert(!jig_save_arm(&s,600,true,100));
    assert(jig_save_commit(&s,601,true,103)==2);
    assert(!jig_save_arm(&s,700,true,100));jig_save_cancel(&s);
    assert(jig_save_commit(&s,701,true,100)==2&&s.motion_locked);
    assert(!jig_save_arm(&s,800,true,100));
    assert(jig_save_arm(&s,801,true,100)==1&&!s.armed);
    assert(jig_save_commit(&s,802,true,100)==2);
    assert(!jig_save_arm(&s,0xfffffff0U,true,100));
    assert(jig_save_commit(&s,10,true,100)==0);
    s=(jig_save_t){0};assert(!jig_save_arm(&s,0,true,100));
    assert(jig_save_commit(&s,1,false,100)==1&&!s.armed);
    puts("jig save safety PASS");
}
