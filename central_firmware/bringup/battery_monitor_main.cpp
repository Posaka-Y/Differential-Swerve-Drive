#include <Arduino.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include "monitor/battery_monitor.h"
#ifndef BATTERY_BUILD_TAG
#define BATTERY_BUILD_TAG 0U
#endif
using namespace dsd::battery;
constexpr uint8_t addresses[]={0x45,0x44};
constexpr double shunt_ohm=0.0002;
Channel channels[2];
uint8_t io_status[2]={},failed_reg[2]={};
uint32_t usb_dropped=0,usb_errors=0,selftest=0;
bool register_pointer_stop=false;
bool sampling=true;
char line[256];size_t used=0;bool discard=false;

static bool readRegister(unsigned i,uint8_t reg,unsigned bytes,uint32_t &value) {
    Wire.beginTransmission(addresses[i]);Wire.write(reg);
    uint8_t status=Wire.endTransmission(register_pointer_stop);
    if(status) {if(!io_status[i]){io_status[i]=status;failed_reg[i]=reg;}return false;}
    if(Wire.requestFrom(addresses[i],uint8_t(bytes))!=bytes) {
        while(Wire.available())Wire.read();
        if(!io_status[i]){io_status[i]=5;failed_reg[i]=reg;}return false;
    }
    value=0;while(bytes--)value=(value<<8)|uint8_t(Wire.read());return true;
}
static Raw acquire(unsigned i) {
    Raw r;uint32_t value=0;io_status[i]=0;failed_reg[i]=0;
    if(!readRegister(i,0x3e,2,value))return r;r.manufacturer=value;
    if(!readRegister(i,0x3f,2,value))return r;r.device=value;
    unsigned die=r.device>>4;
    if(r.manufacturer!=0x5449||(die!=0x228&&die!=0x238)) {
        r.read_ok=r.config_stable=true;return r;
    }
    if(!readRegister(i,0,2,value))return r;r.config=value;
    if(!readRegister(i,1,2,value))return r;r.adc=value;
    unsigned width=die==0x228?3:2;
    if(!readRegister(i,4,width,r.shunt)||!readRegister(i,5,width,r.bus))return r;
    if((r.adc>>12)==0xF) {
        r.temperature_ok=readRegister(i,6,2,value);
        if(r.temperature_ok)r.temperature=value;
    }
    uint32_t config_after=0,adc_after=0;
    if(!readRegister(i,0,2,config_after)||!readRegister(i,1,2,adc_after))return r;
    r.config_stable=r.config==config_after&&r.adc==adc_after;
    r.read_ok=true;return r;
}
static bool publish(const JsonDocument &doc) {
    if(!Serial)return false;
    static char buffer[4096];size_t n=measureJson(doc);
    if(n+1>=sizeof(buffer)||Serial.availableForWrite()<int(n+1)){++usb_dropped;return false;}
    serializeJson(doc,buffer,sizeof(buffer));Serial.write(buffer,n);Serial.write('\n');return true;
}
static void common(JsonDocument &doc,const char *type,const char *request=nullptr) {
    doc["v"]=1;doc["type"]=type;doc["fw"]="central-battery-monitor-0.1.0-dev.4";
    char tag[9];snprintf(tag,sizeof(tag),"%08lx",(unsigned long)BATTERY_BUILD_TAG);doc["build"]=tag;
    doc["motor_en"]=digitalRead(2);doc["output_permitted"]=false;
    if(request)doc["request"]=request;
}
static void hello(const char *request) {
    JsonDocument doc;common(doc,"hello",request);
    doc["protocol"]="host-usb/1-battery";doc["purpose"]="battery_inputs_before_ideal_diodes";
    doc["can_enabled"]=false;doc["selftest"]=selftest;
    doc["sda_pin"]=18;doc["scl_pin"]=19;doc["i2c_clock_hz"]=100000;
    doc["sample_period_ms"]=200;doc["freshness_ms"]=1000;doc["shunt_ohm"]=shunt_ohm;
    doc["calibrated"]=false;doc["thresholds_configured"]=false;doc["soc_supported"]=false;
    doc["sample_sync"]=false;doc["adc_update_tracked"]=false;
    JsonArray a=doc["addresses"].to<JsonArray>();for(auto address:addresses)a.add(address);
    publish(doc);
}
static void state(const char *request=nullptr) {
    JsonDocument doc;common(doc,"battery_state",request);uint32_t now=millis();
    doc["ms"]=now;doc["selftest"]=selftest;doc["can_enabled"]=false;
    doc["sampling"]=sampling;
    doc["usb_dropped"]=usb_dropped;doc["usb_errors"]=usb_errors;
    JsonArray a=doc["sensors"].to<JsonArray>();
    for(unsigned i=0;i<2;++i) {
        const auto &c=channels[i];const auto &m=c.sample;bool valid=c.fresh(now)&&!selftest;
        JsonObject o=a.add<JsonObject>();o["address"]=addresses[i];
        o["device"]=m.die==0x228?"INA228":m.die==0x238?"INA238":"unknown";
        o["valid"]=valid;o["status"]=selftest?"SELFTEST_FAILED":!c.seen?"NOT_SAMPLED":
            !m.valid?error_name(m.error):!valid?"STALE":"OK";
        o["sequence"]=c.attempts;if(c.seen)o["read_age_ms"]=uint32_t(now-c.at_ms);else o["read_age_ms"]=nullptr;
        o["i2c_status"]=io_status[i];o["failed_register"]=failed_reg[i];
        o["voltage_v"]=nullptr;o["current_a"]=nullptr;o["power_w"]=nullptr;o["temperature_c"]=nullptr;
        if(valid) {
            o["voltage_v"]=m.voltage_v;o["current_a"]=m.current_a;o["power_w"]=m.power_w;
            if(m.temperature_valid)o["temperature_c"]=m.temperature_c;
        }
        o["good_reads"]=c.good;o["bad_reads"]=c.bad;o["consecutive_bad"]=c.consecutive_bad;
        o["net_mah"]=c.net_mah;o["net_wh"]=c.net_wh;
        o["integrated_ms"]=c.integrated_ms;o["unobserved_ms"]=c.unobserved_ms;
        o["min_voltage_v"]=nullptr;o["max_voltage_v"]=nullptr;o["max_abs_current_a"]=nullptr;
        if(c.have_valid){o["min_voltage_v"]=c.min_v;o["max_voltage_v"]=c.max_v;o["max_abs_current_a"]=c.max_abs_a;}
        o["battery_percent"]=nullptr;o["low_voltage"]=nullptr;
    }
    publish(doc);
}
static void raw(const char *request,bool pointer_stop=false) {
    JsonDocument doc;common(doc,"battery_raw",request);
    doc["pointer_stop"]=pointer_stop;register_pointer_stop=pointer_stop;
    JsonArray a=doc["sensors"].to<JsonArray>();
    for(unsigned i=0;i<2;++i) {
        Raw r=pointer_stop?acquire(i):channels[i].raw;
        JsonObject o=a.add<JsonObject>();o["address"]=addresses[i];o["read_ok"]=r.read_ok;
        o["manufacturer_id"]=r.manufacturer;o["device_id"]=r.device;
        o["config_raw"]=r.config;o["adc_config_raw"]=r.adc;
        o["shunt_raw"]=r.shunt;o["bus_raw"]=r.bus;
        o["temperature_raw"]=r.temperature;o["temperature_ok"]=r.temperature_ok;
        o["config_stable"]=r.config_stable;
        o["i2c_status"]=io_status[i];o["failed_register"]=failed_reg[i];
    }
    register_pointer_stop=false;
    publish(doc);
}
static void probe(const char *request) {
    JsonDocument doc;common(doc,"i2c_probe",request);
    JsonArray a=doc["results"].to<JsonArray>();
    for(auto address:addresses) {
        Wire.beginTransmission(address);uint8_t status=Wire.endTransmission();
        JsonObject o=a.add<JsonObject>();o["address"]=address;o["status"]=status;o["ack"]=status==0;
    }
    publish(doc);
}
static void fail(const char *request,const char *code) {
    ++usb_errors;JsonDocument doc;common(doc,"error",request);doc["code"]=code;publish(doc);
}
static bool validRequest(const char *r) {
    if(!r||strlen(r)!=16)return false;
    for(unsigned i=0;i<16;++i)if(!((r[i]>='0'&&r[i]<='9')||(r[i]>='a'&&r[i]<='f')))return false;
    return true;
}
static void receive() {
    JsonDocument doc;auto err=deserializeJson(doc,line,used,DeserializationOption::NestingLimit(2));
    if(err||!doc.is<JsonObject>()){fail(nullptr,"BAD_JSON");return;}
    const char *request=doc["request"],*type=doc["type"];
    if(!validRequest(request)||!doc["v"].is<unsigned>()||doc["v"].as<unsigned>()!=1||!type){fail(nullptr,"BAD_REQUEST");return;}
    for(JsonPairConst p:doc.as<JsonObjectConst>())
        if(strcmp(p.key().c_str(),"v")&&strcmp(p.key().c_str(),"type")&&strcmp(p.key().c_str(),"request")){fail(request,"UNKNOWN_FIELD");return;}
    if(!strcmp(type,"hello"))hello(request);
    else if(!strcmp(type,"snapshot"))state(request);
    else if(!strcmp(type,"raw"))raw(request);
    else if(!strcmp(type,"raw_stop"))raw(request,true);
    else if(!strcmp(type,"probe"))probe(request);
    else if(!strcmp(type,"pause")){sampling=false;state(request);}
    else if(!strcmp(type,"resume")){sampling=true;state(request);}
    else if(!strcmp(type,"read44")||!strcmp(type,"read45")) {
        unsigned i=!strcmp(type,"read44")?1:0;
        channels[i].update(acquire(i),millis(),shunt_ohm);raw(request);
    }
    else fail(request,"MONITOR_ONLY");
}
void setup() {
    digitalWrite(2,LOW);pinMode(2,OUTPUT);digitalWrite(8,LOW);pinMode(8,OUTPUT);
    Serial.begin(115200);Wire.begin();Wire.setClock(100000);
    Raw r;r.read_ok=r.config_stable=true;r.manufacturer=0x5449;r.device=0x2281;
    r.adc=0xFB68;r.shunt=6400U<<4;r.bus=122880U<<4;
    auto m=decode(r);selftest=(!m.valid||fabs(m.voltage_v-24)>1e-8||fabs(m.current_a-10)>1e-8)?1:0;
}
void loop() {
    digitalWrite(2,LOW);digitalWrite(8,LOW);
    for(unsigned i=0;i<256&&Serial.available();++i) {
        char c=Serial.read();
        if(c=='\n') {if(!discard&&used)receive();used=0;discard=false;continue;}
        if(discard)continue;
        if(!c||used==sizeof(line)){used=0;discard=true;fail(nullptr,"BAD_LINE");continue;}
        line[used++]=c;
    }
    static uint32_t sampled=millis()-200U;uint32_t now=millis();
    if(sampling&&now-sampled>=200) {
        sampled=now;
        for(unsigned i=0;i<2;++i)channels[i].update(acquire(i),millis(),shunt_ohm);
    }
    static uint32_t reported=0;
    if(now-reported>=200){reported=now;state();}
}
