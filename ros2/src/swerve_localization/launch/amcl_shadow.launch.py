"""Compare Nav2 AMCL poses against the existing estimator without publishing TF."""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('map_file', description='Occupancy map YAML in course coordinates'),
        DeclareLaunchArgument('scan_topic', default_value='/scan'),
        DeclareLaunchArgument('update_min_d', default_value='0.25'),
        DeclareLaunchArgument('update_min_a', default_value='0.2'),
        Node(
            package='nav2_map_server', executable='map_server', name='map_server', output='screen',
            parameters=[{'yaml_filename': LaunchConfiguration('map_file'), 'frame_id': 'course'}],
        ),
        Node(
            package='nav2_amcl', executable='amcl', name='amcl', output='screen',
            remappings=[('amcl_pose', '/localization/amcl_pose')],
            parameters=[{
                'global_frame_id': 'course',
                'odom_frame_id': 'odom',
                'base_frame_id': 'base_link',
                'scan_topic': LaunchConfiguration('scan_topic'),
                'laser_model_type': 'likelihood_field',
                'robot_model_type': 'nav2_amcl::OmniMotionModel',
                'tf_broadcast': False,
                'update_min_d': ParameterValue(LaunchConfiguration('update_min_d'), value_type=float),
                'update_min_a': ParameterValue(LaunchConfiguration('update_min_a'), value_type=float),
                'set_initial_pose': False,
                'always_reset_initial_pose': True,
            }],
        ),
        Node(
            package='nav2_lifecycle_manager', executable='lifecycle_manager',
            name='lifecycle_manager_amcl_shadow', output='screen',
            parameters=[{'autostart': True, 'node_names': ['map_server', 'amcl']}],
        ),
    ])
