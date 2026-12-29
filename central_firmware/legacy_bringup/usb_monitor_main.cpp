// Output-disabled USB/CAN integration. There is intentionally no motion TX API.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <FlexCAN_T4.h>
#include <math.h>
#include "protocol/monitor_codec.h"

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
    const char *const basic[]={"v","type","request"};
    if(!strcmp(type,"hello")) {
        if(!fields(doc.as<JsonObjectConst>(),basic,3)){fail(request,"UNKNOWN_FIELD");return;}
        JsonDocument out;out["v"]=1;out["type"]="hello";out["request"]=request;
        out["protocol"]="host-usb/1-monitor";out["fw"]="central-usb-monitor-0.1.0-dev.5";
        out["build"]=build_tag;out["purpose"]="output_disabled";
        out["motion_capable"]=false;out["max_line_bytes"]=768;out["input_timeout_ms"]=150;
        out["source"]="diagnostic_probe";out["motor_en"]=digitalRead(2);out["selftest"]=selftest_bits;
        out["sensor_can"]=MONITOR_SENSOR_BUS;out["monitor_generation"]=monitor_generation;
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
        ++monitor_generation;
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
    if(!strcmp(type,"stop")) {probe_open=false;reply("ack",request,"ALREADY_OUTPUT_DISABLED");return;}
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
static void onDrive(const CANFD_message_t &fd) {
        const uint32_t now=millis();
        if(fd.flags.overrun){++can_overrun;return;}
        if(fd.flags.extended||!fd.edl||!fd.brs){++bad_fd;return;}
        if(fd.id>=0x2b1&&fd.id<=0x2b3&&fd.len==64) {
            Drive &unit=units[fd.id-0x2b1];
            if(unit.rx_count&&now-unit.rx_at>unit.rx_max_gap)unit.rx_max_gap=now-unit.rx_at;
            ++unit.rx_count;unit.rx_at=now;unit.rx_seq=u32(fd.buf+24);
            if(unit.stream.accept(u64(fd.buf+16),u32(fd.buf+24),now))memcpy(unit.data,fd.buf,64);
        } else if(fd.id>=0x6d1&&fd.id<=0x6d3&&fd.len==8) {
            unsigned i=fd.id-0x6d1;if(fd.buf[6]!=i+1){++bad_fd;return;}
            units[i].tag=u32(fd.buf);units[i].tag_at=now;units[i].tag_seen=true;
        } else if(!(fd.id>=0x6e1&&fd.id<=0x6e3&&fd.len==8))++bad_fd;
}
static void onSensor(const CAN_message_t &frame) {
        const uint32_t now=millis();
        if(frame.flags.overrun){++can_overrun;return;}
        if(frame.flags.extended||frame.flags.remote||frame.len!=8){++bad_classic;return;}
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
    hex32(MONITOR_BUILD_TAG,build_tag);
    selftest_bits=selftest()|(sensor_codec_selftest()<<16);Serial.begin(115200);
    drives.begin();CANFD_timings_t timing;timing.clock=CLK_24MHz;timing.baudrate=1000000;timing.baudrateFD=2000000;timing.sample=75;
    fd_ready=drives.setBaudRate(timing);drives.setRegions(64);drives.setMBFilter(REJECT_ALL);
    for(unsigned i=0;i<9;++i) {auto mb=static_cast<FLEXCAN_MAILBOX>(i);drives.setMB(mb,RX,STD);
        drives.setMBFilter(mb,(i<3?0x2b1:i<6?0x6d1:0x6e1)+i%3);}
    drives.setMB(MB13,TX,STD);
    drives.onReceive(onDrive);drives.events();
    for(unsigned i=0;i<9;++i)drives.enableMBInterrupt(static_cast<FLEXCAN_MAILBOX>(i));
    odom.begin();odom.setBaudRate(1000000);odom.enableFIFO();odom.setMB(MB8,TX,STD);
    odom.setFIFOFilter(REJECT_ALL);
    for(unsigned i=0;i<5;++i)odom.setFIFOFilter(i,sensor_ids[i],STD);
    odom.setFIFOFilter(5,0x6c4,STD);
    odom.onReceive(onSensor);odom.events();odom.enableFIFOInterrupt();
}
void loop() {
    digitalWrite(2,LOW);digitalWrite(8,LOW);uint32_t now=millis();digitalWrite(7,now%1000<100);
    pollUsb(now);pollCan(now);subscribe(millis());now=millis();
    static uint32_t state_at=0,health_at=0;
    if(now-state_at>=20) {state_at=now;for(unsigned i=0;i<3;++i)emitDrive(i,now);emitOdom(now);}
    if(now-health_at>=100) {
        health_at=now;JsonDocument doc;JsonObject out=doc.to<JsonObject>();out["v"]=1;out["type"]="central_state";
        out["fw"]="central-usb-monitor-0.1.0-dev.5";out["build"]=build_tag;out["ms"]=now;out["state"]="OUTPUT_DISABLED";
        out["motor_en"]=digitalRead(2);out["status_r"]=digitalRead(8);out["output_permitted"]=false;out["selftest"]=selftest_bits;
        out["can3_ready"]=fd_ready;out["bad_fd"]=bad_fd;out["bad_classic"]=bad_classic;out["can_overruns"]=can_overrun;
        out["sensor_can"]=MONITOR_SENSOR_BUS;out["monitor_generation"]=monitor_generation;
        out["sensor_can_ecr"]=FLEXCANb_ECR(MONITOR_SENSOR_DEVICE);out["sensor_can_esr1"]=FLEXCANb_ESR1(MONITOR_SENSOR_DEVICE);
        out["drive_can_ecr"]=FLEXCANb_ECR(CAN3);out["drive_can_esr1"]=FLEXCANb_ESR1(CAN3);
        out["can_tx_failed"]=tx_failed;out["subscription_seq"]=sub_sequence;out["usb_dropped"]=usb_dropped;out["usb_errors"]=usb_errors;
        out["estop_n"]=digitalRead(3);out["usb_fault_n"]=digitalRead(9);out["pwr_fault_n"]=digitalRead(32);
        out["probe_count"]=probe_count;out["probe_fresh"]=probe_open&&probe_seen;out["probe_only"]=true;
        out["probe_vx_mps"]=probe_vx;out["probe_vy_mps"]=probe_vy;out["probe_omega_rad_s"]=probe_w;
        out["probe_r1"]=probe_r1;out["probe_options"]=probe_options;out["probe_circle"]=probe_circle;out["probe_neutral"]=probe_neutral;
        JsonArray sensor_stats=out["sensor_streams"].to<JsonArray>();
        for(unsigned i=0;i<5;++i){JsonObject x=sensor_stats.add<JsonObject>();x["kind"]=sensor_kinds[i];x["fresh"]=sensors[i].stream.fresh();x["seq"]=sensors[i].stream.sequence;x["assembly_errors"]=sensors[i].assembly.errors;}
        publish(doc);
    }
}
