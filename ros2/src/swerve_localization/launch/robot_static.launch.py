"""Publish the sensor mount and the adapter to the original CAD root."""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    axes = ('x', 'y', 'z', 'roll', 'pitch', 'yaw')
    laser_arguments = [
        value for axis in axes for value in (f'--{axis}', LaunchConfiguration(f'laser_{axis}'))
    ]
    return LaunchDescription([
        *[DeclareLaunchArgument(
            f'laser_{axis}', description=f'Laser mount {axis} relative to the vehicle center (m or rad)'
        ) for axis in axes],
        Node(
            package='tf2_ros',
            executable='static_transform_publisher',
            name='vehicle_laser_tf',
            arguments=[*laser_arguments, '--frame-id', 'base_link', '--child-frame-id', 'laser'],
        ),
        Node(
            package='tf2_ros',
            executable='static_transform_publisher',
            name='vehicle_urdf_root_tf',
            # Inverse of the CAD root -> body_center translation in ROBOT_TRANSFORMS.md.
            arguments=['--x', '0.162025', '--y', '0.093545', '--z', '0.055000',
                       '--frame-id', 'base_link', '--child-frame-id', 'urdf_base_link'],
        ),
    ])
