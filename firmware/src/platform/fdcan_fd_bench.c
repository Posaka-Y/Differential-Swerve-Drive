#include "platform/fdcan_fd_bench.h"

#include "platform/clock.h"
#include "platform/stm32g4xx_min.h"

/* STM32G4 FDCAN uses a fixed message RAM layout per instance (RM0440):
 * word offsets within the 0x350-byte instance block. Elements are always
 * FD-sized (2 header words + 16 data words) even in classic mode. */
enum {
    MSGRAM_INSTANCE_STRIDE_WORDS = 212U, /* 0x350 bytes */
    MSGRAM_RXFIFO0_OFFSET_WORDS = 44U,   /* 28 std + 8x2 ext filter words */
    MSGRAM_TXBUF_OFFSET_WORDS = 158U,    /* after RX FIFO1 and TX events */
    MSGRAM_ELEMENT_WORDS = 18U,
    INIT_TIMEOUT_LOOPS = 100000U,
};

typedef struct {
    fdcan_registers_t *regs;
    gpio_registers_t *port;
    uint8_t rx_pin;
    uint8_t tx_pin;
    uint8_t instance_index;
    uint8_t af;
} fdcan_hw_t;

static const fdcan_hw_t fdcan_hw[] = {
    [FDCAN_BUS_CENTRAL] = { FDCAN1, GPIOA, 11U, 12U, 0U, 9U },
    [FDCAN_BUS_C620] = { FDCAN2, GPIOB, 12U, 13U, 1U, 9U },
    [FDCAN_DRIVE_FD] = { FDCAN2, GPIOB, 12U, 13U, 1U, 9U },
    [FDCAN_SENSOR_CLASSIC] = { FDCAN3, GPIOA, 8U, 15U, 2U, 11U },
};

static bool fd_enabled(fdcan_bus_t bus)
{
    return bus == FDCAN_BUS_CENTRAL || bus == FDCAN_DRIVE_FD;
}

static volatile uint32_t *msgram_base(const fdcan_hw_t *hw)
{
    return (volatile uint32_t *)SRAMCAN_BASE +
           (uint32_t)hw->instance_index * MSGRAM_INSTANCE_STRIDE_WORDS;
}

static void configure_pins(const fdcan_hw_t *hw)
{
    RCC->AHB2ENR |= RCC_AHB2ENR_GPIOAEN | RCC_AHB2ENR_GPIOBEN;
    (void)RCC->AHB2ENR;

    const uint8_t pins[2] = { hw->rx_pin, hw->tx_pin };
    for (uint32_t i = 0U; i < 2U; ++i) {
        const uint32_t pin = pins[i];
        hw->port->MODER = (hw->port->MODER & ~(3UL << (pin * 2U))) |
                          (2UL << (pin * 2U));
        hw->port->OSPEEDR |= 3UL << (pin * 2U);
        hw->port->PUPDR &= ~(3UL << (pin * 2U));
        hw->port->AFR[pin / 8U] =
            (hw->port->AFR[pin / 8U] & ~(0xFUL << ((pin % 8U) * 4U))) |
            ((uint32_t)hw->af << ((pin % 8U) * 4U));
    }
}

bool fdcan_init(fdcan_bus_t bus, fdcan_mode_t mode)
{
    const fdcan_hw_t *hw = &fdcan_hw[bus];
    fdcan_registers_t *can = hw->regs;

    configure_pins(hw);

    RCC->APB1ENR1 |= RCC_APB1ENR1_FDCANEN;
    (void)RCC->APB1ENR1;
    RCC->CCIPR = (RCC->CCIPR & ~RCC_CCIPR_FDCANSEL_MASK) |
                 RCC_CCIPR_FDCANSEL_PCLK;

    can->CCCR |= FDCAN_CCCR_INIT;
    uint32_t guard = INIT_TIMEOUT_LOOPS;
    while ((can->CCCR & FDCAN_CCCR_INIT) == 0U) {
        if (--guard == 0U) {
            return false;
        }
    }
    can->CCCR |= FDCAN_CCCR_CCE;
#if defined(DRIVE_JIG_MONITOR) || defined(DRIVE_JOG_BENCH) || defined(DSD_DRIVE_CAN_APP)
    can->CCCR |= 1UL << 6; /* DAR: jig monitor never retries without a peer. */
#if defined(DRIVE_CLOSED_BENCH) || defined(DSD_DRIVE_CAN_APP)
    /* On the shared drive FD bus a lost arbitration must be retried. DAR=1
     * silently cancels those frames: unit1 wins, unit2/3 lose valid samples.
     * Keep one-shot transmission on the separate, possibly unpowered C620
     * bench bus; motor/link deadlines and current cancellation are unchanged. */
    if (bus == FDCAN_BUS_CENTRAL) can->CCCR &= ~(1UL << 6);
#endif
#endif

    can->CKDIV = 0U;

    /* 1 Mbps from the 16 MHz HSI kernel clock (PCLK1, no PLL):
     * 16 tq per bit = sync(1) + seg1(13) + seg2(2), sample point 87.5%.
     * Register fields hold value-minus-one. */
    if (clock_frequency_hz() != 16000000U) {
        return false;
    }
    can->NBTP = (1UL << 25) |  /* NSJW  = 2 tq */
                (0UL << 16) |  /* NBRP  = /1  */
                (12UL << 8) |  /* NTSEG1 = 13 tq */
                (1UL << 0);    /* NTSEG2 = 2 tq */

    /* RM0440: FDOE bit8, BRSE bit9. C620 remains classic. */
    can->CCCR &= ~((1UL << 8) | (1UL << 9));
    if (fd_enabled(bus)) {
        can->CCCR |= (1UL << 8) | (1UL << 9);
        /* HSI16 / 8 tq = 2 Mbps: sync1 + seg1=5 + seg2=2, SJW2.
         * TDC offset 6 kernel clocks; measured transceiver delay added by HW. */
        can->DBTP = (1UL << 23) | (4UL << 8) | (1UL << 4) | 1UL;
        can->TDCR = 6UL << 8;
    }

    /* Accept all standard/extended frames into RX FIFO0, no filters yet. */
    can->RXGFC = 0U;

    volatile uint32_t *ram = msgram_base(hw);
    for (uint32_t i = 0U; i < MSGRAM_INSTANCE_STRIDE_WORDS; ++i) {
        ram[i] = 0U;
    }

    if (mode == FDCAN_MODE_INTERNAL_LOOPBACK) {
        can->CCCR |= FDCAN_CCCR_TEST | FDCAN_CCCR_MON;
        can->TEST |= FDCAN_TEST_LBCK;
    } else {
        can->CCCR &= ~(FDCAN_CCCR_TEST | FDCAN_CCCR_MON);
    }

    can->CCCR &= ~FDCAN_CCCR_INIT;
    guard = INIT_TIMEOUT_LOOPS;
    while ((can->CCCR & FDCAN_CCCR_INIT) != 0U) {
        if (--guard == 0U) {
            return false;
        }
    }
    return true;
}

#ifdef DSD_CAN_RELAY
bool fdcan_send(fdcan_bus_t bus, const fdcan_frame_t *frame)
{
    return fdcan_send_guarded(bus,frame,1,0,0);
}

static bool write_tx_element(fdcan_bus_t bus, const fdcan_frame_t *frame, uint32_t put_index)
#else
bool fdcan_send(fdcan_bus_t bus, const fdcan_frame_t *frame)
#endif
{
#ifdef DRIVE_JIG_MONITOR
    if (bus != FDCAN_BUS_CENTRAL) return false; /* RX-only C620 boundary. */
#endif
    const fdcan_hw_t *hw = &fdcan_hw[bus];
    static const uint8_t lengths[16] = {0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64};
    uint32_t encoded = 0;
    while (encoded < 16 && lengths[encoded] != frame->dlc) ++encoded;
    if (encoded == 16 || (!frame->fd && frame->dlc > 8) ||
        (frame->fd && (!fd_enabled(bus) || frame->remote)) ||
        (frame->brs && !frame->fd)) {
        return false;
    }
#ifndef DSD_CAN_RELAY
    fdcan_registers_t *can = hw->regs;
    if (can->TXFQS & (1UL << 21)) return false;
    const uint32_t put_index = (can->TXFQS >> 16) & 3UL;
#endif
    volatile uint32_t *element = msgram_base(hw) + MSGRAM_TXBUF_OFFSET_WORDS +
                                 put_index * MSGRAM_ELEMENT_WORDS;

    uint32_t header0;
    if (frame->extended) {
        header0 = (1UL << 30) | (frame->id & 0x1FFFFFFFUL);
    } else {
        header0 = (frame->id & 0x7FFUL) << 18;
    }
    if (frame->remote) {
        header0 |= 1UL << 29;
    }
    element[0] = header0;
    element[1] = (encoded << 16) | (frame->fd ? 1UL << 21 : 0) |
                 (frame->brs ? 1UL << 20 : 0);
    for (uint32_t i = 0; i < 16; ++i) {
        uint32_t word = 0;
        for (uint32_t j = 0; j < 4; ++j) {
            uint32_t k = 4*i+j;
            if (k < frame->dlc) word |= (uint32_t)frame->data[k] << (8*j);
        }
        element[2+i] = word;
    }

#ifndef DSD_CAN_RELAY
    can->TXBAR = 1UL << put_index;
#endif
    return true;
}

#ifdef DSD_CAN_RELAY
bool fdcan_send_guarded(fdcan_bus_t bus, const fdcan_frame_t *frames, unsigned count,
                        bool (*allowed)(void), uint32_t *slot)
{
    const fdcan_hw_t *hw = &fdcan_hw[bus];
    fdcan_registers_t *can = hw->regs;
    // RM0440 Rev 9 p.1974: consecutive elements from TFQPI, one add request.
    const uint32_t status = can->TXFQS;
    uint32_t put_index = (status >> 16) & 3U;
    if (!count || count > 3 || put_index >= 3 || (status & (1UL << 21)) ||
        (count > 1 && ((status & 7U) < count || (can->TXBC & (1UL << 24))))) return false;
    uint32_t mask = 0;
    for (unsigned n = 0; n < count; ++n) {
        if (!write_tx_element(bus,frames+n,put_index)) return false;
        mask |= 1UL << put_index;
        put_index = (put_index + 1) % 3;
    }
    // An interrupt during any copy must leave the entire group unrequested.
    if (allowed && !allowed()) return false;
    can->TXBAR = mask;
    if (slot) *slot = mask;
    return true;
}
#endif

bool fdcan_receive(fdcan_bus_t bus, fdcan_frame_t *frame)
{
    const fdcan_hw_t *hw = &fdcan_hw[bus];
    fdcan_registers_t *can = hw->regs;

    if ((can->RXF0S & 0xFUL) == 0U) { /* F0FL: fill level */
        return false;
    }

    const uint32_t get_index = (can->RXF0S >> 8) & 3UL;
    volatile const uint32_t *element = msgram_base(hw) +
                                       MSGRAM_RXFIFO0_OFFSET_WORDS +
                                       get_index * MSGRAM_ELEMENT_WORDS;

    const uint32_t header0 = element[0];
    const uint32_t header1 = element[1];

    frame->extended = (header0 & (1UL << 30)) != 0U;
    frame->remote = (header0 & (1UL << 29)) != 0U;
    frame->id = frame->extended ? (header0 & 0x1FFFFFFFUL)
                                : ((header0 >> 18) & 0x7FFUL);
    static const uint8_t lengths[16] = {0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64};
    uint32_t dlc = (header1 >> 16) & 15U;
    frame->fd = (header1 & (1UL << 21)) != 0;
    frame->brs = (header1 & (1UL << 20)) != 0;
    if (!frame->fd && dlc > 8) {
        can->RXF0A = get_index;
        return false;
    }
    frame->dlc = lengths[dlc];
    for (unsigned i=0; i<frame->dlc; i+=4) {
        const uint32_t word = element[2+i/4];
        __builtin_memcpy(frame->data+i, &word, 4);
    }
    __builtin_memset(frame->data+frame->dlc, 0, 64-frame->dlc);
    can->RXF0A = get_index;
    return true;
}

uint32_t fdcan_protocol_status(fdcan_bus_t bus)
{
    return fdcan_hw[bus].regs->PSR;
}

#ifdef DSD_CAN_RELAY
/* The G474 has only three FIFO0 slots. Drain them independently of the
 * host codec, fusion, and the synchronous drive transmissions. Never call
 * the application or transmit from this interrupt. */
enum { DRIVE_IRQ=86, SENSOR_IRQ=88, RX_CAPACITY=16, RF0N=1u, RF0L=4u };
typedef struct {
    fdcan_rx_event_t events[RX_CAPACITY];
    uint32_t produced, consumed, losses;
} rx_queue_t;
static rx_queue_t sensor_queue, drive_queue;

static void drain(fdcan_bus_t bus,rx_queue_t *queue)
{
    fdcan_registers_t *can=fdcan_hw[bus].regs;
    uint32_t events=can->IR & (RF0N|RF0L);
    can->IR=events;  /* clear before draining, so later arrivals re-pend */
    if (events&RF0L) __atomic_fetch_add(&queue->losses,1,__ATOMIC_RELAXED);
    for (unsigned i=0;i<3;++i) {
        fdcan_frame_t frame;
        uint32_t arrival=clock_micros();
        if (!fdcan_receive(bus,&frame)) break;
        if (frame.extended || frame.remote) continue;
        if (bus==FDCAN_DRIVE_FD ? (!frame.fd || !frame.brs) : (frame.fd || frame.dlc!=8)) continue;
        uint32_t head=__atomic_load_n(&queue->produced,__ATOMIC_RELAXED);
        if (head-__atomic_load_n(&queue->consumed,__ATOMIC_ACQUIRE)>=RX_CAPACITY) {
            __atomic_fetch_add(&queue->losses,1,__ATOMIC_RELAXED);
            continue;
        }
        fdcan_rx_event_t *dst=&queue->events[head%RX_CAPACITY];
        dst->arrival_us=arrival;
        dst->id=(uint16_t)frame.id;
        dst->dlc=frame.dlc;
        __builtin_memcpy(dst->data,frame.data,frame.dlc);
        __atomic_store_n(&queue->produced,head+1,__ATOMIC_RELEASE);
    }
}

void FDCAN3_IT0_IRQHandler(void) { drain(FDCAN_SENSOR_CLASSIC,&sensor_queue); }
void FDCAN2_IT0_IRQHandler(void) { drain(FDCAN_DRIVE_FD,&drive_queue); }

static void enable_fifo_irq(fdcan_registers_t *can,unsigned irq)
{
    volatile uint32_t *iser=(volatile uint32_t *)0xe000e100u;
    volatile uint8_t *priority=(volatile uint8_t *)0xe000e400u;
    priority[irq]=0x10; /* below SysTick; no application work in the ISR */
    can->ILS &= ~1u;     /* FIFO0 group -> interrupt line 0 */
    can->IE |= RF0N|RF0L;
    can->ILE |= 1u;
    iser[irq/32]=1u<<(irq%32);
}

void fdcan_rx_start(void)
{
    enable_fifo_irq(FDCAN2,DRIVE_IRQ);
    enable_fifo_irq(FDCAN3,SENSOR_IRQ);
}

static rx_queue_t *queue_for(fdcan_bus_t bus)
{
    return bus==FDCAN_SENSOR_CLASSIC ? &sensor_queue : &drive_queue;
}

bool fdcan_rx_pop(fdcan_bus_t bus,uint32_t now_us,fdcan_rx_event_t *sample)
{
    rx_queue_t *queue=queue_for(bus);
    uint32_t tail=__atomic_load_n(&queue->consumed,__ATOMIC_RELAXED);
    if (tail==__atomic_load_n(&queue->produced,__ATOMIC_ACQUIRE)) return false;
    const fdcan_rx_event_t *src=&queue->events[tail%RX_CAPACITY];
    /* The interrupt may have arrived after this iteration's clock sample. */
    if (now_us-src->arrival_us>=0x80000000u) return false;
    *sample=*src;
    __atomic_store_n(&queue->consumed,tail+1,__ATOMIC_RELEASE);
    return true;
}

uint32_t fdcan_rx_losses(fdcan_bus_t bus)
{
    return __atomic_load_n(&queue_for(bus)->losses,__ATOMIC_RELAXED);
}
#endif

bool fdcan_filter_drive_v3(uint8_t unit_id)
{
    if (unit_id < 1 || unit_id > 3) return false;
    fdcan_registers_t *can = FDCAN1;
    can->CCCR |= FDCAN_CCCR_INIT;
    uint32_t guard = INIT_TIMEOUT_LOOPS;
    while (!(can->CCCR & FDCAN_CCCR_INIT)) if (--guard == 0) return false;
    can->CCCR |= FDCAN_CCCR_CCE;
    volatile uint32_t *ram = msgram_base(&fdcan_hw[FDCAN_BUS_CENTRAL]);
    /* Standard filter element: SFT[31:30]=1 dual ID, SFEC[29:27]=1 -> FIFO0,
     * SFID1[26:16], SFID2[10:0] (RM0440 FDCAN standard message ID filter). */
    const uint32_t pairs[4][2] = {
        {0x010U, 0x021U},
        {0x230U + unit_id, 0x410U + unit_id},
        {0x430U + unit_id, 0x680U + unit_id},
        {0x6A0U + unit_id, 0x5C0U},
    };
    for (uint32_t i = 0; i < 4; ++i)
        ram[i] = (1UL << 30) | (1UL << 27) | (pairs[i][0] << 16) | pairs[i][1];
    /* LSS=4, non-matching std/ext rejected (ANFS=ANFE=2), remote rejected. */
    can->RXGFC = (4UL << 16) | (2UL << 4) | (2UL << 2) | 3UL;
    can->CCCR &= ~FDCAN_CCCR_INIT;
    guard = INIT_TIMEOUT_LOOPS;
    while (can->CCCR & FDCAN_CCCR_INIT) if (--guard == 0) return false;
    return true;
}

bool fdcan_filter_central_unit(uint8_t unit_id)
{
    if (unit_id < 1 || unit_id > 3) return false;
    fdcan_registers_t *can = FDCAN1;
    can->CCCR |= FDCAN_CCCR_INIT;
    uint32_t guard = INIT_TIMEOUT_LOOPS;
    while (!(can->CCCR & FDCAN_CCCR_INIT)) if (--guard == 0) return false;
    can->CCCR |= FDCAN_CCCR_CCE;
    volatile uint32_t *ram = msgram_base(&fdcan_hw[FDCAN_BUS_CENTRAL]);
    const uint32_t ids[3] = {0x010, 0x020, 0x130U + unit_id};
    for (uint32_t i=0;i<3;++i)
        ram[i] = (2UL<<30) | (1UL<<27) | (ids[i]<<16) | 0x7ffUL;
    /* Three standard mask filters -> FIFO0; reject nonmatches and remotes. */
    can->RXGFC = (3UL<<16) | (2UL<<4) | (2UL<<2) | 3UL;
    can->CCCR &= ~FDCAN_CCCR_INIT;
    guard = INIT_TIMEOUT_LOOPS;
    while (can->CCCR & FDCAN_CCCR_INIT) if (--guard == 0) return false;
    return true;
}
