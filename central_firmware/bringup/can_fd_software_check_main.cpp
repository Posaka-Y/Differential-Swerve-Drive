#include <Arduino.h>
#include <FlexCAN_T4.h>
// CAN3 internal only; no external frames or actuator permissions.
FlexCAN_T4FD<CAN3,RX_SIZE_256,TX_SIZE_16> bus;
CANFD_message_t expected{};
uint32_t received=0,matched=0;
void receive(const CANFD_message_t &m){++received;if(m.id==expected.id&&m.len==expected.len&&m.flags.extended==expected.flags.extended&&m.edl==expected.edl&&m.brs==expected.brs&&!memcmp(m.buf,expected.buf,m.len))++matched;}
bool freeze(bool yes){FLEXCANb_MCR(CAN3)|=FLEXCAN_MCR_FRZ|FLEXCAN_MCR_HALT;uint32_t t=micros();while(!(FLEXCANb_MCR(CAN3)&FLEXCAN_MCR_FRZ_ACK)){if(micros()-t>10000)return false;}if(!yes){FLEXCANb_MCR(CAN3)&=~FLEXCAN_MCR_HALT;t=micros();while(FLEXCANb_MCR(CAN3)&FLEXCAN_MCR_FRZ_ACK){if(micros()-t>10000)return false;}}return true;}
void suite(){const uint8_t lengths[]={0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64};const FLEXCAN_CLOCK clocks[]={CLK_24MHz,CLK_60MHz};
for(unsigned c=0;c<2&&Serial;c++)for(unsigned irq=0;irq<2&&Serial;irq++){
 bus.begin();CANFD_timings_t timing;timing.clock=clocks[c];timing.baudrate=1000000;timing.baudrateFD=2000000;timing.sample=75;bool ready=bus.setBaudRate(timing);
 bus.setRegions(64);bus.setMB(MB0,RX,STD);bus.setMB(MB1,RX,EXT);bus.setMBFilter(ACCEPT_ALL);bus.setMB(MB13,TX,STD);bus.enableMBInterrupt(MB0,irq);bus.enableMBInterrupt(MB1,irq);bus.onReceive(receive);
 ready=freeze(true)&&ready;FLEXCANb_MCR(CAN3)&=~FLEXCAN_MCR_SRX_DIS;FLEXCANb_CTRL1(CAN3)|=FLEXCAN_CTRL_LPB;FLEXCANb_CTRL1(CAN3)&=~FLEXCAN_CTRL_LOM;FLEXCANb_FDCTRL(CAN3)&=~(1UL<<15);ready=freeze(false)&&ready;
 received=matched=0;unsigned sent=0,rejected=0;
 if(ready)for(unsigned ext=0;ext<2&&Serial;ext++)for(unsigned brs=0;brs<2&&Serial;brs++)for(unsigned n=0;n<16&&Serial;n++){
 expected=CANFD_message_t{};expected.id=ext?0x16e4:0x6e4;expected.flags.extended=ext;expected.edl=true;expected.brs=brs;expected.len=lengths[n];for(unsigned j=0;j<expected.len;j++)expected.buf[j]=n*7+j;
 if(bus.write(MB13,expected))++sent;else ++rejected;uint32_t t=millis();while(Serial&&millis()-t<8){if(irq)bus.events();else{CANFD_message_t m;while(bus.read(m))receive(m);}yield();}
 }
 uint32_t ecr=FLEXCANb_ECR(CAN3);bool frozen=freeze(true);
 Serial.printf("{\"phase\":\"result\",\"bus\":3,\"fd\":true,\"local\":true,\"clock_index\":%u,\"irq\":%u,\"ready\":%d,\"sent\":%u,\"rejected\":%u,\"received\":%lu,\"matched\":%lu,\"ecr\":%lu,\"frozen\":%d}\n",c,irq,ready,sent,rejected,(unsigned long)received,(unsigned long)matched,(unsigned long)ecr,frozen);
}freeze(true);Serial.println("{\"phase\":\"done\"}");}
void setup(){pinMode(2,OUTPUT);digitalWrite(2,LOW);pinMode(8,OUTPUT);digitalWrite(8,LOW);Serial.begin(115200);bus.begin();freeze(true);}
void loop(){if(Serial.available()){char c=Serial.read();if(c=='l')suite();if(c=='s')freeze(true);}yield();}
