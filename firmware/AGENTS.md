# Firmware editing guide

**試験・判定変更前に必読**　[試験を進めるための判断方針](../docs/testing/TEST_POLICY.md)。現に危険があれば即停止する。異常履歴と現在の状態を分け、無励磁・台上・床上ごとに判断する。条件が変わらなければ同じ確認を繰り返さない。禁止条件を増やす前に対象操作と再開条件を明確にし、影響のない調査は続ける。

- Primary test target: STM32G474CE on Matek CAN-G474. Fallback/regression target: STM32G474RET6 on NUCLEO-G474RE.
- Keep board-specific pin maps separate. CAN-G474 uses CAN1 PA11/PA12, CAN2 PB5/PB6, and exposed SPI2 PB13/PB14/PB15 with PB12 as the candidate AMT22 CS; the existing NUCLEO map differs.
- Current behavior: B1 USER (PC13, active high) controls LD2 (PA5, active high).
- The custom board will use an STM32G4-family MCU; keep board pin mapping isolated in `src/platform/gpio.c`.
- Keep hardware-specific code in `src/platform/` and public interfaces in `include/platform/`.
- Keep application policy and control logic out of the platform layer.
- Add every new source file explicitly to `firmware/CMakeLists.txt`.
- Build only under `firmware/build/`; do not generate into source directories.
- Preserve the Cortex-M4F hard-float flags. Recheck linker memory sizes when the custom-board MCU is selected.
- Before handoff, run `firmware/scripts/build.ps1`.
- Start a hardware session with `firmware/scripts/doctor.ps1` (add `-Json` when parsing it). It reports toolchain, ST-Link driver state, COM ports, and build artifacts without changing anything. `probe.ps1` then confirms the target answers over SWD before any flashing. Both are CLI-only and safe to repeat.
- On a machine with no toolchain, `firmware/scripts/setup-windows.ps1` installs Arm GCC, CMake, Ninja, and OpenOCD from winget. The ST-Link debug-interface driver is the one piece winget cannot supply.
- `flash.ps1` prefers OpenOCD and falls back to `STM32_Programmer_CLI`; pass `-Tool` to force one. Pass `-Target stm32f4x` for the ODOM board.
- When SWD is unavailable, `bootloader-ping.ps1` and `flash-uart.ps1` reach the MCU through the UART system bootloader on PA2/PA3 (J7 pin 5/6) with BOOT0 shorted to the adjacent 3V3 test point. Both implement AN3155 directly, so they need no external tool. `flash-uart.ps1 -SelfTest` checks the framing without hardware, and the script refuses to write unless Get ID reports 0x469.
- The `blink` CMake target builds a dependency-free image that only toggles PA5. Use it to decide whether a bring-up failure is the MCU or the surrounding peripherals, and flash it to a NUCLEO for a side-by-side comparison.
- Match interrupt handlers to exact vector-table slots before enabling an IRQ.
- Read `firmware/docs/BOARD_BRINGUP.md` before hardware tests or programming changes.
- Read [STATUS.md](STATUS.md) for the firmware work in scope. Search [PROGRESS.md](PROGRESS.md) for the relevant build, board, symptom, or test date.
- Treat CLI success as insufficient; verify target-side execution with an observable output or SRAM marker.

## ARM emulation test policy

Run Unicorn ARM emulation tests selectively by change scope—do not run the full suite on every iteration:

- Host-only (Python / ROS 2) changes: skip ARM emulation tests.
- Iterative firmware development: use host CTest / SIL first; run `test_central_boot_arm.py` and `test_rotation_arm.py` as the pre-flash safety gate.
- `test_fullrate_arm.py`: run only when changing 1 kHz full-rate logging, FR01 format, or USB trace aggregation.
- `test_imu_phase_arm.py` (50-phase sweep): run only when changing F405 odometry, IMU fault detection, or safety coil-off timing.
