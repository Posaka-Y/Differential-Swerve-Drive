/* The application has already set up CAN, the board clock and the LED GPIOs.
 * No HAL callbacks, interrupt handlers, DMA or Flash-resident tables needed. */
#include "platform/update_wave.h"
#include "platform/wave_io.h"
#ifdef LED_WAVE_TAPE
#include "platform/wave_tape.h"
#endif

#define REG(a) (*(volatile uint32_t *)(a))
#define DWT REG(0xe0001004U)
#if defined(STM32G474xx)
#include "platform/stm32g4xx_min.h"
#include "platform/fdcan_fd_bench.h"
enum { MHZ=16 };
#elif defined(ODOM_CAN_MAINTENANCE)
enum { MHZ=48 };
#else
enum { MHZ=64 };
#endif

static inline void lamps(unsigned m)
{
#if defined(LED_CAN_MAINTENANCE)
    /* D221, D222, D223: RUN, COMM, PWR. PWR is MCU-driven on this PCB. */
    unsigned a = ((m&3U)<<2) | ((m&4U)<<3);
    REG(0x48000018U) = a | ((a ^ 0x2cU)<<16);
#else
    unsigned a = (m&1U)<<5;
#if defined(ODOM_CAN_MAINTENANCE)
    /* ODOM D8,D10,D9 are RUN,ERR,COMM in physical order. */
    unsigned b = ((m&2U)<<10) | ((m&4U)<<8);
    REG(0x40020018U) = a | ((a ^ 32U)<<16);
    REG(0x40020418U) = b | ((b ^ 0xc00U)<<16);
#else
    /* Drive D8,D9,D10 are RUN,COMM,ERR. Never touch PB12/PB13. */
    unsigned b = (m&6U)<<9;
    GPIOA->BSRR = a | ((a ^ 32U)<<16);
    GPIOB->BSRR = b | ((b ^ 0xc00U)<<16);
#endif
#endif
}

void wave_io_init(void)
{
#ifdef STM32G474xx
    GPIOB->OTYPER &= ~0xc00U;
    GPIOB->PUPDR &= ~(15U<<20);
    GPIOB->MODER = (GPIOB->MODER & ~(15U<<20)) | (5U<<20);
#endif
    REG(0xe000edfcU) |= 1U<<24;
    DWT = 0;
    REG(0xe0001000U) |= 1U;
}

/* Inactivity is short compared with one 32-bit cycle-counter revolution.
 * Use unsigned cycle differences for deadlines, including across rollover. */
uint32_t wave_cycles(void) { return DWT; }
bool wave_expired(uint32_t start, unsigned ms)
{
    return DWT - start >= ms * (1000U * MHZ);
}

/* Observe the actual GPIO input registers before the next PWM write. This
 * checks pin activity without a probe. It cannot measure emitted light. */
static uint32_t observed, previous_busy;
uint32_t wave_report(void)
{
#ifdef LED_WAVE_TAPE
    return observed | (0xaU << 12); /* INFO(2) is available */
#else
    return observed;
#endif
}

static void animate(bool flash_busy)
{
#if defined(LED_CAN_MAINTENANCE)
    unsigned a=REG(0x48000010U);
    unsigned sample=((a>>2)&3U) | ((a>>3)&4U);
#elif defined(ODOM_CAN_MAINTENANCE)
    unsigned b=REG(0x40020410U);
    unsigned sample=((REG(0x40020010U)>>5)&1U) | ((b>>10)&2U) | ((b>>8)&4U);
#else
    unsigned sample=((GPIOA->IDR>>5)&1U) | ((GPIOB->IDR>>9)&6U);
#endif
    unsigned levels=sample | ((sample^7U)<<3);
    observed |= levels;
    if (flash_busy) {
        if ((observed & 0xfc0U) && previous_busy!=sample && (observed>>16)<0xffffU)
            observed+=1U<<16;
        previous_busy=sample;
        observed |= levels<<6;
    }
    lamps(update_wave_mask(DWT / (32U * MHZ)));
}

#if !defined(STM32G474xx)
#define CAN 0x40006400U
#endif

#ifdef LED_WAVE_TAPE
/* Continue handling STATE even inside a blocking page erase/program.
 * Never consume update fragments here: only the main loop may do that. */
static bool take_state(void)
{
    if (!(REG(CAN+12)&3U) || REG(CAN+0x1b0)!=(0x606U<<21)) return false;
    if ((REG(CAN+0x1b4)&15U)==8) tape_state(REG(CAN+0x1b8),REG(CAN+0x1bc));
    REG(CAN+12)=32;
    return true;
}
#endif

void wave_busy(void)
{
    animate(true);
#ifdef LED_WAVE_TAPE
    (void)take_state();
    tape_poll(true);
#endif
}

uint32_t wave_service(void)
{
    animate(false);
#ifdef LED_WAVE_TAPE
    tape_poll(false);
#endif
#ifdef STM32G474xx
    /* The drive's existing IWDG remains live. Never feed from an unbounded
     * flash-busy wait, or if the cycle counter stops. */
    static uint32_t last;
    if (wave_expired(last,1)) {
        last = DWT;
        REG(0x40003000U) = 0xaaaa;
    }
#endif
    return DWT / MHZ;
}

#ifdef STM32G474xx
bool wave_read(unsigned unit, uint8_t request[32])
{
    fdcan_frame_t f;
    if (!fdcan_receive(FDCAN_BUS_CENTRAL,&f) || f.id!=0x410U+unit ||
        f.extended || f.remote || !f.fd || !f.brs || f.dlc!=32) return false;
    __builtin_memcpy(request,f.data,32);
    return true;
}

void wave_reply(unsigned unit, uint8_t reply[35])
{
    fdcan_frame_t f = { .id=0x5d0U+unit, .fd=true, .brs=true, .dlc=32 };
    __builtin_memcpy(f.data,reply,32);
    (void)fdcan_send(FDCAN_BUS_CENTRAL,&f);
}
#else
#include "platform/odom_update.h"
static odom_packet_t packet;

bool wave_read(unsigned unit, uint8_t request[32])
{
#ifdef LED_WAVE_TAPE
    if (take_state()) return false;
#endif
    if (!(REG(CAN+12)&3U)) return false;
    uint32_t id=REG(CAN+0x1b0), dlc=REG(CAN+0x1b4)&15U;
    uint32_t frame[2]={REG(CAN+0x1b8),REG(CAN+0x1bc)};
    REG(CAN+12)=32;
    if (id != ((0x6b0U+unit)<<21) || dlc!=8 ||
        !odom_fragment(&packet,(const uint8_t *)frame,DWT/MHZ)) return false;
    __builtin_memcpy(request,packet.data,32);
    return true;
}

void wave_reply(unsigned unit, uint8_t reply[35])
{
    odom_wrap(reply);
    uint32_t start=DWT;
    for (unsigned i=0;i<5;i++) {
        uint32_t words[2];
        uint8_t *data=(uint8_t *)words;
        data[0]=0xe0U+i;
        __builtin_memcpy(data+1,reply+i*7,7);
        while (!(REG(CAN+8)&(1U<<26))) {
            animate(false);
            if (wave_expired(start,10)) return;
        }
        REG(CAN+8)=1; /* clear previous TX completion on mailbox 0 */
        REG(CAN+0x184)=8;
        REG(CAN+0x188)=words[0];
        REG(CAN+0x18c)=words[1];
        REG(CAN+0x180)=((0x6d0U+unit)<<21)|1;
    }
}
#endif
