"""Launch the course estimator in a ROS graph without drive authority."""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('course_file'),
        DeclareLaunchArgument('laser_extrinsics', description='Measured [x_m,y_m,yaw_rad]'),
        DeclareLaunchArgument('odom_input', default_value='metadata'),
        DeclareLaunchArgument('require_odom_meta', default_value='true'),
        DeclareLaunchArgument('use_sim_time', default_value='false'),
        Node(
            package='swerve_localization',
            executable='course_localizer',
            output='screen',
            parameters=[{
                'course_file': LaunchConfiguration('course_file'),
                'laser_extrinsics': LaunchConfiguration('laser_extrinsics'),
                'odom_input': LaunchConfiguration('odom_input'),
                'require_odom_meta': ParameterValue(LaunchConfiguration('require_odom_meta'), value_type=bool),
                'use_sim_time': ParameterValue(LaunchConfiguration('use_sim_time'), value_type=bool),
                'publish_tf': False,
            }],
        ),
    ])
