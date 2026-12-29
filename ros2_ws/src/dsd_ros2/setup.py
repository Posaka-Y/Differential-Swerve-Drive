from glob import glob
from setuptools import setup

nodes = (
    "central_bridge",
    "polarity_probe",
    "teleop",
    "planner",
    "field_map",
    "localization",
    "perception",
    "camera",
    "lidar_detector",
    "camera_detector",
    "world_model",
    "mission",
    "monitor_api",
    "upper_dm",
)
setup(
    name="dsd_ros2",
    version="0.1.0",
    packages=["dsd_ros2"],
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/dsd_ros2"]),
        ("share/dsd_ros2", ["package.xml"]),
        ("share/dsd_ros2/config", ["config/sim.yaml", "config/field.yaml"]),
        ("share/dsd_ros2/config/trials", glob("config/trials/*.yaml")),
        ("share/dsd_ros2/launch", ["launch/robot.launch.py"]),
    ],
    install_requires=["setuptools", "PyYAML"],
    entry_points={"console_scripts": [f"dsd_{n} = dsd_ros2.{n}_node:main" for n in nodes]
                  + ["dsd_trial = dsd_ros2.trial_runner_node:main"]},
)
