cmake_minimum_required(VERSION 3.16)
project(dsd_isaac_sim LANGUAGES C CXX)

find_package(Git REQUIRED)
get_filename_component(repo_dir "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)
set(control_revision "6a7fdfaa4c1438e7f0924adbe7f2948a8a88fc2f")
set(control_dir "${CMAKE_CURRENT_BINARY_DIR}/control-${control_revision}")

# Build directly from the validated RC branch, independently of the current
# checkout's production files. Export only the source trees used by this target.
if(NOT EXISTS "${control_dir}/.complete")
    file(MAKE_DIRECTORY "${control_dir}")
    execute_process(
        COMMAND "${GIT_EXECUTABLE}" -C "${repo_dir}" archive --output=${control_dir}/source.tar "${control_revision}"
            central_firmware/include/control central_firmware/src/control
            firmware/include/config firmware/include/control
            firmware/src/config/unit_control_defaults.c firmware/src/control
        WORKING_DIRECTORY "${control_dir}"
        RESULT_VARIABLE export_result
    )
    if(NOT export_result EQUAL 0)
        message(FATAL_ERROR "Cannot export ${control_revision}. Fetch origin/claude/drive-control-2026-11-16.")
    endif()
    execute_process(
        COMMAND "${CMAKE_COMMAND}" -E tar xf source.tar
        WORKING_DIRECTORY "${control_dir}"
        RESULT_VARIABLE extract_result
    )
    if(NOT extract_result EQUAL 0)
        message(FATAL_ERROR "Cannot extract control sources from ${control_revision}.")
    endif()
    file(REMOVE "${control_dir}/source.tar")
    file(WRITE "${control_dir}/.complete" "${control_revision}\n")
endif()

add_library(dsd_sim_control SHARED
    control_bridge.cpp
    rc_geometry_adapter.cpp
    "${control_dir}/central_firmware/src/control/swerve_coordinator.cpp"
    "${control_dir}/central_firmware/src/control/steer_trajectory.cpp"
    "${control_dir}/central_firmware/src/control/yaw_feedback.cpp"
    "${control_dir}/central_firmware/src/control/operation_controller.cpp"
    "${control_dir}/firmware/src/config/unit_control_defaults.c"
    "${control_dir}/firmware/src/control/unit_controller.c"
    "${control_dir}/firmware/src/control/drive_rc.c"
    "${control_dir}/firmware/src/control/drive_closed.c"
    "${control_dir}/firmware/src/control/motion_profile.c"
)
target_include_directories(dsd_sim_control PRIVATE
    "${control_dir}/central_firmware/include"
    "${control_dir}/central_firmware/src/control"
    "${control_dir}/firmware/include"
)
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
