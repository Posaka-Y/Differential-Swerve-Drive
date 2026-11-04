# Central board USB bringup

Build: `platformio run -d central_firmware`

Upload: `platformio run -d central_firmware -t upload`

Separate diagnostic source directory; production control core is not linked.
GPIO2 MOTOR_PWR_EN is always LOW. GPIO7 RUN flashes for 100 ms per second;
GPIO8 ERR stays LOW. USB serial emits JSON every 500 ms. Safety inputs
3/6/9/32 use pullups and report raw logic levels, not qualified safety state.
A high fault input alone does not prove that its circuit is assembled/powered.
Version 2 enables CAN3 Classic CAN at 1 Mbps (TX31/RX30). USB character `t`
triggers one test per boot: ten 8-byte diagnostic requests, ID 0x6e4, 100 ms
apart. Counts unique matching 0x6e5 echoes and 0x6e6 heartbeats. No motor
commands or production control are implemented. CAN FD is not tested.
`can_tx` is the number accepted by the driver, not a hardware error count;
`echo` is the end-to-end verified count. Hardware may retry unacknowledged TX.

2026-11-03: USB COM10 execution verified; CAN3 to unit_diag_g474 returned
10/10 matching echoes, 3 heartbeats, zero rejected enqueue attempts.
All four raw input levels were high; ESTOP loop-good was not asserted.

## FD diagnostic (2026-11-03)

Build/upload with `-e central_fd_diag`; the default environment remains classic.
Pair with STM32 `unit_fd_diag_g474.hex`, not the classic unit image. CAN3 uses
ISO CAN FD with BRS, arbitration 1 Mbps/data 2 Mbps. C620 remains classic.
No CAN1/CAN2 transmission or motor commands are implemented.

USB `t` starts one test per boot, stop-and-wait at 10 ms minimum intervals.
Payload lengths 8/12/16/20/24/32/48/64 are each tested ten times. Each response
must match its unique sequence, every byte, length, FD and BRS flags.
An echo missing for 500 ms stops issuing new requests; hardware CAN retry
may still occur. A reboot is needed to rerun. This is a bench test, not a
production watchdog or safety controller.

Verified 80/80 unique matching responses, bad=0, enqueue rejected=0,
Teensy ECR=0, STM32 ECR=0. STM32 FD/BRS counts both 80, final length64.
AMT22 good=2025, parity/transfer errors=0 in the sampled snapshot.
C620 RX=0 in this boot; user confirmed C620 is not powered. This is expected;
concurrent motor feedback was not verified.
Full load, long duration, 5 Mbps and production safety behavior are untested.
Sources for implementation: ST RM0440 FDCAN registers and bundled FlexCAN_T4
headers/implementation (Arduino Teensy 1.162.0).

Actual board power instructions: docs/electrical/CENTRAL_BOARD_CONNECTOR_PINOUT.md.
J101 is 5 V only. Confirm VUSB/VIN isolation before adding external power.
