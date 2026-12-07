cmake_minimum_required(VERSION 3.22)

project(differential_swerve_firmware LANGUAGES C ASM)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

set(MCU_FLAGS
    -mcpu=cortex-m4
    -mthumb
    -mfpu=fpv4-sp-d16
    -mfloat-abi=hard
)

add_executable(${PROJECT_NAME}.elf
    src/main.c
    src/config/steer_calibration.c
    src/config/unit_control_defaults.c
    src/control/unit_controller.c
    src/platform/amt22.c
    src/platform/bench_uart.c
    src/platform/calibration_flash.c
    src/platform/clock.c
    src/platform/fdcan.c
    src/platform/gpio.c
    src/platform/system_stm32g4xx.c
    src/platform/uart.c
    src/protocol/c620.c
    src/platform/startup_stm32g4xx.s
)

target_include_directories(${PROJECT_NAME}.elf PRIVATE include)

target_compile_definitions(${PROJECT_NAME}.elf PRIVATE
    STM32G474xx
    NUCLEO_G474RE
)

target_compile_options(${PROJECT_NAME}.elf PRIVATE
    ${MCU_FLAGS}
    -ffunction-sections
    -fdata-sections
    $<$<COMPILE_LANGUAGE:C>:-fno-common>
    $<$<COMPILE_LANGUAGE:C>:-Wall>
    $<$<COMPILE_LANGUAGE:C>:-Wextra>
    $<$<COMPILE_LANGUAGE:C>:-Wpedantic>
    $<$<CONFIG:Debug>:-Og>
    $<$<CONFIG:Debug>:-g3>
    $<$<CONFIG:Release>:-Os>
    $<$<CONFIG:Release>:-g0>
)

target_link_options(${PROJECT_NAME}.elf PRIVATE
    ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32G474RETx_FLASH.ld
    -nostdlib
    -Wl,--gc-sections
    -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/${PROJECT_NAME}.map
)

target_link_libraries(${PROJECT_NAME}.elf PRIVATE gcc)

set_target_properties(${PROJECT_NAME}.elf PROPERTIES
    OUTPUT_NAME ${PROJECT_NAME}
    SUFFIX .elf
)

# POST_BUILD はビルドディレクトリ相対のファイル名だけで記述する。
# 絶対パスを使うと、非ASCIIパス(例: 趣味)が cmd.exe 経由で文字化けして
# objcopy が失敗する。
add_custom_command(TARGET ${PROJECT_NAME}.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex
            $<TARGET_FILE_NAME:${PROJECT_NAME}.elf>
            ${PROJECT_NAME}.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary
            $<TARGET_FILE_NAME:${PROJECT_NAME}.elf>
            ${PROJECT_NAME}.bin
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:${PROJECT_NAME}.elf>
    COMMENT "Generating HEX/BIN images and reporting image size"
)

# --- 基板一次確認用の最小ファーム -------------------------------------------
# 自作基板の bring-up で「MCU が起動してコードを走らせている」ことだけを
# 切り分けるための別成果物。周辺回路を一切初期化しないので、CAN/SPI/水晶の
# 実装状態に関係なく動く。本体ファームとはソースを共有せず独立して壊せる。
set(BLINK_TARGET blink)

add_executable(${BLINK_TARGET}.elf
    src/blink/blink_main.c
    src/platform/clock.c
    src/platform/gpio.c
    src/platform/system_stm32g4xx.c
    src/platform/startup_stm32g4xx.s
)

target_include_directories(${BLINK_TARGET}.elf PRIVATE include)

target_compile_definitions(${BLINK_TARGET}.elf PRIVATE
    STM32G474xx
    NUCLEO_G474RE
)

target_compile_options(${BLINK_TARGET}.elf PRIVATE
    ${MCU_FLAGS}
    -ffunction-sections
    -fdata-sections
    $<$<COMPILE_LANGUAGE:C>:-fno-common>
    $<$<COMPILE_LANGUAGE:C>:-Wall>
    $<$<COMPILE_LANGUAGE:C>:-Wextra>
    $<$<COMPILE_LANGUAGE:C>:-Wpedantic>
    $<$<CONFIG:Debug>:-Og>
    $<$<CONFIG:Debug>:-g3>
    $<$<CONFIG:Release>:-Os>
    $<$<CONFIG:Release>:-g0>
)

target_link_options(${BLINK_TARGET}.elf PRIVATE
    ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32G474RETx_FLASH.ld
    -nostdlib
    -Wl,--gc-sections
    -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/${BLINK_TARGET}.map
)

target_link_libraries(${BLINK_TARGET}.elf PRIVATE gcc)

set_target_properties(${BLINK_TARGET}.elf PROPERTIES
    OUTPUT_NAME ${BLINK_TARGET}
    SUFFIX .elf
)

# POST_BUILD は本体と同じ理由でビルドディレクトリ相対名だけを使う。
add_custom_command(TARGET ${BLINK_TARGET}.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex
            $<TARGET_FILE_NAME:${BLINK_TARGET}.elf>
            ${BLINK_TARGET}.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary
            $<TARGET_FILE_NAME:${BLINK_TARGET}.elf>
            ${BLINK_TARGET}.bin
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:${BLINK_TARGET}.elf>
    COMMENT "Generating blink HEX/BIN images and reporting image size"
)

# Central V2 output-disabled bench: request/reply on J301 and J401.
add_executable(central_v2_can_echo.elf src/central_v2_can_echo.c
    src/platform/central_v2_matek_probe.c
    src/platform/fdcan.c src/platform/clock.c src/platform/gpio.c
    src/platform/system_stm32g4xx.c src/platform/startup_stm32g4xx.s)
set_target_properties(central_v2_can_echo.elf PROPERTIES OUTPUT_NAME central_v2_can_echo SUFFIX .elf)
target_include_directories(central_v2_can_echo.elf PRIVATE include)
target_compile_options(central_v2_can_echo.elf PRIVATE ${MCU_FLAGS}
    -Wall -Wextra -Wpedantic -Werror -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(central_v2_can_echo.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32G474RETx_FLASH.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/central_v2_can_echo.map)
target_link_libraries(central_v2_can_echo.elf PRIVATE gcc)
add_custom_command(TARGET central_v2_can_echo.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:central_v2_can_echo.elf> central_v2_can_echo.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:central_v2_can_echo.elf> central_v2_can_echo.bin)

# Standalone Central V2 MATEK probe, with the RUN LED as the output.
add_executable(central_v2_i2c_led.elf src/central_v2_i2c_led.c
    src/platform/central_v2_matek_probe.c src/platform/clock.c src/platform/gpio.c
    src/platform/system_stm32g4xx.c src/platform/startup_stm32g4xx.s)
set_target_properties(central_v2_i2c_led.elf PROPERTIES OUTPUT_NAME central_v2_i2c_led SUFFIX .elf)
target_include_directories(central_v2_i2c_led.elf PRIVATE include)
target_compile_options(central_v2_i2c_led.elf PRIVATE ${MCU_FLAGS}
    -Wall -Wextra -Wpedantic -Werror -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(central_v2_i2c_led.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32G474RETx_FLASH.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage)
target_link_libraries(central_v2_i2c_led.elf PRIVATE gcc)
add_custom_command(TARGET central_v2_i2c_led.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:central_v2_i2c_led.elf> central_v2_i2c_led.bin)

# Custom G474 bench: sensor reads, central echo, C620 receive only.
add_executable(unit_diag_g474.elf src/platform/unit_g474_bringup.c
    src/platform/amt22.c src/platform/fdcan.c src/platform/clock.c
    src/platform/gpio.c src/platform/system_stm32g4xx.c src/platform/startup_stm32g4xx.s)
set_target_properties(unit_diag_g474.elf PROPERTIES OUTPUT_NAME unit_diag_g474 SUFFIX .elf)
target_include_directories(unit_diag_g474.elf PRIVATE include)
target_compile_definitions(unit_diag_g474.elf PRIVATE STM32G474xx NUCLEO_G474RE)
target_compile_options(unit_diag_g474.elf PRIVATE ${MCU_FLAGS}
    -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(unit_diag_g474.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32G474RETx_FLASH.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/unit_diag_g474.map)
target_link_libraries(unit_diag_g474.elf PRIVATE gcc)
add_custom_command(TARGET unit_diag_g474.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:unit_diag_g474.elf> unit_diag_g474.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:unit_diag_g474.elf> unit_diag_g474.bin
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:unit_diag_g474.elf>)

# Separate FD bench target.
add_executable(unit_fd_diag_g474.elf src/platform/unit_g474_bringup.c
    src/platform/amt22.c src/platform/fdcan_fd_bench.c src/platform/clock.c
    src/platform/gpio.c src/platform/system_stm32g4xx.c src/platform/startup_stm32g4xx.s)
set_target_properties(unit_fd_diag_g474.elf PROPERTIES OUTPUT_NAME unit_fd_diag_g474 SUFFIX .elf)
target_include_directories(unit_fd_diag_g474.elf PRIVATE include)
target_compile_definitions(unit_fd_diag_g474.elf PRIVATE STM32G474xx NUCLEO_G474RE FDCAN_BENCH_FD)
target_compile_options(unit_fd_diag_g474.elf PRIVATE ${MCU_FLAGS}
    -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(unit_fd_diag_g474.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32G474RETx_FLASH.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/unit_fd_diag_g474.map)
target_link_libraries(unit_fd_diag_g474.elf PRIVATE gcc)
add_custom_command(TARGET unit_fd_diag_g474.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:unit_fd_diag_g474.elf> unit_fd_diag_g474.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:unit_fd_diag_g474.elf> unit_fd_diag_g474.bin
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:unit_fd_diag_g474.elf>)

# Output-disabled formal status transport.
add_executable(drive_commission_g474.elf src/drive_jig_main.c src/protocol/drive_v2.c src/protocol/sensor_codec.c src/config/jig_zero.c src/config/steer_calibration.c src/platform/calibration_flash.c src/platform/drive_jig_boot.c src/platform/amt22.c src/platform/fdcan_fd_bench.c src/platform/clock.c src/platform/gpio.c src/platform/system_stm32g4xx.c src/platform/startup_stm32g4xx.s)
set_target_properties(drive_commission_g474.elf PROPERTIES OUTPUT_NAME drive_commission_g474 SUFFIX .elf)
target_include_directories(drive_commission_g474.elf PRIVATE include)
set(DRIVE_BUILD_INPUT "drive-commission/0.1.0-dev.1;drive-can/2;${MCU_FLAGS}")
foreach(DRIVE_SOURCE src/drive_jig_main.c src/protocol/drive_v2.c src/protocol/sensor_codec.c src/config/jig_zero.c src/config/steer_calibration.c src/platform/calibration_flash.c src/platform/drive_jig_boot.c src/platform/amt22.c src/platform/fdcan_fd_bench.c src/platform/clock.c src/platform/gpio.c src/platform/system_stm32g4xx.c src/platform/startup_stm32g4xx.s include/protocol/drive_v2.h include/config/jig_zero.h include/platform/drive_jig_boot.h include/platform/stm32g4xx_min.h include/config/steer_calibration.h linker/STM32G474RE_JIG.ld)
 file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${DRIVE_SOURCE}" DRIVE_SOURCE_HASH)
 string(APPEND DRIVE_BUILD_INPUT ";${DRIVE_SOURCE_HASH}")
endforeach()
string(SHA256 DRIVE_BUILD_HASH "${DRIVE_BUILD_INPUT}")
string(SUBSTRING "${DRIVE_BUILD_HASH}" 0 8 DRIVE_BUILD_TAG_HEX)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/drive_commission_build_id.txt" "${DRIVE_BUILD_HASH}\n")
target_compile_definitions(drive_commission_g474.elf PRIVATE STM32G474xx NUCLEO_G474RE DRIVE_JIG_MONITOR DRIVE_BUILD_TAG=0x${DRIVE_BUILD_TAG_HEX}U)
target_compile_options(drive_commission_g474.elf PRIVATE ${MCU_FLAGS} -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(drive_commission_g474.elf PRIVATE ${MCU_FLAGS} -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32G474RE_JIG.ld -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/drive_commission_g474.map)
target_link_libraries(drive_commission_g474.elf PRIVATE c gcc)
add_custom_command(TARGET drive_commission_g474.elf POST_BUILD
 COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:drive_commission_g474.elf> drive_commission_g474.hex
 COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:drive_commission_g474.elf> drive_commission_g474.bin
 COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:drive_commission_g474.elf>)

# Finite one-shot current pulses; isolated from production enable/trajectory.
set(JOG_SOURCES src/drive_jog_main.c src/control/drive_jog.c src/protocol/drive_v2.c src/protocol/sensor_codec.c src/config/steer_calibration.c src/platform/calibration_flash.c src/platform/drive_jig_boot.c src/platform/amt22.c src/platform/fdcan_fd_bench.c src/platform/clock.c src/platform/gpio.c src/platform/system_stm32g4xx.c src/platform/startup_stm32g4xx.s)
add_executable(drive_jog_g474.elf ${JOG_SOURCES})
set_target_properties(drive_jog_g474.elf PROPERTIES OUTPUT_NAME drive_jog_g474 SUFFIX .elf)
target_include_directories(drive_jog_g474.elf PRIVATE include)
set(JOG_INPUT "drive-jog/0.1.0-dev.1;drive-jog/1;${MCU_FLAGS}")
file(GLOB_RECURSE JOG_HEADERS CONFIGURE_DEPENDS include/*.h)
foreach(JOG_SOURCE ${JOG_SOURCES} ${JOG_HEADERS} linker/STM32G474RE_JIG.ld)
 if(IS_ABSOLUTE "${JOG_SOURCE}")
  file(SHA256 "${JOG_SOURCE}" JOG_HASH)
 else()
  file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${JOG_SOURCE}" JOG_HASH)
 endif()
 string(APPEND JOG_INPUT ";${JOG_HASH}")
endforeach()
string(SHA256 JOG_BUILD_HASH "${JOG_INPUT}")
string(SUBSTRING "${JOG_BUILD_HASH}" 0 8 JOG_BUILD_TAG)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/drive_jog_build_id.txt" "${JOG_BUILD_HASH}\n")
target_compile_definitions(drive_jog_g474.elf PRIVATE STM32G474xx NUCLEO_G474RE DRIVE_JOG_BENCH DRIVE_BUILD_TAG=0x${JOG_BUILD_TAG}U)
target_compile_options(drive_jog_g474.elf PRIVATE ${MCU_FLAGS} -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(drive_jog_g474.elf PRIVATE ${MCU_FLAGS} -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32G474RE_JIG.ld -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/drive_jog_g474.map)
target_link_libraries(drive_jog_g474.elf PRIVATE c gcc)
add_custom_command(TARGET drive_jog_g474.elf POST_BUILD
 COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:drive_jog_g474.elf> drive_jog_g474.hex
 COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:drive_jog_g474.elf> drive_jog_g474.bin
 COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:drive_jog_g474.elf>)

# Existing 2026-07-31 controller and unchanged shared defaults on FD carrier.
set(CLOSED_SOURCES src/drive_closed_main.c src/protocol/drive_ident.c src/control/drive_closed.c src/control/motion_profile.c src/control/unit_controller.c src/config/unit_control_defaults.c src/protocol/drive_v2.c src/protocol/sensor_codec.c src/config/steer_calibration.c src/platform/calibration_flash.c src/platform/drive_jig_boot.c src/platform/amt22.c src/platform/fdcan_fd_bench.c src/platform/clock.c src/platform/gpio.c src/platform/system_stm32g4xx.c src/platform/startup_stm32g4xx.s)
add_executable(drive_closed_g474.elf ${CLOSED_SOURCES})
set_target_properties(drive_closed_g474.elf PROPERTIES OUTPUT_NAME drive_closed_g474 SUFFIX .elf)
target_include_directories(drive_closed_g474.elf PRIVATE include)
set(CLOSED_FIRMWARE_VERSION "0.3.0-dev.3")
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/drive_closed_version.txt" "${CLOSED_FIRMWARE_VERSION}\n")
set(CLOSED_INPUT "drive-closed/${CLOSED_FIRMWARE_VERSION};drive-closed/1;${MCU_FLAGS}")
file(GLOB_RECURSE CLOSED_HEADERS CONFIGURE_DEPENDS include/*.h)
foreach(CLOSED_SOURCE ${CLOSED_SOURCES} ${CLOSED_HEADERS} linker/STM32G474RE_JIG.ld)
 if(IS_ABSOLUTE "${CLOSED_SOURCE}")
  file(SHA256 "${CLOSED_SOURCE}" CLOSED_HASH)
 else()
  file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${CLOSED_SOURCE}" CLOSED_HASH)
 endif()
 string(APPEND CLOSED_INPUT ";${CLOSED_HASH}")
endforeach()
string(SHA256 CLOSED_BUILD_HASH "${CLOSED_INPUT}")
string(SUBSTRING "${CLOSED_BUILD_HASH}" 0 8 CLOSED_BUILD_TAG)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/drive_closed_build_id.txt" "${CLOSED_BUILD_HASH}\n")
target_compile_definitions(drive_closed_g474.elf PRIVATE STM32G474xx NUCLEO_G474RE DRIVE_JOG_BENCH DRIVE_CLOSED_BENCH DRIVE_BUILD_TAG=0x${CLOSED_BUILD_TAG}U)
target_compile_options(drive_closed_g474.elf PRIVATE ${MCU_FLAGS} -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(drive_closed_g474.elf PRIVATE ${MCU_FLAGS} -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32G474RE_JIG.ld -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/drive_closed_g474.map)
target_link_libraries(drive_closed_g474.elf PRIVATE m c gcc)
add_custom_command(TARGET drive_closed_g474.elf POST_BUILD
 COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:drive_closed_g474.elf> drive_closed_g474.hex
 COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:drive_closed_g474.elf> drive_closed_g474.bin
 COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:drive_closed_g474.elf>)

add_executable(unit_status_g474.elf src/platform/unit_status_g474.c src/protocol/drive_can.c
    src/platform/amt22.c src/platform/fdcan_fd_bench.c src/platform/clock.c
    src/platform/gpio.c src/platform/system_stm32g4xx.c src/platform/startup_stm32g4xx.s)
set_target_properties(unit_status_g474.elf PROPERTIES OUTPUT_NAME unit_status_g474 SUFFIX .elf)
target_include_directories(unit_status_g474.elf PRIVATE include)
target_compile_definitions(unit_status_g474.elf PRIVATE STM32G474xx NUCLEO_G474RE)
target_compile_options(unit_status_g474.elf PRIVATE ${MCU_FLAGS}
    -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(unit_status_g474.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32G474RETx_FLASH.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/unit_status_g474.map)
target_link_libraries(unit_status_g474.elf PRIVATE gcc)
add_custom_command(TARGET unit_status_g474.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:unit_status_g474.elf> unit_status_g474.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:unit_status_g474.elf> unit_status_g474.bin
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:unit_status_g474.elf>)

# Independent STM32F405 image; never link G474 platform/startup into this target.
add_executable(blink_f405.elf src/blink_f405/main.c src/blink_f405/startup.s)
set_target_properties(blink_f405.elf PROPERTIES OUTPUT_NAME blink_f405 SUFFIX .elf)
target_compile_options(blink_f405.elf PRIVATE ${MCU_FLAGS}
    -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(blink_f405.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_BLINK.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/blink_f405.map)
target_link_libraries(blink_f405.elf PRIVATE gcc)
add_custom_command(TARGET blink_f405.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:blink_f405.elf> blink_f405.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:blink_f405.elf> blink_f405.bin
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:blink_f405.elf>)

add_executable(amt102_f405.elf
    src/platform/amt102_f405_bringup.c src/blink_f405/startup.s)
set_target_properties(amt102_f405.elf PROPERTIES OUTPUT_NAME amt102_f405 SUFFIX .elf)
target_compile_options(amt102_f405.elf PRIVATE ${MCU_FLAGS}
    -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(amt102_f405.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_BLINK.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/amt102_f405.map)
target_link_libraries(amt102_f405.elf PRIVATE gcc)
add_custom_command(TARGET amt102_f405.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:amt102_f405.elf> amt102_f405.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:amt102_f405.elf> amt102_f405.bin
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:amt102_f405.elf>)

add_executable(imu_f405.elf
    src/platform/imu_f405_bringup.c src/blink_f405/startup.s)
set_target_properties(imu_f405.elf PROPERTIES OUTPUT_NAME imu_f405 SUFFIX .elf)
target_compile_options(imu_f405.elf PRIVATE ${MCU_FLAGS}
    -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(imu_f405.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_BLINK.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/imu_f405.map)
target_link_libraries(imu_f405.elf PRIVATE gcc)
add_custom_command(TARGET imu_f405.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:imu_f405.elf> imu_f405.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:imu_f405.elf> imu_f405.bin
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:imu_f405.elf>)

add_executable(odom_diag_f405.elf src/platform/amt102_f405_bringup.c
    src/platform/imu_f405_bringup.c src/blink_f405/startup.s)
set_target_properties(odom_diag_f405.elf PROPERTIES OUTPUT_NAME odom_diag_f405 SUFFIX .elf)
target_compile_definitions(odom_diag_f405.elf PRIVATE ODOM_COMBINED)
target_compile_options(odom_diag_f405.elf PRIVATE ${MCU_FLAGS}
    -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(odom_diag_f405.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_BLINK.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/odom_diag_f405.map)
target_link_libraries(odom_diag_f405.elf PRIVATE gcc)
add_custom_command(TARGET odom_diag_f405.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:odom_diag_f405.elf> odom_diag_f405.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:odom_diag_f405.elf> odom_diag_f405.bin
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:odom_diag_f405.elf>)

# Standalone V1 ODOM CAN diagnostics (no application/motor code).
add_executable(can_f405.elf src/platform/can_f405_bringup.c src/blink_f405/startup.s)
set_target_properties(can_f405.elf PROPERTIES OUTPUT_NAME can_f405 SUFFIX .elf)
target_compile_options(can_f405.elf PRIVATE ${MCU_FLAGS}
    -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(can_f405.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_BLINK.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/can_f405.map)
target_link_libraries(can_f405.elf PRIVATE gcc)
add_custom_command(TARGET can_f405.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:can_f405.elf> can_f405.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:can_f405.elf> can_f405.bin
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:can_f405.elf>)

add_executable(odom_state_f405.elf src/odom_main.c src/odometry.c src/odom_gyro.c src/odom_quality.c src/protocol/sensor_codec.c src/platform/odom_f405.c src/blink_f405/startup.s)
set_target_properties(odom_state_f405.elf PROPERTIES OUTPUT_NAME odom_state_f405 SUFFIX .elf)
target_include_directories(odom_state_f405.elf PRIVATE include)
set(ODOM_BUILD_INPUT "odometry/0.1.0-dev.9;config5;-Os;-flto;${MCU_FLAGS}")
foreach(ODOM_SOURCE src/odom_main.c src/odometry.c src/odom_gyro.c include/odom_gyro.h src/odom_quality.c include/odom_quality.h src/protocol/sensor_codec.c src/platform/odom_f405.c src/blink_f405/startup.s include/odometry.h include/sensor_codec.h include/platform/odom_f405.h linker/STM32F405RG_BLINK.ld)
    file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${ODOM_SOURCE}" ODOM_SOURCE_HASH)
    string(APPEND ODOM_BUILD_INPUT ";${ODOM_SOURCE_HASH}")
endforeach()
string(SHA256 ODOM_BUILD_HASH "${ODOM_BUILD_INPUT}")
string(SUBSTRING "${ODOM_BUILD_HASH}" 0 8 ODOM_BUILD_TAG_HEX)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/odom_state_build_id.txt" "${ODOM_BUILD_HASH}\n")
target_compile_definitions(odom_state_f405.elf PRIVATE ODOM_BUILD_TAG=0x${ODOM_BUILD_TAG_HEX}U)
target_compile_options(odom_state_f405.elf PRIVATE ${MCU_FLAGS} -flto -Wall -Wextra -Wpedantic -Os -g3 -ffunction-sections -fdata-sections)
target_link_options(odom_state_f405.elf PRIVATE ${MCU_FLAGS} -flto -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_BLINK.ld -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/odom_state_f405.map)
target_link_libraries(odom_state_f405.elf PRIVATE m c gcc)
add_custom_command(TARGET odom_state_f405.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:odom_state_f405.elf> odom_state_f405.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:odom_state_f405.elf> odom_state_f405.bin
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:odom_state_f405.elf>)

# RAM capture variant; never overwrites the portable odom release.
add_executable(odom_swing_f405.elf src/odom_main.c src/swing_logger.c src/odometry.c src/odom_gyro.c src/odom_quality.c src/protocol/sensor_codec.c src/platform/odom_f405.c src/blink_f405/startup.s)
set_target_properties(odom_swing_f405.elf PROPERTIES OUTPUT_NAME odom_swing_f405 SUFFIX .elf)
target_include_directories(odom_swing_f405.elf PRIVATE include)
set(SWING_BUILD_INPUT "odom-swing/0.1.0-dev.8;record-v1;config5;-Os;-flto;${MCU_FLAGS}")
foreach(SWING_SOURCE src/odom_main.c src/swing_logger.c include/swing_logger.h src/odometry.c src/odom_gyro.c include/odom_gyro.h src/odom_quality.c include/odom_quality.h src/protocol/sensor_codec.c src/platform/odom_f405.c src/blink_f405/startup.s include/odometry.h include/sensor_codec.h include/platform/odom_f405.h linker/STM32F405RG_SWING.ld)
    file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${SWING_SOURCE}" SWING_SOURCE_HASH)
    string(APPEND SWING_BUILD_INPUT ";${SWING_SOURCE_HASH}")
endforeach()
string(SHA256 SWING_BUILD_HASH "${SWING_BUILD_INPUT}")
string(SUBSTRING "${SWING_BUILD_HASH}" 0 8 SWING_TAG)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/odom_swing_build_id.txt" "${SWING_BUILD_HASH}\n")
target_compile_definitions(odom_swing_f405.elf PRIVATE ODOM_SWING_LOGGER=1 ODOM_BUILD_TAG=0x${SWING_TAG}U)
target_compile_options(odom_swing_f405.elf PRIVATE ${MCU_FLAGS} -flto -Wall -Wextra -Wpedantic -Werror -Os -g3 -ffunction-sections -fdata-sections)
target_link_options(odom_swing_f405.elf PRIVATE ${MCU_FLAGS} -flto -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_SWING.ld -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/odom_swing_f405.map)
target_link_libraries(odom_swing_f405.elf PRIVATE m c gcc)
add_custom_command(TARGET odom_swing_f405.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:odom_swing_f405.elf> odom_swing_f405.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:odom_swing_f405.elf> odom_swing_f405.bin
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:odom_swing_f405.elf>)

# LED status v1 bench, separate from the preserved diagnostics.
add_executable(led_status_f303.elf src/led_f303/status_main.c src/led_f303/led_status.c src/platform/led_f303.c src/led_f303/startup.s)
target_include_directories(led_status_f303.elf PRIVATE include)
set(LED_FIRMWARE_VERSION "0.1.0-dev.3")
set(LED_BUILD_INPUT "led-bench/1;${LED_FIRMWARE_VERSION};profile2;${MCU_FLAGS}")
foreach(LED_SOURCE src/led_f303/status_main.c src/led_f303/led_status.c src/platform/led_f303.c src/led_f303/startup.s include/led_status.h include/platform/led_f303.h linker/STM32F303K8_DIAG.ld)
    file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${LED_SOURCE}" LED_SOURCE_HASH)
    string(APPEND LED_BUILD_INPUT ";${LED_SOURCE_HASH}")
endforeach()
string(SHA256 LED_BUILD_HASH "${LED_BUILD_INPUT}")
string(SUBSTRING "${LED_BUILD_HASH}" 0 8 LED_BUILD_TAG_HEX)
target_compile_definitions(led_status_f303.elf PRIVATE LED_BUILD_TAG=0x${LED_BUILD_TAG_HEX}U)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/led_status_build_id.txt" "${LED_BUILD_HASH}\n")
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/led_status_version.txt" "${LED_FIRMWARE_VERSION}\n")
set_target_properties(led_status_f303.elf PROPERTIES OUTPUT_NAME led_status_f303 SUFFIX .elf)
target_compile_options(led_status_f303.elf PRIVATE ${MCU_FLAGS} -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(led_status_f303.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F303K8_DIAG.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/led_status_f303.map)
target_link_libraries(led_status_f303.elf PRIVATE gcc)
add_custom_command(TARGET led_status_f303.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:led_status_f303.elf> led_status_f303.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:led_status_f303.elf> led_status_f303.bin
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:led_status_f303.elf>)

# Independent LED node diagnostic: F303K8, tape output disabled.
add_executable(can_test_f303.elf src/led_f303/can_test.c src/led_f303/startup.s)
set_target_properties(can_test_f303.elf PROPERTIES OUTPUT_NAME can_test_f303 SUFFIX .elf)
target_compile_options(can_test_f303.elf PRIVATE ${MCU_FLAGS} -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(can_test_f303.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F303K8_DIAG.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/can_test_f303.map)
target_link_libraries(can_test_f303.elf PRIVATE gcc)
add_custom_command(TARGET can_test_f303.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:can_test_f303.elf> can_test_f303.hex
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:can_test_f303.elf>)

add_executable(tape_test_f303.elf src/led_f303/tape_test.c src/led_f303/startup.s)
set_target_properties(tape_test_f303.elf PROPERTIES OUTPUT_NAME tape_test_f303 SUFFIX .elf)
target_compile_options(tape_test_f303.elf PRIVATE ${MCU_FLAGS} -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(tape_test_f303.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F303K8_DIAG.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/tape_test_f303.map)
target_link_libraries(tape_test_f303.elf PRIVATE gcc)
add_custom_command(TARGET tape_test_f303.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:tape_test_f303.elf> tape_test_f303.hex
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:tape_test_f303.elf>)

add_executable(led_diag_f303.elf src/led_f303/main.c src/led_f303/startup.s)
set_target_properties(led_diag_f303.elf PROPERTIES OUTPUT_NAME led_diag_f303 SUFFIX .elf)
target_compile_options(led_diag_f303.elf PRIVATE ${MCU_FLAGS} -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(led_diag_f303.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F303K8_DIAG.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/led_diag_f303.map)
target_link_libraries(led_diag_f303.elf PRIVATE gcc)
add_custom_command(TARGET led_diag_f303.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:led_diag_f303.elf> led_diag_f303.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:led_diag_f303.elf> led_diag_f303.bin
    COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:led_diag_f303.elf>)

option(CENTRAL_V2_USB_MONITOR "Build the Central V2 USB CDC monitor" OFF)
if(CENTRAL_V2_USB_MONITOR)
    include(FetchContent)
    FetchContent_Declare(tinyusb
        GIT_REPOSITORY https://github.com/hathach/tinyusb.git
        GIT_TAG 86ad6e56c1700e85f1c5678607a762cfe3aa2f47)
    FetchContent_Declare(cmsis_g4
        GIT_REPOSITORY https://github.com/STMicroelectronics/cmsis_device_g4.git
        GIT_TAG f4ee399953e3b5c437788526e93b10efa5fad4fa)
    FetchContent_Declare(cmsis_core
        GIT_REPOSITORY https://github.com/ARM-software/CMSIS_5.git
        GIT_TAG 2b7495b8535bdcb306dac29b9ded4cfb679d7e5c)
    foreach(dependency tinyusb cmsis_g4 cmsis_core)
        FetchContent_GetProperties(${dependency})
        if(NOT ${dependency}_POPULATED)
            FetchContent_Populate(${dependency})
        endif()
    endforeach()
    set(usb "${tinyusb_SOURCE_DIR}/src")
    add_executable(central_v2_monitor.elf
        src/central_v2_monitor.c src/platform/fdcan_fd_bench.c
        src/platform/clock.c src/platform/system_stm32g4xx.c
        src/platform/startup_stm32g4xx.s
        ${usb}/tusb.c ${usb}/common/tusb_fifo.c
        ${usb}/device/usbd.c ${usb}/device/usbd_control.c
        ${usb}/class/cdc/cdc_device.c
        ${usb}/portable/st/stm32_fsdev/dcd_stm32_fsdev.c)
    set_target_properties(central_v2_monitor.elf PROPERTIES
        OUTPUT_NAME central_v2_monitor SUFFIX .elf C_EXTENSIONS ON)
    target_include_directories(central_v2_monitor.elf PRIVATE
        include include/central_v2_monitor ${usb}
        ${cmsis_g4_SOURCE_DIR}/Include ${cmsis_core_SOURCE_DIR}/CMSIS/Core/Include)
    target_compile_definitions(central_v2_monitor.elf PRIVATE STM32G474xx)
    option(CENTRAL_V2_COIL_BENCH "Build an isolated one-shot coil test" OFF)
    option(CENTRAL_V2_RC_BENCH "Build a capped floating RC test" OFF)
    option(CENTRAL_V2_RC_POWER_HOLD "Allow operator-held RC power with a renewable hardware watchdog" OFF)
    if(CENTRAL_V2_RC_POWER_HOLD AND NOT CENTRAL_V2_RC_BENCH)
        message(FATAL_ERROR "CENTRAL_V2_RC_POWER_HOLD requires CENTRAL_V2_RC_BENCH")
    endif()
    set(CENTRAL_V2_RC_WHEEL_LIMIT_RPM "45" CACHE STRING "RC relay wheel speed limit (45, 100, 600 or 1200 rpm)")
    if(CENTRAL_V2_RC_BENCH)
        if(CENTRAL_V2_COIL_BENCH OR CENTRAL_V2_ID1_BENCH OR CENTRAL_V2_DRIVE_BENCH_UNIT)
            message(FATAL_ERROR "Choose one Central V2 power test")
        endif()
        if(NOT CENTRAL_V2_RC_WHEEL_LIMIT_RPM MATCHES "^(45|100|600|1200)$")
            message(FATAL_ERROR "RC wheel relay limit must be 45, 100, 600 or 1200 rpm")
        endif()
        target_compile_definitions(central_v2_monitor.elf PRIVATE CENTRAL_V2_RC_BENCH=1
            CENTRAL_V2_RC_WHEEL_LIMIT_RPM=${CENTRAL_V2_RC_WHEEL_LIMIT_RPM})
        if(CENTRAL_V2_RC_POWER_HOLD)
            target_compile_definitions(central_v2_monitor.elf PRIVATE CENTRAL_V2_RC_POWER_HOLD=1)
        endif()
    endif()
    set(CENTRAL_V2_DRIVE_BENCH_UNIT "" CACHE STRING "Build a finite low-speed test for one drive ID")
    option(CENTRAL_V2_ID1_BENCH "Build the ID1 low-speed test" OFF)
    if(CENTRAL_V2_ID1_BENCH AND CENTRAL_V2_DRIVE_BENCH_UNIT STREQUAL "")
        set(CENTRAL_V2_DRIVE_BENCH_UNIT 1)
    endif()
    if(NOT CENTRAL_V2_DRIVE_BENCH_UNIT STREQUAL "")
        if(CENTRAL_V2_RC_BENCH OR CENTRAL_V2_COIL_BENCH OR NOT CENTRAL_V2_DRIVE_BENCH_UNIT MATCHES "^[123]$")
            message(FATAL_ERROR "Choose one valid Central V2 power test")
        endif()
        target_sources(central_v2_monitor.elf PRIVATE
            src/central_v2_drive_bench.c src/protocol/sensor_codec.c)
        target_compile_definitions(central_v2_monitor.elf PRIVATE
            CENTRAL_V2_DRIVE_BENCH_UNIT=${CENTRAL_V2_DRIVE_BENCH_UNIT})
    endif()
    if(CENTRAL_V2_COIL_BENCH)
        set(CENTRAL_V2_COIL_BENCH_MS "3000" CACHE STRING "Coil-only test duration (ms)")
        if(NOT CENTRAL_V2_COIL_BENCH_MS MATCHES "^[1-9][0-9]*$" OR
           CENTRAL_V2_COIL_BENCH_MS LESS 100 OR CENTRAL_V2_COIL_BENCH_MS GREATER 10000)
            message(FATAL_ERROR "Coil-only test duration must be 100–10000 ms")
        endif()
        target_compile_definitions(central_v2_monitor.elf PRIVATE
            CENTRAL_V2_COIL_BENCH=1 CENTRAL_V2_COIL_BENCH_MS=${CENTRAL_V2_COIL_BENCH_MS}U)
    endif()
    option(CENTRAL_V2_LED_INDICATOR "Run led-bench/1 on the J401 sensor bus" OFF)
    option(CENTRAL_V2_LED_POWER_OFF "Send bit 11 for LED dev.4 or later" OFF)
    if(CENTRAL_V2_LED_POWER_OFF AND NOT CENTRAL_V2_LED_INDICATOR)
        message(FATAL_ERROR "CENTRAL_V2_LED_POWER_OFF requires CENTRAL_V2_LED_INDICATOR")
    endif()
    if(CENTRAL_V2_LED_INDICATOR)
        if(CENTRAL_V2_COIL_BENCH OR CENTRAL_V2_DRIVE_BENCH_UNIT)
            message(FATAL_ERROR "LED indicator requires the USB monitor or RC bench")
        endif()
        enable_language(CXX)
        target_sources(central_v2_monitor.elf PRIVATE src/central_v2_led_indicator.cpp)
        target_compile_features(central_v2_monitor.elf PRIVATE cxx_std_11)
        target_include_directories(central_v2_monitor.elf PRIVATE ../central_firmware/include)
        target_compile_definitions(central_v2_monitor.elf PRIVATE CENTRAL_V2_LED_INDICATOR=1)
        if(CENTRAL_V2_LED_POWER_OFF)
            target_compile_definitions(central_v2_monitor.elf PRIVATE CENTRAL_V2_LED_POWER_OFF=1)
        endif()
        set_target_properties(central_v2_monitor.elf PROPERTIES LINKER_LANGUAGE C)
    endif()
    option(CENTRAL_V2_BATTERY "Read the two Central V2 Matek inputs" OFF)
    if(CENTRAL_V2_BATTERY)
        if(NOT CENTRAL_V2_LED_INDICATOR)
            message(FATAL_ERROR "CENTRAL_V2_BATTERY requires CENTRAL_V2_LED_INDICATOR")
        endif()
        set(CENTRAL_V2_BATTERY_LED_EMPTY_MV "20000" CACHE STRING "6S display voltage at 0% (mV)")
        set(CENTRAL_V2_BATTERY_LED_FULL_MV "25200" CACHE STRING "6S display voltage at 100% (mV)")
        if(NOT CENTRAL_V2_BATTERY_LED_EMPTY_MV MATCHES "^[1-9][0-9]?[0-9]?[0-9]?[0-9]?$" OR
           NOT CENTRAL_V2_BATTERY_LED_FULL_MV MATCHES "^[1-9][0-9]?[0-9]?[0-9]?[0-9]?$" OR
           CENTRAL_V2_BATTERY_LED_EMPTY_MV GREATER_EQUAL CENTRAL_V2_BATTERY_LED_FULL_MV)
            message(FATAL_ERROR "Set increasing battery display endpoints in millivolts")
        endif()
        target_sources(central_v2_monitor.elf PRIVATE src/central_v2_battery.cpp)
        target_compile_definitions(central_v2_monitor.elf PRIVATE CENTRAL_V2_BATTERY=1
            CENTRAL_V2_BATTERY_LED_EMPTY_MV=${CENTRAL_V2_BATTERY_LED_EMPTY_MV}
            CENTRAL_V2_BATTERY_LED_FULL_MV=${CENTRAL_V2_BATTERY_LED_FULL_MV})
    endif()
    target_compile_options(central_v2_monitor.elf PRIVATE ${MCU_FLAGS}
        -Os -g -ffunction-sections -fdata-sections -Wall -Wextra)
    target_link_options(central_v2_monitor.elf PRIVATE ${MCU_FLAGS}
        --specs=nano.specs --specs=nosys.specs -nostartfiles
        -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32G474RETx_FLASH.ld
        -Wl,--gc-sections -Wl,--print-memory-usage)
    add_custom_command(TARGET central_v2_monitor.elf POST_BUILD
        COMMAND ${CMAKE_OBJCOPY} -O binary
            $<TARGET_FILE_NAME:central_v2_monitor.elf> central_v2_monitor.bin)
endif()
