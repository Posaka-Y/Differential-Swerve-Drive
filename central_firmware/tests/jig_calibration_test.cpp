#include <cassert>
#include "control/jig_calibration.h"
int main() {
    JigCalibration c;
    assert(!c.arm(0,0,1,1,true));assert(!c.arm(0,3,1,1,false));
    assert(c.arm(0,3,2,1,true)&&c.locked);
    assert(!c.commit(1,3,2,1,true));c.result(2,8,0);assert(c.phase==c.AwaitArm);
    c.result(3,8,0);assert(c.phase==c.Armed);
    assert(!c.commit(2,2,2,1,true));assert(!c.commit(2,3,3,1,true));
    assert(!c.commit(2,3,2,2,true));assert(c.commit(3,3,2,1,true));
    assert(!c.commit(4,3,2,1,true));c.result(3,17,0);assert(c.phase==c.Done);
    assert(!c.arm(10,3,2,2,true));
    assert(c.arm(10,3,3,2,true));c.result(3,8,0);
    assert(!c.commit(410,3,3,2,true)&&c.phase==c.Failed&&c.locked);
    assert(c.arm(500,3,4,3,true));c.cancel();c.result(3,8,0);assert(c.phase==c.Failed);
    assert(c.arm(600,3,5,4,true));c.result(3,8,0);
    assert(!c.commit(601,3,5,4,false));
    assert(c.arm(0xfffffff0U,3,6,5,true));c.result(3,8,0);
    assert(c.commit(10,3,6,5,true));c.result(3,1,0);assert(c.phase==c.Failed);
}
