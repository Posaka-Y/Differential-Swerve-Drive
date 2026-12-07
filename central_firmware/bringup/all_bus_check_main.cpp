#include <Arduino.h>
#include <FlexCAN_T4.h>
#include "control/led_safety_link.h"
// Bounded telemetry-only census; never enables power, motion or calibration.
FlexCAN_T4<CAN1,RX_SIZE_256,TX_SIZE_16> sensor;
FlexCAN_T4<CAN2,RX_SIZE_256,TX_SIZE_16> led;
FlexCAN_T4FD<CAN3,RX_SIZE_256,TX_SIZE_16> drive;
LedSafetyLink link;
struct Entry {uint32_t id=0,count=0;uint8_t bus=0,len=0;bool fd=false,brs=false;};
Entry entries[64];unsigned used=0;uint32_t overflow=0,seq=9000000,started=0,lastO=0,lastD=0,lastReport=0,failed=0;unsigned nextUnit=0;bool active=false,ready=false;
void record(unsigned b,uint32_t id,uint8_t len,bool fd=false,bool brs=false){unsigned i=0;for(;i<used;i++)if(entries[i].bus==b&&entries[i].id==id)break;if(i==used){if(used==64){++overflow;return;}entries[used++]={id,0,(uint8_t)b,len,fd,brs};}++entries[i].count;}
void rx1(const CAN_message_t&m){record(1,m.id,m.len);}
void rx2(const CAN_message_t&m){record(2,m.id,m.len);if(m.len==8)link.receive(millis(),m.id,m.buf);}
void rx3(const CANFD_message_t&m){record(3,m.id,m.len,m.edl,m.brs);}
void halt(){active=false;for(auto p:{CAN1,CAN2,CAN3})FLEXCANb_MCR(p)|=FLEXCAN_MCR_FRZ|FLEXCAN_MCR_HALT;}
void report(){Serial.printf("{\"fw\":\"all-bus-check-0.1.0-dev.1\",\"active\":%d,\"fd_ready\":%d,\"motor_en\":%d,\"led_status_count\":%lu,\"failed\":%lu,\"overflow\":%lu,\"seq\":%lu,\"ecr1\":%lu,\"ecr2\":%lu,\"ecr3\":%lu}\n",active,ready,digitalRead(2),(unsigned long)link.received,(unsigned long)failed,(unsigned long)overflow,(unsigned long)seq,(unsigned long)FLEXCANb_ECR(CAN1),(unsigned long)FLEXCANb_ECR(CAN2),(unsigned long)FLEXCANb_ECR(CAN3));for(unsigned i=0;i<used;i++){auto&e=entries[i];Serial.printf("{\"bus\":%u,\"id\":%lu,\"count\":%lu,\"len\":%u,\"fd\":%d,\"brs\":%d}\n",e.bus,(unsigned long)e.id,(unsigned long)e.count,e.len,e.fd,e.brs);}}
void setup(){pinMode(2,OUTPUT);digitalWrite(2,LOW);pinMode(8,OUTPUT);digitalWrite(8,LOW);Serial.begin(115200);}
void start(){used=overflow=failed=0;link=LedSafetyLink();sensor.begin();sensor.setBaudRate(1000000);sensor.enableFIFO();sensor.setMB(MB8,TX,STD);sensor.onReceive(rx1);sensor.enableFIFOInterrupt();led.begin();led.setBaudRate(1000000);led.enableFIFO();led.setMB(MB8,TX,STD);led.onReceive(rx2);led.enableFIFOInterrupt();drive.begin();CANFD_timings_t t;t.clock=CLK_24MHz;t.baudrate=1000000;t.baudrateFD=2000000;t.sample=75;ready=drive.setBaudRate(t);drive.setRegions(64);drive.setMBFilter(REJECT_ALL);for(unsigned i=0;i<9;i++){auto mb=static_cast<FLEXCAN_MAILBOX>(i);drive.setMB(mb,RX,STD);drive.setMBFilter(mb,ACCEPT_ALL);drive.enableMBInterrupt(mb);}drive.setMB(MB13,TX,STD);drive.onReceive(rx3);started=millis();lastO=lastD=started;active=true;}
void loop(){digitalWrite(2,LOW);digitalWrite(8,LOW);while(Serial.available()){char c=Serial.read();if(c=='g'&&!active)start();if(c=='s'){halt();report();}}if(!active)return;uint32_t now=millis();sensor.events();led.events();drive.events();if(!Serial||now-started>=15000){halt();report();return;}if(now-lastO>=100){lastO=now;CAN_message_t m{};m.id=0x6b4;m.len=8;memcpy(m.buf,"OD2\1",4);uint32_t n=++seq;memcpy(m.buf+4,&n,4);if(FLEXCAN_get_code(FLEXCANb_MBn_CS(CAN1,8))==FLEXCAN_MB_CODE_TX_INACTIVE){if(!sensor.write(MB8,m))++failed;}else ++failed;}if(ready&&now-lastD>=30){lastD=now;CANFD_message_t m{};m.id=0x6a1+nextUnit;nextUnit=(nextUnit+1)%3;m.len=8;m.edl=true;m.brs=true;m.seq=true;memcpy(m.buf,"JG1\1",4);uint32_t n=++seq;memcpy(m.buf+4,&n,4);if(!drive.write(MB13,m))++failed;}LedSafetyLink::Frame f;if(link.next(now,f)&&FLEXCAN_get_code(FLEXCANb_MBn_CS(CAN2,8))==FLEXCAN_MB_CODE_TX_INACTIVE){CAN_message_t m{};m.id=f.id;m.len=8;memcpy(m.buf,f.data,8);if(led.write(MB8,m))link.sent(now,f);}if(now-lastReport>=1000){lastReport=now;report();}}
