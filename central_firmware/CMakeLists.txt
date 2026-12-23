cmake_minimum_required(VERSION 3.16)
project(differential_swerve_central_core LANGUAGES C CXX)

add_library(differential_swerve_central_core
    src/control/central_rt_core.cpp
    src/control/rotation_trial.cpp
    src/control/central_fusion.cpp
    ../firmware/src/protocol/can1_compact_v2b.c
    src/protocol/host_bin_v3.cpp
    src/control/swerve_coordinator.cpp
    src/control/steer_trajectory.cpp
    src/control/arm_controller.cpp
    src/control/operation_controller.cpp
)
target_include_directories(differential_swerve_central_core PUBLIC include ../firmware/include)
target_compile_features(differential_swerve_central_core PUBLIC cxx_std_11 c_std_11)
target_compile_options(differential_swerve_central_core PRIVATE
    -Wall -Wextra -Wpedantic -Werror
)

add_executable(swerve_coordinator_test
    tests/swerve_coordinator_test.cpp
)
target_link_libraries(swerve_coordinator_test PRIVATE
    differential_swerve_central_core
)
target_compile_options(swerve_coordinator_test PRIVATE
    -Wall -Wextra -Wpedantic -Werror
)

enable_testing()
add_test(NAME swerve_coordinator_test COMMAND swerve_coordinator_test)

add_executable(operation_controller_test
    tests/operation_controller_test.cpp
)
target_link_libraries(operation_controller_test PRIVATE
    differential_swerve_central_core
)
target_compile_options(operation_controller_test PRIVATE
    -Wall -Wextra -Wpedantic -Werror
)
add_test(NAME operation_controller_test COMMAND operation_controller_test)

add_library(drive_can_protocol ../firmware/src/protocol/drive_can.c)
target_include_directories(drive_can_protocol PUBLIC ../firmware/include)
target_compile_features(drive_can_protocol PUBLIC c_std_11)
target_compile_options(drive_can_protocol PRIVATE -Wall -Wextra -Wpedantic -Werror)
add_executable(drive_can_test ../firmware/tests/drive_can_test.c)
target_link_libraries(drive_can_test PRIVATE drive_can_protocol)
target_compile_options(drive_can_test PRIVATE -Wall -Wextra -Wpedantic -Werror)
add_test(NAME drive_can_test COMMAND drive_can_test)

foreach(test IN ITEMS host_bin_v3_test central_rt_core_test central_fusion_test)
    add_executable(${test} tests/${test}.cpp)
    target_link_libraries(${test} PRIVATE differential_swerve_central_core)
    target_compile_options(${test} PRIVATE -Wall -Wextra -Wpedantic -Werror)
    add_test(NAME ${test} COMMAND ${test})
endforeach()

add_executable(can_fault_policy_test ../firmware/tests/can_fault_policy_test.c
    ../firmware/src/control/can_fault_policy.c)
target_include_directories(can_fault_policy_test PRIVATE ../firmware/include)
target_compile_features(can_fault_policy_test PRIVATE c_std_11)
target_compile_options(can_fault_policy_test PRIVATE -Wall -Wextra -Wpedantic -Werror)
add_test(NAME can_fault_policy_test COMMAND can_fault_policy_test)

foreach(test IN ITEMS can1_compact_v2b_test upper_canonical_core_test)
    add_executable(${test} ../firmware/tests/${test}.c)
    target_link_libraries(${test} PRIVATE differential_swerve_central_core)
    target_compile_options(${test} PRIVATE -Wall -Wextra -Wpedantic -Werror)
    add_test(NAME ${test} COMMAND ${test})
endforeach()
target_sources(upper_canonical_core_test PRIVATE ../firmware/upper_body/upper_canonical_core.c)
target_include_directories(upper_canonical_core_test PRIVATE ../firmware/upper_body)

add_executable(fusion_replay sil/fusion_replay.cpp)
target_link_libraries(fusion_replay PRIVATE differential_swerve_central_core)
target_compile_options(fusion_replay PRIVATE -Wall -Wextra -Wpedantic -Werror)

set(canonical ../firmware/canonical)
add_library(canonical_drive STATIC
    ${canonical}/drive_v3_app.c
    ../firmware/src/control/unit_controller.c
    ../firmware/src/config/unit_control_defaults.c
    ../firmware/src/control/can_fault_policy.c
    ../firmware/src/protocol/drive_v2.c
    ../firmware/src/protocol/sensor_codec.c)
target_include_directories(canonical_drive PUBLIC include ../firmware/include)
target_compile_options(canonical_drive PRIVATE -Wall -Wextra -Wpedantic -Werror)
foreach(app IN ITEMS central drive odom upper)
    set(test ${app}_v3_app_test)
    set(ext c)
    if(app STREQUAL "central")
        set(ext cpp)
    endif()
    add_executable(${test} ${canonical}/${test}.${ext})
    if(NOT app STREQUAL "drive")
        target_sources(${test} PRIVATE ${canonical}/${app}_v3_app.${ext})
    endif()
    target_include_directories(${test} PRIVATE ../firmware/upper_body)
    target_compile_features(${test} PRIVATE cxx_std_17 c_std_11)
    target_compile_options(${test} PRIVATE -Wall -Wextra -Wpedantic -Werror -UNDEBUG)
    target_link_libraries(${test} PRIVATE differential_swerve_central_core)
    add_test(NAME ${test} COMMAND ${test})
endforeach()
add_executable(usb_serial_test ${canonical}/usb_serial_test.c)
target_compile_options(usb_serial_test PRIVATE -Wall -Wextra -Wpedantic -Werror -UNDEBUG)
add_test(NAME usb_serial_test COMMAND usb_serial_test)
target_link_libraries(central_v3_app_test PRIVATE canonical_drive)
# The deployed LED F303 dev7 status logic (c4996df) answers the central V3 LED master.
target_sources(central_v3_app_test PRIVATE tests/led_dev7/led_status.c)
target_include_directories(central_v3_app_test PRIVATE tests/led_dev7)
# Exact led_status.c/.h from claude/led-xmas 69c0d42 (dev8.2). The checkout's
# firmware/include also contains an older bench header, so prefer this directory.
add_library(led_dev8 STATIC tests/led_dev8/led_status.c)
target_include_directories(led_dev8 PUBLIC tests/led_dev8)
target_compile_options(led_dev8 PRIVATE -Wall -Wextra -Wpedantic -Werror)
add_executable(central_led_test tests/central_led_test.cpp ${canonical}/central_v3_app.cpp)
target_include_directories(central_led_test PRIVATE ${canonical})
target_link_libraries(central_led_test PRIVATE led_dev8 differential_swerve_central_core)
target_compile_features(central_led_test PRIVATE cxx_std_17)
target_compile_options(central_led_test PRIVATE -Wall -Wextra -Wpedantic -Werror -UNDEBUG)
add_test(NAME central_led_test COMMAND central_led_test)
# Same opt-in central V3 build as the maintenance image, with in-memory USB and CAN.
add_executable(central_service_test tests/central_service_test.cpp ${canonical}/central_v3_app.cpp
    ${canonical}/central_v3_service.cpp ../firmware/src/protocol/upd1.c ../firmware/src/protocol/sensor_codec.c)
target_include_directories(central_service_test PRIVATE ${canonical})
target_link_libraries(central_service_test PRIVATE differential_swerve_central_core)
target_compile_features(central_service_test PRIVATE cxx_std_17)
target_compile_definitions(central_service_test PRIVATE DSD_CAN_RELAY)
target_compile_options(central_service_test PRIVATE -Wall -Wextra -Wpedantic -Werror -UNDEBUG)
add_test(NAME central_service_test COMMAND central_service_test)
add_executable(rotation_trial_test tests/rotation_trial_test.cpp sil/drive_plant.cpp
    ${canonical}/central_v3_app.cpp ${canonical}/central_v3_service.cpp ../firmware/src/protocol/upd1.c)
target_include_directories(rotation_trial_test PRIVATE ${canonical})
target_link_libraries(rotation_trial_test PRIVATE differential_swerve_central_core canonical_drive)
target_compile_features(rotation_trial_test PRIVATE cxx_std_17)
target_compile_definitions(rotation_trial_test PRIVATE DSD_CAN_RELAY)
target_compile_options(rotation_trial_test PRIVATE -Wall -Wextra -Wpedantic -Werror -UNDEBUG)
add_test(NAME rotation_trial_test COMMAND rotation_trial_test)
add_test(NAME rotation_dynamic_start COMMAND rotation_trial_test --dynamic)
add_test(NAME rotation_dynamic_stall COMMAND rotation_trial_test --stall)
target_link_libraries(drive_v3_app_test PRIVATE canonical_drive)
target_sources(odom_v3_app_test PRIVATE ../firmware/src/odometry.c
    ../firmware/src/odom_gyro.c ../firmware/src/odom_quality.c)
target_sources(upper_v3_app_test PRIVATE ../firmware/upper_body/upper_canonical_core.c
    ../firmware/upper_body/axis_servo.c)

# The RC bridge and deployed drive core live on separate branches. Use the
# same immutable sources as the ground trials, without the Isaac runtime.
option(DSD_BUILD_SIL "Build the benchmark using locally available RC and drive revisions" ON)
if(DSD_BUILD_SIL)
    target_compile_definitions(differential_swerve_central_core PUBLIC DSD_SIL_LOAD_SWEEP)
    add_subdirectory(sil)
endif()


# The exact encoder from the CAN image, checked against the host decoder.
find_package(Python3 REQUIRED COMPONENTS Interpreter)
add_executable(fullrate_codec_test ../tools/fullrate/test.c ${canonical}/fullrate_codec.c)
target_compile_options(fullrate_codec_test PRIVATE -Wall -Wextra -Werror -UNDEBUG)
add_test(NAME fullrate_codec_test COMMAND ${Python3_EXECUTABLE} -m tools.fullrate.test $<TARGET_FILE:fullrate_codec_test>)
set_tests_properties(fullrate_codec_test PROPERTIES WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}/..")

add_executable(trace_ring_test tests/trace_ring_test.cpp)
target_include_directories(trace_ring_test PRIVATE ${canonical})
target_compile_options(trace_ring_test PRIVATE -Wall -Wextra -Werror -UNDEBUG)
add_test(NAME trace_ring_test COMMAND trace_ring_test)
