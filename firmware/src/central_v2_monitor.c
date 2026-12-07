#include "platform/clock.h"
#include "platform/fdcan_fd_bench.h"
#include "tusb.h"
#include "stm32g4xx.h"

#include <stdio.h>
#include <string.h>
#ifdef CENTRAL_V2_LED_INDICATOR
#include "led_indicator.h"
#ifdef CENTRAL_V2_BATTERY
#include "battery.h"
#endif
#endif
#ifdef CENTRAL_V2_DRIVE_BENCH_UNIT
#include "drive_bench.h"
#define STRINGIFY_VALUE(x) #x
#define STRINGIFY(x) STRINGIFY_VALUE(x)
#define DRIVE_BENCH_ID STRINGIFY(CENTRAL_V2_DRIVE_BENCH_UNIT)
#endif

enum { ESTOP_PIN = 0, ENABLE_PIN = 1, USB_FAULT_PIN = 2 };
enum { DFU_MARKER = 0x6abe47d1U, ROM_BASE = 0x1fff0000U };
static volatile uint32_t dfu_request __attribute__((section(".noinit")));

__attribute__((naked, noreturn)) static void jump_to_rom(void)
{
    __asm volatile(
        "ldr r0, =0x1fff0000\n"
        "ldr r1, [r0, #0]\n"
        "ldr r2, [r0, #4]\n"
        "msr msp, r1\n"
        "bx r2\n");
}

void EarlyBoot_Handler(void)
{
    /* DfuSe GO can enter with the ROM's clocks, USB and vector mapping active. */
    if ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_HSI ||
        (RCC->APB1ENR1 & RCC_APB1ENR1_USBEN)) {
        dfu_request = 0;
        NVIC_SystemReset();
    }

    const bool requested = (RCC->CSR & RCC_CSR_SFTRSTF) && dfu_request == DFU_MARKER;
    dfu_request = 0;
    RCC->CSR |= RCC_CSR_RMVF;
    if (requested) {
        RCC->APB2ENR |= RCC_APB2ENR_SYSCFGEN;
        (void)RCC->APB2ENR;
        SYSCFG->MEMRMP = (SYSCFG->MEMRMP & ~SYSCFG_MEMRMP_MEM_MODE) | 1U;
        SCB->VTOR = ROM_BASE;
        __DSB();
        __ISB();
        jump_to_rom();
    }
    SCB->VTOR = FLASH_BASE;
    __DSB();
    __ISB();
}

static void safety_init(void)
{
    RCC->AHB2ENR |= RCC_AHB2ENR_GPIOCEN;
    (void)RCC->AHB2ENR;
    GPIOC->BSRR = 1UL << (16 + ENABLE_PIN);
    GPIOC->OTYPER &= ~(1UL << ENABLE_PIN);
    GPIOC->PUPDR &= ~0x3fUL; /* External pull resistors are on the board. */
    GPIOC->MODER = (GPIOC->MODER & ~0x3fUL) | (1UL << (2 * ENABLE_PIN));
}

#if defined(CENTRAL_V2_COIL_BENCH) || defined(CENTRAL_V2_DRIVE_BENCH_UNIT) || defined(CENTRAL_V2_RC_BENCH)
#define CENTRAL_V2_POWER_BENCH 1
enum { COIL_IDLE, COIL_RUNNING, COIL_TIMEOUT, COIL_ESTOP, COIL_CANCELLED };
static volatile unsigned coil_state;

static bool coil_inputs_ok(void)
{
    const uint32_t inputs = GPIOC->IDR;
    return (inputs & (1UL << ESTOP_PIN)) == 0 &&
           (inputs & (1UL << USB_FAULT_PIN)) != 0;
}

static void coil_end(unsigned result)
{
    GPIOC->BSRR = 1UL << (16 + ENABLE_PIN);
    TIM6->CR1 = 0;
    if (coil_state == COIL_RUNNING) coil_state = result;
}

void EXTI0_IRQHandler(void)
{
    coil_end(COIL_ESTOP);
    EXTI->PR1 = EXTI_PR1_PIF0;
}

void TIM6_DAC_IRQHandler(void)
{
    coil_end(COIL_TIMEOUT);
    TIM6->SR = 0;
}

void HardFault_Handler(void)
{
    GPIOC->BSRR = 1UL << (16 + ENABLE_PIN);
    for (;;) __WFI();
}

static void coil_test_init(void)
{
    RCC->APB1ENR1 |= RCC_APB1ENR1_TIM6EN;
    RCC->APB2ENR |= RCC_APB2ENR_SYSCFGEN;
    (void)RCC->APB1ENR1;
    (void)RCC->APB2ENR;
    TIM6->PSC = 15999U;
#ifdef CENTRAL_V2_COIL_BENCH
    TIM6->ARR = CENTRAL_V2_COIL_BENCH_MS - 1U;
#elif defined(CENTRAL_V2_RC_POWER_HOLD)
    TIM6->ARR = 1199U;
#elif defined(CENTRAL_V2_RC_BENCH)
    TIM6->ARR = 19999U;
#else
    TIM6->ARR = 2999U; /* Maximum power-on window for the drive bench. */
#endif
    TIM6->EGR = TIM_EGR_UG;
    TIM6->SR = 0;
    TIM6->DIER = TIM_DIER_UIE;
    SYSCFG->EXTICR[0] = (SYSCFG->EXTICR[0] & ~SYSCFG_EXTICR1_EXTI0) |
                       SYSCFG_EXTICR1_EXTI0_PC;
    EXTI->RTSR1 |= EXTI_RTSR1_RT0;
    EXTI->PR1 = EXTI_PR1_PIF0;
    EXTI->IMR1 |= EXTI_IMR1_IM0;
    NVIC_EnableIRQ(EXTI0_IRQn);
    NVIC_EnableIRQ(TIM6_DAC_IRQn);
}

static bool coil_start(void)
{
    bool started = false;
    __disable_irq();
    if (coil_state == COIL_IDLE && coil_inputs_ok() &&
        (EXTI->PR1 & EXTI_PR1_PIF0) == 0) {
        coil_state = COIL_RUNNING;
        TIM6->CNT = 0;
        TIM6->CR1 = TIM_CR1_OPM | TIM_CR1_CEN;
        GPIOC->BSRR = 1UL << ENABLE_PIN;
        started = true;
    }
    __enable_irq();
    return started;
}
#ifdef CENTRAL_V2_RC_POWER_HOLD
static void coil_keep(void)
{
    __disable_irq();
    if (coil_state == COIL_RUNNING && coil_inputs_ok() &&
        (EXTI->PR1 & EXTI_PR1_PIF0) == 0 && (TIM6->SR & TIM_SR_UIF) == 0) {
        TIM6->CNT = 0;
    }
    __enable_irq();
}
#endif
#endif

static bool usb_init(void)
{
    RCC->CRRCR |= RCC_CRRCR_HSI48ON;
    const uint32_t start = clock_millis();
    while (!(RCC->CRRCR & RCC_CRRCR_HSI48RDY)) {
        if (clock_millis() - start >= 20U) return false;
    }
    RCC->CCIPR &= ~RCC_CCIPR_CLK48SEL;
    RCC->APB1ENR1 |= RCC_APB1ENR1_CRSEN | RCC_APB1ENR1_USBEN;
    (void)RCC->APB1ENR1;
    CRS->CFGR = (2UL << CRS_CFGR_SYNCSRC_Pos) | (34UL << CRS_CFGR_FELIM_Pos) | 47999UL;
    CRS->CR |= CRS_CR_AUTOTRIMEN | CRS_CR_CEN;

    RCC->AHB2ENR |= RCC_AHB2ENR_GPIOAEN;
    (void)RCC->AHB2ENR;
    GPIOA->MODER &= ~((3UL << 22) | (3UL << 24));
    GPIOA->PUPDR &= ~((3UL << 22) | (3UL << 24));
    const tusb_rhport_init_t config = { .role = TUSB_ROLE_DEVICE, .speed = TUSB_SPEED_FULL };
    return tusb_init(0, &config);
}

void USB_HP_IRQHandler(void) { tud_int_handler(0); }
void USB_LP_IRQHandler(void) { tud_int_handler(0); }
void USBWakeUp_IRQHandler(void) { tud_int_handler(0); }
uint32_t tusb_time_millis_api(void) { return clock_millis(); }

static const tusb_desc_device_t device = {
    .bLength = sizeof(tusb_desc_device_t), .bDescriptorType = TUSB_DESC_DEVICE,
    .bcdUSB = 0x0200, .bDeviceClass = TUSB_CLASS_MISC,
    .bDeviceSubClass = MISC_SUBCLASS_COMMON, .bDeviceProtocol = MISC_PROTOCOL_IAD,
    .bMaxPacketSize0 = CFG_TUD_ENDPOINT0_SIZE,
    /* TinyUSB example VID/PID for local bench enumeration only. */
    .idVendor = 0xcafe, .idProduct = 0x4001, .bcdDevice = 0x0200,
    .iProduct = 1, .bNumConfigurations = 1,
};
static const uint8_t configuration[] = {
    TUD_CONFIG_DESCRIPTOR(1, 2, 0, TUD_CONFIG_DESC_LEN + TUD_CDC_DESC_LEN, 0, 500),
    TUD_CDC_DESCRIPTOR(0, 0, 0x81, 8, 0x03, 0x82, 64),
};
const uint8_t *tud_descriptor_device_cb(void) { return (const uint8_t *)&device; }
const uint8_t *tud_descriptor_configuration_cb(uint8_t index)
{
    return index == 0 ? configuration : NULL;
}
const uint16_t *tud_descriptor_string_cb(uint8_t index, uint16_t language)
{
    (void)language;
    static uint16_t descriptor[32];
    static const char product[] = "Central V2 CAN FD Monitor";
    if (index == 0) {
        descriptor[0] = (TUSB_DESC_STRING << 8) | 4;
        descriptor[1] = 0x0409;
    } else if (index == 1) {
        descriptor[0] = (TUSB_DESC_STRING << 8) | (2 * sizeof(product));
        for (size_t i = 0; i < sizeof(product) - 1; ++i) descriptor[i + 1] = (uint8_t)product[i];
    } else {
        return NULL;
    }
    return descriptor;
}

static bool write_line(const char *line, uint32_t length)
{
    if (!tud_cdc_connected() || tud_cdc_write_available() < length) return false;
    return tud_cdc_write(line, length) == length;
}

enum { RX_QUEUE_SIZE = 512, FRAME_BUFFER_SIZE = 248 };
#ifdef CENTRAL_V2_LED_INDICATOR
enum { STATUS_BUFFER_SIZE = 320 };
#else
enum { STATUS_BUFFER_SIZE = 228 };
#endif

typedef struct {
    fdcan_frame_t frame;
    uint32_t rx_ms;
    bool odom_bus;
} received_frame_t;

/* CAN IRQs share a priority and serialize writes. Main consumes the queue. */
static received_frame_t rx_queue[RX_QUEUE_SIZE];
static volatile uint32_t rx_write, rx_read, rx_frames, rx_overrun, rx_queue_lost;
#ifdef CENTRAL_V2_RC_BENCH
static volatile bool forward_odom_counts;
#endif

#ifdef CENTRAL_V2_LED_INDICATOR
static bool sensor_bus_ready;
static volatile bool forward_sensor_frames;
#ifdef CENTRAL_V2_RC_POWER_HOLD
static bool led_auto_session, led_auto_cycle_seen, led_test_fault;
static uint32_t led_auto_cycle_ms;
#endif
#endif

static void receive_irq(fdcan_bus_t bus, FDCAN_GlobalTypeDef *regs)
{
    const uint32_t flags = regs->IR & (FDCAN_IR_RF0N | FDCAN_IR_RF0L);
    regs->IR = flags;
    if (flags & FDCAN_IR_RF0L) ++rx_overrun;

    for (;;) {
        const uint32_t write = rx_write;
        const bool room = write - rx_read < RX_QUEUE_SIZE;
        received_frame_t *entry = &rx_queue[write % RX_QUEUE_SIZE];
        fdcan_frame_t scratch;
        if (!fdcan_receive(bus, room ? &entry->frame : &scratch)) break;
#if defined(CENTRAL_V2_RC_BENCH) || defined(CENTRAL_V2_LED_INDICATOR)
        const fdcan_frame_t *frame = room ? &entry->frame : &scratch;
#endif
#ifdef CENTRAL_V2_LED_INDICATOR
        if (bus == FDCAN_BUS_CENTRAL_V2_UPPER) {
            if (!frame->fd && !frame->extended && !frame->remote && frame->dlc == 8 &&
                (frame->id == 0x686U || frame->id == 0x696U || frame->id == 0x6a6U)) {
                led_indicator_receive(clock_millis(), (uint16_t)frame->id, frame->data);
                continue;
            }
            if (!forward_sensor_frames) continue;
        }
#endif
#ifdef CENTRAL_V2_RC_BENCH
        if (bus == FDCAN_BUS_CENTRAL_V2_UPPER && frame->id != 0x304U &&
            !(forward_odom_counts && frame->id == 0x344U)) continue;
#endif
        ++rx_frames;
        if (room) {
            entry->rx_ms = clock_millis();
            entry->odom_bus = bus == FDCAN_BUS_CENTRAL_V2_UPPER;
            __DMB();
            rx_write = write + 1;
        } else {
            ++rx_queue_lost;
        }
    }
}

void FDCAN2_IT0_IRQHandler(void) { receive_irq(FDCAN_BUS_C620, FDCAN2); }
void FDCAN3_IT0_IRQHandler(void) { receive_irq(FDCAN_BUS_CENTRAL_V2_UPPER, FDCAN3); }

static bool report_frame(const received_frame_t *entry, const char *port)
{
    static const char hex[] = "0123456789abcdef";
    const fdcan_frame_t *frame = &entry->frame;
    char line[FRAME_BUFFER_SIZE];
    const int prefix = snprintf(line, sizeof(line),
        "{\"port\":\"%s\",\"rx_ms\":%lu,\"id\":%lu,\"fd\":%u,\"brs\":%u,\"ext\":%u,\"rtr\":%u,\"data\":\"",
        port, (unsigned long)entry->rx_ms, (unsigned long)frame->id,
        frame->fd, frame->brs, frame->extended, frame->remote);
    if (prefix < 0 || (size_t)prefix + 2 * frame->dlc + 3 > sizeof(line)) return false;
    size_t end = (size_t)prefix;
    for (size_t i = 0; !frame->remote && i < frame->dlc; ++i) {
        line[end++] = hex[frame->data[i] >> 4];
        line[end++] = hex[frame->data[i] & 15];
    }
    memcpy(&line[end], "\"}\n", 3);
    return tud_cdc_write_available() >= end + 3 + STATUS_BUFFER_SIZE && write_line(line, end + 3);
}

/* NUL distinguishes a fixed-size ODOM record from the JSON status lines. */
static bool report_odom_binary(const received_frame_t *entry)
{
    const fdcan_frame_t *frame = &entry->frame;
    if (frame->fd || frame->extended || frame->remote) return false;
    const uint32_t ms = entry->rx_ms;
    char packet[16] = {
        0, (char)ms, (char)(ms >> 8), (char)(ms >> 16), (char)(ms >> 24),
        (char)frame->id, (char)(frame->id >> 8), (char)frame->dlc,
    };
    memcpy(packet + 8, frame->data, frame->dlc);
    return tud_cdc_write_available() >= sizeof(packet) + STATUS_BUFFER_SIZE &&
           write_line(packet, sizeof(packet));
}

/* Marker 1, receive time, standard ID, BRS flag and payload length. */
static bool report_drive_binary(const received_frame_t *entry)
{
    const fdcan_frame_t *frame = &entry->frame;
    const uint32_t ms = entry->rx_ms;
    char packet[72] = {
        1, (char)ms, (char)(ms >> 8), (char)(ms >> 16), (char)(ms >> 24),
        (char)frame->id, (char)((frame->id >> 8) | (frame->brs ? 0x80U : 0)),
        (char)frame->dlc,
    };
    memcpy(packet + 8, frame->data, frame->dlc);
    const uint32_t size = 8U + frame->dlc;
    return tud_cdc_write_available() >= size + STATUS_BUFFER_SIZE && write_line(packet, size);
}

typedef enum { MONITOR_IDLE, MONITOR_DRIVE, MONITOR_ODOM, MONITOR_BOTH } monitor_mode_t;

typedef struct {
    monitor_mode_t mode;
    fdcan_bus_t bus;
    uint32_t drive_sequence;
    uint32_t start, last, usb_frames;
    bool ready, subscribing, binary;
#ifdef CENTRAL_V2_DRIVE_BENCH_UNIT
    drive_bench_t bench;
#endif
} monitor_t;

static void stop_bus(FDCAN_GlobalTypeDef *regs, IRQn_Type irq)
{
    NVIC_DisableIRQ(irq);
    regs->ILE = 0;
    regs->IE = 0;
    regs->CCCR |= FDCAN_CCCR_INIT;
    NVIC_ClearPendingIRQ(irq);
}

static void stop_monitor(monitor_t *monitor)
{
#ifdef CENTRAL_V2_RC_BENCH
    forward_odom_counts = false;
    coil_end(COIL_CANCELLED);
#endif
#ifdef CENTRAL_V2_DRIVE_BENCH_UNIT
    drive_bench_stop(&monitor->bench, 5);
    coil_end(COIL_CANCELLED);
#endif
    if (monitor->mode == MONITOR_DRIVE || monitor->mode == MONITOR_BOTH)
        stop_bus(FDCAN2, FDCAN2_IT0_IRQn);
#ifdef CENTRAL_V2_LED_INDICATOR
    forward_sensor_frames = false;
#ifdef CENTRAL_V2_RC_POWER_HOLD
    if (led_auto_session) led_test_fault = true;
    led_auto_session = false;
#endif
#else
    if (monitor->mode == MONITOR_ODOM || monitor->mode == MONITOR_BOTH)
        stop_bus(FDCAN3, FDCAN3_IT0_IRQn);
#endif
    monitor->mode = MONITOR_IDLE;
    monitor->ready = false;
    monitor->subscribing = false;
    monitor->binary = false;
}

#ifndef CENTRAL_V2_COIL_BENCH
static bool start_bus(bool odom)
{
    const fdcan_bus_t bus = odom ? FDCAN_BUS_CENTRAL_V2_UPPER : FDCAN_BUS_C620;
    if (!fdcan_init(bus, odom ? FDCAN_MODE_NORMAL_CLASSIC_ONE_SHOT : FDCAN_MODE_NORMAL_FD))
        return false;
    FDCAN_GlobalTypeDef *regs = odom ? FDCAN3 : FDCAN2;
    const IRQn_Type irq = odom ? FDCAN3_IT0_IRQn : FDCAN2_IT0_IRQn;
    NVIC_SetPriority(irq, 1);
    regs->ILS = 0;
    regs->IE = FDCAN_IE_RF0NE | FDCAN_IE_RF0LE;
    regs->ILE = FDCAN_ILE_EINT0;
    NVIC_EnableIRQ(irq);
    return true;
}

static void select_monitor(monitor_t *monitor, monitor_mode_t mode, uint32_t now, bool odom_counts)
{
    stop_monitor(monitor);
#ifdef CENTRAL_V2_RC_BENCH
    forward_odom_counts = odom_counts;
#else
    (void)odom_counts;
#endif
    monitor->mode = mode;
    rx_write = rx_read = rx_frames = rx_overrun = rx_queue_lost = 0;
    monitor->usb_frames = 0;
    monitor->start = now;
    monitor->last = now - 100U;
    monitor->bus = mode == MONITOR_ODOM ? FDCAN_BUS_CENTRAL_V2_UPPER : FDCAN_BUS_C620;
    const bool drive_ready = mode == MONITOR_ODOM || start_bus(false);
#ifdef CENTRAL_V2_LED_INDICATOR
    const bool odom_ready = mode == MONITOR_DRIVE || sensor_bus_ready;
    forward_sensor_frames = mode != MONITOR_DRIVE && odom_ready;
#else
    const bool odom_ready = mode == MONITOR_DRIVE || start_bus(true);
#endif
    monitor->ready = drive_ready && odom_ready;
    if (mode == MONITOR_BOTH && !monitor->ready) {
        stop_monitor(monitor);
        return;
    }
    monitor->subscribing = monitor->ready;
}

static void subscribe(monitor_t *monitor, uint32_t now)
{
    if (!monitor->subscribing) return;
    if (monitor->mode == MONITOR_BOTH &&
        (now - monitor->start >= 1200U || monitor->drive_sequence == UINT32_MAX)) {
        stop_monitor(monitor);
        return;
    }
    if (!tud_cdc_connected() ||
        (now - monitor->start >= 10000U
#if defined(CENTRAL_V2_LED_INDICATOR) && !defined(CENTRAL_V2_RC_BENCH)
         && monitor->mode != MONITOR_ODOM
#endif
        )) {
        monitor->subscribing = false;
        return;
    }
    if (now - monitor->last < 100U) return;
    monitor->last = now;

    if (monitor->mode != MONITOR_DRIVE) {
        const fdcan_frame_t odom = { .id = 0x6b4U, .dlc = 8, .data = {'O', 'D', '2', 1} };
        (void)fdcan_send(FDCAN_BUS_CENTRAL_V2_UPPER, &odom);
        if (monitor->mode == MONITOR_ODOM) return;
    }

    const uint32_t sequence = ++monitor->drive_sequence;
    fdcan_frame_t drive = {
        .dlc = 8, .fd = true, .brs = true,
        .data = {'J', 'G', '1', 1, (uint8_t)sequence,
                 (uint8_t)(sequence >> 8), (uint8_t)(sequence >> 16),
                 (uint8_t)(sequence >> 24)},
    };
    for (uint32_t unit = 1; unit <= 3; ++unit) {
        drive.id = 0x6a0U + unit;
        (void)fdcan_send(monitor->bus, &drive);
    }
}

#endif

#ifndef CENTRAL_V2_COIL_BENCH
static bool parse_sequence(const char *text, uint32_t *result)
{
    uint32_t value = 0;
    if (*text == '\0') return false;
    for (; *text; ++text) {
        if (*text < '0' || *text > '9') return false;
        const uint32_t digit = (uint32_t)(*text - '0');
        if (value > (UINT32_MAX - 100U - digit) / 10U) return false;
        value = value * 10U + digit;
    }
    *result = value;
    return true;
}

#endif

#ifdef CENTRAL_V2_DRIVE_BENCH_UNIT
static bool handle_drive_bench_command(monitor_t *monitor, const char *line, uint32_t now)
{
    const bool motion = strncmp(line, "spin-id" DRIVE_BENCH_ID " ", 9) == 0;
    if (!motion && strncmp(line, "check-id" DRIVE_BENCH_ID " ", 10) != 0) return false;
    const char *digits = line + (motion ? 9 : 10);
    uint64_t host = 0;
    for (; *digits; ++digits) {
        if (*digits < '0' || *digits > '9') return false;
        const unsigned digit = (unsigned)(*digits - '0');
        if (host > (UINT64_MAX - digit) / 10) return false;
        host = host * 10 + digit;
    }
    if (host == 0 || host <= monitor->bench.host || monitor->bench.active ||
        monitor->mode != MONITOR_DRIVE || !monitor->subscribing || !coil_inputs_ok()) return false;
    if (motion && (monitor->bench.result != 1 || monitor->bench.motion || !coil_start())) return false;
    drive_bench_start(&monitor->bench, host, motion, now);
    return true;
}
#endif

#ifdef CENTRAL_V2_RC_BENCH
/* Keep the wire limit in milli-rpm (signed wheel speed per unit). */
#define RC_WHEEL_LIMIT_MRPM (CENTRAL_V2_RC_WHEEL_LIMIT_RPM * 1000)
static int unhex(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    return -1;
}

static uint32_t rc_u32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static bool rc_frame_ok(const fdcan_frame_t *frame)
{
    const bool powered = coil_state == COIL_RUNNING && coil_inputs_ok();
    const uint32_t id = frame->id;
    const int32_t wheel = (int32_t)rc_u32(frame->data + 36);
    const bool traj = id >= 0x231 && id <= 0x233 && frame->dlc == 48 &&
                      rc_u32(frame->data + 40) == 0 &&
                      wheel >= -RC_WHEEL_LIMIT_MRPM && wheel <= RC_WHEEL_LIMIT_MRPM &&
                      (powered || (wheel == 0 && !rc_u32(frame->data + 28) &&
                                  !rc_u32(frame->data + 32)));
    return traj || (id == 0x021 && frame->dlc == 24) ||
           (id >= 0x411 && id <= 0x413 && frame->dlc == 32) ||
           (powered && id >= 0x431 && id <= 0x433 && frame->dlc == 32) ||
           (id >= 0x681 && id <= 0x683 && frame->dlc == 0);
}

static bool rc_tx(fdcan_frame_t *frame)
{
    const uint32_t start = clock_millis();
    while (!fdcan_send(FDCAN_BUS_C620, frame)) {
        if (clock_millis() - start >= 2U || !coil_inputs_ok()) return false;
    }
    return true;
}

static bool rc_send(const char *command)
{
    const size_t length = strlen(command);
    if (length < 4 || command[3] != ' ' || (length - 4) % 2 != 0 || length > 100) return false;
    fdcan_frame_t frame = {.fd = true, .brs = true, .dlc = (uint8_t)((length - 4) / 2)};
    for (size_t i = 0; i < 3; ++i) {
        const int v = unhex(command[i]);
        if (v < 0) return false;
        frame.id = (frame.id << 4) | (uint32_t)v;
    }
    for (size_t i = 0; i < frame.dlc; ++i) {
        const int high = unhex(command[4 + 2*i]), low = unhex(command[5 + 2*i]);
        if (high < 0 || low < 0) return false;
        frame.data[i] = (uint8_t)(high * 16 + low);
    }
    return rc_frame_ok(&frame) && rc_tx(&frame);
}

enum { RC_BATCH_BYTES = 3 * 48 + 24 };
static bool rc_cycle(const uint8_t payload[RC_BATCH_BYTES])
{
    fdcan_frame_t frames[4] = {
        {.id = 0x231, .fd = true, .brs = true, .dlc = 48},
        {.id = 0x232, .fd = true, .brs = true, .dlc = 48},
        {.id = 0x233, .fd = true, .brs = true, .dlc = 48},
        {.id = 0x021, .fd = true, .brs = true, .dlc = 24},
    };
    for (size_t i = 0; i < 4; ++i) {
        memcpy(frames[i].data, payload + 48*i, frames[i].dlc);
        if (!rc_frame_ok(&frames[i]) || memcmp(frames[i].data, payload, 20) != 0)
            return false;
    }
    for (size_t i = 0; i < 4; ++i) {
        if (!rc_tx(&frames[i])) return false;
    }
    return true;
}
#endif

static void handle_command(monitor_t *monitor, const char *line, uint32_t now)
{
#ifdef CENTRAL_V2_BATTERY
    if (strcmp(line, "battery") == 0) {
        char report[704];
        const int length = battery_report(report, sizeof(report), now);
        if (length > 0 && (size_t)length < sizeof(report)) write_line(report, (uint32_t)length);
        return;
    }
#endif
#ifdef CENTRAL_V2_RC_BENCH
#if defined(CENTRAL_V2_LED_INDICATOR) && defined(CENTRAL_V2_RC_POWER_HOLD)
    if (monitor->mode == MONITOR_BOTH && monitor->ready) {
        if (strcmp(line, "test-fault") == 0) {
            led_test_fault = true;
            led_auto_session = false;
            coil_end(COIL_CANCELLED);
            return;
        }
        if (strcmp(line, "test-end") == 0) {
            if (led_auto_session) {
                if (coil_state != COIL_RUNNING) led_test_fault = true;
                led_auto_session = false;
                coil_end(COIL_CANCELLED);
            }
            return;
        }
    }
#endif
    if (monitor->mode == MONITOR_BOTH && monitor->ready &&
        now - monitor->start < 1200U) {
#ifdef CENTRAL_V2_RC_POWER_HOLD
        if (strcmp(line, "power-hold") == 0 && coil_start()) return;
#ifdef CENTRAL_V2_LED_INDICATOR
        if (strcmp(line, "power-hold-auto") == 0 && coil_start()) {
            led_auto_session = true;
            led_auto_cycle_seen = false;
            led_test_fault = false;
            return;
        }
#endif
#else
        if (strcmp(line, "power") == 0 && coil_start()) return;
#endif
        if (strncmp(line, "tx ", 3) == 0) {
            if (rc_send(line + 3)) return;
            stop_monitor(monitor);
        }
        if (strcmp(line, "power-off") == 0) {
            coil_end(COIL_CANCELLED);
            return;
        }
    }
#endif
#ifdef CENTRAL_V2_DRIVE_BENCH_UNIT
    if (handle_drive_bench_command(monitor, line, now)) return;
    if (monitor->bench.active && strcmp(line, "stop") != 0) return;
#endif
#ifdef CENTRAL_V2_COIL_BENCH
    (void)now;
    if (strcmp(line, "coil-test") == 0 && coil_start()) {
        return;
    }
    if (strcmp(line, "stop") == 0) coil_end(COIL_CANCELLED);
#else
    uint32_t sequence;
#ifndef CENTRAL_V2_DRIVE_BENCH_UNIT
    const bool odom_counts =
#ifdef CENTRAL_V2_RC_BENCH
        strncmp(line, "both-raw ", 9) == 0;
#else
        false;
#endif
    if ((odom_counts || strncmp(line, "both ", 5) == 0) &&
        parse_sequence(line + (odom_counts ? 9 : 5), &sequence) &&
        sequence >= monitor->drive_sequence) {
        monitor->drive_sequence = sequence;
        select_monitor(monitor, MONITOR_BOTH, now, odom_counts);
        monitor->binary = true;
        return;
    }
    if (strcmp(line, "keep") == 0 && monitor->mode == MONITOR_BOTH &&
        now - monitor->start < 1200U) {
        monitor->start = now;
#ifdef CENTRAL_V2_RC_POWER_HOLD
        coil_keep();
#endif
        return;
    }
#endif
    if (strcmp(line, "odom") == 0 || strcmp(line, "odom-bin") == 0) {
        select_monitor(monitor, MONITOR_ODOM, now, false);
        monitor->binary = strcmp(line, "odom-bin") == 0;
    } else if (strncmp(line, "drive ", 6) == 0 && parse_sequence(line + 6, &sequence) &&
               sequence >= monitor->drive_sequence) {
        monitor->drive_sequence = sequence;
        select_monitor(monitor, MONITOR_DRIVE, now, false);
        return;
    }
    if (strcmp(line, "odom") == 0 || strcmp(line, "odom-bin") == 0) return;
#endif
    if (strcmp(line, "stop") == 0) {
        stop_monitor(monitor);
    } else if (strcmp(line, "reboot-dfu") == 0 && (GPIOC->IDR & (1UL << ENABLE_PIN)) == 0) {
        stop_monitor(monitor);
        tud_disconnect();
        clock_delay_ms(100);
        dfu_request = DFU_MARKER;
        NVIC_SystemReset();
    } else {
        static const char error[] = "{\"error\":\"invalid_command\"}\n";
        write_line(error, sizeof(error) - 1U);
    }
}

static void read_commands(monitor_t *monitor, uint32_t now)
{
#ifdef CENTRAL_V2_RC_BENCH
    static char line[104];
    static uint8_t batch[RC_BATCH_BYTES];
    static size_t batch_length;
    static bool reading_batch;
#else
    static char line[32];
#endif
    static size_t length;
    static bool invalid;
    if (!tud_cdc_connected()) {
        length = 0;
        invalid = false;
#ifdef CENTRAL_V2_RC_BENCH
        reading_batch = false;
#endif
        if (monitor->mode != MONITOR_IDLE) stop_monitor(monitor);
        return;
    }
    uint8_t input[64];
    const uint32_t received = tud_cdc_read(input, sizeof(input));
    for (uint32_t index = 0; index < received; ++index) {
        const uint8_t byte = input[index];
#ifdef CENTRAL_V2_RC_BENCH
        if (reading_batch) {
            batch[batch_length++] = (uint8_t)byte;
            if (batch_length == sizeof(batch)) {
                reading_batch = false;
                if (monitor->mode != MONITOR_BOTH || !monitor->ready ||
                    clock_millis() - monitor->start >= 1200U || !rc_cycle(batch)) {
                    stop_monitor(monitor);
                    static const char error[] = "{\"error\":\"invalid_cycle\"}\n";
                    write_line(error, sizeof(error) - 1U);
                }
#if defined(CENTRAL_V2_LED_INDICATOR) && defined(CENTRAL_V2_RC_POWER_HOLD)
                else if (led_auto_session) {
                    led_auto_cycle_ms = clock_millis();
                    led_auto_cycle_seen = true;
                }
#endif
            }
            continue;
        }
        if (byte == 1 && length == 0 && !invalid) {
            batch_length = 0;
            reading_batch = true;
            continue;
        }
#endif
        if (byte == '\n') {
            if (!invalid) {
                line[length] = '\0';
                handle_command(monitor, line, now);
            }
            length = 0;
            invalid = false;
        } else if (byte < 32 || byte > 126 || length >= sizeof(line) - 1U) {
            invalid = true;
        } else if (!invalid) {
            line[length++] = (char)byte;
        }
    }
}

int main(void)
{
    safety_init();
    clock_init();
#ifdef CENTRAL_V2_POWER_BENCH
    coil_test_init();
#endif
    NVIC_SetPriority(USB_HP_IRQn, 2);
    NVIC_SetPriority(USB_LP_IRQn, 2);
    NVIC_SetPriority(USBWakeUp_IRQn, 2);
    if (!usb_init()) for (;;) __WFI();
#ifdef CENTRAL_V2_BATTERY
    battery_init();
#endif

#ifdef CENTRAL_V2_LED_INDICATOR
    sensor_bus_ready = start_bus(true);
    bool led_fresh = false;
    uint8_t led_display = 255U;
#endif
    monitor_t monitor = {0};
    uint32_t report_at = 0;
#ifdef CENTRAL_V2_COIL_BENCH
    unsigned last_coil_state = COIL_IDLE;
#endif
    for (;;) {
        tud_task();
        const uint32_t now = clock_millis();
#ifdef CENTRAL_V2_POWER_BENCH
        if (coil_state == COIL_RUNNING && (!tud_cdc_connected() || !coil_inputs_ok()))
            coil_end(COIL_CANCELLED);
#endif
        read_commands(&monitor, now);
#ifdef CENTRAL_V2_BATTERY
        battery_poll(clock_millis());
#endif
#ifdef CENTRAL_V2_LED_INDICATOR
        if (sensor_bus_ready) {
#ifdef CENTRAL_V2_BATTERY
            const uint8_t battery_level = battery_led_level(clock_millis());
            const battery_warning_t voltage_warning = battery_warning();
#else
            const uint8_t battery_level = 255U;
            const battery_warning_t voltage_warning = BATTERY_WARNING_UNKNOWN;
#endif
            NVIC_DisableIRQ(FDCAN3_IT0_IRQn);
            const uint32_t pins = GPIOC->IDR;
            bool loop_ok = (pins & (1UL << ESTOP_PIN)) == 0;
#ifdef CENTRAL_V2_RC_BENCH
            loop_ok = loop_ok && coil_state != COIL_ESTOP;
#endif
            const uint32_t led_now = clock_millis();
            bool automatic = false;
            bool warning = false;
#ifdef CENTRAL_V2_RC_POWER_HOLD
            if (led_auto_session && coil_state != COIL_RUNNING) led_test_fault = true;
            automatic = led_auto_session && led_auto_cycle_seen && led_now - led_auto_cycle_ms < 150U;
            warning = led_test_fault;
#endif
            led_indicator_poll(led_now, loop_ok, (pins & (1UL << ENABLE_PIN)) != 0,
                               automatic, warning, battery_level, voltage_warning, &led_fresh, &led_display);
            NVIC_EnableIRQ(FDCAN3_IT0_IRQn);
        }
#endif
#ifdef CENTRAL_V2_DRIVE_BENCH_UNIT
        if (monitor.bench.active && (!coil_inputs_ok() ||
            (monitor.bench.motion && coil_state != COIL_RUNNING))) {
            drive_bench_stop(&monitor.bench, 5);
        }
#endif

        if (monitor.ready) {
#ifndef CENTRAL_V2_COIL_BENCH
            subscribe(&monitor, now);
#endif
            for (unsigned count = 0; count < 8 && monitor.ready && rx_read != rx_write; ++count) {
                const uint32_t reserve = STATUS_BUFFER_SIZE +
                    (monitor.mode == MONITOR_BOTH ? 72U : monitor.binary ? 16U : FRAME_BUFFER_SIZE);
                if (tud_cdc_write_available() < reserve) break;
                const uint32_t read = rx_read;
                __DMB();
                const received_frame_t *entry = &rx_queue[read % RX_QUEUE_SIZE];
#ifdef CENTRAL_V2_DRIVE_BENCH_UNIT
                drive_bench_receive(&monitor.bench, &entry->frame, entry->rx_ms);
#endif
                const bool binary = monitor.binary && entry->odom_bus && !entry->frame.fd &&
                                    !entry->frame.extended && !entry->frame.remote;
                const bool drive_binary = monitor.mode == MONITOR_BOTH && !entry->odom_bus &&
                                          entry->frame.fd && !entry->frame.extended && !entry->frame.remote;
                const bool sent = binary ? report_odom_binary(entry) :
                    drive_binary ? report_drive_binary(entry) :
                    report_frame(entry, entry->odom_bus ? "J401" : "J301");
                if (!sent) break;
                ++monitor.usb_frames;
                __DMB();
                rx_read = read + 1;
            }
        }
#ifdef CENTRAL_V2_DRIVE_BENCH_UNIT
        drive_bench_poll(&monitor.bench, clock_millis());
        if (!monitor.bench.active && coil_state == COIL_RUNNING) coil_end(COIL_CANCELLED);
        static unsigned last_result;
        if (monitor.bench.result == 0) last_result = 0;
        if (monitor.bench.result != last_result) {
            char line[96];
            const int length = snprintf(line, sizeof(line),
                "{\"drive_bench_result\":%u,\"unit\":" DRIVE_BENCH_ID ",\"applied\":%lu,\"permitted\":%u,\"motion\":%u}\n",
                monitor.bench.result, (unsigned long)monitor.bench.applied,
                monitor.bench.permitted, monitor.bench.motion);
            if (length > 0 && (size_t)length < sizeof(line) &&
                write_line(line, (uint32_t)length)) last_result = monitor.bench.result;
        }
#endif
#ifdef CENTRAL_V2_COIL_BENCH
        const unsigned state = coil_state;
        if (now - report_at >= 100 || state != last_coil_state) {
            report_at = now;
            last_coil_state = state;
            const uint32_t pins = GPIOC->IDR;
            char line[112];
            const int length = snprintf(line, sizeof(line),
                "{\"coil_bench\":1,\"state\":%u,\"motor_en\":%lu,\"estop_n\":%lu,\"ms\":%lu}\n",
                state, (pins >> ENABLE_PIN) & 1UL, (pins >> ESTOP_PIN) & 1UL, (unsigned long)now);
            if (length > 0 && (size_t)length < sizeof(line)) write_line(line, (uint32_t)length);
        }
#else
        if (now - report_at >= 500) {
            report_at = now;
            const uint32_t pins = GPIOC->IDR;
            const char *port = monitor.mode == MONITOR_DRIVE ? "J301" :
                               monitor.mode == MONITOR_ODOM ? "J401" :
                               monitor.mode == MONITOR_BOTH ? "both" : "idle";
            char line[STATUS_BUFFER_SIZE];
            const int length = snprintf(line, sizeof(line),
                "{\"monitor\":2,\"port\":\"%s\",\"can_ready\":%u,\"motor_en\":%lu,\"estop_n\":%lu,"
                "\"usb_fault_n\":%lu,\"psr\":%lu,\"frames\":%lu,\"usb_frames\":%lu,"
                "\"dropped\":%lu,\"overrun_events\":%lu"
#ifdef CENTRAL_V2_RC_BENCH
                ",\"rc_wheel_limit_rpm\":%u"
#endif
#ifdef CENTRAL_V2_LED_INDICATOR
                ",\"led_fresh\":%u,\"led_display\":%u"
#ifdef CENTRAL_V2_RC_POWER_HOLD
                ",\"led_auto_capable\":1,\"led_test_result_capable\":1"
#endif
#endif
                "}\n",
                port, monitor.ready, (pins >> ENABLE_PIN) & 1UL, (pins >> ESTOP_PIN) & 1UL,
                (pins >> USB_FAULT_PIN) & 1UL,
                (unsigned long)(monitor.ready ? fdcan_protocol_status(monitor.bus) : 0),
                (unsigned long)rx_frames, (unsigned long)monitor.usb_frames,
                (unsigned long)rx_queue_lost, (unsigned long)rx_overrun
#ifdef CENTRAL_V2_RC_BENCH
                , (unsigned)CENTRAL_V2_RC_WHEEL_LIMIT_RPM
#endif
#ifdef CENTRAL_V2_LED_INDICATOR
                , (unsigned)led_fresh, (unsigned)led_display
#endif
                );
            if (length > 0 && (size_t)length < sizeof(line)) write_line(line, (uint32_t)length);
        }
#endif
        tud_cdc_write_flush();
    }
}
