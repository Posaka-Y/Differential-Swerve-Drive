// USB/CAN diagnosis. Optional bounded coil bench; never a motion TX API.
#include <Arduino.h>
#include <Wire.h>
#include <EEPROM.h>
#include <ArduinoJson.h>
#include <FlexCAN_T4.h>
#include <math.h>
#include "protocol/monitor_codec.h"
#include "control/coil_bench.h"
#include "control/jig_calibration.h"
#include "control/fault_input.h"
#include "control/led_safety_link.h"
#ifndef MONITOR_COIL_BENCH
#define MONITOR_COIL_BENCH 0
#endif
#ifndef MONITOR_ODOM_ONLY
#define MONITOR_ODOM_ONLY 0
#endif
#if MONITOR_ODOM_ONLY && MONITOR_COIL_BENCH
#error ODOM-only monitor cannot enable coil bench
#endif

using namespace dsd::monitor;
#ifndef MONITOR_BUILD_TAG
#define MONITOR_BUILD_TAG 0U
#endif
#ifndef MONITOR_SENSOR_BUS
#define MONITOR_SENSOR_BUS 1
#endif
#if MONITOR_SENSOR_BUS == 2
#define MONITOR_SENSOR_DEVICE CAN2
#elif MONITOR_SENSOR_BUS == 1
#define MONITOR_SENSOR_DEVICE CAN1
#else
#error Unsupported monitor sensor CAN bus
#endif
FlexCAN_T4FD<CAN3,RX_SIZE_256,TX_SIZE_16> drives;
FlexCAN_T4<MONITOR_SENSOR_DEVICE,RX_SIZE_256,TX_SIZE_16> odom;
struct Drive {
    Freshness stream;
    uint8_t data[64]={};
    uint32_t tag=0,tag_at=0;
    uint32_t rx_count=0,rx_at=0,rx_seq=0,rx_max_gap=0;
    bool tag_seen=false;
    uint64_t calibration_boot=0;uint32_t boot_at=0;
    uint16_t calibration_raw=65535;uint8_t calibration_flags=0;
} units[3];
constexpr uint32_t sensor_ids[]={0x304,0x314,0x324,0x344,0x354};
constexpr uint8_t sensor_kinds[]={1,2,3,5,6};
constexpr uint8_t sensor_sizes[]={32,32,16,24,24};
struct Sensor {SensorAssembly assembly;Freshness stream;uint8_t block[68]={};} sensors[5];
bool fd_ready=false;
char build_tag[9]="00000000";
uint32_t selftest_bits=0,bad_fd=0,bad_classic=0,can_overrun=0,tx_failed=0;
uint32_t usb_dropped=0,usb_errors=0,probe_count=0,source_opens=0,sub_sequence=0;
uint32_t monitor_generation=1;
uint32_t odom_tag=0,odom_ident_at=0;bool odom_ident_seen=false;
char line[769];unsigned used=0;bool discard=false;uint32_t frame_at=0;
uint64_t probe_source=0,probe_token=0,probe_sequence=0;
uint32_t probe_at=0;bool probe_open=false,probe_seen=false;
double probe_vx=0,probe_vy=0,probe_w=0;
bool probe_neutral=false,probe_r1=false,probe_options=false,probe_circle=false;

JigCalibration calibration;
uint64_t calibration_epoch=0,calibration_request=0;
uint16_t calibration_zero=65535,calibration_sequence=0;
uint8_t calibration_result=255,calibration_result_flags=0;
// EEPROM bytes 0..31 reserved for two boot-generation records. No per-command writes.
static void initCalibrationEpoch() {
    struct Record {uint64_t value,inverse;} slots[2],verify;
    EEPROM.get(0,slots[0]);EEPROM.get(16,slots[1]);
    uint64_t latest=0;int index=-1;bool erased=true;
    for(int i=0;i<2;++i){
        if(slots[i].value!=UINT64_MAX||slots[i].inverse!=UINT64_MAX)erased=false;
        if(slots[i].value&&slots[i].value!=UINT64_MAX&&slots[i].inverse==~slots[i].value&&slots[i].value>latest){latest=slots[i].value;index=i;}
    }
    if((index<0&&!erased)||latest>=UINT64_MAX-1)return;
    Record next{latest+1,~(latest+1)};int address=index==0?16:0;
    EEPROM.put(address,next);EEPROM.get(address,verify);
    if(verify.value==next.value&&verify.inverse==next.inverse)calibration_epoch=next.value;
}
CoilBench coil_gate(150,300000);
LedSafetyLink led_safety;
volatile bool estop_irq=false;
volatile uint32_t usb_fault_fall_us=0,usb_fault_width_us=0,usb_fault_edges=0,usb_fault_max_width_us=0;
volatile bool usb_fault_low=false;
static void usbFaultInterrupt() {
    uint32_t now=micros();
    if(digitalRead(9)==LOW){usb_fault_fall_us=now;usb_fault_low=true;++usb_fault_edges;}
    else if(usb_fault_low){usb_fault_width_us=now-usb_fault_fall_us;if(usb_fault_width_us>usb_fault_max_width_us)usb_fault_max_width_us=usb_fault_width_us;usb_fault_low=false;}
}
bool coil_arm=false,coil_stop=false;
uint64_t coil_request=0;
uint8_t coil_fault_bits=0;uint32_t coil_fault_at=0;
static void estopInterrupt() {
    if(digitalRead(3)==HIGH) {digitalWrite(2,LOW);digitalWrite(8,LOW);estop_irq=true;}
}
static void updateSafety(uint32_t now) {
    noInterrupts();bool trip=estop_irq;estop_irq=false;interrupts();
    bool loop_ok=digitalRead(3)==LOW&&!trip;
    bool was_active=coil_gate.active;
    bool usb_fault=usb_fault_qualified(usb_fault_low,micros(),usb_fault_fall_us,usb_fault_max_width_us);
    uint8_t faults=(usb_fault?1:0)|(digitalRead(32)==LOW?2:0)|(selftest_bits?4:0);
    if(was_active&&faults&&!coil_fault_bits){coil_fault_bits=faults;coil_fault_at=now;}
    bool enabled=coil_gate.update(now,loop_ok,bool(Serial),faults==0,MONITOR_COIL_BENCH&&coil_arm&&!calibration.locked,coil_stop);
    coil_arm=false;coil_stop=false;
    led_safety.observe(loop_ok,!was_active&&enabled,was_active&&!enabled);
    noInterrupts();
    bool permit=MONITOR_COIL_BENCH&&enabled&&!estop_irq&&digitalRead(3)==LOW;
    digitalWrite(2,permit?HIGH:LOW);digitalWrite(8,permit?HIGH:LOW);
    interrupts();
}
static void updateLedSafety(uint32_t now) {
#ifdef MONITOR_LED_DISABLED
    return; // Calibration diagnostic: no LED ownership on the sensor bus.
#endif
    LedSafetyLink::Frame frame;
    if(!led_safety.next(now,frame))return;
    if(FLEXCAN_get_code(FLEXCANb_MBn_CS(MONITOR_SENSOR_DEVICE,9))!=FLEXCAN_MB_CODE_TX_INACTIVE)return;
    CAN_message_t tx{};tx.id=frame.id;tx.len=8;memcpy(tx.buf,frame.data,8);
    if(odom.write(MB9,tx))led_safety.sent(now,frame);
}

static void hex64(uint64_t value,char out[17]) {snprintf(out,17,"%08lx%08lx",(unsigned long)(value>>32),(unsigned long)uint32_t(value));}
static void hex32(uint32_t value,char out[9]) {snprintf(out,9,"%08lx",(unsigned long)value);}
static void put64(JsonObject out,const char *key,uint64_t value) {char text[17];hex64(value,text);out[key]=text;}
static void publish(const JsonDocument &doc) {
    if(!Serial)return;
    char output[1536];const size_t n=measureJson(doc);
    if(n+1>=sizeof(output)||Serial.availableForWrite()<int(n+1)) {++usb_dropped;return;}
    serializeJson(doc,output,sizeof(output));output[n]='\n';Serial.write((const uint8_t*)output,n+1);
}
static void reply(const char *type,const char *request,const char *code) {
    JsonDocument doc;doc["v"]=1;doc["type"]=type;doc["request"]=request;
    doc["code"]=code;doc["motor_en"]=digitalRead(2);doc["output_permitted"]=false;publish(doc);
}
static void fail(const char *request,const char *code) {++usb_errors;reply("error",request,code);}
static bool parseHex(JsonVariantConst value,uint64_t &out) {
    if(!value.is<const char*>())return false;
    JsonString s=value.as<JsonString>();if(s.size()!=16)return false;
    out=0;
    for(unsigned i=0;i<16;++i) {char c=s.c_str()[i];unsigned n;
        if(c>='0'&&c<='9')n=c-'0';else if(c>='a'&&c<='f')n=c-'a'+10;else return false;
        out=(out<<4)|n;
    }return out!=0;
}
static bool fields(JsonObjectConst object,const char *const *allowed,unsigned n) {
    for(JsonPairConst p:object) {bool ok=false;
        for(unsigned i=0;i<n;++i)if(!strcmp(p.key().c_str(),allowed[i]))ok=true;
        if(!ok)return false;
    }return true;
}
struct Reader {
    const char *s;size_t size,pos=0;
    int read(){return pos<size?(uint8_t)s[pos++]:-1;}
    size_t readBytes(char *out,size_t n){size_t count=0;while(count<n&&pos<size)out[count++]=s[pos++];return count;}
};
// Register-pointer writes only; never write sensor configuration or calibration.
static bool readPowerRegister(uint8_t reg,uint8_t bytes,uint32_t &value) {
    Wire.beginTransmission(0x45);Wire.write(reg);
    if(Wire.endTransmission(false)!=0)return false;
    if(Wire.requestFrom(uint8_t(0x45),bytes)!=bytes)return false;
    value=0;while(bytes--)value=(value<<8)|Wire.read();return true;
}
static bool calibrationSafe() {
    return calibration_epoch&&bool(Serial)&&fd_ready&&!selftest_bits&&!coil_gate.active&&
        !coil_arm&&digitalRead(2)==LOW&&digitalRead(8)==LOW;
}
static bool calibrationTarget(unsigned id,uint64_t boot,uint32_t now) {
    if(id<1||id>3)return false;
    const auto &u=units[id-1];
    return u.calibration_boot==boot&&boot&&now-u.boot_at<300&&u.tag_seen&&
        now-u.tag_at<300&&(u.calibration_flags&5)==5&&u.rx_count&&now-u.rx_at<50&&u.stream.fresh()&&now-u.stream.at<50&&
        u.stream.sequence==u.rx_seq&&
        u64(u.data+16)==boot&&!(u16(u.data+56)&1);
}
static bool sendCalibration(unsigned id,bool commit,uint64_t boot) {
    if(MONITOR_ODOM_ONLY)return false;
    // Do not enqueue Flash requests behind subscriptions; reject a busy mailbox.
    CANFD_message_t tx{};tx.id=(commit?0x6c0:0x6b0)+id;tx.edl=true;tx.brs=true;tx.len=8;tx.seq=true;
    sensor_put64(tx.buf,boot);return drives.write(MB13,tx);
}
static void emitCalibration(const char *request,unsigned id) {
    JsonDocument out;out["v"]=1;out["type"]="calibration_status";out["request"]=request;
    out["unit_id"]=id;put64(out.as<JsonObject>(),"central_boot",calibration_epoch);
    const auto &u=units[id-1];put64(out.as<JsonObject>(),"node_boot",u.calibration_boot);
    out["ready"]=calibrationSafe()&&calibrationTarget(id,u.calibration_boot,millis());
    out["raw"]=u.calibration_raw;out["info_flags"]=u.calibration_flags;
    out["phase"]=(unsigned)calibration.phase;out["active_unit"]=calibration.unit;
    put64(out.as<JsonObject>(),"arm_request",calibration.token);
    out["result"]=calibration_result;out["result_flags"]=calibration_result_flags;
    out["saved_zero"]=calibration_zero;out["calibration_sequence"]=calibration_sequence;
    out["power_locked"]=calibration.locked;out["motor_en"]=digitalRead(2);publish(out);
}
static void receiveLine(uint32_t now) {
    JsonDocument doc;Reader reader{line,used,0};
    auto err=deserializeJson(doc,reader,DeserializationOption::NestingLimit(3));
    if(err||!doc.is<JsonObject>()) {fail(nullptr,"BAD_JSON");return;}
    while(reader.pos<reader.size) {char c=reader.s[reader.pos++];if(c!=' '&&c!='\t'&&c!='\r'){fail(nullptr,"TRAILING_DATA");return;}}
    uint64_t request_number;
    if(!parseHex(doc["request"],request_number)){fail(nullptr,"BAD_REQUEST");return;}
    const char *request=doc["request"];
    if(!doc["v"].is<unsigned>()||doc["v"].as<unsigned>()!=1){fail(request,"BAD_VERSION");return;}
    if(!doc["type"].is<const char*>()){fail(request,"BAD_TYPE");return;}
    JsonString kind=doc["type"].as<JsonString>();if(kind.size()!=strlen(kind.c_str())){fail(request,"BAD_TYPE");return;}
    const char *type=kind.c_str();
    if(MONITOR_ODOM_ONLY&&strcmp(type,"hello")&&strcmp(type,"monitor_reset")&&strcmp(type,"stop")) {
        fail(request,"ODOM_MONITOR_ONLY");return;
    }
    const char *const basic[]={"v","type","request"};
    if(!strcmp(type,"hello")) {
        if(!fields(doc.as<JsonObjectConst>(),basic,3)){fail(request,"UNKNOWN_FIELD");return;}
        JsonDocument out;out["v"]=1;out["type"]="hello";out["request"]=request;
        out["protocol"]="host-usb/1-monitor";out["fw"]="central-usb-monitor-0.1.0-dev.21";
        out["build"]=build_tag;out["purpose"]=MONITOR_COIL_BENCH?"coil_only_bench":"output_disabled";out["coil_bench_capable"]=bool(MONITOR_COIL_BENCH);
        out["calibration_capable"]=calibration_epoch!=0;
        out["odom_only"]=bool(MONITOR_ODOM_ONLY);
        out["motion_capable"]=false;out["max_line_bytes"]=768;out["input_timeout_ms"]=150;
        out["source"]="diagnostic_probe";out["motor_en"]=digitalRead(2);out["selftest"]=selftest_bits;
        out["sensor_can"]=MONITOR_SENSOR_BUS;out["monitor_generation"]=monitor_generation;
        publish(out);return;
    }
    if(!strcmp(type,"calibration_status")||!strcmp(type,"calibration_arm")||!strcmp(type,"calibration_commit")) {
        const char *const allowed[]={"v","type","request","unit_id","central_boot","node_boot","arm_request","jig_fixed","motor_power_off"};
        if(!fields(doc.as<JsonObjectConst>(),allowed,9)||!doc["unit_id"].is<unsigned>()) {fail(request,"BAD_CALIBRATION_FIELDS");return;}
        unsigned id=doc["unit_id"];if(id<1||id>3){fail(request,"BAD_UNIT");return;}
        if(!strcmp(type,"calibration_status")){emitCalibration(request,id);return;}
        uint64_t epoch,boot;
        if(!parseHex(doc["central_boot"],epoch)||epoch!=calibration_epoch||
           !parseHex(doc["node_boot"],boot)||!doc["jig_fixed"].is<bool>()||!doc["jig_fixed"].as<bool>()||
           !doc["motor_power_off"].is<bool>()||!doc["motor_power_off"].as<bool>()) {fail(request,"CALIBRATION_CONFIRMATION_REQUIRED");return;}
        if(request_number<=calibration_request){fail(request,"OLD_CALIBRATION_REQUEST");return;}
        calibration_request=request_number;
        bool safe=calibrationSafe()&&calibrationTarget(id,boot,now);
        bool commit=!strcmp(type,"calibration_commit");uint64_t armRequest=0;
        if(commit&&!parseHex(doc["arm_request"],armRequest)){fail(request,"BAD_ARM_REQUEST");return;}
        bool accepted=commit?calibration.commit(now,id,boot,armRequest,safe):calibration.arm(now,id,boot,request_number,safe);
        if(!accepted){fail(request,"CALIBRATION_NOT_READY");return;}
        if(!commit){calibration_result=255;calibration_result_flags=0;calibration_zero=65535;calibration_sequence=0;}
        if(!sendCalibration(id,commit,boot)){calibration.cancel();fail(request,"CALIBRATION_TX_FAILED");return;}
        reply("ack",request,commit?"CALIBRATION_COMMIT_SENT":"CALIBRATION_ARM_SENT");return;
    }
    if(!strcmp(type,"coil_heartbeat")||!strcmp(type,"coil_arm")||!strcmp(type,"coil_stop")) {
        if(!MONITOR_COIL_BENCH){fail(request,"OUTPUT_DISABLED");return;}
        if(calibration.locked){fail(request,"CALIBRATION_POWER_LOCKED");return;}
        if(!fields(doc.as<JsonObjectConst>(),basic,3)){fail(request,"UNKNOWN_FIELD");return;}
        if(request_number<=coil_request){fail(request,"OLD_COIL_REQUEST");return;}
        coil_request=request_number;
        if(!strcmp(type,"coil_heartbeat"))coil_gate.heartbeat(now);
        else if(!strcmp(type,"coil_arm"))coil_arm=true;
        else coil_stop=true;
        updateSafety(millis());
        reply("ack",request,coil_gate.active?"COIL_ACTIVE":"COIL_OFF");return;
    }
    if(!strcmp(type,"led_probe")||!strcmp(type,"led_estop_display")) {
        fail(request,"AUTOMATIC_LED_OWNER");return;
    }
    if(!strcmp(type,"power_read")) {
        if(!fields(doc.as<JsonObjectConst>(),basic,3)){fail(request,"UNKNOWN_FIELD");return;}
        JsonDocument out;out["v"]=1;out["type"]="power_read";out["request"]=request;
        out["address"]=0x45;out["motor_en"]=digitalRead(2);out["output_permitted"]=false;
        uint32_t manufacturer=0,device=0,config=0,adc=0,shunt=0,bus=0;
        bool ok=readPowerRegister(0x3e,2,manufacturer)&&readPowerRegister(0x3f,2,device);
        uint16_t die=device>>4;bool known=manufacturer==0x5449&&(die==0x228||die==0x238);
        out["manufacturer_id"]=manufacturer;out["device_id"]=device;
        if(ok&&known)ok=readPowerRegister(0,2,config)&&readPowerRegister(1,2,adc)&&
            readPowerRegister(4,die==0x228?3:2,shunt)&&readPowerRegister(5,die==0x228?3:2,bus);
        out["read_ok"]=ok&&known;out["known_device"]=known;out["config_raw"]=config;
        out["adc_config_raw"]=adc;out["shunt_raw"]=shunt;out["bus_raw"]=bus;
        out["sample_ms"]=millis();publish(out);return;
    }
    if(!strcmp(type,"i2c_probe")) {
        if(!fields(doc.as<JsonObjectConst>(),basic,3)){fail(request,"UNKNOWN_FIELD");return;}
        // Address-only transactions: no sensor register/configuration writes.
        JsonDocument out;out["v"]=1;out["type"]="i2c_probe";out["request"]=request;
        out["bus"]=0;out["sda_pin"]=18;out["scl_pin"]=19;out["clock_hz"]=100000;
        out["motor_en"]=digitalRead(2);out["output_permitted"]=false;
        JsonArray results=out["results"].to<JsonArray>();
        for(uint8_t address:{0x45,0x44,0x41}) {
            Wire.beginTransmission(address);uint8_t status=Wire.endTransmission();
            JsonObject result=results.add<JsonObject>();result["address"]=address;
            result["status"]=status;result["ack"]=status==0;
        }
        publish(out);return;
    }
    if(!strcmp(type,"monitor_reset")) {
        const char *const allowed[]={"v","type","request","subscription_after"};
        if(!fields(doc.as<JsonObjectConst>(),allowed,4)){fail(request,"UNKNOWN_FIELD");return;}
        if(!doc["subscription_after"].isNull()) {
            if(!doc["subscription_after"].is<uint32_t>()||doc["subscription_after"].as<uint32_t>()<sub_sequence||
               doc["subscription_after"].as<uint32_t>()>0xffffff00U){fail(request,"BAD_SUBSCRIPTION_COUNTER");return;}
            sub_sequence=doc["subscription_after"];
        }
        if(monitor_generation==UINT32_MAX){fail(request,"GENERATION_EXHAUSTED");return;}
        calibration.cancel();++monitor_generation;
        for(auto &unit:units)unit=Drive();for(auto &sensor:sensors)sensor=Sensor();
        odom_ident_seen=false;probe_open=false;
        reply("ack",request,"MONITOR_RESET");return;
    }
    if(!strcmp(type,"probe_open")) {
        const char *const allowed[]={"v","type","request","source_boot"};uint64_t source;
        if(!fields(doc.as<JsonObjectConst>(),allowed,4)||!parseHex(doc["source_boot"],source)) {fail(request,"BAD_SOURCE");return;}
        if(probe_token==UINT64_MAX){fail(request,"TOKEN_EXHAUSTED");return;}
        ++probe_token;++source_opens;probe_source=source;probe_sequence=0;probe_seen=false;probe_open=true;
        JsonDocument out;out["v"]=1;out["type"]="probe_open";out["request"]=request;
        put64(out.as<JsonObject>(),"probe_token",probe_token);
        out["probe_only"]=true;out["motor_en"]=digitalRead(2);publish(out);return;
    }
    if(!strcmp(type,"input_probe")) {
        const char *const allowed[]={"v","type","request","source_boot","probe_token","seq","age_ms","connected","r1","options","circle","neutral","vx_mps","vy_mps","omega_rad_s"};
        uint64_t source,token,seq;
        if(!fields(doc.as<JsonObjectConst>(),allowed,15)||!parseHex(doc["source_boot"],source)||
           !parseHex(doc["probe_token"],token)||!parseHex(doc["seq"],seq)) {fail(request,"BAD_FIELDS");return;}
        if(!probe_open||source!=probe_source||token!=probe_token){fail(request,"STALE_SOURCE");return;}
        if(seq<=probe_sequence){fail(request,"REPLAY");return;}
        if(!doc["age_ms"].is<uint32_t>()){fail(request,"BAD_AGE");return;}
        const uint32_t age=doc["age_ms"];
        for(const char *key:{"connected","r1","options","circle","neutral"})if(!doc[key].is<bool>()){fail(request,"BAD_BOOL");return;}
        for(const char *key:{"vx_mps","vy_mps","omega_rad_s"})if(!doc[key].is<double>()||!isfinite(doc[key].as<double>())){fail(request,"BAD_NUMBER");return;}
        const double vx=doc["vx_mps"],vy=doc["vy_mps"],w=doc["omega_rad_s"];
        if(fabs(vx)>1.5||fabs(vy)>1.5||fabs(w)>4.0){fail(request,"OUT_OF_RANGE");return;}
        if((doc["neutral"].as<bool>()||!doc["r1"].as<bool>())&&(vx!=0||vy!=0||w!=0)){fail(request,"INCONSISTENT_INPUT");return;}
        if(age>=150||!doc["connected"].as<bool>()){probe_open=false;fail(request,"INPUT_EXPIRED");return;}
        probe_sequence=seq;
        probe_at=now-age;probe_seen=true;++probe_count;
        probe_vx=vx;probe_vy=vy;probe_w=w;probe_r1=doc["r1"];probe_options=doc["options"];
        probe_circle=doc["circle"];probe_neutral=doc["neutral"];
        reply("ack",request,"PROBE_ACCEPTED");return;
    }
    if(!strcmp(type,"stop")) {calibration.cancel();probe_open=false;coil_stop=true;updateSafety(millis());reply("ack",request,"ALREADY_OUTPUT_DISABLED");return;}
    if(!strcmp(type,"input")||!strcmp(type,"start")||!strcmp(type,"config")||!strcmp(type,"mode")) {fail(request,"OUTPUT_DISABLED");return;}
    fail(request,"UNKNOWN_TYPE");
}
static void pollUsb(uint32_t now) {
    if(probe_open&&probe_seen&&now-probe_at>=150)probe_open=false;
    if(used&&now-frame_at>=100) {used=0;discard=true;fail(nullptr,"LINE_TIMEOUT");}
    for(unsigned n=0;n<256&&Serial.available();++n) {
        const int c=Serial.read();if(c<0)break;
        if(c=='\n') {if(!discard&&used)receiveLine(now);used=0;discard=false;continue;}
        if(discard)continue;
        if(!used)frame_at=now;
        if(c==0||used==768) {used=0;discard=true;fail(nullptr,c==0?"BAD_CHARACTER":"LINE_TOO_LONG");continue;}
        line[used++]=(char)c;
    }
    if(probe_open&&probe_seen&&now-probe_at>=150)probe_open=false;
}
static void subscribe(uint32_t now) {
    static uint32_t last_drive=0,last_odom=0;static unsigned next_drive=0;
    if(!Serial||selftest_bits||sub_sequence==UINT32_MAX)return;
    if(fd_ready&&now-last_drive>=30) {
        last_drive=now;CANFD_message_t tx{};tx.id=0x6a1+next_drive;tx.edl=true;tx.brs=true;tx.len=8;
        // FlexCAN's mailbox write otherwise waits up to 100ms for a busy TX.
        tx.seq=true;memcpy(tx.buf,"JG1\1",4);sensor_put32(tx.buf+4,++sub_sequence);
        if(!drives.write(MB13,tx))++tx_failed;
        next_drive=(next_drive+1)%3;
    }
    if(now-last_odom>=100&&sub_sequence!=UINT32_MAX) {
        last_odom=now;CAN_message_t tx{};tx.id=0x6b4;tx.len=8;
        memcpy(tx.buf,"OD2\1",4);sensor_put32(tx.buf+4,++sub_sequence);
        // Avoid accumulating stale subscriptions in the library TX queue.
        if(FLEXCAN_get_code(FLEXCANb_MBn_CS(MONITOR_SENSOR_DEVICE,8))!=FLEXCAN_MB_CODE_TX_INACTIVE||
           !odom.write(MB8,tx))++tx_failed;
    }
}
struct CanCensus {uint32_t id=0,count=0;uint8_t len=0;bool fd=false,brs=false;uint8_t first[8]={};};
CanCensus can_census[16];unsigned census_used=0;uint32_t census_overflow=0,unknown_fd=0;
static void census(const CANFD_message_t &f) {
    unsigned i=0;for(;i<census_used;++i)if(can_census[i].id==f.id)break;
    if(i==census_used){if(census_used==16){++census_overflow;return;}++census_used;can_census[i].id=f.id;}
    auto &entry=can_census[i];++entry.count;entry.len=f.len;entry.fd=f.edl;entry.brs=f.brs;
    memcpy(entry.first,f.buf,f.len<8?f.len:8);
}
static void emitCensus() {
    for(unsigned page=0;page<(census_used+7)/8;++page) {
    JsonDocument doc;doc["offset"]=page*8;doc["v"]=1;doc["type"]="can3_census";doc["overflow"]=census_overflow;
    JsonArray entries=doc["ids"].to<JsonArray>();
    for(unsigned i=page*8;i<census_used&&i<page*8+8;++i){const auto &e=can_census[i];JsonObject x=entries.add<JsonObject>();
        x["id"]=e.id;x["count"]=e.count;x["len"]=e.len;x["fd"]=e.fd;x["brs"]=e.brs;
        char bytes[17];for(unsigned j=0;j<8;++j)snprintf(bytes+j*2,3,"%02x",e.first[j]);x["first8_hex"]=bytes;}
    publish(doc);
    }
}
static void onDrive(const CANFD_message_t &fd) {
        census(fd);
        const uint32_t now=millis();
        if(fd.flags.overrun){++can_overrun;return;}
        if(fd.flags.extended||!fd.edl||!fd.brs){++bad_fd;return;}
        if(fd.id>=0x2b1&&fd.id<=0x2b3&&fd.len==64) {
            Drive &unit=units[fd.id-0x2b1];
            if(calibration.unit==fd.id-0x2b0&&u64(fd.buf+16)!=calibration.boot)calibration.cancel();
            if(unit.rx_count&&now-unit.rx_at>unit.rx_max_gap)unit.rx_max_gap=now-unit.rx_at;
            ++unit.rx_count;unit.rx_at=now;unit.rx_seq=u32(fd.buf+24);
            if(unit.stream.accept(u64(fd.buf+16),u32(fd.buf+24),now))memcpy(unit.data,fd.buf,64);
        } else if(fd.id>=0x6d1&&fd.id<=0x6d3&&fd.len==8) {
            unsigned i=fd.id-0x6d1;if(fd.buf[6]!=i+1){++bad_fd;return;}
            units[i].tag=u32(fd.buf);units[i].tag_at=now;units[i].tag_seen=true;
            units[i].calibration_raw=u16(fd.buf+4);units[i].calibration_flags=fd.buf[7];
        } else if(fd.id>=0x6e1&&fd.id<=0x6e3&&fd.len==8) {
            auto &u=units[fd.id-0x6e1];uint64_t boot=u64(fd.buf);
            if(calibration.unit==fd.id-0x6e0&&calibration.boot!=boot)calibration.cancel();
            u.calibration_boot=boot;u.boot_at=now;
        } else if(fd.id>=0x6f1&&fd.id<=0x6f3&&fd.len==8) {
            unsigned id=fd.id-0x6f0;
            if(id==calibration.unit){
                calibration_zero=u16(fd.buf);calibration_result_flags=fd.buf[4];
                calibration_result=fd.buf[5];calibration_sequence=u16(fd.buf+6);
                calibration.result(id,fd.buf[4],fd.buf[5]);
            }
        } else ++unknown_fd;
}
static void onSensor(const CAN_message_t &frame) {
        const uint32_t now=millis();
        if(frame.flags.overrun){++can_overrun;return;}
        if(frame.flags.extended||frame.flags.remote||frame.len!=8){++bad_classic;return;}
        if(frame.id==0x696||frame.id==0x686) {led_safety.receive(now,frame.id,frame.buf);return;}
        if(frame.id==0x6c4) {odom_tag=u32(frame.buf);odom_ident_at=now;odom_ident_seen=true;return;}
        for(unsigned i=0;i<5;++i)if(frame.id==sensor_ids[i]) {
            auto &sensor=sensors[i];
            if(sensor.assembly.push(frame.buf,sensor_kinds[i],sensor_sizes[i],now)&&
               sensor.stream.accept(u64(sensor.assembly.block+4),u32(sensor.assembly.block+12),now))
                memcpy(sensor.block,sensor.assembly.block,36+sensor_sizes[i]);
        }
}
static void pollCan(uint32_t now) {
    for(auto &unit:units)unit.stream.poll(now,100);
    for(unsigned i=0;i<5;++i)sensors[i].stream.poll(now,i==0?100:i==1?150:500);
    // IRQ handlers only fill the library's bounded rings; decoding is in this
    // foreground dispatch. Short hardware FIFOs cannot cover USB TX bursts.
    for(unsigned n=0;fd_ready&&n<48;++n)if((drives.events()>>12)==0)break;
    for(unsigned n=0;n<96;++n)if((odom.events()>>12)==0)break;
}
static void number(JsonObject out,const char *key,const uint8_t *p,bool valid,double scale) {
    int32_t n=i32(p);if(valid&&n!=INT32_MIN)out[key]=n*scale;else out[key]=nullptr;
}
static void emitDrive(unsigned i,uint32_t now) {
    auto &unit=units[i];const bool fresh=unit.stream.fresh();const uint16_t valid=u16(unit.data+58);
    JsonDocument doc;JsonObject out=doc.to<JsonObject>();out["v"]=1;out["type"]="drive_state";out["unit_id"]=i+1;
    out["fresh"]=fresh;out["seen"]=unit.stream.seen;out["expired"]=unit.stream.expired;
    put64(out,"boot",unit.stream.boot);out["sequence"]=unit.stream.sequence;
    if(unit.stream.seen)out["age_ms"]=now-unit.stream.at;else out["age_ms"]=nullptr;
    out["gaps"]=unit.stream.gaps;out["restarts"]=unit.stream.restarts;out["rejected"]=unit.stream.rejected;
    out["rx_count"]=unit.rx_count;out["rx_seq"]=unit.rx_seq;out["rx_gap_max_ms"]=unit.rx_max_gap;
    out["rx_age_ms"]=unit.rx_count?now-unit.rx_at:0;
    out["expired_at_ms"]=unit.stream.expired_at;out["expiry_elapsed_ms"]=unit.stream.expiry_elapsed;
    char tag[9];hex32(unit.tag,tag);if(unit.tag_seen&&now-unit.tag_at<500)out["last_build_tag"]=tag;else out["last_build_tag"]=nullptr;
    constexpr double degToRad=0.000017453292519943295;
    number(out,"steer_rad",unit.data+36,fresh&&(valid&1),degToRad);
    number(out,"steer_rad_s",unit.data+40,fresh&&(valid&2),degToRad);
    number(out,"wheel_rad_s",unit.data+44,fresh&&(valid&4),0.00010471975511965977);
    number(out,"motor1_rpm",unit.data+48,fresh&&(valid&8),0.001);
    number(out,"motor2_rpm",unit.data+52,fresh&&(valid&16),0.001);
    out["sample_flags"]=u16(unit.data+56);out["sample_validity"]=valid;out["sample_errors"]=u32(unit.data+60);
    out["motor_en"]=digitalRead(2);publish(doc);
}
static void emitOdom(uint32_t now) {
    auto &sensor=sensors[0];const bool fresh=sensor.stream.fresh();const uint8_t *p=sensor.block+32;const uint32_t valid=u32(p+28);
    JsonDocument doc;JsonObject out=doc.to<JsonObject>();out["v"]=1;out["type"]="odom_state";out["unit_id"]=4;
    out["fresh"]=fresh;out["seen"]=sensor.stream.seen;out["expired"]=sensor.stream.expired;put64(out,"boot",sensor.stream.boot);
    out["sequence"]=sensor.stream.sequence;if(sensor.stream.seen)out["age_ms"]=now-sensor.stream.at;else out["age_ms"]=nullptr;
    if(sensor.stream.seen) {
        put64(out,"capture_us",u64(sensor.block+16));
        out["frame_epoch"]=u32(sensor.block+24);
        out["config_revision"]=u32(sensor.block+28);
    } else {
        out["capture_us"]=nullptr;
        out["frame_epoch"]=nullptr;
        out["config_revision"]=nullptr;
    }
    number(out,"x_m",p,fresh&&(valid&1),0.0001);number(out,"y_m",p+4,fresh&&(valid&2),0.0001);
    number(out,"yaw_rad",p+8,fresh&&(valid&4),0.000017453292519943295);
    number(out,"vx_mps",p+12,fresh&&(valid&8),0.001);number(out,"vy_mps",p+16,fresh&&(valid&16),0.001);
    number(out,"omega_rad_s",p+20,fresh&&(valid&32),0.000017453292519943295);
    out["sample_flags"]=u32(p+24);out["sample_validity"]=valid;out["gaps"]=sensor.stream.gaps;
    out["assembly_errors"]=sensor.assembly.errors;out["rejected"]=sensor.stream.rejected;out["restarts"]=sensor.stream.restarts;
    char tag[9];hex32(odom_tag,tag);if(odom_ident_seen&&now-odom_ident_at<500)out["last_build_tag"]=tag;else out["last_build_tag"]=nullptr;
    publish(doc);
}
void setup() {
    digitalWrite(2,LOW);pinMode(2,OUTPUT);digitalWrite(8,LOW);pinMode(8,OUTPUT);pinMode(7,OUTPUT);
    for(uint8_t pin:{3,6,9,32})pinMode(pin,INPUT_PULLUP);
    attachInterrupt(digitalPinToInterrupt(3),estopInterrupt,CHANGE);
    usb_fault_fall_us=micros();usb_fault_low=digitalRead(9)==LOW;
    attachInterrupt(digitalPinToInterrupt(9),usbFaultInterrupt,CHANGE);
    NVIC_SET_PRIORITY(IRQ_GPIO6789,0); // physical ESTOP precedes CAN/USB service
    if(!MONITOR_ODOM_ONLY){Wire.begin();Wire.setClock(100000);}
    hex32(MONITOR_BUILD_TAG,build_tag);
    if(!MONITOR_ODOM_ONLY)initCalibrationEpoch();
    selftest_bits=selftest()|(sensor_codec_selftest()<<16);Serial.begin(115200);
#if !MONITOR_ODOM_ONLY
    drives.begin();CANFD_timings_t timing;timing.clock=CLK_24MHz;timing.baudrate=1000000;timing.baudrateFD=2000000;timing.sample=75;
    fd_ready=drives.setBaudRate(timing);drives.setRegions(64);drives.setMBFilter(REJECT_ALL);
    for(unsigned i=0;i<9;++i) {auto mb=static_cast<FLEXCAN_MAILBOX>(i);drives.setMB(mb,RX,STD);
        drives.setMBFilter(mb,(i<3?0x2b1:i<6?0x6d1:0x6e1)+i%3);}
    drives.setMBFilter(MB0,ACCEPT_ALL); // diagnostic census includes other standard IDs/Classic frames
    drives.setMB(MB13,TX,STD);
    drives.onReceive(onDrive);drives.events();
    for(unsigned i=0;i<9;++i)drives.enableMBInterrupt(static_cast<FLEXCAN_MAILBOX>(i));
#endif
    odom.begin();odom.setBaudRate(1000000);odom.enableFIFO();odom.setMB(MB8,TX,STD);odom.setMB(MB9,TX,STD);
    odom.setFIFOFilter(REJECT_ALL);
    for(unsigned i=0;i<5;++i)odom.setFIFOFilter(i,sensor_ids[i],STD);
    odom.setFIFOFilter(5,0x6c4,STD);odom.setFIFOFilter(6,0x696,STD);odom.setFIFOFilter(7,0x686,STD);
    odom.onReceive(onSensor);odom.events();odom.enableFIFOInterrupt();
}
void loop() {
    uint32_t now=millis();updateSafety(now);digitalWrite(7,now%1000<100);
    calibration.poll(now,calibrationSafe());
    pollUsb(now);updateSafety(millis());pollCan(now);
    if(calibration.unit&&units[calibration.unit-1].calibration_boot!=calibration.boot)calibration.cancel();subscribe(millis());now=millis();updateSafety(now);if(!MONITOR_ODOM_ONLY)updateLedSafety(now);
    static uint32_t census_at=0;
    if(now-census_at>=1000){census_at=now;emitCensus();}
    static uint32_t state_at=0,health_at=0;
    if(now-state_at>=20) {state_at=now;for(unsigned i=0;i<3;++i)emitDrive(i,now);emitOdom(now);}
    if(now-health_at>=100) {
        health_at=now;JsonDocument doc;JsonObject out=doc.to<JsonObject>();out["v"]=1;out["type"]="central_state";
        out["fw"]="central-usb-monitor-0.1.0-dev.21";out["build"]=build_tag;out["ms"]=now;out["state"]=MONITOR_COIL_BENCH?(coil_gate.active?"COIL_BENCH_ACTIVE":"COIL_BENCH_OFF"):"OUTPUT_DISABLED";
        out["motor_en"]=digitalRead(2);out["status_r"]=digitalRead(8);out["output_permitted"]=false;out["selftest"]=selftest_bits;
        out["can3_ready"]=fd_ready;out["bad_fd"]=bad_fd;out["unknown_fd"]=unknown_fd;out["bad_classic"]=bad_classic;out["can_overruns"]=can_overrun;
        out["sensor_can"]=MONITOR_SENSOR_BUS;out["monitor_generation"]=monitor_generation;
        out["sensor_can_ecr"]=FLEXCANb_ECR(MONITOR_SENSOR_DEVICE);out["sensor_can_esr1"]=FLEXCANb_ESR1(MONITOR_SENSOR_DEVICE);
        out["odom_only"]=bool(MONITOR_ODOM_ONLY);
        out["drive_can_ecr"]=MONITOR_ODOM_ONLY?0:FLEXCANb_ECR(CAN3);out["drive_can_esr1"]=MONITOR_ODOM_ONLY?0:FLEXCANb_ESR1(CAN3);
        out["can_tx_failed"]=tx_failed;out["subscription_seq"]=sub_sequence;out["usb_dropped"]=usb_dropped;out["usb_errors"]=usb_errors;
        out["led_estop_latched"]=led_safety.estop_latched;out["led_fresh"]=led_safety.fresh(now);
        out["led_active_display"]=led_safety.active_display;out["led_rx"]=led_safety.received;
        out["led_reconnects"]=led_safety.reconnects;out["coil_used"]=coil_gate.used;out["coil_reason"]=coil_gate.reason;out["coil_fault_bits"]=coil_fault_bits;out["coil_fault_at_ms"]=coil_fault_at;
        out["usb_fault_edges"]=usb_fault_edges;out["usb_fault_width_us"]=usb_fault_width_us;out["usb_fault_low"]=usb_fault_low;out["usb_fault_max_width_us"]=usb_fault_max_width_us;out["usb_fault_filter_us"]=1000;
        out["estop_irq_priority"]=NVIC_GET_PRIORITY(IRQ_GPIO6789);out["estop_n"]=digitalRead(3);out["usb_fault_n"]=digitalRead(9);out["pwr_fault_n"]=digitalRead(32);
        out["probe_count"]=probe_count;out["probe_fresh"]=probe_open&&probe_seen;out["probe_only"]=true;
        out["probe_vx_mps"]=probe_vx;out["probe_vy_mps"]=probe_vy;out["probe_omega_rad_s"]=probe_w;
        out["probe_r1"]=probe_r1;out["probe_options"]=probe_options;out["probe_circle"]=probe_circle;out["probe_neutral"]=probe_neutral;
        JsonArray sensor_stats=out["sensor_streams"].to<JsonArray>();
        for(unsigned i=0;i<5;++i){JsonObject x=sensor_stats.add<JsonObject>();x["kind"]=sensor_kinds[i];x["fresh"]=sensors[i].stream.fresh();x["seq"]=sensors[i].stream.sequence;x["assembly_errors"]=sensors[i].assembly.errors;}
        publish(doc);
    }
}
