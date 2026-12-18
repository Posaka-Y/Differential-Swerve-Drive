cmake_minimum_required(VERSION 3.16)
project(differential_swerve_central_core LANGUAGES C CXX)

add_library(differential_swerve_central_core
    src/control/central_rt_core.cpp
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

# The RC bridge and deployed drive core live on separate branches. Use the
# same immutable sources as the ground trials, without the Isaac runtime.
option(DSD_BUILD_SIL "Build the benchmark using locally available RC and drive revisions" ON)
if(DSD_BUILD_SIL)
    add_subdirectory(sil)
endif()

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
