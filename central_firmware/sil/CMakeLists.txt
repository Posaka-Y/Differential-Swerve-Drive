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
add_executable(swerve_sil benchmark.cpp error_budget.cpp swerve_plant.cpp
    ../src/control/swerve_coordinator.cpp ../src/control/operation_controller.cpp
    ${rc}/src/control/canable_rc_bridge.cpp ${rc}/src/control/steer_trajectory.cpp
    ${rc}/src/control/yaw_feedback.cpp ${unit}/src/config/unit_control_defaults.c
    ${unit}/src/control/unit_controller.c ${unit}/src/control/drive_closed.c
    ${unit}/src/control/drive_rc.c ${unit}/src/control/motion_profile.c)
target_include_directories(swerve_sil PRIVATE ${rc}/include ../include ${unit}/include)
target_compile_features(swerve_sil PRIVATE c_std_11 cxx_std_11)
target_compile_options(swerve_sil PRIVATE -Wall -Wextra -Wpedantic -Werror)
target_compile_definitions(swerve_sil PRIVATE RC_DRIVE_COULOMB_FF=450)
file(STRINGS "${CMAKE_CURRENT_BINARY_DIR}/simulation/isaac_sim/steer_tune_response_2026-11-29.json" profile)
foreach(line IN LISTS profile)
    if(line MATCHES "\"([a-z_]+)\" *: *([0-9.]+)")
        string(TOUPPER "SIMSYNC_${CMAKE_MATCH_1}=${CMAKE_MATCH_2}" definition)
        target_compile_definitions(swerve_sil PRIVATE "${definition}")
    endif()
endforeach()
add_test(NAME swerve_sil_test COMMAND swerve_sil --test)
