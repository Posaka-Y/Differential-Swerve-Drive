#include <Arduino.h>
#include <FlexCAN_T4.h>

// Classic CAN2 diagnosis only. GPIO2/8 fixed LOW, no actuator/save requests.
// l = internal loopback; e = external DBG+echo; s = freeze including retries.
FlexCAN_T4<CAN2,RX_SIZE_256,TX_SIZE_16> bus;
bool active=false,internal=true,freeze_ok=true;
bool gpio_test=false;
uint32_t gpio_started=0;
bool rx_probe=false;
bool tx_pulse=false;
bool burst=false;
uint32_t pulse_count=0,rx_low_samples=0;
volatile uint32_t rx_edges=0;
static void rxEdge(){++rx_edges;}
uint32_t sent=0,received=0,matched=0,rejected=0,sequence=0,started=0,last_tx=0;
bool seen[100]={};
static void stop() {
    if(gpio_test)digitalWrite(1,HIGH);
    if(rx_probe)detachInterrupt(digitalPinToInterrupt(0));
    rx_probe=false;
    tx_pulse=false;
    burst=false;
    gpio_test=false;
    active=false;FLEXCANb_MCR(CAN2)|=FLEXCAN_MCR_FRZ|FLEXCAN_MCR_HALT;
    uint32_t at=micros();
    while(!(FLEXCANb_MCR(CAN2)&FLEXCAN_MCR_FRZ_ACK))
        if(micros()-at>10000){freeze_ok=false;return;}
}
static void start(bool local) {
    if(rx_probe)detachInterrupt(digitalPinToInterrupt(0));
    rx_probe=false;
    tx_pulse=false;
    burst=false;
    gpio_test=false;
    active=false;internal=local;
    bus.begin();bus.setBaudRate(1000000);bus.enableFIFO();bus.setMB(MB8,TX,STD);
    bus.enableLoopBack(local);
    sent=received=matched=rejected=sequence=0;memset(seen,0,sizeof(seen));
    started=last_tx=millis();active=true;freeze_ok=true;
}
void setup() {
    digitalWrite(2,LOW);pinMode(2,OUTPUT);
    digitalWrite(8,LOW);pinMode(8,OUTPUT);Serial.begin(115200);
    start(true);stop();
}
void loop() {
    digitalWrite(2,LOW);digitalWrite(8,LOW);
    while(Serial.available()) {
        char c=Serial.read();
        if(c=='l')start(true);else if(c=='e')start(false);else if(c=='s')stop();
        else if(c=='g') {
            stop();pinMode(1,OUTPUT);digitalWrite(1,HIGH);pinMode(0,INPUT);
            gpio_started=millis();gpio_test=true;
        }
        else if(c=='r'||c=='p'||c=='b') {
            stop();pinMode(1,OUTPUT);digitalWrite(1,HIGH);pinMode(0,INPUT);
            rx_edges=0;gpio_started=millis();rx_probe=true;
            tx_pulse=c=='p'||c=='b';burst=c=='b';last_tx=millis();
            pulse_count=rx_low_samples=0;
            attachInterrupt(digitalPinToInterrupt(0),rxEdge,CHANGE);
        }
    }
    CAN_message_t rx;
    for(unsigned i=0;i<64&&bus.read(rx);++i) {
        ++received;
        if(!rx.flags.extended&&!rx.flags.remote&&rx.id==(internal?0x6e4:0x6e5)&&
           rx.len==8&&!memcmp(rx.buf,"DBG\1",4)) {
            uint32_t n;memcpy(&n,rx.buf+4,4);
            if(n>0&&n<=sequence&&n<100&&!seen[n]){seen[n]=true;++matched;}
        }
    }
    uint32_t now=millis();
    // CAN2 must be isolated to the CANable for this static logic test.
    // TCAN TXD dominant timeout means a held LOW is not a held dominant bus.
    // This tests only MCU TX / transceiver TXD voltage and RXD logic.
    if(gpio_test) {
        if(!Serial||now-gpio_started>=30000)stop();
        else digitalWrite(1,((now-gpio_started)/2000)%2?LOW:HIGH);
    }
    if(rx_probe&&(!Serial||now-gpio_started>=(burst?30000U:5000U)))stop();
    if(rx_probe&&tx_pulse&&(burst||now-last_tx>=100)) {
        last_tx=now;
        digitalWrite(1,LOW);delayMicroseconds(50);
        rx_low_samples+=digitalRead(0)==LOW;++pulse_count;
        delayMicroseconds(50);digitalWrite(1,HIGH);
        if(burst)delayMicroseconds(100);
    }
    if(active&&(!Serial||now-started>=5000))stop();
    if(active&&now-last_tx>=100) {
        last_tx=now;CAN_message_t tx{};tx.id=0x6e4;tx.len=8;tx.seq=true;
        memcpy(tx.buf,"DBG\1",4);uint32_t n=++sequence;memcpy(tx.buf+4,&n,4);
        if(bus.write(MB8,tx))++sent;else ++rejected;
    }
    static uint32_t logged=0;
    if(Serial&&now-logged>=200&&Serial.availableForWrite()>=512) {
        logged=now;
        Serial.printf("{\"fw\":\"can2-debug-0.1.0-dev.6\",\"ms\":%lu,\"internal\":%d,\"active\":%d,\"freeze_ok\":%d,\"motor_en\":%d,\"sent\":%lu,\"rx\":%lu,\"matched\":%lu,\"rejected\":%lu,\"mcr\":%lu,\"ctrl1\":%lu,\"ecr\":%lu,\"esr1\":%lu,\"tx1_mux\":%lu,\"rx0_mux\":%lu,\"rx_daisy\":%lu,\"gpio_test\":%d,\"tx_level\":%d,\"rx_level\":%d,\"rx_probe\":%d,\"rx_edges\":%lu,\"pulse_count\":%lu,\"rx_low_samples\":%lu}\n",
            (unsigned long)now,internal,active,freeze_ok,digitalRead(2),
            (unsigned long)sent,(unsigned long)received,(unsigned long)matched,
            (unsigned long)rejected,(unsigned long)FLEXCANb_MCR(CAN2),
            (unsigned long)FLEXCANb_CTRL1(CAN2),(unsigned long)FLEXCANb_ECR(CAN2),
            (unsigned long)FLEXCANb_ESR1(CAN2),
            (unsigned long)IOMUXC_SW_MUX_CTL_PAD_GPIO_AD_B0_02,
            (unsigned long)IOMUXC_SW_MUX_CTL_PAD_GPIO_AD_B0_03,
            (unsigned long)IOMUXC_FLEXCAN2_RX_SELECT_INPUT,
            gpio_test,digitalRead(1),digitalRead(0),rx_probe,(unsigned long)rx_edges,(unsigned long)pulse_count,(unsigned long)rx_low_samples);
    }
}
