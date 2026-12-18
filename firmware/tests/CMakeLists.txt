# Host (PC) unit tests for the STM32 firmware cores. Build with the native
# compiler, not the ARM toolchain:
#   cmake -S firmware/tests -B firmware/build/host -G Ninja && ctest --test-dir firmware/build/host
# firmware/scripts/test-host.sh and scripts/check.sh wrap this.
cmake_minimum_required(VERSION 3.16)
project(differential_swerve_firmware_host_tests LANGUAGES C)

set(FW ${CMAKE_CURRENT_SOURCE_DIR}/..)
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(HOST_WARNINGS -Wall -Wextra -Werror)

# Shared drive-control core (same sources as the G474 images).
add_library(fw_control STATIC
    ${FW}/src/control/unit_controller.c
    ${FW}/src/control/drive_closed.c
    ${FW}/src/control/drive_rc.c
    ${FW}/src/control/motion_profile.c
    ${FW}/src/config/unit_control_defaults.c
    ${FW}/src/protocol/sensor_codec.c)
target_include_directories(fw_control PUBLIC ${FW}/include)
target_compile_options(fw_control PRIVATE ${HOST_WARNINGS})
target_link_libraries(fw_control PUBLIC m)

enable_testing()

# name -> extra sources (beyond fw_control)
function(fw_test name)
    add_executable(${name} ${FW}/tests/${name}.c ${ARGN})
    target_link_libraries(${name} PRIVATE fw_control)
    target_compile_options(${name} PRIVATE ${HOST_WARNINGS})
    add_test(NAME ${name} COMMAND ${name})
endfunction()

fw_test(unit_controller_observer_test)
fw_test(drive_rc_test)
fw_test(drive_update_test ${FW}/src/protocol/drive_update.c)
fw_test(drive_ff_sim_test)
fw_test(rc_telemetry_test)
fw_test(can_health_test)
fw_test(steer_calibration_test ${FW}/src/config/steer_calibration.c)
fw_test(jig_save_test ${FW}/src/config/jig_save.c ${FW}/src/config/jig_zero.c)
fw_test(drive_can_test ${FW}/src/protocol/drive_can.c)
fw_test(led_status_test ${FW}/src/led_f303/led_status.c)
fw_test(tape_effects_test)
fw_test(update_wave_test)

# F405 odometry estimator core (same sources as the odom_*_f405 images).
set(ODOM_CORE ${FW}/src/odometry.c ${FW}/src/odom_gyro.c ${FW}/src/odom_quality.c)
fw_test(test_odom_gyro ${ODOM_CORE})
fw_test(test_odom_quality ${FW}/src/odom_quality.c)
fw_test(test_odom_imu_rate ${ODOM_CORE})
