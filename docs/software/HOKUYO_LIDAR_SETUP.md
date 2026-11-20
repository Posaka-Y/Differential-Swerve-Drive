# Hokuyo USB LiDAR 設定・表示手順

最終確認日: 2026-11-20（USBビューアとROS 2 Jazzyの実機確認。下段のRViz構成は2026-07-12の記録）

## mini PCの2Dスキャンビューア

リポジトリのルートで実行する。USBモードはPython 3と既存の `pyserial`（`tools/linux/requirements.txt`）を使用する。

```bash
python3 tools/linux/lidar_viewer.py
```

同じ端末のブラウザで [http://127.0.0.1:8766/](http://127.0.0.1:8766/) を開く。
LiDARを原点に、上が前方、左が左方向。表示半径、一時停止、入力周波数、表示点数、正面距離を確認できる。一時停止は画面の固定で、測距は継続する。終了は端末で Ctrl+C。USBモードは測距停止の応答を確認してポートを閉じる。入力が1秒途切れるとライブ画面から古い点を消す。USB切断後は再接続してビューアを再起動する。

### ROS 2へ移行する

北陽電機の[公式ドライバの日本語README](https://github.com/Hokuyo-aut/urg_node2/blob/main/README_ja.md)にはUTM-30LXとHumbleが動作確認済みとして載っている。公式 `urg_node2` のUSB設定では、`config/params_serial.yaml` に下記の永続パスを指定し、launchでそのファイルを選ぶ。 `serial_baud: 115200`、`frame_id: laser`、`publish_multiecho: false` で `/scan` を配信する。ビューアのUSBモードを終了してからドライバを起動する。

ROS 2 Humbleとドライバのワークスペースをsourceした端末で、`/scan` の受信とビューアを確認する。

```bash
ros2 topic echo /scan --qos-reliability best_effort --once
python3 tools/linux/lidar_viewer.py --source ros --topic /scan
```

ROSモードは `rclpy` と `sensor_msgs` を利用する。ビューアは `LaserScan` をSensor Data QoSで購読し、受信したフレーム内で角度をrad、距離をmとして描画する。無効な距離は描画から除外する。ROS側で接続済みなら同時にRVizでも `LaserScan` として確認できる。

### 現行mini PCのROS 2 Jazzy環境

Ubuntu 24.04のmini PCには、ユーザー領域の `.local/ros2` にPixi/RoboStackのJazzy、RViz2、公式 `urg_node2` を導入した。環境は `pixi.toml` と `pixi.lock`、USB設定は `hokuyo.yaml` に保存している。公式ドライバはコミット `f02d8af` を再帰取得。ビルドはC++17と、付属Cライブラリの `usleep` 宣言用に `-DCMAKE_C_FLAGS=-include unistd.h` を指定した。 `.local/ros2/run` はJazzyとドライバの環境を読み込み、既定でDDSの探索を同じ端末に限定する。

リポジトリのルートで次を実行すると、現在の配信を確認できる。

```bash
.local/ros2/run ros2 topic hz /scan
.local/ros2/run rviz2 -d .local/ros2/laser.rviz
```

ドライバとビューアは一時的なユーザーサービスで起動した。状態は `systemctl --user status hokuyo-ros-driver hokuyo-lidar-viewer` で確認できる。ログインし直すなどして両方のサービスが消えた場合は、リポジトリのルートで以下を実行する。USBモードのビューアが動いていれば先に終了する。

```bash
systemd-run --user --unit=hokuyo-ros-driver --working-directory="$PWD" \
  "$PWD/.local/ros2/run" ros2 run urg_node2 urg_node2_node --ros-args \
  --params-file "$PWD/.local/ros2/hokuyo.yaml"
.local/ros2/run ros2 lifecycle set /urg_node2 configure
.local/ros2/run ros2 lifecycle set /urg_node2 activate
systemd-run --user --unit=hokuyo-lidar-viewer --working-directory="$PWD" \
  "$PWD/.local/ros2/run" python3 tools/linux/lidar_viewer.py --source ros --topic /scan
```

終了は `systemctl --user stop hokuyo-lidar-viewer hokuyo-ros-driver`。実機では `/scan` が約39.9 Hz、1,081点/スキャン、frame `laser` でビューアに届くことを確認した。

地図照合やXY軌跡表示との接続は[ROS 2自己位置推定とXY軌跡表示](ROS2_LOCALIZATION_AND_TRAJECTORY.md)を参照。

## 旧ROSワークスペースのRViz表示

以下は2026-07-12に使用した `urg_node2_nl` 構成の記録。現在のmini PCではこのワークスペースは確認できていない。

## 確認済み構成

| 項目 | 値 |
|---|---|
| LiDAR | Hokuyo Data Flex for USB URG-Series USB Driver |
| 接続 | USB CDC ACM |
| ROS 2 | Humble |
| ドライバ | `urg_node2_nl` |
| ハードウェアID | `00905840` |
| メッセージ型 | `sensor_msgs/msg/LaserScan` |
| トピック | `/scan` |
| frame_id | `laser` |
| 通信QoS | `Best Effort` |
| 実測角度範囲 | 約 -135 deg から +135 deg |
| 表示範囲設定 | 0.1 m から 2.0 m |

Hokuyoは3D点群ではなく、LiDARの高さにおける2Dの距離走査を出力する。RVizでは `PointCloud2` ではなく `LaserScan` 表示を使う。

## USBデバイス名の扱い

USBを抜き差しすると、Linuxの一時的なデバイス名は `/dev/ttyACM0` と `/dev/ttyACM1` の間で変わる。CANableなど他のUSB-CDC機器もあるため、`/dev/ttyACM0` を固定で指定してはならない。

Hokuyo固有の永続パスを使用する。

```text
/dev/serial/by-id/usb-Hokuyo_Data_Flex_for_USB_URG-Series_USB_Driver-if00
```

現在の接続先は次で確認できる。

```bash
ls -l /dev/serial/by-id/usb-Hokuyo_Data_Flex_for_USB_URG-Series_USB_Driver-if00
```

このリンクが `ttyACM0` または `ttyACM1` のどちらを指していても、ROS設定の変更は不要。

## ROSワークスペース側の設定

ROSワークスペースは `/home/tirobot/Harurobo_2025_WS`。

| ファイル | 役割 |
|---|---|
| `src/urg_node2_nl/config/params_serial.yaml` | Hokuyoの永続USBパス、115200 baud、`laser` frameを指定 |
| `src/urg_node2_nl/launch/usb_view.launch.py` | LiDARノードとRVizを同時に起動 |
| `src/urg_node2_nl/config/usb_scan.rviz` | `/scan` のLaserScan表示、`Best Effort` QoS、固定フレーム `laser` |

既存の `urg_node2.launch.py` はEthernet接続の2台構成 (`192.168.0.10` / `192.168.0.12`) 用であり、USB接続のHokuyoには使用しない。

## 起動

```bash
cd ~/Harurobo_2025_WS
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 launch urg_node2_nl usb_view.launch.py
```

このlaunchでLiDARノードとRVizが起動する。RVizでは赤い点列が表示され、原点の座標軸はLiDAR本体位置を表す。

## RVizで手動設定する場合

1. Fixed Frameを `laser` にする。
2. `Add` から `LaserScan` を追加する。
3. Topicを `/scan` にする。
4. Reliability Policyを `Best Effort` にする。

HokuyoノードはSensorDataQoSでpublishするため、RVizを `Reliable` のままにするとQoS不一致で何も表示されない。

## 動作確認と切り分け

LiDARデータを直接確認する。

```bash
source /opt/ros/humble/setup.bash
source ~/Harurobo_2025_WS/install/setup.bash
ros2 topic echo /scan --qos-reliability best_effort --once
```

正常時の目安:

- `frame_id: laser`
- `angle_min: -2.356...`、`angle_max: 2.356...`
- `range_min: 0.1`、`range_max: 2.0`
- `ranges` に距離値が並ぶ。反射がない方向は `nan` になる。

`/scan` にデータがない場合は、USBを抜き差ししてから永続パスの存在を確認し、上記のlaunchを再起動する。`/dev/ttyACM*` の番号を手で設定ファイルに書き戻さない。

## 表示の読み方

LiDARの出力はカメラ画像ではない。壁は線状、机の脚や人は点の塊として、LiDARの高さで切った断面が見える。今回の設定では最大2 mまでを表示するため、それより遠い物体は表示されない。
