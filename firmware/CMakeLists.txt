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
set(CLOSED_SOURCES src/config/jig_save.c src/config/jig_zero.c src/drive_closed_main.c src/protocol/drive_ident.c src/control/drive_closed.c src/control/motion_profile.c src/control/unit_controller.c src/config/unit_control_defaults.c src/protocol/drive_v2.c src/protocol/sensor_codec.c src/config/steer_calibration.c src/platform/calibration_flash.c src/platform/drive_jig_boot.c src/platform/amt22.c src/platform/fdcan_fd_bench.c src/platform/clock.c src/platform/gpio.c src/platform/system_stm32g4xx.c src/platform/startup_stm32g4xx.s)
add_executable(drive_closed_g474.elf ${CLOSED_SOURCES})
set_target_properties(drive_closed_g474.elf PROPERTIES OUTPUT_NAME drive_closed_g474 SUFFIX .elf)
target_include_directories(drive_closed_g474.elf PRIVATE include)
set(CLOSED_FIRMWARE_VERSION "0.3.0-dev.4")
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

add_executable(upper_limit_f405.elf src/platform/upper_limit_f405.c src/blink_f405/startup.s)
set_target_properties(upper_limit_f405.elf PROPERTIES OUTPUT_NAME upper_limit_f405 SUFFIX .elf)
target_compile_options(upper_limit_f405.elf PRIVATE ${MCU_FLAGS}
    -Wall -Wextra -Wpedantic -Werror -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(upper_limit_f405.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_BLINK.ld
    -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/upper_limit_f405.map)
target_link_libraries(upper_limit_f405.elf PRIVATE gcc)
add_custom_command(TARGET upper_limit_f405.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:upper_limit_f405.elf> upper_limit_f405.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:upper_limit_f405.elf> upper_limit_f405.bin)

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
set(SWING_BUILD_INPUT "odom-swing/0.1.0-dev.9;record-v1;config5;-Os;-flto;${MCU_FLAGS}")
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
set(LED_FIRMWARE_VERSION "0.1.0-dev.4")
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

# Isolated, output-free upper-body path planner timing bench.
add_executable(upper_path_bench.elf EXCLUDE_FROM_ALL upper_body/arm_path.c
    upper_body/arm_path_bench.c src/blink_f405/startup.s)
target_compile_options(upper_path_bench.elf PRIVATE ${MCU_FLAGS} -Os -g
    -Wall -Wextra -Werror -ffunction-sections -fdata-sections)
target_link_options(upper_path_bench.elf PRIVATE ${MCU_FLAGS}
    -T${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_BLINK.ld -nostdlib -Wl,--gc-sections)
target_link_libraries(upper_path_bench.elf PRIVATE m c gcc)
set_target_properties(upper_path_bench.elf PROPERTIES OUTPUT_NAME upper_path_bench SUFFIX .elf)

add_library(upper_homing_f405 STATIC EXCLUDE_FROM_ALL
    upper_body/arm_homing.c upper_body/home_drive.c upper_body/arm_path.c)
target_include_directories(upper_homing_f405 PUBLIC upper_body)
target_compile_options(upper_homing_f405 PRIVATE ${MCU_FLAGS} -Os -Wall -Wextra -Werror)

# CANable manual RC adapter: existing v2 trajectories/COMMIT, separate image.
set(RC_SOURCES ${CLOSED_SOURCES} src/control/drive_rc.c)
option(LED_CAN_MAINTENANCE "F303K8 node 6 maintenance" OFF)
option(ODOM_CAN_MAINTENANCE "F405RG ODOM loader and sector 4 config5 app" OFF)
option(DRIVE_CAN_MAINTENANCE "G474RE loader and RC image at 0x08040000" OFF)
set(RC_LINKER linker/STM32G474RE_JIG.ld)
if(DRIVE_CAN_MAINTENANCE)
    set(RC_LINKER linker/STM32G474RE_MAINT.ld)
    list(APPEND RC_SOURCES src/protocol/drive_update.c include/protocol/drive_update.h
         include/platform/drive_update_g474.h)
    add_executable(drive_boot_g474.elf src/drive_boot_main.c src/protocol/drive_update.c
        src/platform/drive_update_g474.c src/platform/fdcan_fd_bench.c src/platform/clock.c
        src/platform/system_stm32g4xx.c src/platform/startup_stm32g4xx.s)
    set_target_properties(drive_boot_g474.elf PROPERTIES OUTPUT_NAME drive_boot_g474 SUFFIX .elf)
    target_include_directories(drive_boot_g474.elf PRIVATE include)
    target_compile_definitions(drive_boot_g474.elf PRIVATE STM32G474xx DRIVE_JIG_MONITOR)
    target_compile_options(drive_boot_g474.elf PRIVATE ${MCU_FLAGS} -Wall -Wextra -Wpedantic
        -Os -g3 -ffunction-sections -fdata-sections)
    target_link_options(drive_boot_g474.elf PRIVATE ${MCU_FLAGS} -Wl,--defsym=__image_base=0x08000000
        -T${CMAKE_CURRENT_SOURCE_DIR}/${RC_LINKER} -nostdlib -Wl,--gc-sections
        -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/drive_boot_g474.map)
    target_link_libraries(drive_boot_g474.elf PRIVATE c gcc)
    add_custom_command(TARGET drive_boot_g474.elf POST_BUILD
        COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:drive_boot_g474.elf> drive_boot_g474.hex
        COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:drive_boot_g474.elf> drive_boot_g474.bin
        COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:drive_boot_g474.elf>)
endif()
add_executable(drive_rc_g474.elf ${RC_SOURCES})
if(DRIVE_CAN_MAINTENANCE)
    target_compile_definitions(drive_rc_g474.elf PRIVATE DRIVE_CAN_MAINTENANCE)
    target_link_options(drive_rc_g474.elf PRIVATE -Wl,--defsym=__image_base=0x08040000)
    set_target_properties(drive_boot_g474.elf drive_rc_g474.elf PROPERTIES
        LINK_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/${RC_LINKER}")
endif()
set_target_properties(drive_rc_g474.elf PROPERTIES OUTPUT_NAME drive_rc_g474 SUFFIX .elf)
target_include_directories(drive_rc_g474.elf PRIVATE include)
set(RC_FIRMWARE_VERSION "0.1.0-dev.15")
option(SIMSYNC_STEER_CANDIDATE "Build RC bench with the SimSync steering response candidate" OFF)
if(SIMSYNC_STEER_CANDIDATE)
    set(RC_FIRMWARE_VERSION "0.1.0-dev.15-simsync.1")
    set(profile_file "${CMAKE_CURRENT_SOURCE_DIR}/../simulation/isaac_sim/steer_tune_response_2026-11-29.json")
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${profile_file}")
    file(READ "${profile_file}" profile_json)
    file(SHA256 "${profile_file}" profile_hash)
    foreach(key angle_kp moving_angle_kp rate_kp rate_ki accel_ff brake_ff brake_kp_multiplier fast_rate_kp_multiplier)
        string(JSON value GET "${profile_json}" "${key}")
        string(TOUPPER "${key}" macro)
        target_compile_definitions(drive_rc_g474.elf PRIVATE "SIMSYNC_${macro}=${value}")
    endforeach()
endif()
set(RC_DRIVE_COULOMB_FF "" CACHE STRING "Override drive_coulomb_ff_current (raw) for bench variants; empty keeps the source value")
set(RC_VARIANT_VERSION "" CACHE STRING "Override the RC firmware version string for bench variants")
if(RC_VARIANT_VERSION)
    set(RC_FIRMWARE_VERSION "${RC_VARIANT_VERSION}")
endif()
if(RC_DRIVE_COULOMB_FF)
    target_compile_definitions(drive_rc_g474.elf PRIVATE "RC_DRIVE_COULOMB_FF=${RC_DRIVE_COULOMB_FF}")
endif()
include(cmake/update-wave.cmake)
set(RC_BUILD_INPUT "drive-rc/1;${RC_FIRMWARE_VERSION};${MCU_FLAGS}")
if(APP_UPDATE_WAVE AND DRIVE_CAN_MAINTENANCE)
    file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/src/platform/drive_update_g474.c" flash_hash)
    string(APPEND RC_BUILD_INPUT ";${WAVE_INPUT};${flash_hash}")
endif()
if(RC_DRIVE_COULOMB_FF)
    string(APPEND RC_BUILD_INPUT ";coulomb=${RC_DRIVE_COULOMB_FF}")
endif()
if(SIMSYNC_STEER_CANDIDATE)
    string(APPEND RC_BUILD_INPUT ";${profile_hash}")
endif()
foreach(RC_SOURCE ${RC_SOURCES} ${CLOSED_HEADERS} ${RC_LINKER})
    if(IS_ABSOLUTE "${RC_SOURCE}")
        file(SHA256 "${RC_SOURCE}" RC_HASH)
    else()
        file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${RC_SOURCE}" RC_HASH)
    endif()
    string(APPEND RC_BUILD_INPUT ";${RC_HASH}")
endforeach()
file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/include/control/drive_rc.h" RC_HASH)
string(APPEND RC_BUILD_INPUT ";${RC_HASH}")
string(SHA256 RC_BUILD_HASH "${RC_BUILD_INPUT}")
string(SUBSTRING "${RC_BUILD_HASH}" 0 8 RC_BUILD_TAG)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/drive_rc_build_id.txt" "${RC_BUILD_HASH}\n")
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/drive_rc_version.txt" "${RC_FIRMWARE_VERSION}\n")
target_compile_definitions(drive_rc_g474.elf PRIVATE STM32G474xx NUCLEO_G474RE DRIVE_JOG_BENCH DRIVE_CLOSED_BENCH DRIVE_RC_VARIANT DRIVE_BUILD_TAG=0x${RC_BUILD_TAG}U)
target_compile_options(drive_rc_g474.elf PRIVATE ${MCU_FLAGS} -Wall -Wextra -Wpedantic -Og -g3 -ffunction-sections -fdata-sections)
target_link_options(drive_rc_g474.elf PRIVATE ${MCU_FLAGS} -T${CMAKE_CURRENT_SOURCE_DIR}/${RC_LINKER} -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/drive_rc_g474.map)
target_link_libraries(drive_rc_g474.elf PRIVATE m c gcc)
add_custom_command(TARGET drive_rc_g474.elf POST_BUILD
 COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:drive_rc_g474.elf> drive_rc_g474.hex
 COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:drive_rc_g474.elf> drive_rc_g474.bin
 COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:drive_rc_g474.elf>)

if(ODOM_CAN_MAINTENANCE)
    set(ODOM_UPDATE_COMMON src/platform/odom_f405.c src/blink_f405/startup.s
        src/protocol/drive_update.c src/protocol/odom_update.c src/platform/odom_update.c)
    set(ODOM_UPDATE_APP src/odom_main.c src/swing_logger.c src/odometry.c
        src/odom_gyro.c src/odom_quality.c src/protocol/sensor_codec.c)
    set(ODOM_UPDATE_INPUT "odom-swing/0.1.0-dev.10;config5;ODOM-CAN-1;-Os;-flto;${MCU_FLAGS}")
    if(APP_UPDATE_WAVE)
        string(REPLACE "dev.10;" "dev.11-wave.1;" ODOM_UPDATE_INPUT "${ODOM_UPDATE_INPUT};${WAVE_INPUT}")
    endif()
    foreach(input ${ODOM_UPDATE_COMMON} ${ODOM_UPDATE_APP} src/odom_boot_main.c
            include/platform/odom_update.h include/platform/odom_f405.h include/protocol/drive_update.h
            include/odom_gyro.h include/odom_quality.h include/swing_logger.h include/odometry.h
            include/sensor_codec.h linker/STM32F405RG_SWING.ld linker/STM32F405RG_ODOM_CAN.ld)
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/${input}")
        file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${input}" hash)
        string(APPEND ODOM_UPDATE_INPUT ";${hash}")
    endforeach()
    string(SHA256 ODOM_UPDATE_HASH "${ODOM_UPDATE_INPUT}")
    string(SUBSTRING "${ODOM_UPDATE_HASH}" 0 8 ODOM_TAG)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/odom_can_build_id.txt" "${ODOM_UPDATE_HASH}\n")
    add_executable(odom_boot_f405.elf src/odom_boot_main.c ${ODOM_UPDATE_COMMON})
    add_executable(odom_can_f405.elf ${ODOM_UPDATE_APP} ${ODOM_UPDATE_COMMON})
    if(APP_UPDATE_WAVE)
        add_wave_worker(odom_can_f405 odom 131072)
    endif()
    target_compile_definitions(odom_can_f405.elf PRIVATE ODOM_SWING_LOGGER=1 ODOM_RELOCATED=1 ODOM_BUILD_TAG=0x${ODOM_TAG}U)
    foreach(name odom_boot_f405 odom_can_f405)
        if(name STREQUAL "odom_boot_f405")
            set(layout STM32F405RG_SWING.ld)
        else()
            set(layout STM32F405RG_ODOM_CAN.ld)
        endif()
        set(linker "${CMAKE_CURRENT_SOURCE_DIR}/linker/${layout}")
        set_target_properties(${name}.elf PROPERTIES OUTPUT_NAME ${name} SUFFIX .elf LINK_DEPENDS "${linker}")
        target_include_directories(${name}.elf PRIVATE include)
        target_compile_definitions(${name}.elf PRIVATE ODOM_CAN_MAINTENANCE=1)
        target_compile_options(${name}.elf PRIVATE ${MCU_FLAGS} -flto -Wall -Wextra -Wpedantic -Werror -Os -g3 -ffunction-sections -fdata-sections)
        target_link_options(${name}.elf PRIVATE ${MCU_FLAGS} -flto -T${linker} -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/${name}.map)
        target_link_libraries(${name}.elf PRIVATE m c gcc)
        add_custom_command(TARGET ${name}.elf POST_BUILD COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:${name}.elf> ${name}.bin)
    endforeach()
endif()

if(LED_CAN_MAINTENANCE)
    set(LED_COMMON src/platform/led_f303.c src/led_f303/startup.s src/protocol/drive_update.c
        src/protocol/odom_update.c src/platform/led_update.c)
    set(LED_APP src/led_f303/status_main.c src/led_f303/led_status.c)
    set(LED_INPUT "led/0.1.0-dev.5;profile2;LED-CAN-1;-Os;-flto;${MCU_FLAGS}")
    if(APP_UPDATE_WAVE)
        string(REPLACE "dev.5;" "dev.6-wave.1;" LED_INPUT "${LED_INPUT};${WAVE_INPUT}")
    endif()
    if(LED_WAVE_TAPE)
        string(REPLACE "dev.6-wave.1;" "dev.7-tape.1;" LED_INPUT "${LED_INPUT};-Oz;-fno-tree-loop-distribute-patterns")
        set(LED_TAPE_INPUTS src/platform/wave_tape.c include/platform/wave_tape.h linker/LED_TAPE_WORKER.ld)
    endif()
    foreach(input ${LED_TAPE_INPUTS} ${LED_COMMON} ${LED_APP} src/led_f303/boot.c include/platform/led_update.h
            include/platform/odom_update.h include/platform/led_f303.h include/protocol/drive_update.h
            include/led_status.h linker/STM32F303K8_CAN.ld)
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/${input}")
        file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${input}" hash)
        string(APPEND LED_INPUT ";${hash}")
    endforeach()
    string(SHA256 LED_HASH "${LED_INPUT}")
    string(SUBSTRING "${LED_HASH}" 0 8 LED_TAG)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/led_can_build_id.txt" "${LED_HASH}\n")
    add_executable(led_boot_f303.elf src/led_f303/boot.c ${LED_COMMON})
    add_executable(led_can_f303.elf ${LED_APP} ${LED_COMMON})
    if(APP_UPDATE_WAVE)
        add_wave_worker(led_can_f303 led 12288)
    endif()
    target_compile_definitions(led_boot_f303.elf PRIVATE LED_LOADER=1)
    target_compile_definitions(led_can_f303.elf PRIVATE LED_BUILD_TAG=0x${LED_TAG}U)
    target_link_options(led_boot_f303.elf PRIVATE -Wl,--defsym=__image_base=0x08000000)
    target_link_options(led_can_f303.elf PRIVATE -Wl,--defsym=__image_base=0x08002000)
    set(linker "${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F303K8_CAN.ld")
    foreach(name led_boot_f303 led_can_f303)
        set_target_properties(${name}.elf PROPERTIES OUTPUT_NAME ${name} SUFFIX .elf LINK_DEPENDS "${linker}")
        target_include_directories(${name}.elf PRIVATE include)
        target_compile_definitions(${name}.elf PRIVATE LED_CAN_MAINTENANCE=1)
        target_compile_options(${name}.elf PRIVATE ${MCU_FLAGS} -flto -Wall -Wextra -Wpedantic -Werror -Os -g3 -ffunction-sections -fdata-sections)
        target_link_options(${name}.elf PRIVATE ${MCU_FLAGS} -flto -T${linker} -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/${name}.map)
        target_link_libraries(${name}.elf PRIVATE c gcc)
        add_custom_command(TARGET ${name}.elf POST_BUILD COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:${name}.elf> ${name}.bin)
    endforeach()
endif()

if(LED_WAVE_TAPE)
    target_compile_options(led_can_f303.elf PRIVATE -Oz -fno-tree-loop-distribute-patterns)
endif()

option(UPPER_CAN_MAINTENANCE "Upper F405RG J301 loader and J401 monitor" OFF)
if(UPPER_CAN_MAINTENANCE)
    set(UPPER_SHARED src/blink_f405/startup.s src/platform/upper_f405.c
        src/protocol/drive_update.c src/protocol/odom_update.c src/platform/odom_update.c)
    set(UPPER_INPUT "upper-monitor/0.1.0-dev.1;UPPR-V1;-Os;-flto;${MCU_FLAGS}")
    foreach(input ${UPPER_SHARED} src/upper_boot_main.c src/upper_monitor_main.c include/platform/upper_z_position.h
            include/platform/upper_f405.h include/platform/odom_update.h
            include/protocol/drive_update.h linker/STM32F405RG_SWING.ld linker/STM32F405RG_ODOM_CAN.ld)
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/${input}")
        file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${input}" hash)
        string(APPEND UPPER_INPUT ";${hash}")
    endforeach()
    string(SHA256 UPPER_HASH "${UPPER_INPUT}")
    string(SUBSTRING "${UPPER_HASH}" 0 8 UPPER_TAG)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/upper_can_build_id.txt" "${UPPER_HASH}\n")
    foreach(kind boot monitor)
        set(name upper_${kind}_f405)
        add_executable(${name}.elf src/upper_${kind}_main.c ${UPPER_SHARED})
        if(kind STREQUAL "boot")
            set(layout STM32F405RG_SWING.ld)
            target_compile_definitions(${name}.elf PRIVATE UPPER_LOADER=1)
        else()
            set(layout STM32F405RG_ODOM_CAN.ld)
        endif()
        set(linker "${CMAKE_CURRENT_SOURCE_DIR}/linker/${layout}")
        set_target_properties(${name}.elf PROPERTIES OUTPUT_NAME ${name} SUFFIX .elf LINK_DEPENDS "${linker}")
        target_include_directories(${name}.elf PRIVATE include)
        target_compile_definitions(${name}.elf PRIVATE UPPER_CAN_MAINTENANCE=1 UPPER_TAG=0x${UPPER_TAG}U)
        target_compile_options(${name}.elf PRIVATE ${MCU_FLAGS} -flto -Wall -Wextra -Wpedantic -Werror -Os -g3 -ffunction-sections -fdata-sections)
        target_link_options(${name}.elf PRIVATE ${MCU_FLAGS} -flto -T${linker} -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/${name}.map)
        target_link_libraries(${name}.elf PRIVATE c gcc)
        add_custom_command(TARGET ${name}.elf POST_BUILD COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:${name}.elf> ${name}.bin)
    endforeach()
endif()

# Separate maintenance application, never linked into the resident loader or monitor.
if(UPPER_CAN_MAINTENANCE)
    set(z_sources src/upper_z_setup_main.c src/platform/upper_z_setup.c)
    set(z_input "upper-z-id/1;1,0->2,18;${UPPER_HASH}")
    foreach(input ${z_sources} include/platform/upper_z_setup.h)
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/${input}")
        file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${input}" hash)
        string(APPEND z_input ";${hash}")
    endforeach()
    string(SHA256 z_hash "${z_input}")
    string(SUBSTRING "${z_hash}" 0 8 z_tag)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/upper_z_build_id.txt" "${z_hash}\n")
    add_executable(upper_z_setup_f405.elf EXCLUDE_FROM_ALL ${z_sources} ${UPPER_SHARED})
    set(linker "${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_ODOM_CAN.ld")
    set_target_properties(upper_z_setup_f405.elf PROPERTIES OUTPUT_NAME upper_z_setup_f405 SUFFIX .elf LINK_DEPENDS "${linker}")
    target_include_directories(upper_z_setup_f405.elf PRIVATE include)
    target_compile_definitions(upper_z_setup_f405.elf PRIVATE UPPER_CAN_MAINTENANCE=1 UPPER_TAG=0x${z_tag}U)
    target_compile_options(upper_z_setup_f405.elf PRIVATE ${MCU_FLAGS} -flto -Wall -Wextra -Wpedantic -Werror -Os -g3 -ffunction-sections -fdata-sections)
    target_link_options(upper_z_setup_f405.elf PRIVATE ${MCU_FLAGS} -flto -T${linker} -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/upper_z_setup_f405.map)
    target_link_libraries(upper_z_setup_f405.elf PRIVATE c gcc)
    add_custom_command(TARGET upper_z_setup_f405.elf POST_BUILD COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:upper_z_setup_f405.elf> upper_z_setup_f405.bin)
endif()

# Separate PA8 bench. Keeps the existing loader and the read-only monitor image unchanged.
if(UPPER_CAN_MAINTENANCE)
    set(servo_sources src/upper_servo_main.c src/platform/upper_servo.c)
    set(servo_input "upper-servo/1;1400..1600;100Hz;${UPPER_HASH}")
    foreach(input ${servo_sources} include/platform/upper_servo.h)
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/${input}")
        file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${input}" hash)
        string(APPEND servo_input ";${hash}")
    endforeach()
    string(SHA256 servo_hash "${servo_input}")
    string(SUBSTRING "${servo_hash}" 0 8 servo_tag)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/upper_servo_build_id.txt" "${servo_hash}\n")
    add_executable(upper_servo_f405.elf EXCLUDE_FROM_ALL ${servo_sources} ${UPPER_SHARED})
    set(linker "${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_ODOM_CAN.ld")
    set_target_properties(upper_servo_f405.elf PROPERTIES OUTPUT_NAME upper_servo_f405 SUFFIX .elf LINK_DEPENDS "${linker}")
    target_include_directories(upper_servo_f405.elf PRIVATE include)
    target_compile_definitions(upper_servo_f405.elf PRIVATE UPPER_CAN_MAINTENANCE=1 UPPER_TAG=0x${servo_tag}U)
    target_compile_options(upper_servo_f405.elf PRIVATE ${MCU_FLAGS} -flto -Wall -Wextra -Wpedantic -Werror -Os -g3 -ffunction-sections -fdata-sections)
    target_link_options(upper_servo_f405.elf PRIVATE ${MCU_FLAGS} -flto -T${linker} -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/upper_servo_f405.map)
    target_link_libraries(upper_servo_f405.elf PRIVATE c gcc)
    add_custom_command(TARGET upper_servo_f405.elf POST_BUILD COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:upper_servo_f405.elf> upper_servo_f405.bin)
endif()

# Separate PA6 / PA7 J801 tape bench. Keeps the existing loader and the read-only monitor image unchanged.
if(UPPER_CAN_MAINTENANCE)
    set(tape_sources src/upper_tape_main.c src/platform/upper_tape.c)
    set(tape_input "upper-tape/1;RGB;800k;12;${UPPER_HASH}")
    foreach(input ${tape_sources} include/platform/upper_tape.h)
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/${input}")
        file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${input}" hash)
        string(APPEND tape_input ";${hash}")
    endforeach()
    string(SHA256 tape_hash "${tape_input}")
    string(SUBSTRING "${tape_hash}" 0 8 tape_tag)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/upper_tape_build_id.txt" "${tape_hash}\n")
    add_executable(upper_tape_f405.elf EXCLUDE_FROM_ALL ${tape_sources} ${UPPER_SHARED})
    set(linker "${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_ODOM_CAN.ld")
    set_target_properties(upper_tape_f405.elf PROPERTIES OUTPUT_NAME upper_tape_f405 SUFFIX .elf LINK_DEPENDS "${linker}")
    target_include_directories(upper_tape_f405.elf PRIVATE include)
    target_compile_definitions(upper_tape_f405.elf PRIVATE UPPER_CAN_MAINTENANCE=1 UPPER_TAG=0x${tape_tag}U)
    target_compile_options(upper_tape_f405.elf PRIVATE ${MCU_FLAGS} -flto -Wall -Wextra -Wpedantic -Werror -Os -g3 -ffunction-sections -fdata-sections)
    target_link_options(upper_tape_f405.elf PRIVATE ${MCU_FLAGS} -flto -T${linker} -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/upper_tape_f405.map)
    target_link_libraries(upper_tape_f405.elf PRIVATE c gcc)
    add_custom_command(TARGET upper_tape_f405.elf POST_BUILD COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:upper_tape_f405.elf> upper_tape_f405.bin)
endif()

# Separate Z-only supported micro-move test. Keeps the existing loader and the read-only monitor image unchanged.
if(UPPER_CAN_MAINTENANCE)
    set(z_probe_sources src/upper_z_probe_main.c src/platform/upper_z_probe.c upper_body/arm_homing.c)
    set(z_probe_input "upper-z_probe/1;upward-0.060rad-smoothstep;4ms;120;${UPPER_HASH}")
    foreach(input ${z_probe_sources} include/platform/upper_z_probe.h upper_body/arm_homing.h upper_body/z_travel.h upper_body/z_lift.h)
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/${input}")
        file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${input}" hash)
        string(APPEND z_probe_input ";${hash}")
    endforeach()
    string(SHA256 z_probe_hash "${z_probe_input}")
    string(SUBSTRING "${z_probe_hash}" 0 8 z_probe_tag)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/upper_z_probe_build_id.txt" "${z_probe_hash}\n")
    add_executable(upper_z_probe_f405.elf EXCLUDE_FROM_ALL ${z_probe_sources} ${UPPER_SHARED})
    set(linker "${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_ODOM_CAN.ld")
    set_target_properties(upper_z_probe_f405.elf PROPERTIES OUTPUT_NAME upper_z_probe_f405 SUFFIX .elf LINK_DEPENDS "${linker}")
    target_include_directories(upper_z_probe_f405.elf PRIVATE include upper_body)
    target_compile_definitions(upper_z_probe_f405.elf PRIVATE UPPER_CAN_MAINTENANCE=1 UPPER_TAG=0x${z_probe_tag}U)
    target_compile_options(upper_z_probe_f405.elf PRIVATE ${MCU_FLAGS} -flto -Wall -Wextra -Wpedantic -Werror -Os -g3 -ffunction-sections -fdata-sections)
    target_link_options(upper_z_probe_f405.elf PRIVATE ${MCU_FLAGS} -flto -T${linker} -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/upper_z_probe_f405.map)
    target_link_libraries(upper_z_probe_f405.elf PRIVATE m c gcc)
    add_custom_command(TARGET upper_z_probe_f405.elf POST_BUILD COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:upper_z_probe_f405.elf> upper_z_probe_f405.bin)
endif()

# General-purpose supervised Z drive firmware (runtime targets & gains over J301).
if(UPPER_CAN_MAINTENANCE)
    set(z_drive_sources src/upper_z_drive_main.c)
    set(z_drive_input "upper-z_drive/1;mit-torque-vel-pos;4ms;${UPPER_HASH}")
    foreach(input ${z_drive_sources} upper_body/z_travel.h)
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/${input}")
        file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${input}" hash)
        string(APPEND z_drive_input ";${hash}")
    endforeach()
    string(SHA256 z_drive_hash "${z_drive_input}")
    string(SUBSTRING "${z_drive_hash}" 0 8 z_drive_tag)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/upper_z_drive_build_id.txt" "${z_drive_hash}\n")
    add_executable(upper_z_drive_f405.elf EXCLUDE_FROM_ALL ${z_drive_sources} ${UPPER_SHARED})
    set(linker "${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_ODOM_CAN.ld")
    set_target_properties(upper_z_drive_f405.elf PROPERTIES OUTPUT_NAME upper_z_drive_f405 SUFFIX .elf LINK_DEPENDS "${linker}")
    target_include_directories(upper_z_drive_f405.elf PRIVATE include upper_body)
    target_compile_definitions(upper_z_drive_f405.elf PRIVATE UPPER_CAN_MAINTENANCE=1 UPPER_TAG=0x${z_drive_tag}U)
    target_compile_options(upper_z_drive_f405.elf PRIVATE ${MCU_FLAGS} -flto -Wall -Wextra -Wpedantic -Werror -Os -g3 -ffunction-sections -fdata-sections)
    target_link_options(upper_z_drive_f405.elf PRIVATE ${MCU_FLAGS} -flto -T${linker} -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/upper_z_drive_f405.map)
    target_link_libraries(upper_z_drive_f405.elf PRIVATE m c gcc)
    add_custom_command(TARGET upper_z_drive_f405.elf POST_BUILD COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:upper_z_drive_f405.elf> upper_z_drive_f405.bin)
endif()

# General-purpose supervised R drive firmware (1 kHz C610 ID 1, runtime targets & gains over J301).
if(UPPER_CAN_MAINTENANCE)
    set(r_drive_sources src/upper_r_drive_main.c)
    set(r_drive_input "upper-r_drive/1;c610-cur-vel-pos;1ms;${UPPER_HASH}")
    foreach(input ${r_drive_sources})
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/${input}")
        file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${input}" hash)
        string(APPEND r_drive_input ";${hash}")
    endforeach()
    string(SHA256 r_drive_hash "${r_drive_input}")
    string(SUBSTRING "${r_drive_hash}" 0 8 r_drive_tag)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/upper_r_drive_build_id.txt" "${r_drive_hash}\n")
    add_executable(upper_r_drive_f405.elf EXCLUDE_FROM_ALL ${r_drive_sources} ${UPPER_SHARED})
    set(linker "${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_ODOM_CAN.ld")
    set_target_properties(upper_r_drive_f405.elf PROPERTIES OUTPUT_NAME upper_r_drive_f405 SUFFIX .elf LINK_DEPENDS "${linker}")
    target_include_directories(upper_r_drive_f405.elf PRIVATE include upper_body)
    target_compile_definitions(upper_r_drive_f405.elf PRIVATE UPPER_CAN_MAINTENANCE=1 UPPER_TAG=0x${r_drive_tag}U)
    target_compile_options(upper_r_drive_f405.elf PRIVATE ${MCU_FLAGS} -flto -Wall -Wextra -Wpedantic -Werror -Os -g3 -ffunction-sections -fdata-sections)
    target_link_options(upper_r_drive_f405.elf PRIVATE ${MCU_FLAGS} -flto -T${linker} -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/upper_r_drive_f405.map)
    target_link_libraries(upper_r_drive_f405.elf PRIVATE m c gcc)
    add_custom_command(TARGET upper_r_drive_f405.elf POST_BUILD COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:upper_r_drive_f405.elf> upper_r_drive_f405.bin)
endif()

# General-purpose supervised J601 servo drive firmware (500..2500 us live over J301).
if(UPPER_CAN_MAINTENANCE)
    set(servo_drive_sources src/upper_servo_drive_main.c)
    set(servo_drive_input "upper-servo_drive/1;500..2500;100Hz;${UPPER_HASH}")
    foreach(input ${servo_drive_sources})
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/${input}")
        file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${input}" hash)
        string(APPEND servo_drive_input ";${hash}")
    endforeach()
    string(SHA256 servo_drive_hash "${servo_drive_input}")
    string(SUBSTRING "${servo_drive_hash}" 0 8 servo_drive_tag)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/upper_servo_drive_build_id.txt" "${servo_drive_hash}\n")
    add_executable(upper_servo_drive_f405.elf EXCLUDE_FROM_ALL ${servo_drive_sources} ${UPPER_SHARED})
    set(linker "${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_ODOM_CAN.ld")
    set_target_properties(upper_servo_drive_f405.elf PROPERTIES OUTPUT_NAME upper_servo_drive_f405 SUFFIX .elf LINK_DEPENDS "${linker}")
    target_include_directories(upper_servo_drive_f405.elf PRIVATE include)
    target_compile_definitions(upper_servo_drive_f405.elf PRIVATE UPPER_CAN_MAINTENANCE=1 UPPER_TAG=0x${servo_drive_tag}U)
    target_compile_options(upper_servo_drive_f405.elf PRIVATE ${MCU_FLAGS} -flto -Wall -Wextra -Wpedantic -Werror -Os -g3 -ffunction-sections -fdata-sections)
    target_link_options(upper_servo_drive_f405.elf PRIVATE ${MCU_FLAGS} -flto -T${linker} -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/upper_servo_drive_f405.map)
    target_link_libraries(upper_servo_drive_f405.elf PRIVATE c gcc)
    add_custom_command(TARGET upper_servo_drive_f405.elf POST_BUILD COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:upper_servo_drive_f405.elf> upper_servo_drive_f405.bin)
endif()

# Unified supervised R + Z + Servo upper-body drive firmware (DM ID2 250Hz + C610 ID1 1kHz + J601 100Hz).
if(UPPER_CAN_MAINTENANCE)
    set(rzs_drive_sources src/upper_rzs_drive_main.c)
    set(rzs_drive_input "upper-rzs_drive/1;z250+r1000+s100;${UPPER_HASH}")
    foreach(input ${rzs_drive_sources} upper_body/z_travel.h)
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/${input}")
        file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/${input}" hash)
        string(APPEND rzs_drive_input ";${hash}")
    endforeach()
    string(SHA256 rzs_drive_hash "${rzs_drive_input}")
    string(SUBSTRING "${rzs_drive_hash}" 0 8 rzs_drive_tag)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/upper_rzs_drive_build_id.txt" "${rzs_drive_hash}\n")
    add_executable(upper_rzs_drive_f405.elf EXCLUDE_FROM_ALL ${rzs_drive_sources} ${UPPER_SHARED})
    set(linker "${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F405RG_ODOM_CAN.ld")
    set_target_properties(upper_rzs_drive_f405.elf PROPERTIES OUTPUT_NAME upper_rzs_drive_f405 SUFFIX .elf LINK_DEPENDS "${linker}")
    target_include_directories(upper_rzs_drive_f405.elf PRIVATE include upper_body)
    target_compile_definitions(upper_rzs_drive_f405.elf PRIVATE UPPER_CAN_MAINTENANCE=1 UPPER_TAG=0x${rzs_drive_tag}U)
    target_compile_options(upper_rzs_drive_f405.elf PRIVATE ${MCU_FLAGS} -flto -Wall -Wextra -Wpedantic -Werror -Os -g3 -ffunction-sections -fdata-sections)
    target_link_options(upper_rzs_drive_f405.elf PRIVATE ${MCU_FLAGS} -flto -T${linker} -nostdlib -Wl,--gc-sections -Wl,--print-memory-usage -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/upper_rzs_drive_f405.map)
    target_link_libraries(upper_rzs_drive_f405.elf PRIVATE m c gcc)
    add_custom_command(TARGET upper_rzs_drive_f405.elf POST_BUILD COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:upper_rzs_drive_f405.elf> upper_rzs_drive_f405.bin)
endif()

# Run only on the development host, never link the test doubles into the MCU.
if(UPPER_CAN_MAINTENANCE AND CMAKE_HOST_UNIX)
    find_program(Z_HOST_CC NAMES cc gcc NO_CMAKE_FIND_ROOT_PATH)
    if(Z_HOST_CC)
        add_custom_target(check_upper_z_lift
            COMMAND ${Z_HOST_CC} -std=c11 -Wall -Wextra -Werror -Iupper_body
                tests/upper_z_lift_test.c -lm -o ${CMAKE_CURRENT_BINARY_DIR}/upper_z_lift_test
            COMMAND ${CMAKE_CURRENT_BINARY_DIR}/upper_z_lift_test
            WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
            VERBATIM)
        add_custom_target(check_upper_z_travel
            COMMAND ${Z_HOST_CC} -std=c11 -Wall -Wextra -Werror -Iupper_body
                tests/upper_z_travel_test.c upper_body/arm_path.c -lm -o ${CMAKE_CURRENT_BINARY_DIR}/upper_z_travel_test
            COMMAND ${CMAKE_CURRENT_BINARY_DIR}/upper_z_travel_test
            WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
            VERBATIM)
        add_custom_target(check_upper_z_position
            COMMAND ${Z_HOST_CC} -std=c11 -Wall -Wextra -Werror -Iinclude
                tests/upper_z_position_test.c -o ${CMAKE_CURRENT_BINARY_DIR}/upper_z_position_test
            COMMAND ${CMAKE_CURRENT_BINARY_DIR}/upper_z_position_test
            WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
            VERBATIM)
        add_custom_target(check_upper_z_probe
            COMMAND ${Z_HOST_CC} -std=c11 -Wall -Wextra -Werror -DUPPER_CAN_MAINTENANCE
                -Iinclude -Iupper_body tests/upper_z_probe_test.c upper_body/arm_homing.c
                -lm -o ${CMAKE_CURRENT_BINARY_DIR}/upper_z_probe_test
            WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
            VERBATIM)
        foreach(scenario RANGE 0 41)
            add_custom_command(TARGET check_upper_z_probe POST_BUILD
                COMMAND ${CMAKE_CURRENT_BINARY_DIR}/upper_z_probe_test ${scenario} VERBATIM)
        endforeach()
    endif()
endif()
