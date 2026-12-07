cmake_minimum_required(VERSION 3.16)
project(differential_swerve_central_core LANGUAGES C CXX)

add_library(differential_swerve_central_core
    src/control/swerve_coordinator.cpp
    src/control/steer_trajectory.cpp
    src/control/arm_controller.cpp
    src/control/operation_controller.cpp
    src/control/yaw_feedback.cpp
)
target_include_directories(differential_swerve_central_core PUBLIC include)
target_compile_features(differential_swerve_central_core PUBLIC cxx_std_11)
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

add_executable(yaw_feedback_test tests/yaw_feedback_test.cpp)
target_link_libraries(yaw_feedback_test PRIVATE differential_swerve_central_core)
target_compile_options(yaw_feedback_test PRIVATE -Wall -Wextra -Wpedantic -Werror)
add_test(NAME yaw_feedback_test COMMAND yaw_feedback_test)

add_library(drive_can_protocol ../firmware/src/protocol/drive_can.c)
target_include_directories(drive_can_protocol PUBLIC ../firmware/include)
target_compile_features(drive_can_protocol PUBLIC c_std_11)
target_compile_options(drive_can_protocol PRIVATE -Wall -Wextra -Wpedantic -Werror)
add_executable(drive_can_test ../firmware/tests/drive_can_test.c)
target_link_libraries(drive_can_test PRIVATE drive_can_protocol)
target_compile_options(drive_can_test PRIVATE -Wall -Wextra -Wpedantic -Werror)
add_test(NAME drive_can_test COMMAND drive_can_test)

foreach(safety_test coil_bench_test led_safety_link_test jig_calibration_test battery_monitor_test)
    add_executable(${safety_test} tests/${safety_test}.cpp)
    target_include_directories(${safety_test} PRIVATE include)
    target_compile_features(${safety_test} PRIVATE cxx_std_11)
    target_compile_options(${safety_test} PRIVATE -Wall -Wextra -Wpedantic -Werror)
    add_test(NAME ${safety_test} COMMAND ${safety_test})
endforeach()

# Local adapter loads the exact MCU/SIL policy, IK and steer trajectory.
add_library(canable_rc_bridge SHARED src/control/canable_rc_bridge.cpp
    src/control/swerve_coordinator.cpp src/control/steer_trajectory.cpp
    src/control/operation_controller.cpp src/control/yaw_feedback.cpp)
target_include_directories(canable_rc_bridge PRIVATE include)
target_compile_features(canable_rc_bridge PRIVATE cxx_std_11)
target_compile_options(canable_rc_bridge PRIVATE -Wall -Wextra -Wpedantic -Werror)

add_executable(canable_rc_bridge_test tests/canable_rc_bridge_test.cpp)
target_link_libraries(canable_rc_bridge_test PRIVATE canable_rc_bridge)
target_compile_options(canable_rc_bridge_test PRIVATE -Wall -Wextra -Wpedantic -Werror)
add_test(NAME canable_rc_bridge_test COMMAND canable_rc_bridge_test)
