cmake_minimum_required(VERSION 3.16)
project(dsd_isaac_sim LANGUAGES C CXX)

find_package(Git REQUIRED)
get_filename_component(repo_dir "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)
# Central RC sources used by the sim: the mini PC runner used on the ground since
# 2026-12-07 (claude/pose-feedback 72640db, RC steer 480 deg/s).
# Pass -DDSD_CONTROL_REVISION=<commit> to build another validated runner for comparison.
if(NOT DSD_CONTROL_REVISION)
    set(DSD_CONTROL_REVISION "72640db97fb661e95cdcb60770362d515be96e05")
endif()
set(control_revision "${DSD_CONTROL_REVISION}")

# Unit drive firmware as flashed on the three drive boards. The deployed RC images are
# built with SIMSYNC_STEER_CANDIDATE and RC_DRIVE_COULOMB_FF, so the sim reproduces
# the same compile-time profile from the image's source commit (manifest source_commit).
#   a9ee42c4: drive-rc-steer-ff-20261210, steer accel/brake FF 1.0 (deployed 2026-12-10)
#   73b11c18: drive-rc-simsync-steer-2, steer brake FF 0.5 (rollback image)
#   cbc11e52: drive-can-maintenance-dev16 (deployed 2026-12-13, default runtime gains)
#   source:   source defaults of DSD_CONTROL_REVISION without bench defines (pre-2026-12-11 sim)
set(DSD_DRIVE_PROFILE "a9ee42c4" CACHE STRING "Drive firmware profile: a9ee42c4, 73b11c18, cbc11e52 or source")
set_property(CACHE DSD_DRIVE_PROFILE PROPERTY STRINGS a9ee42c4 73b11c18 cbc11e52 source)
if(DSD_DRIVE_PROFILE STREQUAL "a9ee42c4")
    set(unit_revision "26e83038621c8b99b1b9ed3d511fe1757d0e768a")
    set(drive_coulomb_ff 450)
elseif(DSD_DRIVE_PROFILE STREQUAL "73b11c18")
    set(unit_revision "acd6d7bc20cdd8d5dd8799ff5969cde54898e6a9")
    set(drive_coulomb_ff 450)
elseif(DSD_DRIVE_PROFILE STREQUAL "cbc11e52")
    set(unit_revision "7a0542097a6c1a9df0c2d1ec5524920e9a891a4d")
    set(drive_coulomb_ff 450)
elseif(DSD_DRIVE_PROFILE STREQUAL "source")
    set(unit_revision "${control_revision}")
    set(drive_coulomb_ff "")
else()
    message(FATAL_ERROR "Unknown DSD_DRIVE_PROFILE '${DSD_DRIVE_PROFILE}'.")
endif()
message(STATUS "Sim control: central ${control_revision}, drive profile ${DSD_DRIVE_PROFILE} (${unit_revision})")

# Build directly from the validated commits, independently of the current checkout's
# production files. Export only the source trees used by this target.
function(dsd_export_control revision dir)
    if(EXISTS "${dir}/.complete")
        return()
    endif()
    file(MAKE_DIRECTORY "${dir}")
    execute_process(
        COMMAND "${GIT_EXECUTABLE}" -C "${repo_dir}" archive --output=${dir}/source.tar "${revision}" ${ARGN}
        WORKING_DIRECTORY "${dir}"
        RESULT_VARIABLE export_result
    )
    if(NOT export_result EQUAL 0)
        message(FATAL_ERROR "Cannot export ${revision}. Fetch origin/claude/pose-feedback and origin/codex/drive-rc-steer-ff-20261210.")
    endif()
    execute_process(
        COMMAND "${CMAKE_COMMAND}" -E tar xf source.tar
        WORKING_DIRECTORY "${dir}"
        RESULT_VARIABLE extract_result
    )
    if(NOT extract_result EQUAL 0)
        message(FATAL_ERROR "Cannot extract control sources from ${revision}.")
    endif()
    file(REMOVE "${dir}/source.tar")
    file(WRITE "${dir}/.complete" "${revision}\n")
endfunction()
set(control_dir "${CMAKE_CURRENT_BINARY_DIR}/control-${control_revision}")
set(unit_dir "${CMAKE_CURRENT_BINARY_DIR}/unit-${unit_revision}")
dsd_export_control("${control_revision}" "${control_dir}"
    central_firmware/include/control central_firmware/src/control
    firmware/include/config firmware/include/control
    firmware/src/config/unit_control_defaults.c firmware/src/control)
set(unit_paths firmware/include firmware/src/config/unit_control_defaults.c firmware/src/control)
if(NOT DSD_DRIVE_PROFILE STREQUAL "source")
    list(APPEND unit_paths simulation/isaac_sim/steer_tune_response_2026-11-29.json)
endif()
dsd_export_control("${unit_revision}" "${unit_dir}" ${unit_paths})

add_library(dsd_sim_control SHARED
    control_bridge.cpp
    rc_geometry_adapter.cpp
    "${control_dir}/central_firmware/src/control/swerve_coordinator.cpp"
    "${control_dir}/central_firmware/src/control/steer_trajectory.cpp"
    "${control_dir}/central_firmware/src/control/yaw_feedback.cpp"
    "${control_dir}/central_firmware/src/control/operation_controller.cpp"
    "${unit_dir}/firmware/src/config/unit_control_defaults.c"
    "${unit_dir}/firmware/src/control/unit_controller.c"
    "${unit_dir}/firmware/src/control/drive_rc.c"
    "${unit_dir}/firmware/src/control/drive_closed.c"
    "${unit_dir}/firmware/src/control/motion_profile.c"
)
# The unit headers come first so the central sources see the flashed unit API.
target_include_directories(dsd_sim_control PRIVATE
    "${control_dir}/central_firmware/include"
    "${control_dir}/central_firmware/src/control"
    "${unit_dir}/firmware/include"
)
# Same compile-time profile as firmware/CMakeLists.txt (SIMSYNC_STEER_CANDIDATE,
# RC_DRIVE_COULOMB_FF) at the image's source commit. accel_ff is absent before a9ee42c4.
if(NOT DSD_DRIVE_PROFILE STREQUAL "source")
    file(READ "${unit_dir}/simulation/isaac_sim/steer_tune_response_2026-11-29.json" profile_json)
    foreach(key angle_kp moving_angle_kp rate_kp rate_ki accel_ff brake_ff brake_kp_multiplier fast_rate_kp_multiplier)
        string(JSON value ERROR_VARIABLE missing GET "${profile_json}" "${key}")
        if(missing)
            continue()
        endif()
        string(TOUPPER "${key}" macro)
        target_compile_definitions(dsd_sim_control PRIVATE "SIMSYNC_${macro}=${value}")
    endforeach()
    target_compile_definitions(dsd_sim_control PRIVATE "RC_DRIVE_COULOMB_FF=${drive_coulomb_ff}")
endif()
target_compile_definitions(dsd_sim_control PRIVATE "DSD_DRIVE_PROFILE_NAME=\"${DSD_DRIVE_PROFILE}\"")
target_compile_features(dsd_sim_control PRIVATE c_std_11 cxx_std_11)
target_compile_options(dsd_sim_control PRIVATE -Wall -Wextra -Wpedantic)
target_link_libraries(dsd_sim_control PRIVATE m)

add_library(dsd_sim_f405 SHARED f405_yaw_sil.c
    "${repo_dir}/firmware/src/odom_gyro.c" "${repo_dir}/firmware/src/odometry.c")
target_include_directories(dsd_sim_f405 PRIVATE "${repo_dir}/firmware/include")
target_compile_features(dsd_sim_f405 PRIVATE c_std_11)
target_compile_options(dsd_sim_f405 PRIVATE -Wall -Wextra -Wpedantic)
target_link_libraries(dsd_sim_f405 PRIVATE m)

add_library(upper_arm_path SHARED "${repo_dir}/firmware/upper_body/arm_path.c")
target_link_libraries(upper_arm_path PRIVATE m)

add_executable(upper_homing_test EXCLUDE_FROM_ALL
    "${repo_dir}/firmware/tests/upper_homing_test.c"
    "${repo_dir}/firmware/upper_body/arm_path.c"
    "${repo_dir}/firmware/upper_body/arm_homing.c" "${repo_dir}/firmware/upper_body/home_drive.c")
target_include_directories(upper_homing_test PRIVATE "${repo_dir}/firmware/upper_body")
target_link_libraries(upper_homing_test PRIVATE m)

add_library(upper_homing_physx SHARED homing_bridge.c
    "${repo_dir}/firmware/upper_body/arm_path.c"
    "${repo_dir}/firmware/upper_body/arm_homing.c" "${repo_dir}/firmware/upper_body/home_drive.c")
target_include_directories(upper_homing_physx PRIVATE "${repo_dir}/firmware/upper_body")
target_link_libraries(upper_homing_physx PRIVATE m)
