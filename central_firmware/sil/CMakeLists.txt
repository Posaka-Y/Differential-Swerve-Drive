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
add_library(sil_plant STATIC swerve_plant.cpp rigid_body.cpp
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
# Do not mix the historical dev16 headers/PI symbols with the V3 firmware.
target_link_libraries(swerve_sil PRIVATE sil_plant)
target_sources(sil_bridge_cli PRIVATE rigid_body.cpp drive_plant.cpp)
target_link_libraries(sil_bridge_cli PRIVATE led_dev8 differential_swerve_central_core canonical_drive)
target_include_directories(sil_bridge_cli PRIVATE ../../firmware/upper_body ../../firmware/canonical)
foreach(target IN ITEMS swerve_sil sil_bridge_cli)
    target_compile_features(${target} PRIVATE cxx_std_17)
    target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic -Werror)
endforeach()
add_test(NAME swerve_sil_test COMMAND swerve_sil --test)

set_target_properties(differential_swerve_central_core canonical_drive PROPERTIES POSITION_INDEPENDENT_CODE ON)
add_library(dsd_v3_sim SHARED v3_isaac_bridge.cpp drive_plant.cpp)
target_include_directories(dsd_v3_sim PRIVATE ../../firmware/canonical)
target_link_libraries(dsd_v3_sim PRIVATE differential_swerve_central_core canonical_drive)
target_compile_features(dsd_v3_sim PRIVATE cxx_std_17)
target_compile_options(dsd_v3_sim PRIVATE -Wall -Wextra -Wpedantic -Werror)
find_package(Python3 REQUIRED COMPONENTS Interpreter)
add_test(NAME v3_isaac_bridge_test COMMAND ${Python3_EXECUTABLE}
    ${CMAKE_CURRENT_SOURCE_DIR}/v3_isaac_test.py $<TARGET_FILE:dsd_v3_sim>)

# A/B overrides exist only in this offline evaluation binary.
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    add_executable(drive_onset_sweep drive_onset_sweep.cpp drive_plant.cpp)
    target_compile_features(drive_onset_sweep PRIVATE cxx_std_17)
    target_compile_options(drive_onset_sweep PRIVATE -Wall -Wextra -Wpedantic -Werror -UNDEBUG)
    target_link_options(drive_onset_sweep PRIVATE -Wl,--wrap=unit_controller_update)
    target_include_directories(drive_onset_sweep PRIVATE ../../firmware/canonical)
    target_link_libraries(drive_onset_sweep PRIVATE canonical_drive)
    add_test(NAME drive_onset_sweep COMMAND drive_onset_sweep)
    add_test(NAME drive_asymmetric COMMAND drive_onset_sweep --asymmetric)
endif()

add_executable(steer_reversal_test steer_reversal_test.cpp drive_plant.cpp)
target_compile_features(steer_reversal_test PRIVATE cxx_std_17)
target_compile_options(steer_reversal_test PRIVATE -Wall -Wextra -Wpedantic -Werror -UNDEBUG)
target_include_directories(steer_reversal_test PRIVATE ../../firmware/canonical)
target_link_libraries(steer_reversal_test PRIVATE differential_swerve_central_core canonical_drive)
add_test(NAME steer_reversal_test COMMAND steer_reversal_test)

add_executable(brake_replay brake_replay.cpp)
target_link_libraries(brake_replay PRIVATE differential_swerve_central_core)
target_compile_features(brake_replay PRIVATE cxx_std_17)
target_compile_options(brake_replay PRIVATE -Wall -Wextra -Wpedantic -Werror)
add_test(NAME brake_replay_test COMMAND ${Python3_EXECUTABLE}
    ${CMAKE_CURRENT_SOURCE_DIR}/test_brake_replay.py $<TARGET_FILE:brake_replay>)

add_executable(trench_sweep trench_sweep.cpp drive_plant.cpp rigid_body.cpp)
target_compile_features(trench_sweep PRIVATE cxx_std_17)
target_compile_options(trench_sweep PRIVATE -Wall -Wextra -Wpedantic -Werror)
target_include_directories(trench_sweep PRIVATE ../../firmware/canonical)
target_link_libraries(trench_sweep PRIVATE differential_swerve_central_core canonical_drive)
add_test(NAME trench_sweep_test COMMAND ${Python3_EXECUTABLE}
    ${CMAKE_CURRENT_SOURCE_DIR}/test_trench_sweep.py $<TARGET_FILE:trench_sweep>)

add_executable(response_test response_test.cpp)
target_compile_features(response_test PRIVATE cxx_std_17)
target_compile_options(response_test PRIVATE -Wall -Wextra -Wpedantic -Werror -UNDEBUG)
target_link_libraries(response_test PRIVATE differential_swerve_central_core)
add_test(NAME response_test COMMAND response_test)

foreach(name IN ITEMS contact_replay tire_contact_test)
    add_executable(${name} ${name}.cpp)
    target_compile_features(${name} PRIVATE cxx_std_17)
    target_compile_options(${name} PRIVATE -Wall -Wextra -Wpedantic -Werror -UNDEBUG)
    target_link_libraries(${name} PRIVATE differential_swerve_central_core)
endforeach()
add_test(NAME tire_contact_test COMMAND tire_contact_test)

add_library(step3_plant SHARED step3_plant.cpp rigid_body.cpp)
target_compile_features(step3_plant PRIVATE cxx_std_17)
target_compile_options(step3_plant PRIVATE -Wall -Wextra -Wpedantic -Werror)
target_link_libraries(step3_plant PRIVATE differential_swerve_central_core)
