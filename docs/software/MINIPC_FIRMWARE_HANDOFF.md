# mini PCへのファーム開発引継ぎ

更新: 2026-11-06。最初にルートAGENTS.md、PROGRESS.md、firmware/PROGRESS.mdを読む。

## 2026-11-06 最終保存状態・再開用（最優先）

ユーザーがLEDテープ発熱で消灯し、取り外し時のID3との接触/スパークを報告。全ロボット電源切断を確認。その後ID3単体・電流制限5Vでread-only SWDを試したが対象電圧0.0032Vで接続不可。故障部位/MCU故障は未確定、ID3への書込み/原点再保存なし。次回は新しい基板の製作・確認から再開する。

- **中央最終Flash:** dev.15/builde1c0dded、環境central_safety_bench_can2、purpose=coil_only_bench。非常停止GPIO IRQ priority0。明示要求だけで最大5分/heartbeat150ms、1boot1試行。回転指令なし。ロボットUSBは切断済み、追加励磁を行わない。
- **駆動:** 事故前は3枚とも0.3.0-dev.3/build189f01a4のCAN状態を確認。ID2はSWDでDIP2/fault0/selftest0も確認。RUNは1秒周期で、ID回数表示ではない。ID3はスパーク後の健全性を未確認。
- **C620:** SET保存/電源再投入後、全3ユニットのID1/2、計6台のfeedback0rpmを確認。回転試験は未実施。事故後の健全性は別検証。
- **LED:** 0.1.0-dev.3/buildc75fd0b2、CAN2/node6。CAN受信error・clock起動異常が再発し未解決。SWDで実行/タイマー/DMA/bufferを停止後、ユーザーが24Vを切って消灯確認。LED自身のFlash書込みなし。
- **Matek:** 0x45のINA228単体で約22.14V/電流ゼロ近傍を読取り。2台目はユーザー確認で68(0x44)ジャンパ済みだが未検出。詳細は保留し、未設定と推定し直さない。
- **ODOM:** このmini PCでの受信は未再確認。CAN2での旧検証記録と現在の健全性を区別する。

再開時は新基板の無通電短絡/極性確認→制限付き単体給電/5V・3.3V→SWD識別から始める。元ID3はFlash/原点を回収できるか電源系の切分後に判断するため保持。個体校正の退避はGit外でWindows側にもあり、新個体へ引継ぎ済みとはしない。駆動制御版のPB10/PB11初期化改善と、本番運転session統合は未実施。

診断購読counterは220000以上。中央再起動後は前回high-water markを考慮する。生ログ/SWD読取り/個体台帳は.local/firmware、中央候補dev.5〜15はoutput/firmware/releasesに保持。Git portable CURRENTは事故前の検証済み引継ぎ版を維持する。

詳細はfirmware/PROGRESS.mdの最優先節。以下の表は11/05の引継ぎ履歴であり、現物の最新状態を示すものではない。

## 2026-11-05引継ぎ時点（履歴）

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

2026-11-06 mini PC入力用の準備:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r tools/linux/requirements.txt
.venv/bin/python -m unittest discover -s tools/linux -p test_dualsense_control.py -v
```

シリアルが`Permission denied`なら`id`と`ls -l /dev/ttyACM0`で確認する。
Ubuntuでポートのgroupがdialoutの場合は`sudo usermod -aG dialout "$USER"`後、
ログアウト/ログインしてアプリも開き直す。DualSenseはUSB接続してから入力デバイスを確認する。
入力snapshotには○の`circle`と、R1/速度倍率適用前の操作軸から算出した`neutral`を追加済み。
これは入力処理のみで、本番USB送信adapter/運転許可の実装完了ではない。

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
[PJRC公式](https://www.pjrc.com/teensy/00-teensy.rules)を使い、必要なときだけ導入する。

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
