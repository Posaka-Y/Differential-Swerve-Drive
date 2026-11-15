#include <Arduino.h>
#include <FlexCAN_T4.h>
#include "control/coil_bench.h"
#include "control/fault_input.h"
#include "control/led_safety_link.h"
FlexCAN_T4<CAN2,RX_SIZE_256,TX_SIZE_16> ledBus;
LedSafetyLink ledLink;
void receiveLed(const CAN_message_t &m){if(!m.flags.extended&&!m.flags.remote&&m.len==8)ledLink.receive(millis(),m.id,m.buf);}
void updateLed(uint32_t n,bool permit,bool arm,bool trip){
 ledLink.power_off=!permit;ledLink.observe(!trip&&digitalRead(3)==LOW,arm&&permit);
 ledBus.events();LedSafetyLink::Frame f;
 if(ledLink.next(n,f)&&FLEXCAN_get_code(FLEXCANb_MBn_CS(CAN2,8))==FLEXCAN_MB_CODE_TX_INACTIVE){CAN_message_t m{};m.id=f.id;m.len=8;memcpy(m.buf,f.data,8);if(ledBus.write(MB8,m))ledLink.sent(n,f);}
}
// Fixed one-shot ID3 bench: wheel=0, relative steer=+5deg, duration=2s.
// USB h heartbeat, a power arm, g one START, s stop. No automatic START.
FlexCAN_T4FD<CAN3,RX_SIZE_256,TX_SIZE_16> bus;
CoilBench gate(150,8000);
bool restartUsed=false;uint64_t expectedBoot=0;uint32_t restartAt=0;
uint64_t boot=0;uint32_t rxAt=0,seq=23000000,lastSub=0,flags=0,validity=0,errors=0,trialAt=0,nowMs=0;
int32_t angle=0,rpm1=INT32_MIN,rpm2=INT32_MIN;uint8_t reason=0,used=0;bool ready=false,started=false,attempted=false,stopping=false;
volatile uint32_t estopEdgeAt=0;
volatile bool estopTrip=false,usbLow=false;volatile uint32_t usbAt=0,usbWidth=0;
void estopISR(){estopEdgeAt=millis();if(digitalRead(3)==HIGH){digitalWrite(2,LOW);digitalWrite(8,LOW);estopTrip=true;}}
void usbISR(){uint32_t n=micros();if(digitalRead(9)==LOW){usbLow=true;usbAt=n;}else if(usbLow){uint32_t w=n-usbAt;if(w>usbWidth)usbWidth=w;usbLow=false;}}
uint32_t get32(const uint8_t*p){uint32_t n;memcpy(&n,p,4);return n;}
void receive(const CANFD_message_t&m){if(!m.edl||!m.brs||m.flags.extended)return;if(m.id==0x2b3&&m.len==64){uint64_t b;memcpy(&b,m.buf+16,8);if(expectedBoot){if(b!=expectedBoot)return;expectedBoot=0;}if(boot&&boot!=b&&gate.active)stopping=true;boot=b;rxAt=millis();angle=(int32_t)get32(m.buf+36);rpm1=(int32_t)get32(m.buf+48);rpm2=(int32_t)get32(m.buf+52);flags=m.buf[56]|m.buf[57]<<8;validity=m.buf[58]|m.buf[59]<<8;errors=get32(m.buf+60);}if(m.id==0x693&&m.len==16){uint64_t b;memcpy(&b,m.buf,8);if(expectedBoot||!boot||b!=boot)return;reason=m.buf[12];used=m.buf[13];}}
bool tx(uint32_t id,const uint8_t*p,unsigned len){CANFD_message_t m{};m.id=id;m.len=len;m.edl=m.brs=true;m.seq=true;memcpy(m.buf,p,len);return bus.write(MB13,m);}
void stop(){digitalWrite(2,LOW);digitalWrite(8,LOW);uint8_t zero[8]={};tx(0x683,zero,8);gate.update(millis(),false,false,false,false,true);stopping=false;}
void setup(){pinMode(2,OUTPUT);digitalWrite(2,LOW);pinMode(8,OUTPUT);digitalWrite(8,LOW);for(int p:{3,9,32})pinMode(p,INPUT_PULLUP);attachInterrupt(digitalPinToInterrupt(3),estopISR,CHANGE);attachInterrupt(digitalPinToInterrupt(9),usbISR,CHANGE);NVIC_SET_PRIORITY(IRQ_GPIO6789,0);Serial.begin(115200);ledLink.observe(digitalRead(3)==LOW,true);ledBus.begin();ledBus.setBaudRate(1000000);ledBus.enableFIFO();ledBus.setMB(MB8,TX,STD);ledBus.onReceive(receiveLed);ledBus.enableFIFOInterrupt();bus.begin();CANFD_timings_t t;t.clock=CLK_24MHz;t.baudrate=1000000;t.baudrateFD=2000000;t.sample=75;ready=bus.setBaudRate(t);bus.setRegions(64);bus.setMBFilter(REJECT_ALL);bus.setMB(MB0,RX,STD);bus.setMBFilter(MB0,0x2b3);bus.setMB(MB1,RX,STD);bus.setMBFilter(MB1,0x693);bus.setMB(MB13,TX,STD);bus.onReceive(receive);bus.enableMBInterrupt(MB0);bus.enableMBInterrupt(MB1);}
void loop(){uint32_t n=millis();bus.events();bool arm=false,go=false,halt=false;while(Serial.available()){char c=Serial.read();if(c=='h')gate.heartbeat(n);if(c=='a')arm=true;if(c=='g')go=true;if(c=='s')halt=true;if(c=='r'&&!restartUsed&&gate.active&&!attempted&&!started&&boot&&boot!=UINT64_MAX&&!expectedBoot){restartUsed=true;expectedBoot=boot+1;restartAt=n;boot=0;rxAt=n;used=1;reason=0;}}bool fault=usb_fault_qualified(usbLow,micros(),usbAt,usbWidth)||digitalRead(32)==LOW;noInterrupts();if(arm&&!fault&&digitalRead(3)==LOW&&n-estopEdgeAt>=100)estopTrip=false;bool trip=estopTrip;interrupts();bool okay=ready&&!fault&&digitalRead(3)==LOW;bool old=gate.active;bool enabled=gate.update(n,okay,bool(Serial),!fault,arm,halt||trip);if(old&&!enabled)stopping=true;if(halt)stopping=true;
 if(expectedBoot&&n-restartAt>=1000)stopping=true;
 if(started&&(n-trialAt>=2300||n-rxAt>=50||errors||reason>=2))stopping=true;
 if(stopping){stop();enabled=false;}
 noInterrupts();bool permit=enabled&&!estopTrip&&digitalRead(3)==LOW;digitalWrite(2,permit?HIGH:LOW);digitalWrite(8,permit?HIGH:LOW);interrupts();
 updateLed(n,permit,arm,estopTrip);
 if(ready&&Serial&&n-lastSub>=30){lastSub=n;uint8_t d[8]={'J','G','1',1};uint32_t q=++seq;memcpy(d+4,&q,4);if(!tx(0x6a3,d,8)&&gate.active){stop();return;}}
 if(go&&!attempted){attempted=true;if(gate.active&&!expectedBoot&&boot&&n-rxAt<30&&(flags&60)==60&&!(flags&65)&&validity==31&&!errors&&!used&&rpm1>=-19000&&rpm1<=19000&&rpm2>=-19000&&rpm2<=19000){uint8_t d[32]={};memcpy(d,&boot,8);memcpy(d+8,&seq,4);int32_t delta=5000;uint32_t duration=2000;memcpy(d+16,&delta,4);memcpy(d+20,&duration,4);trialAt=n;started=tx(0x663,d,32);if(!started)stop();}else stop();}
 static uint32_t logged=0;if(Serial&&n-logged>=20&&Serial.availableForWrite()>=600){logged=n;Serial.printf("{\"fw\":\"id3-motion-0.1.0-dev.6\",\"ms\":%lu,\"ready\":%d,\"motor_en\":%d,\"estop_n\":%d,\"fault\":%d,\"estop_trip\":%d,\"gate_active\":%d,\"permit\":%d,\"pin2_mux\":%lu,\"pin2_output\":%d,\"pin2_dr\":%d,\"gate_used\":%d,\"gate_reason\":%u,\"attempted\":%d,\"started\":%d,\"boot\":%lu,\"age\":%lu,\"angle_mdeg\":%ld,\"rpm1_milli\":%ld,\"rpm2_milli\":%ld,\"flags\":%lu,\"validity\":%lu,\"errors\":%lu,\"reason\":%u,\"drive_used\":%u}\n",(unsigned long)n,ready,digitalRead(2),digitalRead(3),fault,estopTrip,gate.active,permit,(unsigned long)CORE_PIN2_CONFIG,bool(CORE_PIN2_DDRREG&CORE_PIN2_BITMASK),bool(CORE_PIN2_PORTREG&CORE_PIN2_BITMASK),gate.used,gate.reason,attempted,started,(unsigned long)boot,(unsigned long)(n-rxAt),(long)angle,(long)rpm1,(long)rpm2,(unsigned long)flags,(unsigned long)validity,(unsigned long)errors,reason,used);}}
