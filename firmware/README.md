# NUCLEO-G474RE firmware

STM32G474RET6 向けの GCC/CMake ベアメタルプロジェクトです。NUCLEO-G474RE の B1 USER (PC13、アクティブHigh) を押している間、LD2 (PA5) が点灯します。入力は20 msデバウンスされます。

## 必要なツール

- STM32Cube for Visual Studio Code 拡張
- Arm GNU Toolchain (`arm-none-eabi-gcc`) — `winget install Arm.GnuArmEmbeddedToolchain`
- CMake 3.22 以降
- Ninja
- 書き込み時のみ STM32CubeProgrammer

CMake / Ninja / STM32CubeProgrammer / ST-LINK GDB Server は STM32Cube 拡張が
`%LOCALAPPDATA%\stm32cube\bundles` に導入済みのものを使う。手動で PATH に
追加する必要はない。`scripts/toolchain.ps1` が build/flash 実行時に自動で
発見して PATH へ載せる(優先順: 既存 PATH → 拡張バンドル → Arm GNU Toolchain
既定インストール先)。

VS Code のデバッグ構成 (`.vscode/launch.json`) はバンドル内の
`arm-none-eabi-gdb` / `ST-LINK_gdbserver` / `STM32_Programmer_CLI` を
絶対パスで参照している。拡張がバンドルを更新してバージョンディレクトリが
変わった場合はパスを追従させること。

## CLI

リポジトリのルートから実行します。

```powershell
.\firmware\scripts\build.ps1
.\firmware\scripts\build.ps1 -Configuration Release
.\firmware\scripts\flash.ps1
```

POSIX 環境では `firmware/scripts/build.sh` と `flash.sh` を使えます。生成物は `firmware/build/debug` または `firmware/build/release` に配置されます。

## 構成

- `src/main.c`: アプリケーションのエントリポイント
- `src/platform/`: STM32 固有の startup、clock、GPIO
- `include/app_config.h`: アプリ共通設定
- `linker/`: メモリマップ
- `cmake/`: GCC クロスコンパイル設定
- `scripts/`: 再現可能なビルド・書き込みコマンド

新機能は原則として `src/` と `include/` の対応するモジュールへ追加し、MCU レジスタへの直接アクセスは `platform/` 内に限定します。

自作基板へ移行するときは、最初に `src/platform/gpio.c` のLED・ボタンのポート、ピン番号、入力極性を基板回路に合わせて変更します。

実機書き込みで詰まりやすい点、接続モード、エンコーダの配線・段階テスト、自作基板のSWD要件は [docs/BOARD_BRINGUP.md](docs/BOARD_BRINGUP.md) にまとめています。

現在の完了項目、実機状態、次の作業は [PROGRESS.md](PROGRESS.md) を参照してください。

### 中央V2 USB CANモニター

中央V2のUSB CDCから駆動CAN FD（J301、1/2 Mbps BRS）とODOM Classic CAN（J401、1 Mbps）を切り替えられます。PC1の励磁許可はLow固定です。

```sh
cmake -S firmware -B firmware/build/central-v2-monitor -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE=cmake/arm-none-eabi-gcc.cmake -DCENTRAL_V2_USB_MONITOR=ON
cmake --build firmware/build/central-v2-monitor --target central_v2_monitor.elf
```

初回ビルドは固定コミットのTinyUSBとCMSISを取得します。成果物はビルドディレクトリ内の `central_v2_monitor.bin` です。通常起動後に `Central V2 CAN FD Monitor` のCDCポートを開き、ASCIIの1行コマンドをLFで終端して送信します。

| コマンド | 動作 |
|---|---|
| `drive 123456789` | J301を選択し、指定値から増やしたJG1連番で最大10秒の駆動状態購読。値は駆動ノードが最後に受理した連番以上を指定。 |
| `odom` | J401を選択し、最大10秒のOD2購読。フレームはJSONで出力。 |
| `odom-bin` | 同じJ401購読を開始し、標準Classicフレームを固定16バイトで出力。状態行はJSON。 |
| `both 123456789` | 通常監視版でJ301とJ401を同時選択。駆動とODOMをバイナリで出力。状態行はJSON。 |
| `keep` | `both` 選択中の監視を延長。1.2秒途絶すると両CANを停止し、再開には `both` が必要。 |
| `stop` | 選択中のCANを停止。CDC切断でも停止。 |
| `reboot-dfu` | 励磁許可Lowを読戻したうえで、選択中のCANを停止してSTM32内蔵DFUへ移行。 |

起動時はCANがidleです。USBへCANフレームと500 ms周期のJSON状態を出力します。`port` は `idle`、`J301`、`J401`、`both` のいずれかです。CANフレームのJSON行は実際に受信したポート名を含みます。`motor_en` はPC1、`estop_n` はPC0の読戻しです。主接点の電気的状態は計測しません。`frames` は割込みで読み出したフレーム、`usb_frames` はCDC送信バッファに渡したフレーム、`dropped` はRAMキュー満杯で破棄したフレームです。`overrun_events` はCAN FIFOの喪失フラグ観測回数です。フレームの `rx_ms` は中央での受信時刻（起動基準）です。

DFUでは対象と既存Flashを照合・退避し、書込み後は読戻しを確認します。その後 `dfu-util -a 0 -s 0x08000000:leave` で通常起動に戻します。実機の `dfu-util 0.11` では切断時に `Error during download get_status` が出るため、離脱の成否は通常CDCの再列挙と状態行で判定します。USB列挙が確認できない場合は、BOOTを放した状態で物理RESETします。

ODOMの座標とIMUをCRC付きで復元するには、mini PCで `python3 tools/odom/central_v2_odom.py` を実行します。USBの分割転送に関係なく、中央で記録した受信時刻で再組立します。複数台接続時は `--port` で指定します。バイナリフレームは先頭NUL、受信ms u32LE、CAN ID u16LE、長さu8、ゼロ埋めデータ8バイトの順です。

`-DCENTRAL_V2_COIL_BENCH=ON` はコンタクタ試験専用ビルドです。CANは起動せず、非常停止ループ成立・USB電源異常なしのときだけ `coil-test` を起動につき1回受け付けます。タイマーで既定3秒後に励磁許可を落とします。`CENTRAL_V2_COIL_BENCH_MS` で100〜10000 msを指定できます。非常停止入力の開放割込み、`stop`、USB切断でも解除します。試験後は通常の監視版に戻します。

`-DCENTRAL_V2_DRIVE_BENCH_UNIT=1`（ID1）または `=2`（ID2）は浮上・ジグ取外し済みの指定ユニット単体試験専用です。既存RC dev.13の識別を照合し、`drive <購読連番>` の後、`check-idN <中央boot ID>`（Nはビルドで選んだID） で励磁も出力許可も与えず、ゼロ軌道が適用されることを確認します。同じUSB接続で成功後、`spin-idN <新しい中央boot ID>` で単発試験を開始できます。中央boot IDは既存RCツールと同じくローカルで単調増加を管理してください。実回転の目標は10 rpmで最大500 ms、続けてゼロを300 ms指令し、対象IDへのSTOPと励磁OFFで終了します。試験後は通常の監視版に戻します。

`python3 tools/odom/central_v2_odom.py --both-after <購読連番> --seconds 20` で両バスを同時に計測できます。J301標準FDレコードは先頭0x01、受信ms u32LE、CAN ID u16LE（bit15=BRS）、長さu8、データの順です。J401の固定16バイト形式は共通です。

`-DCENTRAL_V2_RC_BENCH=ON` は中央V2経由の3輪浮上ラジコン試験版です。通常監視版とは別ビルドで、`both` と `keep` を使い、ODOMはposeだけを転送します。`power` は非常停止ループ成立時に1起動1回、最大20秒だけ励磁を許可します。USB切断・更新期限・非常停止・`stop` で解除します。

USB入力の0x01＋168バイトはID1/2/3の48バイトTRAJECTORYと24バイトCOMMITの一組です。中央は共通セッションと連番、各車輪指令±25 rpmの範囲、励磁OFF時のゼロ指令を照合します。PCランナーの浮上上限は20 rpmです。Yaw補正はPCでログのみ、駆動へ適用しません。試験後は通常監視版に戻します。
