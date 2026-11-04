# mini PC–Teensy USB操作通信の実装案

更新: 2026-11-04。操作経路はユーザー指定として確定。wire/周期は実装案であり、codec・Teensy書込み・走行確認は未実施。

2026-11-04実装追記: 最初の出力禁止段階は[Teensy USB/CANモニター](TEENSY_USB_MONITOR_V1.md)。診断input_probeを使用し、本書の本番INPUT/運転session/開始はまだ実装していない。今回ODOM接続はCAN2のbench設定。

## 操作経路と責務

`DualSense → mini PC → USB CDCシリアル → Teensy → CAN3 FD → 駆動3基`

当面の手動操作はこの経路を用いる。従来ESP32/Wi-Fi/CAN2を必須経路とする記述は履歴。
開始停止・再接続は[運転仕様](OPERATION_AND_SIM_CONTRACT.md)を引き継ぐ。

| 要素 | 責務 |
|---|---|
| mini PC | DualSense接続監視、軸/ボタン取得、deadband・速度スケール、機体速度要求、GUI/ログ |
| Teensy | 操作元選択、指令寿命/世代管理、開始停止、電源許可、3輪IK、flip、軌道/速度制限 |
| 駆動G474 | センサー/校正原点、軌道補間、局所速度/操舵ループ、電流出力、局所監視 |

将来の自律走行も機体速度要求vx/vy/omegaを使う。操作元manual/autonomyの切替はOFF時、同時に有効な操作元は1つ。
監視GUIと操作元リンクを分け、GUIだけの切断を運転session変更の理由にしない。

## USBメッセージ案

初版候補はUTF-8 JSON Lines（1オブジェクト＋LF）、独立した通信版`host-usb/1`。CAN wire v2と別に版を管理する。
フレーム長上限、字句/型/範囲検査、受信時間制限、未知type/fieldの扱いはcodec実装前に固定する。改行なし/過大入力を無制限に保持しない。
64bit識別子/連番は16桁hex文字列とし、JSON実数の精度に依存させない。NaN/Infinityは禁止。

| 分類 | 内容と規則 |
|---|---|
| HELLO / SOURCE_OPEN | 版/役割/build/config、中央/操作元boot、機能を交換。中央が接続tokenを発行 |
| INPUT | 新しい採取連番、蓄積age、connected、R1、Options、○、中立判定、vx/vy/omega |
| STOP | 現操作元の明示停止。INPUT内の○も停止要求。開始と同時なら停止優先 |
| STATE / DIAG | 運転状態/理由/電源許可、各輪参照/実測/validity/age、故障、受理番号、build/config |
| CONFIG / MODE | OFF時だけ変更、検査結果と適用版/hashを返信 |
| ACK / ERROR | request番号と結果/固定理由コードを返信。速度INPUTごとの同期往復は要求しない |

USB境界の単位はm/s・rad/s、車体系+X前/+Y左/+Z上、反時計回りyaw正。deg/rpm/CAN整数値との換算は名前付きadapterで行う。
USBを開くmini PCプロセスは1つとし、GUI/ログ/操作元をそこで多重化する。

## 入力と停止

- INPUTは50Hzを初期案とする。値が変わらなくても、接続中デバイスを確認した新サンプルは送る。
- ageは採取/取得の新しさ。古いキャッシュの再送で連番やageを更新しない。無操作でevdevイベントが無いことだけを切断判定に使わない。
- 中立はdeadband後・R1/速度スケールでゼロ化する前の軸で判定。R1解放だけで開始用の中立条件を偽装しない。
- Options/○は押下状態をINPUTに含め、中央が新しいサンプルからedgeを判定。中継側の1周期イベントだけに依存しない。
- Options新規押下で開始、○で減速後OFF。中立/R1解放は減速・最後の操舵目標保持・電源維持。R1再保持時中立確認は既存契約どおり。
- 途絶150msで停止開始、connected=falseは即停止。重複/逆行/旧boot/tokenで期限を延ばさない。復帰で自動再始動しない。
- USB接続だけでは電源ONしない。現在source/boot/token、版/設定、通常の開始操作と駆動準備を満たして運転へ進む。
- 状態返信50Hz、詳細診断/200Hz同定ログは購読式を初期案とする。USB送信待ちを制御周期に持ち込まずdrop数を残す。

## 実装順

1. USB codec/mini PC adapterと中央operation_controllerをhost試験。部分行/不正値/遅延/旧token/再接続を含む。
2. Teensyへ出力OFFのUSB受信/応答・状態監視を実装し、DualSense実入力を検証。
3. 中央↔駆動の本番v2 HELLO/PREPARE/出力許可/軌道/COMMITを接続、故障注入と出力OFF通信試験。
4. 3輪実機操作を確認し、共通ログをSimへ渡す。

将来の外部制御は操作元adapterとして追加し、3輪IK/運転coreを複製しない。
現在の駆動0.3.0-dev.1は有限空走benchであり、本番運転session/周期軌道の実装完了ではない。USBと並行して駆動側も更新する。
