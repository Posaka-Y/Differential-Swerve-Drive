"""Publish planar wheel locations in the vehicle frame (+X forward, +Y left)."""
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    # All origins lie in the base_link XY plane. Axes stay parallel to base_link.
    # Driving pivots: (forward, left) = (-CAD y, CAD x), relative to their centroid.
    # Passive wheels: measured layout conventions in ODOMETRY_GEOMETRY.md.
    positions = {
        'drive_wheel_front_right_xy': (0.134986, -0.233802),
        'drive_wheel_front_left_xy': (0.134985, 0.233803),
        'drive_wheel_rear_xy': (-0.269972, 0.000001),
        'odom_wheel_j4_xy': (0.200, 0.0),
        'odom_wheel_j5_xy': (0.193, -0.080),
        'odom_wheel_j6_xy': (0.193, 0.080),
    }
    return LaunchDescription([
        Node(package='tf2_ros', executable='static_transform_publisher',
             name=f'{child}_tf',
             arguments=['--frame-id', 'base_link', '--child-frame-id', child,
                        '--x', str(x), '--y', str(y), '--z', '0'])
        for child, (x, y) in positions.items()
    ])
