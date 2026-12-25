# DSD ROS 2 Jazzy

One bridge owns USB or the SIL pipe. Central retains motion authority, trajectory tracking and the 150 ms input watchdog. The bridge uses the repository's Python modules directly. Keep the matching checkout on `PYTHONPATH` in every terminal.

## Host layers

1. **Transport** — `CentralBridge` owns USB or pipe framing, time sync and 1 kHz capture. `bridge_telemetry.py` publishes the existing topics. Command payloads retain their `ByteMultiArray` layout.
2. **Session** — `bridge_policy.py` arbitrates command sources, OB restrictions and current-epoch ACKs. `PolaritySession` handles verified cache loading, spin verification, return and final SET. `SessionNode` binds field and trial motion to the local ARM, neutral heartbeat and fresh feedback.
3. **Motion** — `trajectory.py` supplies routes and `chunk()`. Planner runs feed-forward or MPC. Hardware mission mode sees Ready on `/session/motion_state` only after calibration and retains its existing fresh mission start event.
4. **Evaluation** — TrialRunner sequences scenarios and multi-trials, evaluates hold windows and tracking quality, and publishes `/trial/status`.

## OB manual demo

From the repository root run `bash tools/linux/ob_demo.sh sim` for a simulated rehearsal. The default `bash tools/linux/ob_demo.sh` on the mini PC inspects the central and the separate J301 adapter with motor power isolated. A later inspection after the 180-second test failed on 106 cumulative odometry transmit drops. Motor power remains disconnected. No physical motion was tested. See the [operator guide](../docs/software/OB_DEMO_HANDOFF.md) and [rotation trial](../docs/testing/V3_ROTATION_TRIAL.md).

## Offline test from the repository root

```bash
cmake -S central_firmware -B central_firmware/build/host
cmake --build central_firmware/build/host -j4
PYTHONPATH=.:ros2_ws/src/dsd_ros2 bash simulation/isaac_sim/run_ros2.sh --python \
  -m unittest discover -s ros2_ws/src/dsd_ros2/test -v
```

The test uses domain 97 and localhost DDS. To run individual nodes, replace the unittest command after `--python` with e.g. `-m dsd_ros2.central_bridge_node --ros-args -p transport:=pipe`. In `--stepped` SIL each TIME_SYNC advances 10 ms and replies after telemetry. The first exchange anchors ROS stamps. Normal pipe mode runs in real time. SIL uses ideal odometry from the asymmetric plant, initial steering 90°, ideal upper position feedback and simulated limit switches. Battery readings are placeholders and the IMU supplies yaw rate only.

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

- SIL needs the host build above. Add `gamepad:=true` for DualSense. The default route is manual. Selecting `route:=straight|figure8|axis_cycle|trench_cycle` schedules one run per newly armed epoch. Only the offline test supplies synthetic deadman samples.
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

## Drive model in pipe SIL

The default `sil_bridge_cli` uses the canonical V3 drive library for all three wheels. Each simulated drive receives 5 ms CAN segments, calls `drive_tick` at 1 kHz and returns quantized speed and signed current commands. The simplified motor load includes static friction and delay. Ground contact is a tangent projection, so successful probes do not validate real traction. The historical dev16 controller remains in `swerve_sil` for comparison. See the [offline comparison](../output/sim-review/r6-onset-20261221/README.md).

## Trench cycle

For a simulated trial with a local gamepad, use the following launch arguments.

```sh
ros2 launch dsd_ros2 robot.launch.py sim:=true gamepad:=true mode:=trial \
  route:=trench_cycle team:=blue trench_speed:=0.5 use_field_map:=true
```

Align base_link +X with field +X for both teams. The initial robot centre is
(6.320, 3.462) m for blue or (0.680, 3.462) m for red. The route is relative
to that pose. It follows the home aisle to y=2.481, enters to x=3.500,
retraces to the aisle, repeats at y=4.443 and returns home. Each quintic
leg ends at rest. Holds are 0.4 s at corners and 1 s at both trench endpoints
and home. Peak speeds 0.5 (default), 1.0 and 1.5 m/s give cycles of 61.615,
33.108 and 24.753 s excluding calibration. Only 0.5 and 1.0 have closed-loop
SIL coverage. The nominal 81 mm clearance assumes a 400 mm radius and
exact placement. Check the actual footprint and starting alignment separately.

For hardware `mode:=field route:=trench_cycle use_field_map:=true` and
`mode:=trial route:=trench_cycle`, one neutral Options press starts the
ground procedure and route. Both preserve the pre-probe pose. Field mode
anchors the relative path using the first healthy, timestamp-matched
`/localization/pose`, status and odometry estimate. Planner applies bounded
`corrected_transform` updates at the commanded point. It uses odometry
until a full estimate is available and stops if that estimate is lost.
Omit `multi_preset`, `trial_config` and mission mode for this route.

Optional `use_field_map:=true` publishes the checkout's static USDA timber
map on latched `/map` at 15 mm resolution. This does not set the initial
map-to-odom transform or provide obstacle avoidance.

## Motor recording

See [canonical 1 kHz recording](../docs/testing/V3_FULLRATE_CANONICAL.md) for the R10/R4 raw USB sidecar, 50 Hz diagnostics, and R11/R5 command alignment and MCAP export.

For the dedicated supervised multi-condition trial, use `mode:=trial` with `multi_preset:=hold|repeat30|speeds|all` (select one, omit trial_config). One fresh neutral Options starts the entire series. No physical R1 is required for this explicit profile. The robot resumes after each measured dwell. Circle, extra input or loss of the pad stops it. The existing manual and lifted-trial deadman controls are unchanged.

## V3 wheel polarity

After the return turn, the probe commands zero for at least 400 ms. It then
requires 100 ms of consecutive Ready reports with all three wheel speeds at
or below 3 rpm in magnitude. A speed rebound restarts only the 100 ms hold.
Loss of Ready or a heading error over 3 degrees after the initial wait aborts
the probe, as does reaching 1.2 s from the start of settling without success.

Use `mode:=probe sim:=true sim_auto_run:=true` for a pipe-only rehearsal. Real probing requires a radial Central, wheels on the ground, a clear area for rotation and a local stop. With `mode:=probe sim:=false`, arm at neutral with Options, then hold R1 at Ready. Release or Circle aborts. Watch `/state/polarity_probe` for DONE or ABORT. A fresh probe uses equal 350 ms forward and reverse observation windows, checks reverse rotation and returns toward the initial heading. Motion bounds are 45 degrees and 100 mm of measured translation. This does not calibrate steering origins.

Hardware `mode:=trial` (including `multi_preset`) or `mode:=field` with a route or `use_mission:=true` selects the supervised ground profile. Approve the rotation area and the whole route before pressing Options once at neutral. This profile uses the live neutral gamepad heartbeat without a physical R1 hold. Circle, another Options press, stick movement, lost feedback or a disconnected pad end the session. Relaunch after an abort. Manual RC and lifted trials never start this sequence.

With no matching verified cache, the session requests `RUN_PROBE=6`, checks the reverse spin, returns to the initial heading and waits for standstill. This requires a Central built with the new action. R12 lacks it and cannot complete a fresh automatic probe. After verification the session stores the mask in `~/.local/state/dsd/polarity_cache.json`. Reuse requires the same host and Central boots, generated mounting geometry, robot constants and verification provenance. Remove the cache after a physical remount that leaves the configuration unchanged. Every ground session reapplies the mask and waits for the current epoch's matching ACK before priming the trajectory. Other trials take their origin after the ACK. The control MCAP includes probe commands, ACKs and `/trial/status`. The existing full-rate capture spans the same power epoch.


Hardware `mode:=teleop use_polarity_cache:=true` only restores a verified
mask after local ARM. In powered Ready it retries SET every 50 ms for up
to 400 ms. RUN_TELEOP requires a matching ACK. Missing or stale cache,
disconnect or STOP cannot trigger rotation or automatic restart.
