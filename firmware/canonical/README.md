# 正本 STM32 V3 ファームウェア（`firmware/canonical/`）

全4基板（STM32 ベアメタル・非ROS 2・ゼロヒープ・`.patch` なし）の唯一の正本ソース。

| ターゲット | MCU | 役割 | 通信境界 |
|---|---|---|---|
| `central_v3_g474` | STM32G474RE | 200 Hz 主制御（`CentralRtCore`・`CentralFusion`・再ARMコイル・安全監視） | USB `host-bin/3` / CAN3 FD (`DATA_MODEL_V2`) / CAN1 (`Compact v2b`) |
| `drive_v3_g474` | STM32G474RE | 1 kHz モード座標PI・輪加速度FF・`can_fault_policy`（TEC誤停止廃止） | CAN3 FD (`DATA_MODEL_V2`) / C620 CAN2 |
| `odom_v3_f405` | STM32F405RG | 1 kHz 測定輪＋ジャイロ積分・静止バイアス学習 | CAN1 (`Compact v2b`, 占有率 5.85%) |
| `upper_v3_f405` | STM32F405RG | `upper_canonical_core`（安全順ホーミング・Z-R干渉ガード・J601 500/1600 µs）＋`axis_servo` | CAN1 (`Compact v2b`) |

[R10/R4の1 kHz記録とR11/R5候補の追加記録](../../docs/testing/V3_FULLRATE_CANONICAL.md)は標準のCAN中継ビルドに含む。

## 導入済みCANローダー用（2026-12-19）

12/20の駆動候補 `a0c5c159` は停止時のBUS保持を修正した未配備版。中央中継版の再ビルドはこの駆動タグを取り込むため、[保存済みの中央r8](../../docs/software/V3_CAN_UPDATE.md#r8-offline)と異なる。配布物と[台帳](../releases/CURRENT.json)は変更していない。

駆動・測位の配備候補は `bash firmware/canonical/build_all_arm.sh --can-apps`、中央V3中継版は `bash firmware/canonical/build_central_usb.sh "$DEPS" --can-relay`。後者は前者もビルドし、両タグを固定する。出力先はそれぞれ `firmware/build/canonical-can/` と `firmware/build/canonical-relay/`。[配布物・検証・手順](../../docs/software/V3_CAN_UPDATE.md)を参照。通常の駆動・測位の先頭配置BINは既存ローダーを上書きするため使用しない。

## オフライン検証・ビルド

```bash
# 1. ホスト全単体テスト＋SIL
cmake -S central_firmware -B central_firmware/build/host
cmake --build central_firmware/build/host -j4
ctest --test-dir central_firmware/build/host --output-on-failure

# 2. 実STM32 4ターゲット一括ARMビルド（ゼロヒープ検査・SHA-256付き）
bash firmware/canonical/build_all_arm.sh
```

- 設計契約書: [CENTRAL_HOST_BOUNDARY_V3.md](../../docs/communication/CENTRAL_HOST_BOUNDARY_V3.md)
- 単一正本定数: [config/robot_constants.json](../../config/robot_constants.json)
- 旧ベンチ／単発試験用コードは `firmware/legacy/` および `central_firmware/legacy_bringup/` へ退避済み（正本ビルドには混在させない）。

## 中央の軌道追従ゲイン

実機中央・SILブリッジ・夜間試験の既定値は [control_gains.json](../../config/control_gains.json) で変更する。リポジトリ直下で `python3 tools/constants/gen_robot_constants.py` を実行し、`--check` でC++・Pythonの生成結果を確認してから再ビルドする。ゲインのSHA-256先頭32ビット（キー昇順、空白なし、値は浮動小数）は機体定数ハッシュから独立。実際の値は `CONTROL_DIAG` で確認できる。旧夜間設定は省略されたkd_xy、kd_yaw、taperを0.15、0.08、0.2で復元する。

R14候補は58,820 B（R13比+148 B）、アプリ領域の残り459,324 B。USBは52 B×2 Hz増。128 MHz設定のUnicornで、静止センサーに対して速度0.1 m/s、横ずれ10 mm、方位差0.02 radの軌道を入力し、開始を含む120周期で `CentralApp::tick` の命令数を計測した。平均／最大はR13で16,648／38,300、R14で16,948／38,798。5 msは640,000クロックに相当し、最大命令数で割ると約16.5クロック/命令。USB端点は模擬で、割込みや待ち時間を含む実機の所要時間は未測定。
