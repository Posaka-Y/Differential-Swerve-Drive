/* LED node F303K8: Classic CAN 1Mbps, HSE 8MHz, PA11/12 AF9.
 * Tape PA6/PA7 held low. Isolated bench protocol: 6E4 -> 6E5 echo;
 * 6E6 heartbeat only for 1500ms after a host request. No unsolicited TX.
 * diagnostic: magic, phase, ms, fault, loopback, HSE, txOK, txFail,
 * rx, lastID, DLC, low, high, ESR, TSR, MSR, CR, CFGR, BTR, RXpin,
 * overrun, echoDrop, txRequests, loopbackESR. Remaining words reserved.
 */
#include <stdint.h>
#define R(a) (*(volatile uint32_t *)(a))
#define RCC 0x40021000UL
#define GPIO 0x48000000UL
#define CAN 0x40006400UL
__attribute__((section(".diagnostic"))) volatile uint32_t diagnostic[32];
static void fault(uint32_t code) {
    R(GPIO+0x18) = (1U<<23) | (1U<<22);
    diagnostic[3]=code;
    for (;;) { }
}
void Default_Handler(void) { fault(0xBADFA017); }
static int wait_bits(uint32_t addr, uint32_t mask, uint32_t value) {
    for (uint32_t n=0;n<2000000U;++n) if ((R(addr)&mask)==value) return 1;
    return 0;
}
static void reset_can(void) {
    R(RCC+0x10)|=1U<<25; R(RCC+0x10)&=~(1U<<25);
}
static void init_can(uint32_t timing) {
    R(CAN)=(1U<<6)|(1U<<4)|1U; /* ABOM + no automatic retries */
    if (!wait_bits(CAN+4,1,1)) fault(1);
    R(CAN+0x1C)=timing;
    R(CAN+0x200)=1;
    R(CAN+0x21C)=0; R(CAN+0x204)=0; R(CAN+0x20C)=1; R(CAN+0x214)=0;
    R(CAN+0x240)=0x6E4U<<21;
    R(CAN+0x244)=0xFFE00006U; /* exact standard data-frame ID */
    R(CAN+0x21C)=1; R(CAN+0x200)=0; R(CAN)&=~1U;
    if (!wait_bits(CAN+4,1,0)) fault(2);
}
static int send(uint32_t id,uint32_t dlc,uint32_t lo,uint32_t hi) {
    if (!(R(CAN+8)&(1U<<26))) return 0;
    R(CAN+0x184)=dlc; R(CAN+0x188)=lo; R(CAN+0x18C)=hi;
    R(CAN+0x180)=(id<<21)|1U; ++diagnostic[22]; return 1;
}
int main(void) {
    R(RCC+0x14)|=1U<<17;
    R(RCC+0x1C)|=1U<<25;
    (void)R(RCC+0x1C);
    R(GPIO+0x18)=(1U<<5)|((1U<<2|1U<<3|1U<<6|1U<<7)<<16);
    uint32_t pins=(3U<<4)|(3U<<6)|(3U<<10)|(3U<<12)|(3U<<14);
    R(GPIO)=(R(GPIO)&~pins)|(1U<<4)|(1U<<6)|(1U<<10)|(1U<<12)|(1U<<14);
    R(GPIO+0x24)=(R(GPIO+0x24)&~0x000FF000U)|0x00099000U;
    R(GPIO+0x0C)=(R(GPIO+0x0C)&~(15U<<22))|(1U<<22);
    R(GPIO)=(R(GPIO)&~(15U<<22))|(10U<<22);
    diagnostic[0]=0xF303CA01U; diagnostic[1]=1;
    /* Silent loopback first, using reset HSI 8MHz. */
    reset_can(); init_can(0xC0140000U);
    send(0x6E4,8,0x12345678,0xABCDEF01);
    if (!wait_bits(CAN+0x0C,3,1)) fault(3);
    if (R(CAN+0x1B0)!=(0x6E4U<<21) || (R(CAN+0x1B4)&15U)!=8 ||
        R(CAN+0x1B8)!=0x12345678 || R(CAN+0x1BC)!=0xABCDEF01) fault(4);
    diagnostic[4]=1; diagnostic[23]=R(CAN+0x18);
    reset_can(); diagnostic[1]=2;
    R(RCC)|=1U<<16;
    if (!wait_bits(RCC,1U<<17,1U<<17)) fault(5);
    diagnostic[5]=1;
    R(RCC+4)=1; /* HSE 8MHz, all buses /1 */
    if (!wait_bits(RCC+4,12,4)) fault(6);
    init_can(0x00140000U); /* 1+5+2 TQ, BRP1, sample point75% */
    diagnostic[22]=0; diagnostic[1]=3;
    R(0xE000E014UL)=7999; R(0xE000E018UL)=0; R(0xE000E010UL)=5;
    uint32_t activity=0,last_request=0,last_heartbeat=0,seen_host=0;
    for (;;) {
        uint32_t tsr=R(CAN+8);
        if (tsr&1U) {
            if (tsr&2U) ++diagnostic[6]; else ++diagnostic[7];
            R(CAN+8)=1;
        }
        uint32_t fifo=R(CAN+0x0C);
        if (fifo&16U) { ++diagnostic[20]; R(CAN+0x0C)=16; }
        if (fifo&3U) {
            uint32_t id=R(CAN+0x1B0),dlc=R(CAN+0x1B4)&15U;
            uint32_t lo=R(CAN+0x1B8),hi=R(CAN+0x1BC);
            ++diagnostic[8]; diagnostic[9]=id; diagnostic[10]=dlc;
            diagnostic[11]=lo; diagnostic[12]=hi; R(CAN+0x0C)=32;
            if (id==(0x6E4U<<21) && dlc<=8) {
                seen_host=1; last_request=diagnostic[2]; activity=200;
                if (!send(0x6E5,dlc,lo,hi)) ++diagnostic[21];
            }
        }
        if (R(0xE000E010UL)&(1U<<16)) {
            ++diagnostic[2]; if (activity) --activity;
            if (seen_host && diagnostic[2]-last_request<1500U &&
                diagnostic[2]-last_heartbeat>=1000U) {
                /* Wait for echo completion before reusing mailbox0. */
                if (!(R(CAN+8)&1U) && send(0x6E6,8,diagnostic[2],diagnostic[8]))
                    last_heartbeat=diagnostic[2];
            }
            R(GPIO+0x18)=diagnostic[2]%1000U<200U ? 1U<<2 : 1U<<18;
            R(GPIO+0x18)=activity ? 1U<<3 : 1U<<19;
        }
        diagnostic[13]=R(CAN+0x18); diagnostic[14]=R(CAN+8);
        diagnostic[15]=R(CAN+4); diagnostic[16]=R(RCC);
        diagnostic[17]=R(RCC+4); diagnostic[18]=R(CAN+0x1C);
        diagnostic[19]=(R(GPIO+0x10)>>11)&1U;
    }
}
