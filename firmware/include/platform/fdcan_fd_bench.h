#pragma once

#include <stdbool.h>
#include <stdint.h>

/* Bus assignment per docs/electrical/CARRIER_BOARD_REQUIREMENTS.md:
 * FDCAN_BUS_CENTRAL = FDCAN1 on PA11(RX)/PA12(TX)
 * FDCAN_BUS_C620    = FDCAN2 on PB12(RX)/PB13(TX)
 * Bench only: CENTRAL FD 1/2 Mbps; C620 classic 1 Mbps. */
typedef enum {
    FDCAN_BUS_CENTRAL = 0,
    FDCAN_BUS_C620 = 1,
    /* Central V2 logical CAN3 (J301) and CAN1 (J401). */
    FDCAN_DRIVE_FD = 2,
    FDCAN_SENSOR_CLASSIC = 3,
} fdcan_bus_t;

typedef enum {
    FDCAN_MODE_NORMAL,
    /* Internal loopback: TX looped to RX inside the peripheral, pins idle.
     * No transceiver or wiring required. */
    FDCAN_MODE_INTERNAL_LOOPBACK,
} fdcan_mode_t;

typedef struct {
    uint32_t id;
    uint8_t dlc; /* payload length in bytes, not encoded DLC */
    bool fd;
    bool brs;
    bool extended;
    bool remote;
    uint8_t data[64];
} fdcan_frame_t;

bool fdcan_init(fdcan_bus_t bus, fdcan_mode_t mode);
/* UPD1 and drive-v2 control on a shared CAN-FD bus. */
bool fdcan_filter_drive_v3(uint8_t unit_id);
/* Output-disabled protocol monitor: accept own trajectory, COMMIT and ESTOP. */
bool fdcan_filter_central_unit(uint8_t unit_id);

/* Queues one frame. Returns false if the 3-slot TX FIFO is full. */
bool fdcan_send(fdcan_bus_t bus, const fdcan_frame_t *frame);

/* Pops one frame from RX FIFO0. Returns false if empty. */
bool fdcan_receive(fdcan_bus_t bus, fdcan_frame_t *frame);

#ifdef DSD_CAN_RELAY
bool fdcan_send_guarded(fdcan_bus_t bus, const fdcan_frame_t *frames, unsigned count,
                        bool (*allowed)(void), uint32_t *slot);
/* One producer per bus (its IT0), single consumer (central loop). */
typedef struct {
    uint32_t arrival_us;
    uint16_t id;
    uint8_t dlc;
    uint8_t data[64];
} fdcan_rx_event_t;
void fdcan_rx_start(void);
bool fdcan_rx_pop(fdcan_bus_t bus,uint32_t now_us,fdcan_rx_event_t *event);
uint32_t fdcan_rx_losses(fdcan_bus_t bus);
#endif

/* Raw PSR register for diagnostics (LEC[2:0], EP bit5, EW bit6, BO bit7). */
uint32_t fdcan_protocol_status(fdcan_bus_t bus);
