# ソフトウェア設計ガイド

2026-11-06: [バッテリー監視の実装・USB仕様](../communication/BATTERY_MONITOR_V1.md)。dev.4書込み確認、0x45実測あり・0x44未応答、未校正。


端末を移して開発を続ける場合は[mini PC引継ぎ](MINIPC_FIRMWARE_HANDOFF.md)。検証済みHEX/BINは`firmware/releases/CURRENT.json`、個体Flash/生ログはGit外に保持する。

旧Teensyの最初のUSB/CAN統合は[出力禁止モニター](../communication/TEENSY_USB_MONITOR_V1.md)。実機benchは駆動CAN3・ODOM CAN2、モーター電源LOW固定。USB入力診断と本番の走行許可を区別する。

旧構成（2026-11-04）: DualSenseはmini PC→USBシリアル→Teensyを今回の操作経路に採用。[USB通信実装案](../communication/MINIPC_USB_CONTROL_V1.md)。ESP32経由の旧記録と区別する。

差動ステア3輪ロボットの、操作・通信・シミュレーション・ファームウェア管理の入口です。

## 重要ドキュメント・正本仕様

2026-11-03ユーザー指定により、運転・通信ライフサイクル、データ仕様v2と機械可読台帳、ファームウェア管理を重要ドキュメント・実装時の正本仕様として扱います。共通開発ガイドの必読指定に従って参照してください。

定義済みの範囲では本仕様を実装・シミュレーション・レビューの判断基準とします。変更時は仕様版・台帳・関連する決定記録を整合させます。未確定/未実装と明記した部分まで完成済みとは扱いません。

## 最初に読む

| 知りたいこと | 文書 |
|---|---|
| どう操作し、異常時にどう止まるか | [運転・通信ライフサイクル](../communication/OPERATION_AND_SIM_CONTRACT.md) |
| CANのID、データ型、既存フレーム | [通信・命名・ID設計](../communication/COMMUNICATION_NAMING_AND_IDS.md) |
| 本番v2の制御量・センサー値・周期データ配置 | [データ仕様v2](../communication/DATA_MODEL_V2.md) / [機械可読台帳](../communication/schemas/protocol-v2.json) |
| どの基板へどの版を入れるか | [ファームウェアと実機構成の管理](FIRMWARE_RELEASE_MANAGEMENT.md) |
| DualSenseから中央までの現在の接続 | [ESP32ゲートウェイ](ESP32_DUALSENSE_CAN_GATEWAY.md) |
| 中央とmini PCの役割 | [mini PC GUIとTeensy](MINIPC_GUI_AND_TEENSY.md) |
| 静止球の捕球から全軸協調・道中回収までの到達点 | [サプライ回収のマイルストーン](SUPPLY_PICKUP_MILESTONES.md) |
| シムの図・動画・比較結果を見返す | [可視化資料の一覧](../../output/sim-review/README.md) |
| 実機試験の条件をファイル1つで切り替える | [試験プロファイル](TEST_PROFILES.md) |
| 走行ログの形式・圧縮・解析 | [ランログ形式](RUN_LOG_FORMAT.md) |
| 機構の比率と回転方向 | [運動学](../control/KINEMATICS_AND_RPM.md) |

## 現在の到達点

2026-11-24 現在、mini PC は USB CDC で STM32G474 の中央V2に接続する。自動直動試験には [auto_straight.py](../../tools/linux/auto_straight.py) を使う。AMCL は F405 オドメトリとの比較用に記録し、走行指令には使わない。[自己位置推定の評価](LOCALIZATION_FRAMEWORK.md)

DualSenseの手動RCは同じ中央V2のUSB経由で走行し、F405のヨー角・ヨー角速度を方位保持と旋回補正に使う。手動の車輪指令は当面600 rpmを上限とし、600 rpm中継版はビルド済み・書込み待ち。[中央V2の手動運転](../communication/CANABLE_RC_V2_BENCH.md#中央v2のdualsense手動運転)

### 旧構成・過去の実装記録

Isaac Sim向けの実機同定ログは[駆動ログ仕様](../communication/DRIVE_IDENT_DATASET_V1.md)。参照・電流指令・実測・encoderを200Hzで同時snapshotし、SI CSV/単位辞書/有効性/時刻とFW・設定hashを一組で保存する。raw/個体データは`.local/firmware/datasets/`、公開用仕様・codecとは分離する。

最新の動作確認は[前回の空走制御を自作基板で再開](../communication/DRIVE_CLOSED_BENCH_V1.md)。7月31日のunit_controllerと変更のない共通Flash既定で、浮かせたunit1のwheel30rpm指令・steer相対+45deg・停止を確認。raw pulse段階から移行済み。旧ホストprofile/FFは未接続で、追従精度の合格判定は別。

支持台上の初動・符号確認には[駆動有限パルス試験](../communication/DRIVE_JOG_V1.md)を追加。監視/ジグ原点保存イメージを残し、独立したbenchターゲットで最大300ms・電流raw1000・1起動1試行に制限する。本番RUN/軌道追従とは別段階。実機結果はfirmware/PROGRESS.mdの最新追記を参照。

駆動のジグ固定中の初版は[原点保存・本番v2状態出力](../communication/DRIVE_COMMISSION_V1.md)。CANableもFD対応へ更新して速度とBRSを実測。原点Flash保存/再起動後の0度表示まで確認し、運転許可/軌道追従/電流出力の統合は次段階。

ODOMの設計値・推定初版は[寸法と軸対応](../control/ODOMETRY_GEOMETRY.md) / [推定とCAN出力](../communication/ODOMETRY_STATE_V1.md)。輪の変位から機体中心のpose/速度を算出し、IMUと品質診断を別配信する。融合/実走精度は検証範囲を参照。

LEDの表示/CAN初版は[LEDステータス表示・CAN v1](../communication/LED_STATUS_V1.md)。ユーザー提示v0.3を優先し、試験用led-bench/1と本番通信v2を区別する。書込み内容・成果物・検証範囲は同文書とrelease manifestから辿る。

基板の動作確認を経て、本番通信と運転状態の設計を進めています。
操作は当面DualSense。ディスプレーと3キーの操作コンソールは後段で実装します。
既存診断ファームと本番設計は別で、文書の仕様版はファームの実装完了を意味しません。

Sim-to-Realでは同じ制御core・通信codec・状態機械を使い、時計/通信/センサー/モーターのadapterを差し替えます。
運転仕様、周期軌道/status/センサーのbyte配置と補間式は定義済み。handshake/入力/設定のwire、実装、リリース管理の自動化は次の作業です。

## 文書の使い分け

- 本ガイドとリンク先の正本: 公開時にも読める仕様・手順。
- [アーキテクチャ決定事項](../ARCHITECTURE_DECISIONS.md): 決定理由と変更履歴。
- [プロジェクト進捗](../../PROGRESS.md): 作業状況・次の作業。公開用概要とは別。
- 検討票: 決定前の論点。正本と矛盾する場合は正本を優先。

スマホでの監視・作業指示と受入試験は[スマホ運用の機能要件書](MOBILE_ROBOT_OPERATIONS_REQUIREMENTS.md)を参照してください。

- [試験コース用 自己位置推定フレームワーク](LOCALIZATION_FRAMEWORK.md): ROS 2ノード（純Python core）、ODOM＋LiDARの既知壁によるEKF、実機・bag・Isaac Simで共通。mini PC制御のROS 2移行方針も§15に記載。シャドー用の初版を実装し、合成・ROS 2ノードを検証済み。
- [CANable暫定手動運転](../communication/CANABLE_RC_V2_BENCH.md): 独立RC bench、既存v2軌道/COMMITと共通core。中央電源/ODOMなし、実機到達点はfirmware/PROGRESS参照。

- [機体とセンサーのTF引継ぎ](ROBOT_TF_REFERENCE.md)で、既存URDF、機体中心、地図・ODOM、LiDAR・IMUの取付TFを照合する。
