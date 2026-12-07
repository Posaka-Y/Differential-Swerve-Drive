#include <Arduino.h>
#include <FlexCAN_T4.h>
#ifndef CHECK_BUS
#define CHECK_BUS 2
#endif
#if CHECK_BUS == 1
#define PORT CAN1
#elif CHECK_BUS == 2
#define PORT CAN2
#else
#define PORT CAN3
#endif
// Isolated diagnostic: no actuator, subscription, configuration or save frames.
FlexCAN_T4<PORT,RX_SIZE_256,TX_SIZE_16> bus;
CAN_message_t expected{};
uint32_t received=0,matched=0,heartbeats=0;
bool local=true;
uint32_t error_flags=0,error_samples=0,max_tec=0,max_rec=0;
void receive(const CAN_message_t &m) {
 ++received;
 if(m.id==0x6e6) ++heartbeats;
 if(m.id==(local?expected.id:0x6e5)&&m.len==expected.len&&m.flags.extended==expected.flags.extended&&!memcmp(m.buf,expected.buf,m.len))++matched;
}
void halt(){FLEXCANb_MCR(PORT)|=FLEXCAN_MCR_FRZ|FLEXCAN_MCR_HALT;uint32_t t=micros();while(!(FLEXCANb_MCR(PORT)&FLEXCAN_MCR_FRZ_ACK)&&micros()-t<10000){} }
void pump(bool irq,uint32_t duration){uint32_t t=millis();while(Serial&&millis()-t<duration){if(irq)bus.events();else{CAN_message_t m;while(bus.read(m))receive(m);}CAN_error_t error;while(bus.error(error,false)){error_flags|=error.ESR1;++error_samples;max_tec=max(max_tec,(uint32_t)error.TX_ERR_COUNTER);max_rec=max(max_rec,(uint32_t)error.RX_ERR_COUNTER);}yield();}}
void suite(bool internal,bool quick=false){
 local=internal;
 const FLEXCAN_CLOCK clocks[]={CLK_24MHz,CLK_60MHz};
 const uint32_t rates[]={125000,250000,500000,1000000};
 for(unsigned c=0;c<2&&Serial;c++)for(unsigned r=quick?3:0;r<4&&Serial;r++)for(unsigned mode=0;mode<4&&Serial;mode++){
 bool fifo=mode&1,irq=mode&2;
 bus.begin();bus.setClock(clocks[c]);bus.setBaudRate(rates[r]);bus.disableMBInterrupts();bus.disableFIFO();
 if(fifo){bus.enableFIFO();bus.setFIFOFilter(ACCEPT_ALL);bus.enableFIFOInterrupt(irq);}else{bus.setMB(MB0,RX,STD);bus.setMB(MB1,RX,EXT);bus.setMBFilter(ACCEPT_ALL);bus.enableMBInterrupt(MB0,irq);bus.enableMBInterrupt(MB1,irq);}
 bus.setMB(MB8,TX,STD);bus.onReceive(receive);bus.enableLoopBack(internal);
 received=matched=heartbeats=0;error_flags=error_samples=max_tec=max_rec=0;CAN_error_t old;while(bus.error(old,false)){}uint32_t sent=0,rejected=0;
 Serial.printf("{\"phase\":\"start\",\"bus\":%d,\"local\":%d,\"clock_index\":%u,\"rate\":%lu,\"mode\":%u}\n",CHECK_BUS,internal,c,(unsigned long)rates[r],mode);
 unsigned count=internal?18:30;
 for(unsigned n=0;n<count&&Serial;n++){
 expected=CAN_message_t{};expected.id=internal&&n>=9?0x16e4:0x6e4;expected.flags.extended=internal&&n>=9;expected.len=internal?n%9:8;
 for(unsigned j=0;j<expected.len;j++)expected.buf[j]=(uint8_t)(n*9+j+c*17+mode);
 if(bus.write(MB8,expected))++sent;else ++rejected;
 pump(irq,internal?8:50);
 }
 Serial.printf("{\"phase\":\"errors\",\"samples\":%lu,\"flags_or\":%lu,\"max_tec\":%lu,\"max_rec\":%lu}\n",(unsigned long)error_samples,(unsigned long)error_flags,(unsigned long)max_tec,(unsigned long)max_rec);
 uint32_t ecr=FLEXCANb_ECR(PORT),esr=FLEXCANb_ESR1(PORT),ctrl=FLEXCANb_CTRL1(PORT);halt();
 Serial.printf("{\"phase\":\"result\",\"bus\":%d,\"local\":%d,\"clock_index\":%u,\"rate\":%lu,\"mode\":%u,\"sent\":%lu,\"rejected\":%lu,\"received\":%lu,\"matched\":%lu,\"heartbeat\":%lu,\"ecr\":%lu,\"esr\":%lu,\"ctrl1\":%lu,\"frozen\":%d}\n",CHECK_BUS,internal,c,(unsigned long)rates[r],mode,(unsigned long)sent,(unsigned long)rejected,(unsigned long)received,(unsigned long)matched,(unsigned long)heartbeats,(unsigned long)ecr,(unsigned long)esr,(unsigned long)ctrl,!!(FLEXCANb_MCR(PORT)&FLEXCAN_MCR_FRZ_ACK));
 }
 halt();Serial.println("{\"phase\":\"done\"}");
}
void setup(){pinMode(2,OUTPUT);digitalWrite(2,LOW);pinMode(8,OUTPUT);digitalWrite(8,LOW);Serial.begin(115200);bus.begin();halt();}
volatile uint32_t edges[3]={};
void edge1(){++edges[0];} void edge2(){++edges[1];} void edge3(){++edges[2];}
void probe(bool pulses){halt();const int tx[]={22,1,31},rx[]={23,0,30};for(int i=0;i<3;i++){pinMode(tx[i],OUTPUT);digitalWrite(tx[i],HIGH);pinMode(rx[i],INPUT);edges[i]=0;}attachInterrupt(23,edge1,CHANGE);attachInterrupt(0,edge2,CHANGE);attachInterrupt(30,edge3,CHANGE);Serial.println("{\"phase\":\"probe_start\"}");uint32_t low=0,total=0,t=millis();while(Serial&&millis()-t<5000){if(pulses){digitalWrite(1,LOW);delayMicroseconds(50);low+=digitalRead(0)==LOW;++total;delayMicroseconds(50);digitalWrite(1,HIGH);delay(20);}yield();}Serial.printf("{\"phase\":\"pulse_result\",\"pulses\":%lu,\"rx0_low\":%lu,\"tx1_idle\":%d}\n",(unsigned long)total,(unsigned long)low,digitalRead(1));detachInterrupt(23);detachInterrupt(0);detachInterrupt(30);Serial.printf("{\"phase\":\"probe_result\",\"rx23_edges\":%lu,\"rx0_edges\":%lu,\"rx30_edges\":%lu,\"rx23\":%d,\"rx0\":%d,\"rx30\":%d}\n",(unsigned long)edges[0],(unsigned long)edges[1],(unsigned long)edges[2],digitalRead(23),digitalRead(0),digitalRead(30));Serial.println("{\"phase\":\"done\"}");}
void loop(){if(Serial.available()){char c=Serial.read();if(c=='r')probe(false);if(c=='p')probe(true);if(c=='q')suite(false,true);if(c=='l')suite(true);if(c=='e')suite(false);if(c=='s')halt();}yield();}
