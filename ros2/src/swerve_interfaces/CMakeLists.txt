cmake_minimum_required(VERSION 3.16)
project(swerve_interfaces)
find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(nav_msgs REQUIRED)
find_package(builtin_interfaces REQUIRED)
find_package(std_msgs REQUIRED)
rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/WheelOdometryState.msg"
  "msg/LocalizationStatus.msg"
  "srv/SetOrigin.srv"
  "srv/Mark.srv"
  DEPENDENCIES nav_msgs builtin_interfaces std_msgs)
ament_export_dependencies(rosidl_default_runtime)
ament_package()
