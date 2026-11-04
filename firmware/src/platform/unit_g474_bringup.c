/* Custom G474 board bench only. No control code or C620 current commands.
 * CENTRAL: Classic 1Mbps, 0x6e4 request -> 0x6e5 echo, 0x6e6 heartbeat
 * for two seconds after a request. C620 bus: receive/ACK only.
 * HSI16MHz, existing AMT222A 12-bit driver. Not production control firmware.
 * FDCAN_BENCH_FD target: CENTRAL FD 1/2 Mbps, echo preserves FD/BRS/length.
 * C620 stays classic. Words 56/57 count FD/BRS RX, 58 last RX byte length.
 * unit_diagnostic words: 0 magic,1 ms,2 init mask (central=1,C620=2),
 * 3 exceptions,4 AMT raw,5 position,6 good,7 parity bad,8 transfer failure,
 * 9 central RX,10 echo queued,11 queue failure,12 C620 RX,13 last C620 ID,
 * 14/15 central/C620 PSR,16/17 ECR,18 C620 valid ID mask,19 AMT current valid,
 * 20/21 FIFO0 loss observations,22 sequence (even stable),23 heartbeat queued,
 * 24..31 feedback counts by motor ID1..8,32..39 last rotor angle,
 * 40..47 last signed rpm,48..55 last temperature. Fields 56..63 reserved.
 */
#include "platform/amt22.h"
#include "platform/clock.h"
#ifdef FDCAN_BENCH_FD
#include "platform/fdcan_fd_bench.h"
#else
#include "platform/fdcan.h"
#endif
#include "platform/gpio.h"
#include "platform/stm32g4xx_min.h"

volatile uint32_t unit_diagnostic[64];

static void fault_stop(void)
{
    unit_diagnostic[3] = 0xBADFA017U;
    for (;;) { }
}
void HardFault_Handler(void) { fault_stop(); }
void MemManage_Handler(void) { fault_stop(); }
void BusFault_Handler(void) { fault_stop(); }
void UsageFault_Handler(void) { fault_stop(); }

int main(void)
{
    clock_init();
    board_io_init();
    unit_diagnostic[0] = 0x474D1A01U;
#ifdef FDCAN_BENCH_FD
    unit_diagnostic[0] = 0x474D1AFDU;
#endif
    amt22_init();
    bool central_ok = fdcan_init(FDCAN_BUS_CENTRAL, FDCAN_MODE_NORMAL);
    bool c620_ok = fdcan_init(FDCAN_BUS_C620, FDCAN_MODE_NORMAL);
    unit_diagnostic[2] = (central_ok ? 1U : 0U) | (c620_ok ? 2U : 0U);
    uint32_t last_sample = 0U, last_heartbeat = 0U, last_request = 0U;
    bool requested = false;
    for (;;) {
        uint32_t now = clock_millis();
        unit_diagnostic[22]++;
        unit_diagnostic[1] = now;
        fdcan_frame_t frame;
        for (uint32_t n = 0; central_ok && n < 3U && fdcan_receive(FDCAN_BUS_CENTRAL, &frame); n++) {
            unit_diagnostic[9]++;
#ifdef FDCAN_BENCH_FD
            if (frame.fd) unit_diagnostic[56]++;
            if (frame.brs) unit_diagnostic[57]++;
            unit_diagnostic[58] = frame.dlc;
#endif
            if (frame.id == 0x6E4U && !frame.extended && !frame.remote) {
                last_request = now;
                requested = true;
                frame.id = 0x6E5U;
                if (fdcan_send(FDCAN_BUS_CENTRAL, &frame)) unit_diagnostic[10]++;
                else unit_diagnostic[11]++;
            }
        }
        for (uint32_t n = 0; c620_ok && n < 3U && fdcan_receive(FDCAN_BUS_C620, &frame); n++) {
            unit_diagnostic[12]++;
            unit_diagnostic[13] = frame.id;
            if (!frame.extended && !frame.remote && frame.dlc == 8U && frame.id >= 0x201U && frame.id <= 0x208U) {
                uint32_t i = frame.id - 0x201U;
                unit_diagnostic[18] |= 1U << i;
                unit_diagnostic[24U + i]++;
                unit_diagnostic[32U + i] = ((uint32_t)frame.data[0] << 8) | frame.data[1];
                uint32_t rpm = ((uint32_t)frame.data[2] << 8) | frame.data[3];
                unit_diagnostic[40U + i] = rpm < 32768U ? rpm : rpm - 65536U;
                unit_diagnostic[48U + i] = frame.data[6];
            }
        }
        if (central_ok && requested && now - last_request < 2000U && now - last_heartbeat >= 1000U) {
            last_heartbeat = now;
            fdcan_frame_t beat;
            beat.id = 0x6E6U;
            beat.dlc = 8U;
            beat.extended = false;
            beat.remote = false;
#ifdef FDCAN_BENCH_FD
            beat.fd = false;
            beat.brs = false;
#endif
            for (uint32_t i = 0; i < 4U; i++) {
                beat.data[i] = (uint8_t)(now >> (8U * i));
                beat.data[i + 4U] = (uint8_t)(unit_diagnostic[9] >> (8U * i));
            }
            if (fdcan_send(FDCAN_BUS_CENTRAL, &beat)) unit_diagnostic[23]++;
            else unit_diagnostic[11]++;
        }
        if (now - last_sample >= 10U) {
            last_sample = now;
            amt22_sample_t sample;
            bool transferred = amt22_read(&sample);
            unit_diagnostic[4] = sample.raw;
            unit_diagnostic[5] = sample.position;
            unit_diagnostic[19] = transferred && sample.check_bits_ok;
            if (!transferred) unit_diagnostic[8]++;
            else if (!sample.check_bits_ok) unit_diagnostic[7]++;
            else unit_diagnostic[6]++;
            unit_diagnostic[14] = fdcan_protocol_status(FDCAN_BUS_CENTRAL);
            unit_diagnostic[15] = fdcan_protocol_status(FDCAN_BUS_C620);
            unit_diagnostic[16] = FDCAN1->ECR;
            unit_diagnostic[17] = FDCAN2->ECR;
            /* RXF0S RF0L is sticky: observations are not a lost-frame count. */
            if (FDCAN1->RXF0S & (1U << 25)) unit_diagnostic[20]++;
            if (FDCAN2->RXF0S & (1U << 25)) unit_diagnostic[21]++;
        }
        unit_diagnostic[22]++;
        status_led_write(now % 1000U < 200U);
    }
}
