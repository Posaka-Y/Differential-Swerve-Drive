"""ROS 2 Jazzy cross-tape measurement. Sensor-only unless explicitly enabled."""

import os
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from launch.actions import (
    DeclareLaunchArgument,
    ExecuteProcess,
    OpaqueFunction,
    Shutdown,
)
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

from launch import LaunchDescription


def build(context):
    def arg(key):
        return LaunchConfiguration(key).perform(context)

    execute = arg("execute") == "true"
    root = Path(arg("robot_root")).expanduser().resolve()
    run_id = datetime.now().strftime("cross-cycle-%Y%m%d-%H%M%S-") + uuid4().hex[:8]
    folder = root / ".local/firmware/tests" / run_id
    actions = []

    def node(name, **params):
        actions.append(
            Node(
                package="dsd_ros2",
                executable="dsd_" + name,
                parameters=[params],
                output="screen",
                on_exit=Shutdown(reason=name + " ended"),
            )
        )

    if arg("start_urg") == "true":
        # The installed mini PC driver uses a separate Pixi ROS environment.
        ros = root / ".local/ros2"
        env = {
            k: v
            for k, v in os.environ.items()
            if k
            not in (
                "AMENT_PREFIX_PATH",
                "PYTHONPATH",
                "LD_LIBRARY_PATH",
                "CMAKE_PREFIX_PATH",
                "COLCON_PREFIX_PATH",
            )
        }
        driver = ros / "ws/install/urg_node2/lib/urg_node2/urg_node2_node"
        actions.append(
            ExecuteProcess(
                cmd=[
                    str(ros / "run"),
                    str(driver),
                    "--ros-args",
                    "-r",
                    "__node:=dsd_trial_urg",
                    "-p",
                    "serial_port:=/dev/dsd-lidar",
                    "-p",
                    "frame_id:=lidar_link",
                    "-p",
                    "angle_min:=-2.356194490192345",
                    "-p",
                    "angle_max:=2.356194490192345",
                ],
                env=env,
                output="screen",
                on_exit=Shutdown(reason="LiDAR exited"),
            )
        )
    if arg("start_camera") == "true":
        node(
            "camera",
            source="v4l2",
            device="/dev/dsd-camera",
            mode="calib",
            publish_compressed=True,
            compressed_every_n=1,
            jpeg_quality=90,
            auto_exposure=True,
            auto_wb=True,
        )
    node("tape", tape_width_mm=12.0)
    node("trial_recorder", folder=str(folder), execute=execute, activate_urg=arg("start_urg") == "true")
    if execute:
        node("roundtrip", run_id=run_id, port="/dev/dsd-central", transport="serial")
    return actions


def generate_launch_description():
    return LaunchDescription(
        [
            DeclareLaunchArgument(
                "robot_root", default_value=str(Path.home() / "Desktop/Differential-Swerve-Drive")
            ),
            DeclareLaunchArgument("execute", default_value="false", choices=["true", "false"]),
            DeclareLaunchArgument("start_urg", default_value="true", choices=["true", "false"]),
            DeclareLaunchArgument("start_camera", default_value="true", choices=["true", "false"]),
            OpaqueFunction(function=build),
        ]
    )
