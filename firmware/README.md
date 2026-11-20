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

### 中央V2 USB CAN FD受信モニター

中央V2のUSB-Cをmini PCへ接続すると、CDCにJ301（FDCAN2）のCAN FD 1 Mbps / 2 Mbps BRSをJSON Linesで出力する診断ターゲットです。CANはlisten-onlyでACKを返しません。ホストからのデータは破棄し、PC1の励磁許可はLowに固定します。

```sh
cmake -S firmware -B firmware/build/central-v2-monitor -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE=cmake/arm-none-eabi-gcc.cmake -DCENTRAL_V2_USB_MONITOR=ON
cmake --build firmware/build/central-v2-monitor --target central_v2_monitor.elf
```

初回ビルドでは、固定コミットのTinyUSBとCMSISを取得します。成果物は同じビルドディレクトリの `central_v2_monitor.bin` です。DFUでは対象と既存Flashを照合・退避してから書込み、読戻しを確認します。

通常起動後、製品名 `Central V2 CAN FD Monitor` のCDCポートを開くと、フレームと500 ms周期の状態を受信します。フレームの `id` は10進、`data` は16進です。`motor_en` はPC1ピンの読戻し、`estop_n` はPC0のループ監視入力です。主接点の電気的状態は計測しません。`frames` は受信したフレーム数、`dropped` はUSBに渡せなかった数、`overrun_events` はCAN受信FIFOの喪失フラグを観測した回数です。

駆動RCファームが購読待ちの場合は、`CENTRAL_V2_SUBSCRIBE_AFTER` に前回のJG1連番以上の値を指定した別ビルドで検証できます。動力OFFでCDCを開くと、起動につき1回だけ、最大10秒間、ID 1〜3宛ての固定JG1購読を100 ms周期で送ります。CANコントローラはこのビルドで通常モードになりACKを返します。PC1のLow固定、ホスト入力の破棄は共通です。

ODOMの疎通確認には別ビルドで `-DCENTRAL_V2_ODOM_MONITOR=ON` を指定します。J401（FDCAN3、Classic 1 Mbps）を使用し、CDC接続から最大10秒だけOD2購読を送ります。駆動用JG1のオプションは同時に指定できません。状態行の `port` が `J401` になります。
