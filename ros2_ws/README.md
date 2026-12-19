# DSD ROS 2 Jazzy

One bridge owns USB or the SIL pipe. Central retains motion authority, trajectory tracking and the 150 ms input watchdog. The bridge uses the repository's Python modules directly. Keep the matching checkout on `PYTHONPATH` in every terminal.

## 十字テープ往復の標準起動（Jazzy）

mini PC で本リポジトリのルートから実行する。必要なパッケージは rosbag2_py、MCAP、OpenCV、evdev、pyserial と既設の Hokuyo 用 Pixi 環境。実機での走行前にセンサー収録と再読込を確認する。

```bash
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=105 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export PYTHONPATH="$PWD:${PYTHONPATH:-}"
(cd ros2_ws && colcon build --packages-select dsd_msgs dsd_ros2)
source ros2_ws/install/setup.bash
ros2 launch dsd_ros2 roundtrip.launch.py
```

既定はカメラとLiDARのみ。十字を確認して静止比較し、MCAPを閉じて再読込する。出力は `~/Desktop/Differential-Swerve-Drive/.local/firmware/tests/cross-cycle-*/` の `bag/`、`bag_check.json`、`score.json`。別の保存先とドライバ配置を使う場合は `robot_root:=...` を指定する。別プロセスで同じセンサーやUSBを開かない。

実機走行時は[経路・停止手段・校正の確認](../docs/testing/V3_CROSS_CYCLE.md)を済ませてから `ros2 launch dsd_ros2 roundtrip.launch.py execute:=true`。中央USBはROS 2ブリッジだけが所有する。操作は現地の中立Options 1回、案内後に中立でR1を保持。0.8 m前進・静止・自動後退。○またはR1解放で中止。停止時の新しい中央OFFと3輪の出力許可解除を確認してから採点する。LiDAR・カメラは評価用。従来の直接USB入口とは併用しない。

## OB manual demo

From the repository root run `bash tools/linux/ob_demo.sh sim` for a simulated rehearsal. The default `bash tools/linux/ob_demo.sh` on the mini PC inspects the central and the separate J301 adapter with motor power isolated. A later inspection after the 180-second test failed on 106 cumulative odometry transmit drops. Motor power remains disconnected. No physical motion was tested. See the [operator guide](../docs/software/OB_DEMO_HANDOFF.md) and [rotation trial](../docs/testing/V3_ROTATION_TRIAL.md).

## Offline test from the repository root

```bash
cmake -S central_firmware -B central_firmware/build/host
cmake --build central_firmware/build/host -j4
PYTHONPATH=.:ros2_ws/src/dsd_ros2 bash simulation/isaac_sim/run_ros2.sh --python \
  -m unittest discover -s ros2_ws/src/dsd_ros2/test -v
```

Tests use localhost DDS and respect ROS_DOMAIN_ID (defaults 96 or 97). To run individual nodes, replace the unittest command after `--python` with e.g. `-m dsd_ros2.central_bridge_node --ros-args -p transport:=pipe`. In `--stepped` SIL each TIME_SYNC advances 10 ms and replies after telemetry. The first exchange anchors ROS stamps. Normal pipe mode runs in real time. SIL uses ideal odometry from the asymmetric plant, initial steering 90°, ideal upper position feedback and simulated limit switches. Battery readings are placeholders and the IMU supplies yaw rate only.

## Mini PC from the repository root

```bash
source /opt/ros/jazzy/setup.bash
export PYTHONPATH="$PWD:${PYTHONPATH:-}"
cd ros2_ws
rosdep install --from-paths src --ignore-src -y
colcon build --packages-select dsd_msgs dsd_ros2
source install/setup.bash
ros2 launch dsd_ros2 robot.launch.py sim:=true bag_profile:=off
```

- SIL needs the host build above. Add `gamepad:=true` for DualSense. The default route is manual. Selecting `route:=straight|figure8|axis_cycle` schedules one run per newly armed epoch. Only the offline test supplies synthetic deadman samples.
- Hardware requires matching host-bin/3 firmware and a verified persistent USB path. Set `sim:=false port:=/dev/serial/by-id/…`. HELLO role 0 requests binding. Central replies with role 1, matching constants hash and nonzero boot ID, and reports each new control epoch via HELLO. Check `/diagnostics` before operation. `/central/state` carries [Central µs, epoch, state, applied chunk, ROS ns, boot ID] from the odom sample.
- Options edge while neutral requests ARM. Hold R1 from neutral for motion. Circle stops. L1 while stationary uses left stick up/left for +Z/+R and Cross for grip toggle after homing. Release and center before driving. Disconnect stops and requires a fresh bridge and controller session. Use only one input source. The alternative stamped `base_link` twist input represents asserted R1. Raw teleop and trajectory topics carry exact payloads without the wire envelope.
- For `use_urg:=true`, source the mini PC's `urg_node2_nl` overlay with `usb_view.launch.py`. Set its serial YAML frame to `lidar_link` and use native inverted angles on best-effort `/scan`. Verify the provisional [mount](../docs/control/ROBOT_TRANSFORMS.md) on hardware. An axis-aligned transient-local `/map` initially aligned with odom enables scan matching. Without a map, shadow pose follows odom. Only `publish_tf:=true` on localization enables matched map TF.
- Run `ros2 launch foxglove_bridge foxglove_bridge_launch.xml` and connect Foxglove Studio to `ws://localhost:8765` on the same host. Use fixed frame `odom` and show TF, `/viz/perception_markers`, `/localization/pose` and `/camera/image_raw/compressed`.
- For camera perception, pass `use_camera:=true camera_mode:=track` (`1344x760@30fps`; use `calib` for `2688x1520@15fps`). Camera intrinsics/extrinsics live in `config/camera_calibration.json` (independent of STM32 `CONSTANTS_HASH`).
- With rosbag2 MCAP installed, never use `-a` with raw camera topics. Choose `bag_profile:=control` (default safe telemetry/scan/detections, no camera images), `bag_profile:=vision` (adds `/camera/image_raw/compressed` + `/camera/camera_info`), or `bag_profile:=calib` (short static calibration only). Replay in a separate domain with hardware disconnected, e.g. `ROS_DOMAIN_ID=98 ros2 bag play BAG --clock --topics /odom /tf /tf_static /scan /joint_states /imu/data_raw /diagnostics`. Keep `/cmd/*` topics out of replay.
- Full node/topic/QoS/TF specification: [docs/communication/ROS2_NODE_CONTRACT_V3.md](../docs/communication/ROS2_NODE_CONTRACT_V3.md).

## LED F303 Christmas theme

With the existing bridge running in the same ROS domain, use one of these commands.

```bash
ros2 param set /dsd_central_bridge led_christmas true
ros2 param set /dsd_central_bridge led_christmas false
```

Default off. No ARM or gamepad input is needed. The bridge refreshes the request every 200 ms. Check `led_fresh=1`, a progressing `led_seq`, `led_requested` and `led_theme` in `/diagnostics`. The latter confirms the F303's setting. The underlying `led_display` still reports the base state. Warnings and events retain priority. See the [LED contract](../docs/communication/LED_STATUS_V1.md) and [field notes](../docs/software/MINIPC_FIRMWARE_HANDOFF.md#led-theme).
