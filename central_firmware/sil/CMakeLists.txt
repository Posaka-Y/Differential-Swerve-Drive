find_package(Git REQUIRED)
function(export_core revision)
    set(archive "${CMAKE_CURRENT_BINARY_DIR}/sources.tar")
    execute_process(COMMAND "${GIT_EXECUTABLE}" archive -o "${archive}" "${revision}" ${ARGN}
        WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}/.." RESULT_VARIABLE result)
    if(result)
        message(FATAL_ERROR "SIL needs ${revision} in local Git history (claude/pose-feedback and codex/g474-can-maintenance). For core tests only, use -DDSD_BUILD_SIL=OFF.")
    endif()
    execute_process(COMMAND "${CMAKE_COMMAND}" -E tar xf "${archive}"
        WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}" RESULT_VARIABLE result)
    if(result)
        message(FATAL_ERROR "Cannot unpack ${revision}")
    endif()
    file(REMOVE "${archive}")
endfunction()

export_core(72640db97fb661e95cdcb60770362d515be96e05
    central_firmware/include/control/steer_trajectory.h central_firmware/include/control/yaw_feedback.h
    central_firmware/src/control/canable_rc_bridge.cpp central_firmware/src/control/steer_trajectory.cpp
    central_firmware/src/control/yaw_feedback.cpp)
# cbc11e52 dev16, steer_tune_response_2026-11-29 profile from this revision.
export_core(7a0542097a6c1a9df0c2d1ec5524920e9a891a4d
    firmware/include/control firmware/include/config firmware/src/config/unit_control_defaults.c
    firmware/src/control simulation/isaac_sim/steer_tune_response_2026-11-29.json)

set(rc "${CMAKE_CURRENT_BINARY_DIR}/central_firmware")
set(unit "${CMAKE_CURRENT_BINARY_DIR}/firmware")
add_library(sil_plant STATIC swerve_plant.cpp
    ${rc}/src/control/canable_rc_bridge.cpp ${rc}/src/control/steer_trajectory.cpp
    ${rc}/src/control/yaw_feedback.cpp ${unit}/src/config/unit_control_defaults.c
    ${unit}/src/control/unit_controller.c ${unit}/src/control/drive_closed.c
    ${unit}/src/control/drive_rc.c ${unit}/src/control/motion_profile.c)
target_link_libraries(sil_plant PUBLIC differential_swerve_central_core)
target_include_directories(sil_plant PUBLIC ${rc}/include ../include ${unit}/include)
target_compile_features(sil_plant PRIVATE c_std_11 cxx_std_11)
target_compile_options(sil_plant PRIVATE -Wall -Wextra -Wpedantic -Werror)
target_compile_definitions(sil_plant PRIVATE RC_DRIVE_COULOMB_FF=450)
file(STRINGS "${CMAKE_CURRENT_BINARY_DIR}/simulation/isaac_sim/steer_tune_response_2026-11-29.json" profile)
foreach(line IN LISTS profile)
    if(line MATCHES "\"([a-z_]+)\" *: *([0-9.]+)")
        string(TOUPPER "SIMSYNC_${CMAKE_MATCH_1}=${CMAKE_MATCH_2}" definition)
        target_compile_definitions(sil_plant PRIVATE "${definition}")
    endif()
endforeach()
add_executable(swerve_sil benchmark.cpp error_budget.cpp)
add_executable(sil_bridge_cli sil_bridge_cli.cpp ../../firmware/upper_body/upper_canonical_core.c)
target_link_libraries(sil_bridge_cli PRIVATE led_dev8)
target_compile_features(sil_bridge_cli PRIVATE cxx_std_17)
target_include_directories(sil_bridge_cli PRIVATE ../../firmware/upper_body)
foreach(target IN ITEMS swerve_sil sil_bridge_cli)
    target_link_libraries(${target} PRIVATE sil_plant)
    target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic -Werror)
endforeach()
add_test(NAME swerve_sil_test COMMAND swerve_sil --test)

set_target_properties(differential_swerve_central_core canonical_drive PROPERTIES POSITION_INDEPENDENT_CODE ON)
add_library(dsd_v3_sim SHARED v3_isaac_bridge.cpp)
target_include_directories(dsd_v3_sim PRIVATE ../../firmware/canonical)
target_link_libraries(dsd_v3_sim PRIVATE differential_swerve_central_core canonical_drive)
target_compile_features(dsd_v3_sim PRIVATE cxx_std_17)
target_compile_options(dsd_v3_sim PRIVATE -Wall -Wextra -Wpedantic -Werror)
find_package(Python3 REQUIRED COMPONENTS Interpreter)
add_test(NAME v3_isaac_bridge_test COMMAND ${Python3_EXECUTABLE}
    ${CMAKE_CURRENT_SOURCE_DIR}/v3_isaac_test.py $<TARGET_FILE:dsd_v3_sim>)

# Compile the board app separately so CAN-only defaults cannot diverge silently.
add_library(drive_can_profile OBJECT ../../firmware/canonical/drive_v3_app.c
    ../../firmware/src/config/unit_control_defaults.c)
target_include_directories(drive_can_profile PRIVATE ../include ../../firmware/include)
target_compile_definitions(drive_can_profile PRIVATE DSD_DRIVE_CAN_APP
    unit_controller_bench_defaults=can_bench_defaults drive_init=can_init
    drive_rx=can_rx drive_tick=can_tick drive_update_idle=can_idle)
add_executable(drive_profile_test drive_profile_test.cpp $<TARGET_OBJECTS:drive_can_profile>)
target_link_libraries(drive_profile_test PRIVATE differential_swerve_central_core canonical_drive)
target_include_directories(drive_profile_test PRIVATE ../../firmware/canonical)
target_compile_options(drive_profile_test PRIVATE -Wall -Wextra -Werror -UNDEBUG)
add_test(NAME drive_profile_test COMMAND drive_profile_test)
# Run explicitly before accepting a Stage 3 baseline. Its Python tuning grid is
# outside the firmware build and may deliberately exercise nonproduction gains.
add_custom_target(check_drive_overnight
    COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/drive_overnight_test.py $<TARGET_FILE:drive_profile_test>
    DEPENDS drive_profile_test VERBATIM)
add_test(NAME drive_overnight_test COMMAND ${Python3_EXECUTABLE}
    ${CMAKE_CURRENT_SOURCE_DIR}/drive_overnight_test.py $<TARGET_FILE:drive_profile_test>)

add_library(twin_replay SHARED twin_replay.cpp)
target_include_directories(twin_replay PRIVATE ../../firmware/canonical)
target_link_libraries(twin_replay PRIVATE differential_swerve_central_core canonical_drive)
target_compile_features(twin_replay PRIVATE cxx_std_17)
target_compile_options(twin_replay PRIVATE -Wall -Wextra -Wpedantic -Werror)
add_library(twin_lab SHARED twin_lab.cpp)
target_include_directories(twin_lab PRIVATE ../../firmware/canonical)
target_link_libraries(twin_lab PRIVATE differential_swerve_central_core canonical_drive)
target_compile_features(twin_lab PRIVATE cxx_std_17)
target_compile_options(twin_lab PRIVATE -Wall -Wextra -Wpedantic -Werror)
