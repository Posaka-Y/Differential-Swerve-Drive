#include "control/central_rt_core.h"
#include <algorithm>
using namespace dsd::central;
static double scale, budget;
extern "C" const RtOutput& __real__ZN3dsd7central13CentralRtCore4stepEmNS0_8RtInputsE(CentralRtCore*,uint64_t,RtInputs);
extern "C" const RtOutput& __wrap__ZN3dsd7central13CentralRtCore4stepEmNS0_8RtInputsE(CentralRtCore* c,uint64_t t,RtInputs i){
    const auto& r=__real__ZN3dsd7central13CentralRtCore4stepEmNS0_8RtInputsE(c,t,i);
    scale=r.allocation.common_scale;
    budget=0;
    for(auto& m:r.allocation.modules) budget=std::max(budget,double(m.motor_budget_used_rpm));
    return r;
}
extern "C" double allocated_scale(){return scale;}
extern "C" double allocated_budget(){return budget;}
