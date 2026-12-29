# 正本の1 kHz収録と引継ぎ調査（2026-12-21）

実機は中央R11・駆動R5、測位 `e081dc9c`。[台上の初回記録](../../firmware/PROGRESS.md)。旧R10/R4のソースは `4398c97`。駆動ゲインと停止条件はR9・駆動R3から変更なし。

## 記録の使い方

- 既存の試験手順と[試験方針](TEST_POLICY.md)を使用する。試験の承認と収録の指定は別。R10の試験オプションは `--v3-20261221-r10`。turn-lift・turn-groundは1 kHz既定で、無効化は `--no-fullrate`。manualでは `--fullrate` を指定する。check・turn-powerは収録予約なし。
- ROS 2実機単独起動時は `fullrate_dir:=<未使用の記録ディレクトリ>` を追加する。空なら従来どおり。inspect・pipeは対象外。起動1回につき最初の運転世代1件。連続運転でも同じ出力許可区間内は収録が続く。接続復旧や次の運転で自動再予約しない。
- USBの受信バイトを別スレッドで `fullrate.usb` に記録し、終了時に `fullrate_capture.json` に中央boot・対象epoch・ホスト側の欠落を記録。既存ファイルを上書きしない。MCAPと50 Hzの診断は従来どおりで、1 kHzデータは別ファイル。実機の実効帯域と欠落は次回実測する。
- 終了後にリポジトリ直下で `python3 -m tools.fullrate.decode "$B"`。Bは試験ディレクトリ。3台分の `motor_1.csv`〜`motor_3.csv` と `fullrate.json` を確認する。各局の先頭印・1 ms間隔・終端件数・分割・欠落を照合する。データ欠落や記録失敗は不完全として扱う。異常停止時も最終ブロックが届くとは限らない。
- 電流指令とC620電流返信は符号付きrawで区別する。RPMは外れ値保留の前、角度は13 bit。fresh1/2が0の行は保持値。1 kHzは採取周期で、新しいモーター返信の到着保証ではない。各台のローカル時計と中央の受信時計を区別する。

## 経路と検証

中央OFF時にホストから0x19でboot・次epochを予約。通常の操作でPREPAREが完了してStartingになると中央がCAN3の0x5C0でFR01を通知する。駆動は両番号一致・準備済み・出力許可前だけ受理。許可中の1 msごとに2モーターの指令・返信・RPM・角度・新着・指令投入成否を採り、[既存の形式](../../tools/fullrate/README.md)で5点ごとに圧縮。最大256ブロック、送信待ちはせず0x5E1〜3と0x5F1〜3を使う。中央は128フレームまで保持し、USBに制御用余裕1024 Bを残せるときに0x92で転送する。記録要求に給電・運転機能はない。

[正本ビルド](../../firmware/canonical/README.md)後に `python3 firmware/scripts/package_v3_can.py` で配布ハッシュを照合。通常のCTestにはcodecの往復・分割・時刻周回・FIFO飽和試験を追加。Unicorn 2環境の `python3 firmware/scripts/test_fullrate_arm.py` でCPU命令を実行し、仮想CAN・USB経由の3局各3,515行を連続復号。実バス負荷や機械応答は模擬対象外。

## R11/R5 への統合　2026-12-21

中央 `e70bf3c6`、駆動 `c4144fb8`、測位 `e081dc9c`。ARMソースは `1d6c43e`。統合後に実機配備。比較元は[12/20の全区間収録](V3_FULLRATE.md)、[USB計測](V3_USB_MARGIN.md)、[複数試験](V3_MULTI_TRIAL.md)、12/21実機版R10/R4。旧生成スクリプトは比較用に残す。通常のCANアプリ・USB中継ビルドだけで再現する。

| 機能 | 正本での動作と確認先 |
|---|---|
| 1 kHz / 50 Hz | FR01とC620返信0x8Eは併存。R11のOB版選択は `--v3-20261221-r11`。既定はturn-lift・turn-groundのみ全区間記録。 |
| 旧発進窓 | `--start-windows`（manualは `--fullrate` も指定）、ROSでは `capture_mode:=burst` と `fullrate_dir` を併用。0x18で次epochを予約。全区間との同時選択なし。100 ms静止後の非ゼロ輪速目標で、直前最大20ブロックと発進含む161ブロックを送る。1ブロックは5 ms。終端保証はFR01のみ。 |
| 中央5 ms指令 | 0x91詳細50 Hz＋0x95短縮150 Hz。送信キュー投入後の実指令・COMMIT・前回のSTATE適用番号を区別。0x17単独は中央boot指定で詳細記録を有効化。長さとオフセットは[定義](../../firmware/include/protocol/v3_trace.h)。 |
| USB混雑 | 16 KiB FIFO。0x94は種別と長さ各1 Bに続く複数レコード。書込み失敗で消費せず、制御用1024 Bと次tickまで750 µsを確保。0x96は100 msごとの待ちバイト・ピーク・破棄・再試行・通常USB失敗・予約欄。0x93は両電源の状態・成功失敗回数・経過・電圧電流。実機帯域は未測定。 |
| RPM保留 | 各局0x5A1〜3の診断は50 Hzを基本に、保留時は次の空き診断枠でbus bit7を送信成功まで保持。時刻は通知時刻。複数事象が重なる場合は1件に集約。FR01の生RPMと新着を照合する。 |
| 旧MCAP | 生ファイルに加え `fullrate.index` に受信単調時刻nsと長さを保存。終了後に[変換](../../tools/fullrate/usb_mcap.py)で `/trial/usb` の受信列を独立したMCAPへ書き出す。従来の映像・十字線・送信列の再現は含まない。既存のMCAPからの読込みも維持。 |
| 採用外 | 反転許可C、停止保持D/E/F、旧摩擦補償は比較用・保留。収録の変更で自動採用しない。 |

### 複数条件の往復

`mode:=trial` に `multi_preset:=hold`（0.3 m・30 rpm・5秒保持×5往復）、`repeat30`（0.8 m・30 rpm・3秒×3往復）、`speeds`（0.8 m・15/30/45/60 rpm・3秒×各2往復）、`all`（この順で16往復）のいずれかを指定。`trial_config` と排他。実機は同じ起動の極性キャッシュ、中央と下位4局の版・起動番号、状態鮮度を照合。既存台上試験の低速始動と実極性はまだ未確認。**この統合は接地試験の許可を兼ねない。**

現地で中立から新しいOptions押下1回。複数条件専用では実R1を押さない。Ready後に中立を確認し、毎回のパッド読取りに基づいてホストが軌道許可ビットを送る。途中静止後は自動で次の区間へ進む。○・Options再押下・試験外のボタンや軸・切断・状態失効で停止。自動再開しない。通常trialと台上旋回の操作は変更なし。

[条件表と保持監視](../../tools/fullrate/multi_plan.py)を共用し、[標準ノードのプラン](../../ros2_ws/src/dsd_ros2/dsd_ros2/multi_trial.py)で静止が崩れたら連続時間を取り直す。旧版の0.25 m/s²台形速度と共通原点、帰着30 mm・2°、折返し50 mm、経路偏差150 mm、保持の逸脱制限を使用。旧ホストでの惰行補正は重ねず現行の中央軌道追従を使う。条件・往復番号・保持窓と再回転イベントは `/trial/status`、保存は `bag_profile:=control`。全区間原本との同時記録は `fullrate_dir` を指定する。

### 解析と検証

```bash
python3 -m tools.fullrate.decode "$B"
python3 -m tools.fullrate.usb_mcap "$B"
python3 firmware/scripts/test_fullrate_arm.py
```

- `motor_1.csv`〜`motor_3.csv` はR10互換。`applied.csv` は各5点ブロック先頭だけをID・駆動ms・適用連番で照合する。16 bitの周回を展開し、異なるboot・epochの混在、部分COMMIT、番号欠落、FIFO破棄、復号エラー、終端欠落を検出。ブロック途中の4標本に同じ指令が適用されたと推測しない。
- `central_ticks.csv` は中央時刻、周期、処理時間、送信状況。`usb_fifo.csv` は混雑履歴。`rpm_events.csv` は保留通知。`burst.csv` は旧発進窓。全区間と発進窓の判定を区別し、`fullrate.json` の `alignment` と各局の `continuous` を確認する。タイムスタンプ索引のないR10生ログは時刻を創作して変換しない。
- 5枚のARM模擬で各局3,515点、指令703件、各局703ブロック一致。発進窓3局合計2,715点。保留前256 rpmとイベント1件を確認。生USBと旧MCAPの復号結果を照合。シミュレーションと物理バス上の欠落・応答時間は別途評価する。
