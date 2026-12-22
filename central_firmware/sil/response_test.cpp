#include "identified_response.h"
#include <cassert>
#include <cmath>

int main()
{
    sil::ResponseAxis axis;
    // Each pole halves the error per tick. Input reaches the filter at 1.5 ticks.
    const double tau=.005/std::log(2.);
    double p[]={tau,.0075,.1,tau};
    axis.reset(10,p);
    assert(std::abs(axis.next(16,20)-11)<1e-10);
    assert(std::abs(axis.next(16,20)-13)<1e-10);
    axis.reset(-45,p);
    assert(axis.next(-45,0)==-45);
    p[1]=.004;
    try {
        axis.reset(0,p);
        return 1;
    } catch (const std::invalid_argument &) {}
    p[1]=.2;
    p[3]=0;
    axis.reset(0,p);
    for (int tick=1; tick<40; ++tick) assert(axis.next(2,0)==0);
    assert(std::abs(axis.next(2,0)-1)<1e-10);
}
