#include <Arduino.h>
#include <FlexCAN_T4.h>

// Diagnostic only: no motor permission or motion/configuration/save requests.
// 'l': internal FD loopback, 'e': external ID1 telemetry subscriptions,
// 'c'/'f': Classic/FD-no-BRS DBG frame, 's': halt controller, including retries.
FlexCAN_T4FD<CAN3, RX_SIZE_256, TX_SIZE_16> bus;
bool ready=false, active=false, internal=true, freeze_ok=false;
uint8_t external_format=2; // 0 classic, 1 FD without BRS, 2 FD+BRS subscription
uint32_t sent=0, received=0, matched=0, rejected=0, sequence=2000000;
uint32_t last_tx=0, started=0;

static void stop() {
    active=false;
    // Stop hardware retransmission too, not just new software requests.
    FLEXCANb_MCR(CAN3)|=FLEXCAN_MCR_FRZ|FLEXCAN_MCR_HALT;
    uint32_t at=micros();
    while(!(FLEXCANb_MCR(CAN3)&FLEXCAN_MCR_FRZ_ACK))
        if(micros()-at>10000){freeze_ok=false;return;}
}

static bool loopback(bool enabled) {
    FLEXCANb_MCR(CAN3) |= FLEXCAN_MCR_FRZ | FLEXCAN_MCR_HALT;
    uint32_t at=micros();
    while (!(FLEXCANb_MCR(CAN3)&FLEXCAN_MCR_FRZ_ACK))
        if (micros()-at>10000) return false;
    if(enabled) {
        FLEXCANb_MCR(CAN3)&=~FLEXCAN_MCR_SRX_DIS;
        FLEXCANb_CTRL1(CAN3)|=FLEXCAN_CTRL_LPB;
        // NXP FlexCAN: transceiver delay compensation is invalid in loopback.
        FLEXCANb_FDCTRL(CAN3)&=~(1UL<<15);
    } else {
        FLEXCANb_MCR(CAN3)|=FLEXCAN_MCR_SRX_DIS;
        FLEXCANb_CTRL1(CAN3)&=~FLEXCAN_CTRL_LPB;
    }
    FLEXCANb_CTRL1(CAN3)&=~FLEXCAN_CTRL_LOM;
    FLEXCANb_MCR(CAN3)&=~FLEXCAN_MCR_HALT;
    at=micros();
    while (FLEXCANb_MCR(CAN3)&FLEXCAN_MCR_FRZ_ACK)
        if (micros()-at>10000) return false;
    return true;
}
static void start(bool local) {
    active=false; internal=local;
    bus.begin();
    CANFD_timings_t timing;
    timing.clock=CLK_24MHz;timing.baudrate=1000000;
    timing.baudrateFD=2000000;timing.sample=75;
    ready=bus.setBaudRate(timing);
    bus.setRegions(64);bus.setMBFilter(REJECT_ALL);
    bus.setMB(MB0,RX,STD);bus.setMBFilter(MB0,ACCEPT_ALL);
    bus.setMB(MB13,TX,STD);
    freeze_ok=loopback(local);
    sent=received=matched=rejected=0;started=millis();last_tx=started;
    active=ready&&freeze_ok;
}
void setup() {
    digitalWrite(2,LOW);pinMode(2,OUTPUT);
    digitalWrite(8,LOW);pinMode(8,OUTPUT);
    Serial.begin(115200);
    start(true);stop(); // No frames until an explicit USB command.
}
void loop() {
    digitalWrite(2,LOW);digitalWrite(8,LOW);
    while(Serial.available()) {
        char c=Serial.read();
        if(c=='l')start(true);
        else if(c=='e'){external_format=2;start(false);}
        else if(c=='c'){external_format=0;start(false);}
        else if(c=='f'){external_format=1;start(false);}
        else if(c=='s')stop();
    }
    CANFD_message_t rx;
    for(unsigned i=0;i<64&&bus.read(rx);++i) {
        ++received;
        if(rx.id==0x6e4&&rx.len==8&&rx.edl&&rx.brs&&
           rx.buf[0]=='D'&&rx.buf[1]=='B'&&rx.buf[2]=='G')++matched;
    }
    uint32_t now=millis();
    if(active&&(!Serial||now-started>=10000))stop();
    if(active&&now-last_tx>=50) {
        last_tx=now;CANFD_message_t tx{};
        bool subscription=!internal&&external_format==2;
        tx.id=subscription?0x6a1:0x6e4;tx.len=8;
        tx.edl=internal||external_format!=0;tx.brs=internal||external_format==2;tx.seq=true;
        memcpy(tx.buf,subscription?"JG1\1":"DBG\1",4);
        uint32_t n=++sequence;memcpy(tx.buf+4,&n,4);
        if(bus.write(MB13,tx))++sent;else ++rejected;
    }
    static uint32_t logged=0;
    if(Serial&&now-logged>=200&&Serial.availableForWrite()>=1024) {
        logged=now;
        Serial.printf("{\"fw\":\"can3-debug-0.1.0-dev.4\",\"ms\":%lu,\"internal\":%d,\"active\":%d,\"ready\":%d,\"freeze_ok\":%d,\"sent\":%lu,\"rx\":%lu,\"matched\":%lu,\"rejected\":%lu,\"sequence\":%lu,\"motor_en\":%d,\"mcr\":%lu,\"ctrl1\":%lu,\"cbt\":%lu,\"fdcbt\":%lu,\"fdctrl\":%lu,\"ecr\":%lu,\"esr1\":%lu,\"clock\":%lu,\"tx31_mux\":%lu,\"rx30_mux\":%lu,\"rx_daisy\":%lu,\"rx30_level\":%d}\n",
            (unsigned long)now,internal,active,ready,freeze_ok,
            (unsigned long)sent,(unsigned long)received,(unsigned long)matched,
            (unsigned long)rejected,(unsigned long)sequence,digitalRead(2),
            (unsigned long)FLEXCANb_MCR(CAN3),(unsigned long)FLEXCANb_CTRL1(CAN3),
            (unsigned long)FLEXCANb_CBT(CAN3),(unsigned long)FLEXCANb_FDCBT(CAN3),
            (unsigned long)FLEXCANb_FDCTRL(CAN3),(unsigned long)FLEXCANb_ECR(CAN3),
            (unsigned long)FLEXCANb_ESR1(CAN3),(unsigned long)CCM_CSCMR2,
            (unsigned long)IOMUXC_SW_MUX_CTL_PAD_GPIO_EMC_36,
            (unsigned long)IOMUXC_SW_MUX_CTL_PAD_GPIO_EMC_37,
            (unsigned long)IOMUXC_CANFD_IPP_IND_CANRX_SELECT_INPUT,digitalRead(30));
    }
}
