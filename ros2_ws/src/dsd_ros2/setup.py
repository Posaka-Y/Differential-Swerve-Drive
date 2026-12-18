from setuptools import setup

nodes = ("central_bridge", "teleop", "planner", "localization", "perception")
setup(
    name="dsd_ros2",
    version="0.1.0",
    packages=["dsd_ros2"],
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/dsd_ros2"]),
        ("share/dsd_ros2", ["package.xml"]),
        ("share/dsd_ros2/launch", ["launch/robot.launch.py"]),
    ],
    install_requires=["setuptools"],
    entry_points={"console_scripts": [f"dsd_{n} = dsd_ros2.{n}_node:main" for n in nodes]},
)
