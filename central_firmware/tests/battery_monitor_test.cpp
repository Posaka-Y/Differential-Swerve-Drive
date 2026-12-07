#include "monitor/battery_monitor.h"
#include <cassert>
#include <cmath>
#include <limits>
using namespace dsd::battery;
static bool close(double a,double b){return std::fabs(a-b)<1e-8;}
static Raw raw(uint16_t die,uint32_t shunt,uint32_t bus) {
    Raw r;r.read_ok=r.config_stable=r.temperature_ok=true;
    r.manufacturer=0x5449;r.device=uint16_t((die<<4)|1);r.adc=0xFB68;
    r.shunt=shunt;r.bus=bus;r.temperature=3200;return r;
}
int main() {
    // Independent datasheet register vectors: 24V and +/-10A across 200uOhm.
    auto a=raw(0x228,6400U<<4,122880U<<4);auto m=decode(a);
    assert(m.valid&&close(m.voltage_v,24)&&close(m.current_a,10)&&close(m.power_w,240));
    assert(m.temperature_valid&&close(m.temperature_c,25));
    auto b=raw(0x238,400,7680);m=decode(b);
    assert(m.valid&&close(m.voltage_v,24)&&close(m.current_a,10)&&close(m.temperature_c,25));
    a.shunt=(1048576U-6400)<<4;b.shunt=65536U-400;
    assert(close(decode(a).current_a,-10)&&close(decode(b).current_a,-10));
    a.config=b.config=0x10;
    assert(close(decode(a).current_a,-2.5)&&close(decode(b).current_a,-2.5));
    b.temperature=uint16_t(65536-1280);assert(close(decode(b).temperature_c,-10));
    b.temperature|=1;assert(decode(b).valid&&!decode(b).temperature_valid);
    auto z=raw(0x228,0,0);assert(decode(z).valid&&close(decode(z).voltage_v,0));
    assert(!decode(z,0).valid&&!decode(z,std::numeric_limits<double>::quiet_NaN()).valid);
    z.read_ok=false;assert(decode(z).error==Error::i2c);z.read_ok=true;
    z.manufacturer=0;assert(decode(z).error==Error::device);z.manufacturer=0x5449;
    z.config_stable=false;assert(decode(z).error==Error::config_changed);z.config_stable=true;
    z.adc=0x9680;assert(decode(z).error==Error::adc_mode);z.adc=0xB680;
    assert(decode(z).valid&&!decode(z).temperature_valid);
    z.bus=1;assert(decode(z).error==Error::raw_format);z.bus=0xffffff;
    assert(!decode(z).valid);z.bus=500000U<<4;assert(decode(z).error==Error::range);
    z.bus=0;z.shunt=524287U<<4;assert(decode(z).error==Error::range);
    Channel c;auto p=raw(0x238,400,7680);c.update(p,100);c.update(p,1100);
    assert(close(c.net_mah,10.0/3.6)&&close(c.net_wh,240.0/3600)&&c.integrated_ms==1000);
    auto saved=c.net_mah;p.read_ok=false;c.update(p,1300);p.read_ok=true;c.update(p,1500);
    assert(close(c.net_mah,saved)&&c.unobserved_ms==400&&c.bad==1&&c.consecutive_bad==0);
    c.update(p,3501);assert(c.unobserved_ms==2401&&close(c.net_mah,saved));
    assert(c.fresh(4501)&&!c.fresh(4502));p.config=0x10;c.update(p,3601);
    assert(close(c.net_mah,saved)&&c.unobserved_ms==2501);
    Channel wrap;p=raw(0x238,400,7680);wrap.update(p,0xffffff00U);wrap.update(p,244);
    assert(wrap.integrated_ms==500&&close(wrap.net_mah,10.0/7.2));
    p.device=0x2281;p.shunt=0;p.bus=0;wrap.update(p,444);assert(wrap.unobserved_ms==200);
}
