from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, IncludeLaunchDescription, OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare

from dsd_ros2.bag_profiles import BAG_PROFILES, bag_record_cmd


def robot(context):
    def arg(key):
        return LaunchConfiguration(key).perform(context)

    def node(name, **params):
        return Node(package="dsd_ros2", executable="dsd_" + name, parameters=[params], output="screen")

    sim = arg("sim") == "true"
    route = arg("route")
    use_mission = arg("use_mission") == "true"
    if use_mission and route:
        raise ValueError("use_mission:=true cannot run alongside planner route:=... (single RUN_TRAJ issuer)")
    actions = [
        node("central_bridge", transport="pipe" if sim else "serial", port=arg("port")),
        node("planner", **({"route": route} if route else {})),
        node("localization", publish_tf=False),
        node("lidar_detector"),
        node("world_model"),
    ]
    if use_mission:
        actions.append(node("mission", team_color=arg("team_color")))
    if arg("use_monitor_api") == "true":
        actions.append(node("monitor_api", host=arg("monitor_host"), port=int(arg("monitor_port"))))
    if not sim or arg("gamepad") == "true":
        actions.append(node("teleop", manual=not route and not use_mission))
    if arg("use_urg") == "true":
        usb = PathJoinSubstitution([FindPackageShare("urg_node2_nl"), "launch", "usb_view.launch.py"])
        actions.append(IncludeLaunchDescription(PythonLaunchDescriptionSource(usb)))
    if arg("use_camera") == "true":
        actions.append(
            node(
                "camera",
                mode=arg("camera_mode"),
                device=arg("camera_device"),
                source="synthetic" if sim else "v4l2",
            )
        )
        actions.append(node("camera_detector"))
    profile = arg("bag_profile")
    if profile == "off" and arg("record_bag") == "true":
        profile = "control"
    bag_cmd = bag_record_cmd(profile)
    if bag_cmd:
        actions.append(ExecuteProcess(cmd=bag_cmd))
    return actions


def generate_launch_description():
    flags = [
        DeclareLaunchArgument(k, default_value=v, choices=["true", "false"])
        for k, v in [
            ("sim", "true"),
            ("use_urg", "false"),
            ("use_camera", "false"),
            ("use_mission", "false"),
            ("use_monitor_api", "false"),
            ("gamepad", "false"),
            ("record_bag", "false"),
        ]
    ]
    return LaunchDescription(
        flags
        + [
            DeclareLaunchArgument("port", default_value="/dev/dsd-central"),
            DeclareLaunchArgument("camera_device", default_value="/dev/video0"),
            DeclareLaunchArgument("camera_mode", default_value="track", choices=["track", "calib"]),
            DeclareLaunchArgument("team_color", default_value="red", choices=["red", "blue"]),
            DeclareLaunchArgument("monitor_host", default_value="127.0.0.1"),
            DeclareLaunchArgument("monitor_port", default_value="8780"),
            DeclareLaunchArgument("bag_profile", default_value="off", choices=sorted(BAG_PROFILES)),
            DeclareLaunchArgument(
                "route", default_value="", choices=["", "straight", "figure8", "axis_cycle"]
            ),
            OpaqueFunction(function=robot),
        ]
    )
