from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, IncludeLaunchDescription, OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def robot(context):
    def arg(key):
        return LaunchConfiguration(key).perform(context)

    def node(name, **params):
        return Node(package="dsd_ros2", executable="dsd_" + name, parameters=[params], output="screen")

    sim = arg("sim") == "true"
    route = arg("route")
    actions = [
        node("central_bridge", transport="pipe" if sim else "serial", port=arg("port")),
        node("planner", **({"route": route} if route else {})),
        node("localization", publish_tf=False),
        node("perception"),
    ]
    if not sim or arg("gamepad") == "true":
        actions.append(node("teleop", manual=not route))
    if arg("use_urg") == "true":
        usb = PathJoinSubstitution([FindPackageShare("urg_node2_nl"), "launch", "usb_view.launch.py"])
        actions.append(IncludeLaunchDescription(PythonLaunchDescriptionSource(usb)))
    if arg("record_bag") == "true":
        actions.append(ExecuteProcess(cmd=["ros2", "bag", "record", "-s", "mcap", "-a"]))
    return actions


def generate_launch_description():
    flags = [
        DeclareLaunchArgument(k, default_value=v, choices=["true", "false"])
        for k, v in [("sim", "true"), ("use_urg", "false"), ("gamepad", "false"), ("record_bag", "false")]
    ]
    return LaunchDescription(
        flags
        + [
            DeclareLaunchArgument("port", default_value="/dev/dsd-central"),
            DeclareLaunchArgument(
                "route", default_value="", choices=["", "straight", "figure8", "axis_cycle"]
            ),
            OpaqueFunction(function=robot),
        ]
    )
