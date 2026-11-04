#include "control/coil_bench.h"
#include <assert.h>
#include <stdio.h>
static CoilBench start() {
    CoilBench g;
    assert(!g.update(0,true,true,true,false,false));
    g.heartbeat(100);
    assert(g.update(100,true,true,true,true,false));
    return g;
}
int main() {
    auto g=start();
    assert(!g.update(101,false,true,true,false,false) && g.reason==1);
    g.heartbeat(500);
    assert(!g.update(500,true,true,true,true,false));
    assert(!g.update(1000,true,true,true,false,false));
    g=start(); assert(!g.update(400,true,true,true,false,false) && g.reason==2);
    g=start(); assert(!g.update(101,true,false,true,false,false) && g.reason==2);
    g=start(); assert(!g.update(101,true,true,false,false,false) && g.reason==4);
    g=start(); assert(!g.update(101,true,true,true,false,true) && g.reason==5);
    g=start(); g.heartbeat(10100);
    assert(!g.update(10100,true,true,true,false,false) && g.reason==3);
    CoilBench rejected;
    rejected.heartbeat(0);
    assert(!rejected.update(0,false,true,true,true,false));
    rejected.heartbeat(1000); rejected.update(1000,true,true,true,false,false);
    assert(!rejected.update(1100,true,true,true,true,false));
    puts("coil bench: fail-closed start, one-shot, ESTOP, USB, timeout, fault, stop PASS");
}
