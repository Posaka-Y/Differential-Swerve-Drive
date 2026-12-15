# mini PCへのファーム開発引継ぎ

更新: 2026-11-05。最初にルートAGENTS.md、PROGRESS.md、firmware/PROGRESS.mdを読む。

## 今の状態

| 対象 | 既知の実機版 | 検証範囲 |
|---|---|---|
| 駆動ID1/2/3 | 0.3.0-dev.3 / 189f01a4 | 原点保持、共有CAN3で約1分35248STATE/欠落0。通信修正版でのモーター動作は未再試験 |
| Teensy4.1 | central-usb-monitor0.1.0-dev.4 / 28efc1a1 | GPIO2/8 LOW固定。USB13群、駆動3枚＋ODOMの同時受信。運転許可なし |
| ODOM F405 | 0.1.0-dev.3 / ac71d16c | pose/IMU/health/raw/quality受信。輪poseはnominal、精度校正/融合は未実施 |
| LED F303 | led-v1 0.1.0-dev.3 / c75fd0b2 | 過去の初期動確、詳細はPROGRESS/manifest。今回の共有CAN試験には含まない |

操作経路はDualSense→mini PC→USB CDC→Teensy→駆動3基。今回はODOMを**CAN2**で試験したため
TeensyのPlatformIO環境は`central_usb_monitor_can2`。通常設計のODOM CAN1とは区別する。
駆動3基はCAN3 FD1M/2M/BRS、ODOMはClassic1M。

現在のTeensyは出力禁止の診断版。`input_probe`の速度/ボタンを受けても動かない。
本番INPUT/Options開始・○停止/運転session/3輪軌道送信はまだ未接続。
次はmini PC入力adapterとoperation_controllerのテスト、本番中央↔駆動v2統合へ進む。

## Gitと環境

```sh
git clone https://github.com/Posaka-Y/Differential-Swerve-Drive.git
cd Differential-Swerve-Drive
git pull --ff-only
python3 -m venv firmware/build/host-tools
. firmware/build/host-tools/bin/activate
python -m pip install -r firmware/requirements-host.txt
python -m serial.tools.list_ports -v
```

既存cloneでは作業をcommitしてからpullする。端末切替前にcommit/push、次の端末でpullする。
同じファイルを2台で同時に編集しない。Windows側の未commit基板/CADは別作業として保持している。
Python環境、build、原点Flash/生ログはGit同期対象外。

USBはTeensyとCANableを取り違えないよう`/dev/serial/by-id/`でも確認する。
Linuxのserial/USBアクセス権はそのOSに合わせて設定する。Teensy書込み用udevルールは
[PJRC公式](https://www.pjrc.com/teensy/49-teensy.rules)を使い、必要なときだけ導入する。

まず出力禁止版のまま監視する（portは実機のものへ置換）:

```sh
python tools/usb/teensy_monitor.py --port /dev/ttyACM0 \
  --output .local/firmware/tests/minipc-first.jsonl --seconds 20 --require-nodes
```

古いbench JG1の購読連番は中央の前回値より大きい必要がある。中央だけ再起動した場合に再購読が遅れる制約と、
診断用`--subscription-after`は[モニター仕様](../communication/TEENSY_USB_MONITOR_V1.md)を参照。
本番epoch/sessionを置換するものではない。

## ビルドと書込み

- STM32: CMake≥3.22/Ninja/Arm GNU embedded toolchainが必要。`sh firmware/scripts/build.sh debug`でビルド。
  最新駆動のターゲットは`drive_closed_g474.elf`、ODOMは`odom_state_f405.elf`。
- Teensy: PlatformIOを用意し、`python -m platformio run -d central_firmware -e central_usb_monitor_can2`でビルド。
  依存版はplatformio.iniへ固定している。
- host回帰: `sh firmware/scripts/test-host.sh`、`bash central_firmware/scripts/test-host.sh`。
  新しいoperation_controllerは保存途中で動作テスト未実施。既存testが通っても同coreの完了とはしない。
- Python dataset: `python firmware/tests/drive_dataset_test.py`。

通常main用の旧`firmware/scripts/flash.sh`を今回の駆動/ODOMへそのまま使わない。
対象MCU・DIP・版/hashを照合し、全Flash退避、適切なターゲット/HEXを指定、原点/boot予約領域を保持して書き、
読戻しと実行を確認する。TeensyはbootloaderがUSB HIDで見え、実行後にCDCポートへ変わる。
CAN3のDAR修正は[原因資料](../communication/CAN3_RETRANSMISSION_FIX_2026-11-05.md)を引き継ぐ。

## 更新を追いやすくする

検証済み配布物は[portable release一覧](../../firmware/releases/CURRENT.json)と各SHA256SUMS。
新たに配布/実機投入する変更はdev番号を進め、source/config/compiler・artifact hash・対象基板・確認結果を残す。
同名releaseを上書きしない。新しいtoolchainで再buildしたものを元の検証済みbinaryと同一と扱わない。
今回同梱HEX/BINは元の検証済みバイト列。ELF/MAPと個体Flashは含めない。

原点は各G474 Flashに保持済み。接続端末の変更だけで再保存する必要はない。
Windows上の原点/Flash backup・約1分のSI snapshot等の生ログは`.local/firmware/`に残し、Gitへは公開可能な要約を送る。

## 2026-12-15 球とかごの画像処理

mini PCの ~/ak-vision-1215 に専用 .venv とperceptionを配置。[撮影と負荷測定](../../simulation/isaac_sim/perception/README.md#mini-pc直接処理2026-12-15)を参照。撮影と認識は別プロセス。上限固定の暫定校正で、制御接続なし。


## 2026-12-15 mini PC軽量版と保持表示

同じ専用環境で --fast --reduced --preview を使用。検出約30 Hz、表示10 Hz。上端の吸着部の外観をGRIPに表示する。[手順と制約](../../simulation/isaac_sim/perception/README.md#2026-12-15-軽量処理保持の表示とシム)。保持信号は制御に接続しない。
