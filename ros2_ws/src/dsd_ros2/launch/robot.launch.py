import math
from pathlib import Path

from launch.actions import (
    DeclareLaunchArgument,
    ExecuteProcess,
    IncludeLaunchDescription,
    OpaqueFunction,
)
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare

from dsd_ros2.bag_profiles import BAG_PROFILES, bag_record_cmd
from launch import LaunchDescription


def robot(context):
    def arg(key):
        return LaunchConfiguration(key).perform(context)

    def node(name, **params):
        return Node(
            package="dsd_ros2",
            executable="dsd_" + name,
            parameters=[params_file, params],
            output="screen",
        )

    sim = arg("sim") == "true"
    params_file = Path(
        arg("params_file")
        or Path(__file__).resolve().parents[1] / "config" / ("sim.yaml" if sim else "field.yaml")
    ).expanduser()
    if not params_file.is_file():
        raise FileNotFoundError(params_file)
    mode = arg("mode")
    multi = arg("multi_preset")
    if multi and (mode != "trial" or arg("trial_config")):
        raise ValueError("multi_preset requires trial and no separate trial_config")
    if arg("capture_mode")=="burst" and not arg("fullrate_dir"):
        raise ValueError("burst requires fullrate_dir")
    route = arg("route")
    use_mission = arg("use_mission") == "true"
    autonomous = mode == "trial" or (mode == "field" and (bool(route) or use_mission))
    ground = autonomous and not sim
    cached = arg("use_polarity_cache") == "true" or ground
    if cached and not ground and (sim or mode != "teleop"):
        raise ValueError("use_polarity_cache requires a hardware trial or teleop")
    auto = arg("sim_auto_run") == "true"
    if auto and (not sim or mode != "probe" or arg("gamepad") == "true"):
        raise ValueError("sim_auto_run requires simulated probe without gamepad")
    from dsd_ros2.trajectory import TRENCH_ROUTES, field_home, parse_trench_caps
    trench = route in TRENCH_ROUTES
    if trench and float(arg("trench_speed")) not in TRENCH_ROUTES[route].allowed_speeds:
        raise ValueError(f"invalid trench_speed for {route}")
    if (trench or route == "return_home") and (multi or arg("trial_config") or use_mission):
        raise ValueError("trench route must be the sole route")
    if mode != "field" and (use_mission or (route and not (mode == "trial" and trench))):
        raise ValueError("route/use_mission require mode:=field")
    source = ("mission" if route or use_mission else "auto_exclusive") if mode == "field" else mode
    # Launch owns the RUN issuer and transport, even with a custom profile.
    planner = {"control_source": "mission" if use_mission else "standalone"}
    if not use_mission:
        planner["route"] = ParameterValue(route, value_type=str)
        if route == "return_home":
            planner.update(team=arg("team"), soft_map_correction=arg("soft_map_correction") == "true")
        if trench:
            planner.update(team=arg("team"), trench_speed=float(arg("trench_speed")),
                           soft_map_correction=arg("soft_map_correction") == "true",
                           use_map_localization=arg("use_map_localization") == "true",
                           start_yaw_deg=float(arg("start_yaw_deg")))
            for key in ("start_x_m", "start_y_m"):
                if arg(key):
                    planner[key] = float(arg(key))
    # Upper body on its own DM-USB2FDCAN link (2026-12-19): the central no longer gets upper
    # goals, and teleop withholds R1 until the upper_dm node reports drive_ok.
    upper_dm = arg("use_upper_dm") == "true"
    if upper_dm and mode == "inspect":
        raise ValueError("inspect is read-only")
    if upper_dm and sim:
        # The real upper adapter must never follow a simulated central's Ready/power state.
        raise RuntimeError("use_upper_dm:=true requires sim:=false (real central)")
    localization = {}
    margin = mode == "field" and route in ("trench_four_smooth", "trench_four_fast", "return_home")
    caps = arg("trench_caps")
    corridor = arg("trench_corridor")
    parse_trench_caps(caps, corridor=corridor, enabled=ground and margin and trench and arg("team") == "blue"
                      and arg("trench_speed") == "2.0")
    planner["trench_corridor"] = ParameterValue(corridor, value_type=str)
    planner["trench_caps"] = ParameterValue(caps, value_type=str)
    if margin:
        planner["field_margin"] = True
    if route == "return_home" and (arg("start_x_m") or arg("start_y_m")):
        if not (arg("start_x_m") and arg("start_y_m")):
            raise ValueError("return_home needs both starting coordinates")
        localization.update(init_x=float(arg("start_x_m")), init_y=float(arg("start_y_m")),
                            init_yaw=math.radians(float(arg("start_yaw_deg"))))

    if trench and arg("use_field_map") == "true":
        default_x = 6.612 if arg("team") == "blue" else 0.388
        if margin:
            default_x = field_home(arg("team")).real
        localization.update(
            init_x=float(arg("start_x_m")) if arg("start_x_m") else default_x,
            init_y=float(arg("start_y_m")) if arg("start_y_m") else 3.462,
            init_yaw=math.radians(float(arg("start_yaw_deg"))),
        )
    actions = [
        node("central_bridge", transport="pipe" if sim else "serial", port=arg("port"),
             capture_mode=arg("capture_mode"),
             fullrate_dir=ParameterValue(arg("fullrate_dir"), value_type=str),
             sim_auto_run=auto, use_polarity_cache=cached,
             forward_upper_goal=not upper_dm, require_upper_drive_ok=upper_dm,
             control_source="auto_exclusive" if mode == "inspect" else source,
             ob_mode=ParameterValue("inspect" if mode == "inspect" else "off", value_type=str)),
        node("localization", **localization),
        node("lidar_detector"),
        node("world_model"),
    ]
    if arg("use_field_map") == "true":
        actions.append(node("field_map"))
    if mode == "field":
        actions.append(node("planner", ground_trial=ground, planner_mode=arg("planner_mode"), **planner))
    elif mode == "probe":
        actions.append(node("polarity_probe", sim_auto_run=auto, simulated=sim))
    elif multi:
        actions.append(node("trial", ground_trial=ground, multi_preset=multi, require_peers=not sim))
    elif trench:
        actions.append(node("trial", ground_trial=ground, route=route, team=arg("team"),
                            trench_speed=float(arg("trench_speed"))))
    elif mode == "trial":
        config = Path(arg("trial_config") or Path(__file__).resolve().parents[1]
                      / "config/trials/hold.yaml").expanduser().resolve(strict=True)
        from dsd_ros2.trial_scenarios import load_scenario
        load_scenario(config)
        actions.append(node("trial", ground_trial=ground, trial_config=str(config)))
    if use_mission:
        actions.append(
            node(
                "mission",
                ground_trial=ground,
                team_color=arg("team_color"),
                **({"route": route} if route else {}),
            )
        )
    if arg("use_rsp") == "true":
        urdf = Path(arg("urdf_path")).expanduser()
        if urdf.is_file():
            description = ParameterValue(urdf.read_text(encoding="utf-8"), value_type=str)
            actions.append(
                Node(
                    package="robot_state_publisher",
                    executable="robot_state_publisher",
                    parameters=[{"robot_description": description}],
                    output="screen",
                )
            )
    if arg("use_monitor") == "true" or arg("use_monitor_api") == "true":
        actions.append(node("monitor_api", host=arg("monitor_host"), port=int(arg("monitor_port"))))
    if upper_dm:
        actions.append(node("upper_dm", sdk_path=arg("upper_sdk"), uid_dir=arg("upper_uid_dir")))
    if mode != "inspect" and arg("external_pad") != "true" and (not sim or arg("gamepad") == "true"):
        actions.append(node("teleop", multi_trial=ground or bool(multi) or (mode == "trial" and trench), manual=mode not in ("trial", "probe") and not route and not use_mission, require_upper_drive_ok=upper_dm, max_v_mps=float(arg("teleop_max_v_mps")), max_omega_rad_s=float(arg("teleop_max_omega_rad_s"))))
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
            ("use_polarity_cache", "false"),
            ("sim_auto_run", "false"),
            ("use_urg", "false"),
            ("use_camera", "false"),
            ("use_mission", "false"),
            ("use_monitor", "false"),
            ("use_rsp", "false"),
            ("use_monitor_api", "false"),
            ("gamepad", "false"),
            ("external_pad", "false"),
            ("record_bag", "false"),
            ("use_upper_dm", "false"),
        ]
    ]
    return LaunchDescription(
        flags
        + [
            DeclareLaunchArgument("mode", default_value="field", choices=["field", "trial", "teleop", "inspect", "probe"]),
            DeclareLaunchArgument("multi_preset", default_value="", choices=["","hold","repeat30","speeds","all"]),
            DeclareLaunchArgument("capture_mode", default_value="full", choices=["full","burst"]),
            DeclareLaunchArgument("fullrate_dir", default_value=""),
            DeclareLaunchArgument("teleop_max_v_mps", default_value="1.0"),
            DeclareLaunchArgument("teleop_max_omega_rad_s", default_value="1.0"),
            DeclareLaunchArgument("trial_config", default_value=""),
            DeclareLaunchArgument("params_file", default_value=""),
            DeclareLaunchArgument("urdf_path", default_value=""),
            DeclareLaunchArgument("port", default_value="/dev/dsd-central"),
            # Git-external paths on the mini PC (DM SDK library, upper SWD enrollment with uid.bin).
            DeclareLaunchArgument("upper_sdk", default_value=""),
            DeclareLaunchArgument("upper_uid_dir", default_value=""),
            DeclareLaunchArgument("camera_device", default_value="/dev/video0"),
            DeclareLaunchArgument("camera_mode", default_value="track", choices=["track", "calib"]),
            DeclareLaunchArgument("team", default_value="blue", choices=["blue", "red"]),
            DeclareLaunchArgument("soft_map_correction", default_value="true", choices=["true", "false"]),
            DeclareLaunchArgument("use_map_localization", default_value="false", choices=["true", "false"]),
            DeclareLaunchArgument("start_yaw_deg", default_value="0.0",
                                  description="Initial map heading in degrees (east 0, north 90)"),
            DeclareLaunchArgument("start_x_m", default_value="", description="Map X, defaults to team home"),
            DeclareLaunchArgument("start_y_m", default_value="", description="Map Y, defaults to team home"),
            DeclareLaunchArgument("trench_corridor", default_value="standard", choices=["standard", "gentle"]),
            DeclareLaunchArgument("trench_caps", default_value="1.00"),
            DeclareLaunchArgument("trench_speed", default_value="0.5", choices=["0.5", "1.0", "1.5", "2.0", "3.0"]),
            DeclareLaunchArgument("use_field_map", default_value="false", choices=["true", "false"]),
            DeclareLaunchArgument("team_color", default_value="red", choices=["red", "blue"]),
            DeclareLaunchArgument("monitor_host", default_value="127.0.0.1"),
            DeclareLaunchArgument("monitor_port", default_value="8780"),
            DeclareLaunchArgument("planner_mode", default_value="feedforward", choices=["feedforward", "mpc"]),
            DeclareLaunchArgument("bag_profile", default_value="off", choices=sorted(BAG_PROFILES)),
            DeclareLaunchArgument(
                "route",
                default_value="",
                choices=["", "straight", "figure8", "axis_cycle", "trench_cycle", "trench_smooth", "trench_four_smooth", "trench_four_fast", "return_home"],
            ),
            OpaqueFunction(function=robot),
        ]
    )
