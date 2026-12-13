# 配布アプリからのCAN更新と3灯表示

2026-12-13。動力24 Vを物理的に切り、USBを使う他のツールを止める。通常の[Classic CAN手順](CLASSIC_CAN_MAINTENANCE.md)と[駆動手順](DRIVE_CAN_MAINTENANCE.md)の対象照合を維持する。

## 使い方

LEDの常駐ローダーはdev5のまま。dev6（936c9801）を通常CANで一度導入すると、以後は次の送信時に `--wave` を指定できる。動作は書換え開始前に入っているアプリが決める。未対応版・ローダー待機時の配信は `--wave` を外す。方式を自動で切り替えない。書込み指定なしなら識別情報を読むだけ。

```bash
ROBOT="$HOME/Desktop/Differential-Swerve-Drive"
PY="$ROBOT/.venv/bin/python"
REL=firmware/releases/led-can-wave-dev6
(cd "$REL" && sha256sum -c SHA256SUMS)
"$PY" tools/linux/led_can_update.py "$REL" --robot-root "$ROBOT" --motor-power-off
# 実際に同じアプリを再配信する場合だけ実行
"$PY" tools/linux/led_can_update.py "$REL" --robot-root "$ROBOT" --motor-power-off --install-from ../records/led --wave
```

アプリが動かないときは既存ローダーで同じ個体に通常配信する。必要なら開始後8秒の間に対象ロジックを再起動して起動窓を捕捉する。旧版への自動復元はない。常駐ローダー、原点・履歴専用領域をアプリ更新で書き換えない。個体記録と生ログはGit外に置く。

## 通信と実装

- UPD1のWAVEは非ゼロのセッション、引数0、UID 12 Bと末尾WAV1を照合する。配布アプリに組み込んだ固定の処理だけをSRAMにコピーして、割込みを禁止しベクタとスタックを移す。駆動は既存の休止条件を満たす場合だけ入り、C620側を停止する。駆動のIWDGは継続する。
- INFO(0)は常駐版が1、SRAM版が2。同じセッションのBEGN・DATA・DONE・RUN!を使い、書込み前に全体CRC・ベクタ・マーカー、書込み後にFlashからCRCを再検証する。有効印は最後。DONE成功前は無通信5秒、成功後はACK再送を考慮して26秒でリセットし、常駐ローダーが再検証する。
- 3灯間を約1.05秒で往復。LEDはPA2/3/5、駆動はPA5/PB10/PB11、ODOMは実装順にPA5/PB11/PB10。INFO(1)はGPIO入力のHigh/Low観測とFlash待機中の変化数を返す。変化数は目で見える点滅回数とは異なる。dev6の自己更新時はテープ出力を止める。
- ARM GCC 13.2.1、各manifestのCMake設定で作成。`APP_UPDATE_WAVE=ON` は明示時のみ有効。ホストの単体試験に加え、Unicorn 2とpyelftoolsで `python3 firmware/scripts/test-wave-arm.py firmware/build/wave` を実行すると、ARM命令の引継ぎ、Flash実行禁止、対象外領域、ACK再送、異常時の動作を模擬確認できる。電断・実時間は模擬試験で検証できない。

## 試験の区別

駆動dev17（e866ed3c）とODOM dev11（31c90e1b）は模擬確認のみ。実機はdev16とdev10を維持。LED dev6だけ、常駐ローダーからの導入とRAMからの2回の再配信を行った。実測と未確認事項は[履歴](../PROGRESS.md)に記録した。
