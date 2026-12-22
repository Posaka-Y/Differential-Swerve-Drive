#include "platform/odom_f405.h"
#define R(a) (*(volatile uint32_t *)(a))
#define B(a) (*(volatile uint8_t *)(a))
#define RCC 0x40023800U
#define GA 0x40020000U
#define GB 0x40020400U
#define GC 0x40020800U
#define GD 0x40020c00U
#define CAN 0x40006400U
#define SPI 0x40003c00U
#define FLASH 0x40023c00U
volatile uint32_t odom_diag[48] __attribute__((section(".diagnostic")));
static uint32_t last_cycle;static uint64_t ticks;
static const uint32_t timers[3]={0x40000000U,0x40000400U,0x40000800U};
static void fault(uint32_t code){odom_diag[3]=code;R(GB+24)=1U<<11;for(;;){}}
void Default_Handler(void){fault(0xbadfa017U);}
static int wait(uint32_t a,uint32_t mask,uint32_t value){for(unsigned i=0;i<2000000;++i)if((R(a)&mask)==value)return 1;return 0;}
static void pin(uint32_t port,unsigned n,unsigned mode,unsigned af){
    unsigned s=n*2;R(port)=(R(port)&~(3U<<s))|(mode<<s);
    R(port+4)&=~(1U<<n);R(port+8)|=1U<<s;
    R(port+12)=(R(port+12)&~(3U<<s))|((mode==2?2U:0U)<<s);
    uint32_t a=port+32+(n/8)*4;s=(n%8)*4;R(a)=(R(a)&~(15U<<s))|(af<<s);
}
uint64_t odom_hw_time(void){uint32_t c=R(0xe0001004U);ticks+=(uint32_t)(c-last_cycle);last_cycle=c;return ticks/48;}
static bool compact;
void odom_hw_init_compact(void){compact=true;odom_hw_init();}
void odom_hw_init(void){
    R(0xe000ed88U)|=0xfU<<20;__asm volatile("dsb\nisb");
#ifdef DSD_ODOM_CAN_APP
    R(0xe000ed08U)=0x08010000U;
#else
    R(0xe000ed08U)=0x08000000U;
#endif
    __asm volatile("dsb\nisb" ::: "memory");
    R(RCC+0x30)|=15;R(RCC+0x40)|=7U|(1U<<15)|(1U<<25);
    pin(GA,5,1,0);pin(GB,10,1,0);pin(GB,11,1,0);R(GB+24)=3U<<26;
    R(RCC)|=1U<<16;if(!wait(RCC,1U<<17,1U<<17))fault(1);
    R(RCC+8)=1;if(!wait(RCC+8,12,4))fault(2);
    /* HSE8 / M8 * N192 / P4 = 48MHz. APB1 /2 = 24MHz.
       Flash one wait state at 3.3V; instruction cache only (journal readback). */
    R(FLASH)=0x301U;
    R(RCC+4)=8U|(192U<<6)|(1U<<16)|(1U<<22)|(4U<<24);
    R(RCC)|=1U<<24;if(!wait(RCC,1U<<25,1U<<25))fault(8);
    R(RCC+8)=2U|(4U<<10);if(!wait(RCC+8,12,8))fault(9);
    pin(GA,0,2,1);pin(GA,1,2,1);pin(GA,6,2,2);pin(GA,7,2,2);pin(GB,6,2,2);pin(GB,7,2,2);
    R(RCC+0x20)|=7;R(RCC+0x20)&=~7U;
    for(unsigned i=0;i<3;++i){uint32_t t=timers[i];R(t+0x28)=0;R(t+0x2c)=65535;R(t+0x18)=0x3131;R(t+0x20)=0x11;R(t+8)=3;R(t+0x14)=1;R(t+0x24)=0;R(t)=1;}
    pin(GA,11,2,9);pin(GA,12,2,9);R(GA+12)=(R(GA+12)&~(3U<<22))|(1U<<22);
    if(compact) R(CAN)=(1U<<6)|1; /* ABOM, hardware retries until ABRQ0 */
    else R(CAN)=(1U<<6)|(1U<<4)|1; /* legacy fragmented stream: one shot */
    if(!wait(CAN+4,1,1))fault(3);
    R(CAN+0x1c)=0x00140002U;R(CAN+0x200)=(14U<<8)|1;
    R(CAN+0x21c)=0;R(CAN+0x204)=0;R(CAN+0x20c)=1;R(CAN+0x214)=0;
    R(CAN+0x240)=0x6b4U<<21;R(CAN+0x244)=0xffe00006U;
    R(CAN+0x21c)=1;R(CAN+0x200)&=~1U;R(CAN)&=~1U;if(!wait(CAN+4,1,0))fault(4);
    R(GD+24)=1U<<2;pin(GD,2,1,0);pin(GC,10,2,6);pin(GC,11,2,6);pin(GC,12,2,6);
    R(SPI)=(1U<<9)|(1U<<8)|(1U<<2)|(4U<<3)|(1U<<6); /* APB1 24MHz /32 = 750kHz */
    R(0xe000edfcU)|=1U<<24;R(0xe0001004U)=0;R(0xe0001000U)|=1;
    odom_diag[0]=0x4f445631U;odom_diag[38]=R(RCC+8);odom_diag[39]=R(CAN+0x1c);
}
void odom_hw_counts(uint16_t c[3]){for(unsigned i=0;i<3;++i)c[i]=(uint16_t)R(timers[i]+0x24);}
int odom_hw_rx(uint16_t *id,uint8_t d[8]){
    uint32_t f=R(CAN+12);if(f&16){++odom_diag[9];R(CAN+12)=16;}
    if(!(f&3))return 0;
    uint32_t a=R(CAN+0x1b0),n=R(CAN+0x1b4)&15,lo=R(CAN+0x1b8),hi=R(CAN+0x1bc);R(CAN+12)=32;
    if((a&6)||n!=8)return 0;
    *id=(uint16_t)(a>>21);
    for(unsigned i=0;i<4;++i){d[i]=(uint8_t)(lo>>(8*i));d[i+4]=(uint8_t)(hi>>(8*i));}++odom_diag[6];return 1;
}
/* Poll both V3 builds between samples. Hardware retries are transparent:
 * diagnostics count reported failures and explicit software retries only. */
enum {
    RQCP0=1U, TXOK0=2U, ALST0=4U, TERR0=8U, ABRQ0=1U<<7, TME0=1U<<26,
    ERROR_RETRY_US=350, ARBITRATION_RETRY_US=440, CANCEL_AT_US=600
};
static struct {
    uint64_t started;
    uint32_t request;
    uint8_t sequence, retries;
    bool sample, saw_error, cancelling;
} tx;
static uint8_t sample_sequence;
static can1_tx_fault_t first_drop;

static void count_tx(unsigned index)
{
    if (odom_diag[index]!=UINT32_MAX) ++odom_diag[index];
}

static void drop(uint16_t id, uint8_t sequence, uint8_t retries, uint8_t reason, uint64_t age,
                 uint32_t status, uint32_t esr)
{
    if (!first_drop.detail) {
        first_drop=(can1_tx_fault_t){
            age>UINT16_MAX ? UINT16_MAX : (uint16_t)age, sequence,
            (uint8_t)((reason<<4)|(retries<<2)|(id-CAN1_ODOM_XY)),
            (uint8_t)status, (uint8_t)esr, (uint8_t)(esr>>16), (uint8_t)(esr>>24)};
    }
    count_tx(ODOM_TX_DROP);
}

bool odom_hw_first_drop(can1_tx_fault_t *out)
{
    if (!first_drop.detail) return false;
    *out=first_drop;
    return true;
}

static void complete_tx(uint64_t now, bool may_retry)
{
    if (!tx.request) return;
    uint32_t status=R(CAN+8);
    uint64_t age=now-tx.started;
    if (!(status&RQCP0)) {
        if (!tx.cancelling && (age>=CANCEL_AT_US || (R(CAN+0x18)&4))) {
            R(CAN+8)=ABRQ0;
            tx.cancelling=true;
        }
        return;
    }
    R(CAN+8)=RQCP0;
    if (status&TXOK0) {
        ++odom_diag[7];
    } else {
        ++odom_diag[8];
        if (tx.sample) {
            if (status&ALST0) count_tx(ODOM_TX_ALST);
            if (status&TERR0) {
                count_tx(ODOM_TX_TERR);
                tx.saw_error=true;
            }
            // Only pure arbitration losses get a second chance. Reserve at
            // least 160 us before cancellation, always from the FIRST TXRQ.
            uint32_t esr=R(CAN+0x18);
            uint8_t reason;
            if (tx.cancelling) reason=CAN1_TX_ABORT;
            else if (!may_retry) reason=CAN1_TX_NEXT_SLOT;
            else if (esr&7) reason=CAN1_TX_BUS_STATE;
            else if (!(status&TME0)) reason=CAN1_TX_BUSY;
            else if (!(status&(ALST0|TERR0))) reason=CAN1_TX_NO_RESULT;
            else if (tx.retries>=(tx.saw_error ? 1 : 2)) reason=CAN1_TX_RETRY_LIMIT;
            else if (age>=(tx.saw_error ? ERROR_RETRY_US : ARBITRATION_RETRY_US)) reason=CAN1_TX_LATE;
            else {
                /* Mailbox 0 is still ours. DLC and both data words are unchanged. */
                count_tx(ODOM_TX_RETRY);
                ++tx.retries;
                R(CAN+0x180)=tx.request;
                return;
            }
            drop(tx.request>>21,tx.sequence,tx.retries,reason,age,status,esr);
        }
    }
    tx.request=0;
}

void odom_hw_tx_poll(uint64_t now_us)
{
    complete_tx(now_us,true);
}

int odom_hw_tx(uint16_t id,const uint8_t d[8]){
    if (compact) {
        bool sample=id>=CAN1_ODOM_XY && id<=CAN1_IMU_COMPACT;
        if (tx.request) complete_tx(odom_hw_time(),false);
        if (id==CAN1_ODOM_XY) ++sample_sequence;
        odom_diag[10]=R(CAN+0x18);
        uint32_t status=R(CAN+8);
        if (tx.request || (odom_diag[10]&4) || !(status&TME0)) {
            if (sample) drop(id,sample_sequence,0,(odom_diag[10]&4) ? CAN1_TX_BUS_STATE : CAN1_TX_BUSY,
                             0,status,odom_diag[10]);
            return 0;
        }
        tx.started=odom_hw_time();
        tx.request=((uint32_t)id<<21)|1;
        tx.sample=sample;
        tx.sequence=sample_sequence;
        tx.retries=0;
        tx.saw_error=tx.cancelling=false;
    } else {
        uint32_t tsr=R(CAN+8);
        if(tsr&1){
            if(tsr&2)++odom_diag[7];
            else{
                ++odom_diag[8];
                R(CAN+8)=1;return 0; /* legacy fragmented stream drops a partial block */
            }
            R(CAN+8)=1;
        }
        odom_diag[10]=R(CAN+0x18);if(odom_diag[10]&4)return 0;
        if(!(R(CAN+8)&(1U<<26)))return 0;
    }
    uint32_t lo=0,hi=0;for(unsigned i=0;i<4;++i){lo|=(uint32_t)d[i]<<(8*i);hi|=(uint32_t)d[i+4]<<(8*i);}
    R(CAN+0x184)=8;R(CAN+0x188)=lo;R(CAN+0x18c)=hi;R(CAN+0x180)=((uint32_t)id<<21)|1;return 1;
}
uint64_t odom_hw_boot(void){
    /* Append-only sector11 journal. Never erases; stop when full.
       Occupied torn records are consumed too, so a power cut cannot reuse an ID. */
    const uint32_t start=0x080e0000U,end=0x08100000U;uint32_t next=start;
    for(uint32_t a=start;a<end;a+=16)if(R(a)!=0xffffffffU||R(a+4)!=0xffffffffU||R(a+8)!=0xffffffffU||R(a+12)!=0xffffffffU)next=a+16;
    if(next>=end)fault(5);
    uint64_t boot=(next-start)/16+1;
    R(FLASH+4)=0x45670123U;R(FLASH+4)=0xcdef89abU;
    if(R(FLASH+16)&(1U<<31))fault(6);
    R(FLASH+12)=0xf3U;R(FLASH+16)=(2U<<8)|1U;
    uint32_t v[4]={(uint32_t)boot,(uint32_t)(boot>>32),~(uint32_t)boot,~(uint32_t)(boot>>32)};
    for(unsigned i=0;i<4;++i){R(next+i*4)=v[i];if(!wait(FLASH+12,1U<<16,0)||(R(FLASH+12)&0xf2U)||R(next+i*4)!=v[i])fault(7);R(FLASH+12)=1;}
    R(FLASH+16)=1U<<31;return boot;
}
static int spi_byte(uint8_t tx,uint8_t *rx){
    for(unsigned i=0;i<2000;++i)if(R(SPI+8)&2){B(SPI+12)=tx;goto sent;}
    return 0;
sent:for(unsigned i=0;i<2000;++i)if(R(SPI+8)&1){*rx=B(SPI+12);return 1;}return 0;
}
static int imu_transfer(uint8_t addr,uint8_t *data,unsigned n,int read){
    uint8_t discard;R(GD+24)=1U<<18;int ok=spi_byte(addr|(read?128:0),&discard);
    for(unsigned i=0;i<n&&ok;++i)ok=spi_byte(read?0:data[i],read?&data[i]:&discard);
    if(ok){unsigned limit=2000;while((R(SPI+8)&128)&&--limit){}if(!limit)ok=0;}
    R(GD+24)=1U<<2;
    if(!ok){R(SPI)&=~(1U<<6);R(SPI)|=1U<<6;++odom_diag[15];}return ok;
}
int odom_hw_imu_init(void){
    uint8_t v=0;if(!imu_transfer(0x76,&v,1,0)||!imu_transfer(0x75,&v,1,1))return 0;
    odom_diag[14]=v;if(v!=0x47)return 0;
    v=6;if(!imu_transfer(0x4f,&v,1,0)||!imu_transfer(0x50,&v,1,0))return 0;
    v=15;if(!imu_transfer(0x4e,&v,1,0))return 0;return 1;
}
int odom_hw_imu_read(int16_t values[7]){
    uint8_t status=0,b[14];if(!imu_transfer(0x2d,&status,1,1)||!(status&8))return 0;
    if(!imu_transfer(0x1d,b,14,1))return 0;
    for(unsigned i=0;i<7;++i)if((int16_t)((uint16_t)b[i*2]<<8|b[i*2+1])==INT16_MIN)return 0;
    for(unsigned i=0;i<7;++i)values[i]=(int16_t)((uint16_t)b[i*2]<<8|b[i*2+1]);
    return 1;
}
