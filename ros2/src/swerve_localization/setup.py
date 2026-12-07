from setuptools import setup

setup(
    name='swerve_localization', version='0.1.0',
    packages=['swerve_localization'],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/swerve_localization']),
        ('share/swerve_localization', ['package.xml', 'config/course.example.json']),
        ('share/swerve_localization/launch', [
            'launch/amcl_shadow.launch.py', 'launch/course_shadow.launch.py', 'launch/robot_static.launch.py',
            'launch/wheel_positions.launch.py',
        ]),
    ],
    install_requires=['setuptools', 'numpy'],
    entry_points={'console_scripts': [
        'course_localizer = swerve_localization.node:main',
        'swerve_odom_bridge = swerve_localization.odom_bridge:main',
    ]},
)
