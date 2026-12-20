#pragma once
#include <math.h>
#include <stdint.h>

namespace dsd { namespace battery {
enum class Error { none, i2c, device, adc_mode, config_changed, raw_format, range, shunt };
inline const char *error_name(Error e) {
    switch(e) {
    case Error::none:return "OK";case Error::i2c:return "I2C_READ_FAILED";
    case Error::device:return "UNSUPPORTED_DEVICE";case Error::adc_mode:return "ADC_NOT_CONTINUOUS_BUS_SHUNT";
    case Error::config_changed:return "CONFIG_CHANGED_DURING_READ";
    case Error::raw_format:return "BAD_REGISTER_FORMAT";case Error::range:return "ADC_OUT_OF_RANGE";
    case Error::shunt:return "INVALID_SHUNT";
    } return "UNKNOWN";
}
struct Raw {
    bool read_ok=false, config_stable=false, temperature_ok=false;
    uint16_t manufacturer=0,device=0,config=0,adc=0,temperature=0;
    uint32_t shunt=0,bus=0;
};
struct Measurement {
    bool valid=false,temperature_valid=false;
    Error error=Error::i2c;
    uint16_t die=0;
    double voltage_v=0,current_a=0,power_w=0,shunt_v=0,temperature_c=0;
};
inline int32_t signed_bits(uint32_t n,unsigned bits) {
    return (n&(1UL<<(bits-1)))?int32_t(n)-int32_t(1UL<<bits):int32_t(n);
}
inline Measurement decode(const Raw &r,double shunt_ohm=0.0002) {
    Measurement m;
    if(!r.read_ok)return m;
    m.die=r.device>>4;
    if(r.manufacturer!=0x5449||(m.die!=0x228&&m.die!=0x238)){m.error=Error::device;return m;}
    if(!r.config_stable){m.error=Error::config_changed;return m;}
    unsigned mode=r.adc>>12;
    if(mode!=0xB&&mode!=0xF){m.error=Error::adc_mode;return m;}
    if(!isfinite(shunt_ohm)||shunt_ohm<=0){m.error=Error::shunt;return m;}
    bool small=(r.config&0x10)!=0;
    int32_t shunt_count;
    if(m.die==0x228) {
        if((r.shunt|r.bus)&0xff00000fU){m.error=Error::raw_format;return m;}
        shunt_count=signed_bits(r.shunt>>4,20);
        m.shunt_v=shunt_count*(small?78.125e-9:312.5e-9);
        m.voltage_v=(r.bus>>4)*195.3125e-6;
        if(shunt_count==-524288||shunt_count==524287){m.error=Error::range;return m;}
    } else {
        if((r.shunt|r.bus)&0xffff0000U){m.error=Error::raw_format;return m;}
        shunt_count=signed_bits(r.shunt,16);
        m.shunt_v=shunt_count*(small?1.25e-6:5e-6);
        m.voltage_v=r.bus*3.125e-3;
        if(shunt_count==-32768||shunt_count==32767){m.error=Error::range;return m;}
    }
    if(m.voltage_v>85.0){m.error=Error::range;return m;}
    m.current_a=m.shunt_v/shunt_ohm;m.power_w=m.voltage_v*m.current_a;
    m.temperature_valid=mode==0xF&&r.temperature_ok&&(m.die==0x228||!(r.temperature&15));
    if(m.temperature_valid)m.temperature_c=signed_bits(r.temperature,16)*0.0078125;
    m.valid=true;m.error=Error::none;return m;
}

}}  // namespace dsd::battery
struct BatteryVoltageThreshold {
    bool active = false;
    bool timing = false;
    uint32_t below_since = 0;

    void update(uint32_t now, int32_t mv, int32_t threshold)
    {
        if (mv <= 0) {
            active = false;
            timing = false;
        } else if (active) {
            if (mv >= threshold + 300) {
                active = false;
                timing = false;
            }
        } else if (mv > threshold) {
            timing = false;
        } else if (!timing) {
            timing = true;
            below_since = now;
        } else if (now - below_since >= 2000U) {
            active = true;
        }
    }
};
