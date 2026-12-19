cmake_minimum_required(VERSION 3.16)
project(dsd_msgs)

find_package(ament_cmake REQUIRED)
find_package(builtin_interfaces REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(std_msgs REQUIRED)
find_package(rosidl_default_generators REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/CentralState.msg"
  "msg/DriveState.msg"
  "msg/MotorCurrents.msg"
  "msg/UpperState.msg"
  "msg/PowerState.msg"
  "msg/ModeRequest.msg"
  "msg/TeleopInput.msg"
  "msg/TrajectorySegment.msg"
  "msg/TrajectoryChunk.msg"
  "msg/UpperGoal.msg"
  "msg/LocalizationStatus.msg"
  "msg/DetectedObject.msg"
  "msg/DetectedObjectArray.msg"
  "msg/TrackedTarget.msg"
  "msg/TrackedTargetArray.msg"
  DEPENDENCIES builtin_interfaces geometry_msgs std_msgs
)

ament_export_dependencies(rosidl_default_runtime)
ament_package()
