#include "platform/clock.h"
#include "platform/fdcan_fd_bench.h"
#include "tusb.h"
#include "stm32g4xx.h"

#include <stdio.h>
#include <string.h>

enum { ESTOP_PIN = 0, ENABLE_PIN = 1, USB_FAULT_PIN = 2 };
#ifdef CENTRAL_V2_ODOM_MONITOR
static const fdcan_bus_t monitor_bus = FDCAN_BUS_CENTRAL_V2_UPPER;
#define MONITOR_REGS FDCAN3
#define MONITOR_PORT "J401"
#else
static const fdcan_bus_t monitor_bus = FDCAN_BUS_C620;
#define MONITOR_REGS FDCAN2
#define MONITOR_PORT "J301"
#endif

static void safety_init(void)
{
    RCC->AHB2ENR |= RCC_AHB2ENR_GPIOCEN;
    (void)RCC->AHB2ENR;
    GPIOC->BSRR = 1UL << (16 + ENABLE_PIN);
    GPIOC->OTYPER &= ~(1UL << ENABLE_PIN);
    GPIOC->PUPDR &= ~0x3fUL; /* External pull resistors are on the board. */
    GPIOC->MODER = (GPIOC->MODER & ~0x3fUL) | (1UL << (2 * ENABLE_PIN));
}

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
    .idVendor = 0xcafe, .idProduct = 0x4001, .bcdDevice = 0x0100,
    .iProduct = 1, .bNumConfigurations = 1,
};
static const uint8_t configuration[] = {
    TUD_CONFIG_DESCRIPTOR(1, 2, 0, TUD_CONFIG_DESC_LEN + TUD_CDC_DESC_LEN, 0, 500),
    TUD_CDC_DESCRIPTOR(0, 0, 0x81, 8, 0x02, 0x82, 64),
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
    tud_cdc_write(line, length);
    tud_cdc_write_flush();
    return true;
}

static bool report_frame(const fdcan_frame_t *frame)
{
    static const char hex[] = "0123456789abcdef";
    char line[212];
    const int prefix = snprintf(line, sizeof(line),
        "{\"id\":%lu,\"fd\":%u,\"brs\":%u,\"ext\":%u,\"rtr\":%u,\"data\":\"",
        (unsigned long)frame->id, frame->fd, frame->brs, frame->extended, frame->remote);
    if (prefix < 0 || (size_t)prefix + 2 * frame->dlc + 3 > sizeof(line)) return false;
    size_t end = (size_t)prefix;
    for (size_t i = 0; !frame->remote && i < frame->dlc; ++i) {
        line[end++] = hex[frame->data[i] >> 4];
        line[end++] = hex[frame->data[i] & 15];
    }
    memcpy(&line[end], "\"}\n", 3);
    return write_line(line, end + 3);
}

#if defined(CENTRAL_V2_SUBSCRIBE_AFTER) || defined(CENTRAL_V2_ODOM_MONITOR)
/* One diagnostic window per boot, starting when a host opens CDC. */
static void subscribe(uint32_t now)
{
#ifdef CENTRAL_V2_SUBSCRIBE_AFTER
    static uint32_t sequence = CENTRAL_V2_SUBSCRIBE_AFTER;
#else
    static uint32_t sequence;
#endif
    static uint32_t start, last;
    static bool started, finished;
    if (finished) return;
    if (!tud_cdc_connected()) {
        if (started) finished = true;
        return;
    }
    if (!started) {
        started = true;
        start = now;
        last = now - 100U;
    }
    if (now - start >= 10000U) {
        finished = true;
        return;
    }
    if (now - last < 100U) return;
    last = now;
    ++sequence;
#ifdef CENTRAL_V2_ODOM_MONITOR
    const fdcan_frame_t request = {
        .id = 0x6b4U, .dlc = 8,
        .data = {'O', 'D', '2', 1, (uint8_t)sequence,
                 (uint8_t)(sequence >> 8), (uint8_t)(sequence >> 16),
                 (uint8_t)(sequence >> 24)},
    };
    (void)fdcan_send(monitor_bus, &request);
#else
    for (uint32_t unit = 1; unit <= 3; ++unit) {
        const fdcan_frame_t request = {
            .id = 0x6a0U + unit, .dlc = 8, .fd = true, .brs = true,
            .data = {'J', 'G', '1', 1, (uint8_t)sequence,
                     (uint8_t)(sequence >> 8), (uint8_t)(sequence >> 16),
                     (uint8_t)(sequence >> 24)},
        };
        (void)fdcan_send(monitor_bus, &request);
    }
#endif
}
#endif

int main(void)
{
    safety_init();
    clock_init();
#if defined(CENTRAL_V2_ODOM_MONITOR)
    const bool can_ready = fdcan_init(monitor_bus, FDCAN_MODE_NORMAL_CLASSIC_ONE_SHOT);
#elif defined(CENTRAL_V2_SUBSCRIBE_AFTER)
    const bool can_ready = fdcan_init(monitor_bus, FDCAN_MODE_NORMAL_FD);
#else
    const bool can_ready = fdcan_init(monitor_bus, FDCAN_MODE_LISTEN_ONLY_FD);
#endif
    if (!usb_init()) for (;;) __WFI();

    uint32_t report_at = 0, frames = 0, dropped = 0, overrun = 0;
    for (;;) {
        tud_task();
        tud_cdc_read_flush(); /* Host writes have no command semantics. */
        if (can_ready) {
            fdcan_frame_t frame;
            if (MONITOR_REGS->IR & FDCAN_IR_RF0L) {
                MONITOR_REGS->IR = FDCAN_IR_RF0L;
                ++overrun;
            }
            if (fdcan_receive(monitor_bus, &frame)) {
                ++frames;
                /* Leave room for periodic safety state even on a busy bus. */
                if (tud_cdc_write_available() < 212U + 200U || !report_frame(&frame)) ++dropped;
            }
        }
        const uint32_t now = clock_millis();
#if defined(CENTRAL_V2_SUBSCRIBE_AFTER) || defined(CENTRAL_V2_ODOM_MONITOR)
        if (can_ready) subscribe(now);
#endif
        if (now - report_at < 500) continue;
        report_at = now;
        const uint32_t pins = GPIOC->IDR;
        char line[200];
        const int length = snprintf(line, sizeof(line),
            "{\"monitor\":1,\"port\":\"" MONITOR_PORT "\",\"can_ready\":%u,\"motor_en\":%lu,\"estop_n\":%lu,"
            "\"usb_fault_n\":%lu,\"psr\":%lu,\"frames\":%lu,\"dropped\":%lu,\"overrun_events\":%lu}\n",
            can_ready, (pins >> ENABLE_PIN) & 1UL, (pins >> ESTOP_PIN) & 1UL,
            (pins >> USB_FAULT_PIN) & 1UL, (unsigned long)(can_ready ? fdcan_protocol_status(monitor_bus) : 0),
            (unsigned long)frames, (unsigned long)dropped, (unsigned long)overrun);
        if (length > 0 && (size_t)length < sizeof(line)) write_line(line, (uint32_t)length);
    }
}
