#include "platform/clock.h"
#include "platform/fdcan_fd_bench.h"
#include "tusb.h"
#include "stm32g4xx.h"

#include <stdio.h>
#include <string.h>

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

static bool report_frame(const fdcan_frame_t *frame, const char *port)
{
    static const char hex[] = "0123456789abcdef";
    char line[232];
    const int prefix = snprintf(line, sizeof(line),
        "{\"port\":\"%s\",\"id\":%lu,\"fd\":%u,\"brs\":%u,\"ext\":%u,\"rtr\":%u,\"data\":\"",
        port, (unsigned long)frame->id, frame->fd, frame->brs, frame->extended, frame->remote);
    if (prefix < 0 || (size_t)prefix + 2 * frame->dlc + 3 > sizeof(line)) return false;
    size_t end = (size_t)prefix;
    for (size_t i = 0; !frame->remote && i < frame->dlc; ++i) {
        line[end++] = hex[frame->data[i] >> 4];
        line[end++] = hex[frame->data[i] & 15];
    }
    memcpy(&line[end], "\"}\n", 3);
    return tud_cdc_write_available() >= end + 3 + 208U && write_line(line, end + 3);
}

typedef enum { MONITOR_IDLE, MONITOR_DRIVE, MONITOR_ODOM } monitor_mode_t;

typedef struct {
    monitor_mode_t mode;
    fdcan_bus_t bus;
    FDCAN_GlobalTypeDef *regs;
    uint32_t drive_sequence;
    uint32_t start, last, frames, dropped, overrun;
    bool ready, subscribing;
} monitor_t;

static void stop_monitor(monitor_t *monitor)
{
    if (monitor->regs) monitor->regs->CCCR |= FDCAN_CCCR_INIT;
    monitor->mode = MONITOR_IDLE;
    monitor->regs = NULL;
    monitor->ready = false;
    monitor->subscribing = false;
}

static void select_monitor(monitor_t *monitor, monitor_mode_t mode, uint32_t now)
{
    stop_monitor(monitor);
    monitor->mode = mode;
    monitor->frames = monitor->dropped = monitor->overrun = 0;
    monitor->start = now;
    monitor->last = now - 100U;
    const bool drive = mode == MONITOR_DRIVE;
    monitor->bus = drive ? FDCAN_BUS_C620 : FDCAN_BUS_CENTRAL_V2_UPPER;
    monitor->regs = drive ? FDCAN2 : FDCAN3;
    monitor->ready = fdcan_init(monitor->bus, drive ? FDCAN_MODE_NORMAL_FD :
                                                   FDCAN_MODE_NORMAL_CLASSIC_ONE_SHOT);
    monitor->subscribing = monitor->ready;
}

static void subscribe(monitor_t *monitor, uint32_t now)
{
    if (!monitor->subscribing) return;
    if (!tud_cdc_connected() || now - monitor->start >= 10000U) {
        monitor->subscribing = false;
        return;
    }
    if (now - monitor->last < 100U) return;
    monitor->last = now;

    if (monitor->mode == MONITOR_ODOM) {
        const fdcan_frame_t odom = { .id = 0x6b4U, .dlc = 8, .data = {'O', 'D', '2', 1} };
        (void)fdcan_send(monitor->bus, &odom);
        return;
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

static void handle_command(monitor_t *monitor, const char *line, uint32_t now)
{
    uint32_t sequence;
    if (strcmp(line, "odom") == 0) {
        select_monitor(monitor, MONITOR_ODOM, now);
    } else if (strncmp(line, "drive ", 6) == 0 && parse_sequence(line + 6, &sequence) &&
               sequence >= monitor->drive_sequence) {
        monitor->drive_sequence = sequence;
        select_monitor(monitor, MONITOR_DRIVE, now);
    } else if (strcmp(line, "stop") == 0) {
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
    static char line[24];
    static size_t length;
    static bool invalid;
    if (!tud_cdc_connected()) {
        length = 0;
        invalid = false;
        if (monitor->mode != MONITOR_IDLE) stop_monitor(monitor);
        return;
    }
    while (tud_cdc_available()) {
        const int32_t byte = tud_cdc_read_char();
        if (byte < 0) break;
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
    if (!usb_init()) for (;;) __WFI();

    monitor_t monitor = {0};
    uint32_t report_at = 0;
    for (;;) {
        tud_task();
        const uint32_t now = clock_millis();
        read_commands(&monitor, now);
        const char *port = monitor.mode == MONITOR_DRIVE ? "J301" :
                           monitor.mode == MONITOR_ODOM ? "J401" : "idle";
        if (monitor.ready) {
            subscribe(&monitor, now);
            if (monitor.regs->IR & FDCAN_IR_RF0L) {
                monitor.regs->IR = FDCAN_IR_RF0L;
                ++monitor.overrun;
            }
            fdcan_frame_t frame;
            if (fdcan_receive(monitor.bus, &frame)) {
                ++monitor.frames;
                if (!report_frame(&frame, port)) ++monitor.dropped;
            }
        }
        if (now - report_at < 500) continue;
        report_at = now;
        const uint32_t pins = GPIOC->IDR;
        char line[208];
        const int length = snprintf(line, sizeof(line),
            "{\"monitor\":2,\"port\":\"%s\",\"can_ready\":%u,\"motor_en\":%lu,\"estop_n\":%lu,"
            "\"usb_fault_n\":%lu,\"psr\":%lu,\"frames\":%lu,\"dropped\":%lu,\"overrun_events\":%lu}\n",
            port, monitor.ready, (pins >> ENABLE_PIN) & 1UL, (pins >> ESTOP_PIN) & 1UL,
            (pins >> USB_FAULT_PIN) & 1UL, (unsigned long)(monitor.ready ? fdcan_protocol_status(monitor.bus) : 0),
            (unsigned long)monitor.frames, (unsigned long)monitor.dropped, (unsigned long)monitor.overrun);
        if (length > 0 && (size_t)length < sizeof(line)) write_line(line, (uint32_t)length);
    }
}
