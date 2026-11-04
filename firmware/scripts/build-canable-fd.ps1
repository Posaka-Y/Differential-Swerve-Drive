[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$firmwareRoot=Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'toolchain.ps1')
$sourceRoot=Join-Path $firmwareRoot 'build/third-party/canable2-fw'
if(-not(Test-Path -LiteralPath (Join-Path $sourceRoot 'Makefile'))){throw 'Fetch the official normaldotcom/canable2-fw source first.'}
$sourceCommit=(& git -C $sourceRoot rev-parse HEAD).Trim()
if($sourceCommit -ne 'b158aa7ab106bc018715cd4d5f02f544f9de1830'){throw 'Unexpected external source commit; review before updating.'}
$cmakeRoot=Join-Path $firmwareRoot 'build/canable2-cmake-source'
New-Item -ItemType Directory -Force $cmakeRoot | Out-Null
@'
cmake_minimum_required(VERSION 3.20)
project(canable2_fd C ASM)
set(UPSTREAM "${CMAKE_CURRENT_SOURCE_DIR}/../third-party/canable2-fw")
set(APP_NAMES main system usbd_conf usbd_cdc_if usb_device usbd_desc interrupts system_stm32g4xx can slcan led error printf)
set(APP_SOURCES)
foreach(NAME IN LISTS APP_NAMES)
  list(APPEND APP_SOURCES "${UPSTREAM}/src/${NAME}.c")
endforeach()
# Matches upstream Makefile's HAL wildcard, compiled into a static library.
file(GLOB HAL_SOURCES "${UPSTREAM}/Drivers/STM32G4xx_HAL_Driver/Src/*.c")
add_library(cube STATIC ${HAL_SOURCES})
add_executable(canable2_fd.elf ${APP_SOURCES} "${UPSTREAM}/src/startup_stm32g431xx.s"
 "${UPSTREAM}/Middlewares/ST/STM32_USB_Device_Library/Core/Src/usbd_ctlreq.c"
 "${UPSTREAM}/Middlewares/ST/STM32_USB_Device_Library/Core/Src/usbd_ioreq.c"
 "${UPSTREAM}/Middlewares/ST/STM32_USB_Device_Library/Core/Src/usbd_core.c"
 "${UPSTREAM}/Middlewares/ST/STM32_USB_Device_Library/Class/CDC/Src/usbd_cdc.c")
set_target_properties(canable2_fd.elf PROPERTIES OUTPUT_NAME canable2_fd SUFFIX .elf)
# Upstream slcan.c calls snprintf_ without its header; GCC14 diagnoses it.
set_source_files_properties("${UPSTREAM}/src/slcan.c" PROPERTIES COMPILE_OPTIONS "-include;${UPSTREAM}/inc/printf.h")
foreach(TARGET cube canable2_fd.elf)
 target_include_directories(${TARGET} PRIVATE "${UPSTREAM}/Drivers/CMSIS/Include" "${UPSTREAM}/Drivers/CMSIS/Device/ST/STM32G4xx/Include" "${UPSTREAM}/Drivers/STM32G4xx_HAL_Driver/Inc" "${UPSTREAM}/inc" "${UPSTREAM}/Middlewares/ST/STM32_USB_Device_Library/Core/Inc" "${UPSTREAM}/Middlewares/ST/STM32_USB_Device_Library/Class/CDC/Inc")
 target_compile_definitions(${TARGET} PRIVATE HSI48_VALUE=48000000 HSE_VALUE=16000000 STM32G431xx INTERNAL_OSCILLATOR GIT_VERSION="b158aa7" GIT_REMOTE="github.com/normaldotcom/canable2-fw")
 target_compile_options(${TARGET} PRIVATE -mcpu=cortex-m4 -mthumb -Os -g -Wall -ffunction-sections -fdata-sections)
endforeach()
target_link_options(canable2_fd.elf PRIVATE -mcpu=cortex-m4 -mthumb "-T${UPSTREAM}/STM32G431CBTx_FLASH.ld" -static -Wl,--gc-sections "-Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/canable2_fd.map")
target_link_libraries(canable2_fd.elf PRIVATE cube c m nosys)
add_custom_command(TARGET canable2_fd.elf POST_BUILD
 COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE_NAME:canable2_fd.elf> canable2_fd.bin
 COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE_NAME:canable2_fd.elf> canable2_fd.hex
 COMMAND ${CMAKE_SIZE} $<TARGET_FILE_NAME:canable2_fd.elf>)
'@ | Set-Content -Encoding utf8 (Join-Path $cmakeRoot 'CMakeLists.txt')
Push-Location $firmwareRoot
try {
    & cmake --fresh -S build/canable2-cmake-source -B build/canable2-fd -G Ninja "-DCMAKE_TOOLCHAIN_FILE=$firmwareRoot/cmake/arm-none-eabi-gcc.cmake"
    if($LASTEXITCODE -ne 0){throw 'CANable configure failed'}
    & cmake --build build/canable2-fd
    if($LASTEXITCODE -ne 0){throw 'CANable build failed'}
} finally {Pop-Location}
