# mini PCへのファーム開発引継ぎ

## 2026-12-16 R-Z-サーボ統合ファームと安全順自動キャリブ

- 統合ファーム `upper_rzs_drive_f405`（`5c09dce8`、12968 B、CRC32 `7209e63c`）を F405 に配備済み。Z（DM ID 2, 250 Hz, Mailbox 0）・R（C610 ID 1, 1 kHz, Mailbox 1）・J601 サーボ（PA8, 100 Hz, OPEN `500 us` / CLOSE `1600 us` ハード固定）を 1 パケット同時指令（`RZS0`/`RZS1`, `10.0 Hz`）で駆動可能。
- `rzs_run.py --homing` で **Z下限 → Z上限 → Z上限 -25 mm 保持 → R収納 → R伸展** の安全順自動キャリブ後、そのまま DualSense 手動（左上下=Z、右上下=R、R1=開閉トグル、○=全停止）へ移行できる。24 V 励磁 1 回ごとに `central_v2_restart.sh` が必要。[記録](../../firmware/PROGRESS.md#2026-12-16-j601サーボ動作固定とr-z-サーボ統合駆動安全順自動キャリブかご持ち上げ成功)

## 2026-12-16 汎用R駆動版 `1b92d742`

F405に汎用R駆動版 `1b92d742`（6184 B、CRC32 `eb9d5b37`、1 kHz C610 ID 1制御）を配備済み。ブレーキ基板のクランプ閾値調整により満充電25 Vバッテリーで500 mm/s往復（最大1.49〜3.38 A）を完走。中央V2は `idle / motor_en=0`、次回給電前は `central_v2_restart.sh` が必要。R両端原点復帰は `rdrive_run.py --homing` 実装済み・次回実機確認。[記録](../../firmware/PROGRESS.md#2026-12-16-汎用r駆動ファームによる全ストローク同定500-mms達成ブレーキ基板閾値解決)

## 2026-12-16 汎用Z駆動版 `d7b26c80`

F405に汎用Z駆動版 `d7b26c80`（7820 B、CRC32 `b110fabd`、500 mm/s級＋CAN連続3回抜け耐性）を配備済み。PC側から `ZPAR`/`ZCMD` で目標・ゲインを動的変更可能。両端2段タッチ原点復帰（実測 `357.254 mm`）と `440 mm/s` 位置決めを完走済み。中央V2は給電1回ごとに `central_v2_restart.sh` が必要。ログ・ランナー（`zdrive_run.py`）はGit外当日フォルダー。[記録](../../firmware/PROGRESS.md#2026-12-16-汎用z駆動ファームによる全ストローク同定高速化両端原点復帰)

## 2026-12-16 Z一励磁三条件

試験版 `fe1d2876`、`speed_sweep=True`、モード4。前回と同じ追従支持・空荷・監視付き共通給電と25 ms一時設定が前提。実機は初段で通信監視停止。停止後のZSEGで区間別の試料数を確認する。再接続だけで再始動しない。[記録](../../firmware/PROGRESS.md#2026-12-16-z一励磁三条件)

## 2026-12-16 Z上昇の速度停止

10 mm上昇の専用モード3は追従保持支持・空荷で2回とも速度停止。ZLFTは指令mN·m、絶対生値（符号なし16 bit）、速度、報告トルク。再始動は行わず、位置差分・速度の立ち上がりを検証する。[記録](../../firmware/PROGRESS.md#2026-12-16-zの10-mm上昇試験)

## 2026-12-16 Zの倍率確認

上半身F405は監視版 `6621f1d0` へ復帰。試験版 `0373a912` のZKTRは無励磁照会専用でその起動中の駆動準備を拒否する。KTは0.0、減速比19.2032。10 mmの折り返し積算はホスト試験まで。[記録](../../firmware/PROGRESS.md#2026-12-16-zの10-mm相対移動の検討とドライバー照会)

## 2026-12-16 トルク各段500 ms

実機は監視版 `6621f1d0` に復帰。各段500 msの試験は `fcd601f2` で498点目まで収録。J301受信修正版 `a306c860` は未配備。試験時は上半身の版とホストのTAGを揃える。記録は[試験ログ](../../firmware/PROGRESS.md#2026-12-16-zトルク各段を500-msに延長)。

## 2026-12-16 Z上向きトルク段階試験

上半身F405は監視版 `6621f1d0` に復帰。試験版 `cbeaaf70` の追加モードはホストの `torque_steps=True` で選び、ZARMの引数2と返信の一致を確認する。ZTQTの先頭列は符号付き指令mN·m、ZTRCの先頭列は位置差カウント。上向き0.20 N·mまでの全5段で最大変位は13カウント。[実測記録](../../firmware/PROGRESS.md#2026-12-16-zの上向きトルク段階試験)

## 2026-12-16 上向きランプ試験後

上半身は監視版 `6621f1d0` に復帰。試験版 `e986e725` の上向き一回試験は静止判定内で終了した。手動計測の座標は給電をまたいで再利用しない。上下端の減速域はホスト模擬のみ。[記録](../../firmware/PROGRESS.md#2026-12-16-zの減速域と上向き試験)

## 2026-12-16 Z座標の読出し

上半身F405は監視版 `6621f1d0`。常設の監視版用ローダー台帳でUIDを照合し、`upper_rz_inputs.py` の `--z-position` でZPOSを受信。J401送信はなく動力OFF時の現在座標はnull。手動収録の生ログはGit外。別給電の上下2本を `python3 tools/linux/upper_z_calibration.py 上昇.log 出力.csv --descent 下降.log` で処理する。手動ログのカウントはセッションごとにリセットし、上向きがZ正。実測値は[履歴](../../firmware/PROGRESS.md#2026-12-16-z手動ストロークと位置換算)を参照。

## 2026-12-15 Z軸の入力電源確認

mini PCへ監視専用の ~/upper-check-1215/upper_z_supply.py を配置しSHA256一致。中央USBを他プロセスが使っていない状態で動力OFFのまま `python3 ~/upper-check-1215/upper_z_supply.py --seconds 6`。電源投入・CAN操作・更新機能なし。Z軸試験ホストは模擬通信のみで確認。共通給電での運転は保留。[測定条件](../../firmware/PROGRESS.md#2026-12-15-z軸の電源監視と停止要求)

## 2026-12-15 Z軸の模擬試験後

試験版3b8a80c8はビルド・模擬試験のみ。前回書込みの監視版9010512eを維持。tools/linux/upper_z_probe.py は入出力を注入する試験用処理。実機用起動処理・電源監視との統合と負荷別点検は未完。θは切離し、足回りは接続されたまま。再接続時の自動起動や一括給電は行わない。[詳細](../../firmware/PROGRESS.md#2026-12-15-z軸の無通電試験)

## 2026-12-15 Z軸の再開点

上半身の実機は通常監視版 `9010512e`。ZのID再照合まで。試験版 `97a7ee91` はビルドのみで未配備。次回は作業ブランチ `codex/g474-can-maintenance` でホスト側と停止試験から再開。USB再接続後はアクセス権と接続先を再確認。外部動力の状態は中央の表示と独立。[保存記録](../../firmware/PROGRESS.md#2026-12-15-z軸試験版の作業中断)

## 2026-12-15 J601とJ801

J601は機械側を切り離し、DS3225の小幅往復を確認。リンクを組んだ開閉範囲は未確認。J801はMCUの信号検出とDMA完走を確認したがテープは発光せず、端子実測は保留。各試験後に上半身の通常監視版へ復帰した。[実機記録](../../firmware/PROGRESS.md#2026-12-15-上半身j801の低輝度ledテープ試験)

## 2026-12-15 上半身のCANとZのID

上半身の現在の実行版は監視版 `9010512e`。Zは受信2、返信18（0x12）で電源入れ直し後に照合済み。M2006用C610は1（0x201）。θはLED消灯。Zだけ給電を切ると宛先1・2のどちらもACKなし。θのIDは未確認。θの電源経路とドライバーを先に点検する。C610が1のときはDMの受信1と重なるので、全接続でIDを書き換えない。[保存と読戻し記録](../../firmware/PROGRESS.md#2026-12-15-zのdm3519を受信2返信18に設定再給電後も一致)

## 2026-12-15 上半身の動力試験中断

**機体全体の動力再投入を保留。** 逆接修正後はコンタクタからの給電約2.9秒でJ401のC610とDMのフレームが各545件増加。約3.41秒で入力電流の絶対値25.275 Aを検出して停止。原因負荷不明。[再試験記録](../../firmware/PROGRESS.md#2026-12-15-逆接修正後のコンタクタとj401の通信)

修正前の状況も記録しておく。 給電時に入力2系統の電圧が低下し、過大な電流表示が8報続いた。現地で短絡とZ軸24 Vコネクタの発熱を申告。点検が済むまで同経路での給電・走行・原点出しを進めない。中央の最終読戻しはidle・motor_en=0。機体側の大元の電源バスで逆接の申告あり。リレー外の外部給電ではJ401でZのDMとC610の応答を確認。外部電源のON/OFFは中央のmotor_enから判定できない。

上半身のJ301はmini PC → DM-USB2FDCAN直結、上半身のJ401はモーター用。作業ブランチ `codex/g474-can-maintenance` の上半身専用CANブート・監視アプリ `9010512e` を導入済み。中央8506565f経由の上半身配信は未実装。設定中は一時的に `e8991d1a` に切り替わる。UID・実行版と外部電源を照合し、設定後は監視版の復帰を確認する。θ・R両端は実機と設計の対応が逆。[実測記録](../../firmware/PROGRESS.md#2026-12-15-上半身f405のcan更新と動力試験中断)

## 2026-11-24 中央V2の測輪カウント中継

中央V2は `codex/central-v2-monitor` の `4c2e8b9`。中央だけを更新し、全512 KiBのFlash読戻しが一致。無励磁で駆動3基各100周期、姿勢168件・生カウント84件を取得し、復号エラーと連番欠落は0。終了時は中央idle・`motor_en=0`。直動での収録と動きの採点は[自動直動試験手順](../testing/AUTO_STRAIGHT_LOOP.md#4-1セッションの手順)を使用する。

## 2026-11-22 中央V2 100 rpm中継試験版

中央V2は `codex/central-v2-monitor` の `d60e2d4`。直前のLED正常・異常対応45 rpm版と事前のFlash全体を照合して更新した。全512 KiBの読戻し一致、起動後の中継上限100 rpm、無励磁で全3輪のゼロ指令各100周期とODOM復号エラー0を確認。詳細は [ファーム進捗](../../firmware/PROGRESS.md) に記録。

## 2026-11-22 正常・異常LED対応版

現在の中央V2は `codex/central-v2-monitor` の `e7171fd`。
RC保持・45 rpm中継・LED dev.3互換。ユーザー確認の駆動24 V OFFで中央のみ更新し、
512 KiB全領域を照合。無励磁で模擬異常を送ってLED ID09を確認したため、現在は
確認用の黄色を保持している。中央idle・motor_en=0。次の自動試験開始または中央再起動で解除する。

## 2026-11-22 自動直進試験と紫LED表示

当時の中央V2は `codex/central-v2-monitor` の `a32447b`、RC保持・45 rpm中継・
LED dev.3互換版。中央のみ書込み、全512 KiB読戻し一致。下記の駆動出力無効版は退避済み。
LEDは自動試験中に表示ID 2（紫の往復光点）、終了後に待機のID 0へ復帰した。
試験後に中央のidle・motor_en=0を確認。駆動24 Vの物理状態は停止後未確認。

右壁基準の片道35 cm・5 rpm試験は往路約267 mmで時間切れ。
直進中のODOM横ずれ最大6.5 mm、壁間隔の変化最大23 mm。復路なし。
その後、保存した原点への8 rpm上限の後退復帰を実施。推定残差は前方2.7 mm、左0.4 mm、
相対方位+1.88°。外部基準による位置精度は未測定。次の短距離試験は向きを揃えて開始する。

## 2026-11-22 6 m直動治具・LED

中央V2は `codex/central-v2-monitor` の `69a9d92` を、LED dev.3互換の
**駆動出力無効版**として書込み済み。全512 KiB読戻し一致、`motor_en=0`。
駆動24 Vはユーザー確認で物理OFF。J401のLED応答とF405の融合位置・生カウントを
同時に確認した。前回の1200 rpm RC版の全FlashはGit外に退避済み。
直動試験時は[記録・解析手順](../testing/ODOMETRY_IMU_EVALUATION_PLAN.md#6-m直動治具での並進評価)を使う。
駆動試験に戻る場合は対象のRC版を照合してから中央を更新する。

## 2026-11-21 ロボット搭載mini PCの停止時引継ぎ

**停止状態**。最後の手動走行はDualSenseの○で終了。中央V2 USBから `port=idle` と `motor_en=0` を読戻し、走行・自動試験プロセスの終了を確認した。駆動用24 Vの物理遮断は未確認。

| 対象 | 現状 |
|---|---|
| 中央STM32G474 V2 | `codex/central-v2-monitor` の `53a27d1`。RC保持版の車輪中継上限1200 rpmをUSBで読戻し。書込み後は全Flash一致、無励磁で駆動3基が各100周期受理。 |
| 駆動・ODOM | 駆動3基はRC dev.13（`4b498a81`）、F405のODOM poseを中央USBで受信。今回の駆動側変更はID1の原点のみ。 |
| 手動操作 | `tools/linux/manual_rc_session.sh rate-ff 30` で低速確認。Options後に中立R1で舵を揃える。右スティック上下で前後・左右で旋回、左スティック左右で斜め方向を指定。十字キーで速度段、○で終了。 |
| 高速制御 | 600 rpm超の設定は前進の加速要求400 rpm/s、旋回後の実舵角整列あり。旋回上限45 rpm、斜め・後退上限600 rpm。選択式の前進計測モードはR1解放から停止までをログ化。 |

### 確認できた結果

- 左壁LiDAR付き自動試験は30往復をレビュー済み。走行速度が上がるほど方位過渡と累積左寄りが大きい。横補償は試験用。Claudeの角速度ループ・学習FFは手動の `rate-ff` から選択済み。比較試験の判定は今後行う。
- 旋回姿勢で終了した実機を再起動し、車輪指令ゼロで前進舵角へ戻ることを確認。通常手動で旋回45 rpm指令・ODOM角速度約39°/s、斜め入力も確認した。
- 最後の手動走行は車輪指令750 rpm、ODOM速度ピーク2.75 m/s、方位保持誤差ピーク9.62°。停止しきい値は10°。1200 rpmは中継版の上限。750 rpm超の接地到達と高速停止距離は未確認。
- ID1はジグ原点が繰り返し変化。最後の保存はsequence 6、再起動後0カウント、CANでも0°。原点値とFlash退避はGit外。

### 次回の開始点

1. ID1のエンコーダーと軸の固定を確認。必要なら24 V OFF・ジグ固定で `tools/linux/id1_jig_zero.py` を読取りとして実行し、差が再発したか記録する。保存手順は [基板立上げ手順](../../firmware/docs/BOARD_BRINGUP.md)。
2. ジグを外し、監視下で低速手動から始める。同じ原点・操作条件で前後を分け、各輪実測と指令、方位誤差、減速距離を比較する。これを揃えてから900 rpm以上を再評価する。
3. ClaudeのPIと角速度ループ＋学習FFの比較を再開する場合は [自動直進試験](../testing/AUTO_STRAIGHT_LOOP.md) の計画を使う。手動操作は評価用の壁・枠の準備を要しない。

手動操作の詳細は [中央V2 RC手順](../communication/CANABLE_RC_V2_BENCH.md)、Flashと原点の記録は [ファーム進捗](../../firmware/PROGRESS.md)。生ログ、個体校正値、Flash退避は `.local/` に保持。

以下は11月7日以前の構成・作業履歴。

## 2026-11-07 最終停止・Claude引継ぎ（最優先）
全3基はRCdev5/buildb16da510。ID1をジグ固定/24V OFF申告で再校正し、出力禁止commissionから同RC版へ復元済み。画像/原点保持とFlash校正CRCを読戻し確認、復元後の動作試験は未実施。ジグ装着・操作runner停止。
**取付の正しいユーザー指定はID3ジグ0が機体正面、前進平行はID1時計回り60deg（局所-60）/ID2反時計回り60deg（+60）/ID3=0deg。原点は放射状120deg。**
**現host geometryファイルと共有exampleには、誤ったID2正面モデルが残る。未修正のままRUNしない。** wheelの180deg反転補償も整理が必要。ユーザーが実装継続を止めClaudeへ移管、最後はID1のRC版復元書込みだけ指定。以後の変更/試走なし。詳細はfirmware/PROGRESS.md末尾。


## 2026-11-07 CANable暫定RC・全3駆動へ同版導入（最新）
**最新は全3基同版:** ID1/2/3=drive-rc0.1.0-dev.5/buildb16da510。診断購読失効で誤停止する旧処理をdev5で修正し、全3基でJG1を止めた1秒超/100COMMITの出力OFF試験PASS。全Flash退避・画像読戻し/原点保持確認済み。
ユーザー確認した固定120deg取付を適用。ID2ジグ0degが正面、正面の局所目標はID1+120/ID2=0/ID3-120deg。旧仮正面schema1は廃止しschema2 geometryへ置換済み。実機の平行精度/回転方向は再確認待ち。全3基の新Options待機へ戻す。実際のrunner有無は次の作業開始時に確認する。
CANable直結、DualSense Bluetooth、右stick縦=wheel前後・左stick横=3基共通舵角。Options開始/R1/○停止、方向キー↑↓速度10〜100％（初期20％）。
全3基出力OFFのstage/COMMIT20回PASS、同時RC実動作はこの記録時点で未確認。中央電源/ESTOP入力/ODOM監視なしの外部給電bench。
実行tools/linux/canable_rc.py、仕様[CANable暫定RC](../communication/CANABLE_RC_V2_BENCH.md)、現状/生ログはfirmware/PROGRESS.md末尾を優先。


更新: 2026-11-06。最初にルートAGENTS.md、PROGRESS.md、firmware/PROGRESS.mdを読む。

## 2026-11-06 I2C2台同時ACK確認（最新）
同じI2C専用FWで0x45/0x44（68）の両方ACKを3/3確認。2台同時address応答が成立。測定レジスタ/長時間安定性は未確認。ログ.local/firmware/tests/2026-11-06_i2c-debug/both-connected、詳細firmware/PROGRESS.md。現中央Flashはi2c-debug0.1.0-dev.1/CAN無効/motor_en0、中央CAN/ID1発熱未解決・ID3原点未保存。

## 2026-11-06 I2C2台目0x44応答（履歴）
同じi2c-debug0.1.0-dev.1で2台目0x44（68）ACK3/3へ復帰、0x45/0x41はNACK。1台目0x45も前にACK3/3確認済み。2台同時接続/測定値は未確認。具体的な復帰前変更は未申告。ログ.local/firmware/tests/2026-11-06_i2c-debug/second-check-r02、詳細firmware/PROGRESS.md。中央の現Flashは以下I2C専用のまま。

## 2026-11-06 I2C専用診断（現在の中央Flash）
中央はcentral-i2c-debug0.1.0-dev.1/central_i2c_debug。GPIO2/8 LOW、CAN/SPI/ODOM/LED/通常USB monitor/校正なし。Matek接続I2C0 SDA18/SCL19/100kHz、USB pのaddress-only probeで0x45 ACK3/3、0x44/0x41 NACK。0x44は既存ジャンパ済み申告を保持。ID registerや測定値は今回未読。前回バッテリー/今回24V直流電源の条件差も申告あり。中央CAN不通/ID1 AMT222発熱は未解決、ID3原点未保存。詳細firmware/PROGRESS.md。

## 2026-11-06 PC–CANable–ODOM直結10秒正常（比較基準）
r03でODOM boot22/buildac71d16cのPOSE1000/IMU500/HEALTH/RAW/QUALITY各100block受信、全5kind欠落0/CRC等復号error0、health errors0/dropped0・pose validity63。CANable停止済み。復帰前の変更箇所は未申告で原因未確定、Teensy経路の正常確認ではない。証跡.local/firmware/tests/2026-11-06_odom-direct-r03、最終OD2購読4200100。中央dev.20、ID3原点未保存、ID1エンコーダ発熱未解決。詳細firmware/PROGRESS.md最上段。

## 2026-11-06 休憩後ODOM–CANable直結を再開（履歴）
ユーザー接続済みで再開。CANableは一度DFU認識/通常CDC不在、BOOTを外して挿し直し後b158aa7通常モードへ復帰。ODOMへClassic1Mbps OD2購読10秒/96要求を送ったが受信0、CANable停止済み。ODOMのPOWER/RUNと脱落コネクタ箇所を確認待ち。中央Flashはdev.20のまま、駆動3枚無給電の前回確認を保持。詳細firmware/PROGRESS.md最上段。

## 2026-11-06 コネクタ脱落・休憩で停止（履歴）
ユーザーが接続準備中にコネクタ脱落を報告して休憩。箇所/破損程度未確認、CANable–ODOM直結試験は未実行。現在の中央は下記dev.20、USB取得終了/追加指令なし。ID1 AMT222発熱/再発があり、駆動3枚無給電のユーザー確認を保持するが、休憩時の全枝給電断は未確認。PC共用電源を切る案内はしない。再開は脱落部の無通電確認/修復とエンコーダ発熱切分から。詳細firmware/PROGRESS.md最優先節。

## 2026-11-06 ID1発熱・ODOM単独監視（現在の中央Flash）
中央はdev.20/build9e3c5c58/central_odom_monitor。CAN1 OD2購読のみ、駆動CAN3/LED/I2C/coil/校正EEPROM無効、GPIO2/8 LOW。中央とODOMだけの給電をユーザー確認し12秒未受信。PC–CANable–ODOM直結の準備待ち。最新購読3000122、直結試験は4000000以降を準備。
ID1 AMT222本体の異常発熱/再発あり。SWD角度は取得できたが発熱原因未確定。ユーザーが現在駆動3枚を無給電にしたと確認、再通電は切分条件を揃える。PC共用電源まで切る案内はせずロボットの枝を分離する。ID3原点未保存。詳細firmware/PROGRESS.md最上段。

## 2026-11-06 CAN2 GPIO信号診断（履歴）
中央はcentral-can2-debug0.1.0-dev.5。停止/Freeze、GPIO1 TX HIGH/GPIO0 RX入力、GPIO2/8 LOW。通常monitor/校正/LED/CAN3なし。dev.2の2秒TX切替をトランシーバ1番でユーザー実測確認。dev.4のCANable Classic入力/最終dev.5の自己TX短パルスでRX GPIOエッジ未検出。S(pin8)電圧の回答待ち。電源/導通確認済み申告を保持。dev.3のGPIO開始LOW不備は修正・当該試行除外。詳細firmware/PROGRESS.md、操作はTEENSY_USB_MONITOR_V1.md末尾。ID3原点未保存。

## 2026-11-06 CAN2単独診断（履歴）
中央はcentral-can2-debug0.1.0-dev.1/central_can2_debug。CAN2のみClassic1Mbps、GPIO1TX/GPIO0RX、GPIO2/8 LOW固定、停止/Freeze済み。内部20/20正常、CANable直結の外部送受信は双方0。USB l/e/sは診断専用で、通常monitor/校正/LED/CAN3は起動しない。次は無給電のTeensy本体信号端子–トランシーバ導通（CAN2 GPIO1→TXD1/GPIO0→RXD4）を確認。電源はユーザー正常報告済み。ID3原点未保存。詳細firmware/PROGRESS.md。

## 2026-11-06 CAN3単独診断（履歴）
中央はcentral-can3-debug0.1.0-dev.4/central_can3_debug。GPIO2/8 LOW固定、CAN3以外のCAN/LED/I2Cと通常USB monitor/校正機能なし。現在停止/Freeze済み。内部FD+BRS61/61正常、外部Classic/FD-no-BRS/FD+BRSはCANable未受信。旧dev.15でも不通を再現。ユーザーのトランシーバ給電確認済み申告を保持し、次はテスターでTXD/RXD電圧→無給電端子導通。ID3はdrive dev.4/原点未保存。詳細firmware/PROGRESS.md、診断操作TEENSY_USB_MONITOR_V1.md末尾。最新購読2000244。

## 2026-11-06 CAN1監視への切替（履歴）
中央Teensyはdev.19/build777ddaca、central_usb_monitorの出力禁止版（sensor CAN1、coil無効）へ変更。CAN1のODOMは10秒未受信、CAN3も未受信で物理経路切分中。ID3は校正対応drive dev.4/builded4c6d2c導入済み・原点未保存。以下の中央dev.18未導入/旧dev.15最終は過去記録。詳細firmware/PROGRESS.md。

## 2026-11-06 継続原点設定の実装（導入待ち・最新）
USB→Teensy→CAN3の原点ARM/COMMITを実装。候補駆動dev.4/ed4c6d2c、中央dev.18/a36af817はbuild/host試験済み、output/firmware/releasesに保存。今回SWDは対象電圧0.001601Vで未接続、Teensy USB未検出のため、新候補書込み/原点保存はしていない。ジグ装着はユーザー申告済み。再開時はモーター24V OFF・制御電源ON/Teensy USB接続から確認し、DIP3/Flash退避→候補導入→tools/usb/teensy_calibrate.py→Flash/再起動保持を検証する。詳細firmware/PROGRESS.md最上段。以下のdev.3導入は今回の校正実装前の履歴。

## 2026-11-06 修復ID3への導入（履歴）
ユーザーの修復・接続済み申告と導入依頼により、ID3のG474/512KiB/DIP3をSWD確認。全Flashは空で、全退避後に検証済みdrive-closed0.3.0-dev.3/build189f01a4を書込み、画像完全一致・起動selftest0/fault0・AMT読取り・出力OFF/電流0を確認。原点は空のまま。CAN対向/C620/動作は未検証。次は原点設定と出力禁止通信確認。詳細はfirmware/PROGRESS.md、個体記録は.local/firmware/deployments/2026-11-06_id3-repaired/。

## 2026-11-06 修復前の保存状態（履歴）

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

### 2026-11-06 CAN2直結ソフト切分け中
バッテリー監視復元候補は `output/firmware/releases/central-battery-monitor-0.1.0-dev.4/`（build7e7bbf79、HEX SHA256 5bbd944f70d0591c2b0444d7b82b746816305a6c7b7639f82a221768e8674ae4）。ユーザー申告の現配線は中央CAN2–CANable直結。ソフト診断で中央を書換えるため、現在FlashはUSB読戻し/作業ログを優先。CANable b158aa7はLコマンド未対応、Eは累積エラー。0x44のジャンパ68設定/2台LED点灯は確認済み、再設定を前提にしない。発熱したID1を含む駆動枝は最後の申告で無給電。

CANソフト診断終了後の最新: Teensyはbattery-monitor dev.4/build7e7bbf79へ復元、USB 5秒で0x45 valid26、0x44 invalid26、decode0。CANable閉局。CAN2外部全条件0、内部各CAN正常、BIT0_ERRとGPIO pulse RX無反応で外部経路が疑わしい。診断詳細は `output/firmware/tests/2026-11-06_can-software-check/REPORT.md`。ユーザーは前には送受信できていたと再強調しているので、固定的な設計誤りの断定を避け、交換/接触/給電/損傷を比較する。

最新21:50ごろ: ユーザーCAN2トランシーバ交換済み。中央はCAN2 r04診断版で停止中（この時点ではbattery版未復元）、CANableは従来1台だけで閉局。内部576/576/ECR0、外部双方0、RX0が以前HIGHからLOW固定へ変化。次は通電中U311 pin4 RXDとGPIO0の状態比較。詳細はfirmware/PROGRESS.mdの交換後項。

最新CAN3 r07: ユーザー直結確認後can3-new-canable.hexへ切替。Classic1MbpsでCANable240受信/中央echo235一致、双方向成立。設定切替を含むECR99があり安定性/FDは未検証。現中央はCAN3専用診断・Freeze停止/GPIO2/8 LOW、CANable閉局。詳細firmware/PROGRESS.md末尾。

最新CAN1 r08: CAN1直結の外部8条件は双方0、内部576/576/ECR0。中央はcentral_can_check1診断版/Freeze停止/GPIO2・8 LOW、CANable閉局。CAN3疎通成立と区別し、次はCAN1外部経路。詳細firmware/PROGRESS.md末尾。

最新CAN3再試験r11: 中央は保存can3-new-canable.hexのCAN3専用診断版、Classic1Mbps。CANable受信240、中央返信一致235。試験後停止/CANable閉局、GPIO2/8 LOW。詳細firmware/PROGRESS.md末尾。

最新CAN2再試験r12: 中央は保存can2-r04.hexのCAN2専用診断版、Classic1Mbps。CANable受信0、中央受信0。試験後停止/CANable閉局、GPIO2/8 LOW。詳細firmware/PROGRESS.md末尾。

最新r16: 中央は保存CAN1 r08診断HEXへ変更、Classic1Mbps8条件でCANable受信240/中央受信353。終了Freeze/CANable閉局、GPIO2/8 LOW。詳細firmware/PROGRESS.md末尾。

最新r17: 中央は保存can2-r04.hexのCAN2診断版へ変更、Classic1Mbps8条件でCANable受信0/中央受信0。終了Freeze/CANable閉局、GPIO2/8 LOW。詳細firmware/PROGRESS.md末尾。

最新r18: CAN2もClassic1Mbpsで双方向成立（CANable240受信/中央返信234一致）。現中央はcan2-r04診断版/Freeze停止、CANable閉局、GPIO2/8 LOW。CAN1/CAN3と合わせ各バス個別疎通は成立したが、復帰原因・安定性・同時動作・FD/BRSは未確定/未検証。詳細firmware/PROGRESS.md末尾。

現配線の訂正（ユーザー確認）: 全基板搭載/接続、CAN1=ODOM、CAN2=LED、CAN3=駆動3枚。これまでのCANable試験で他基板切離しは未確認、各実基板の疎通証明ではない。現中央CAN2専用診断停止中。既存monitorはLEDとODOMが同じ選択busを共用するため現3バス監視には修正が必要。詳細firmware/PROGRESS.md末尾。

最新全基板同時診断: 中央all-bus-check0.1.0-dev.1（output/firmware/releases/central-all-bus-check-0.1.0-dev.1）、15秒後active0/GPIO2・8 LOW。CAN3駆動ID1〜3のSTATE FD+BRS各約3000件、CAN1 ODOM5kind受信、CAN1/3 ECR0。CAN2 LED応答0/ECR128、次はLED経路。raw.local/firmware/tests/2026-11-06_all-bus-check/。データCRC/欠落/回転は未検証。

最新r03: LED接続後、同all-bus-check dev.1の15秒で全基板同時受信成立。CAN1 ODOM5kind、CAN2 LED STATUS151/検証済150・IDENT15、CAN3駆動STATE ID1/2/3=2984/2994/2993（FD+BRS）。終了全CAN ECR0/tx_failed0/motor_en0/active0、購読9001296。現中央は専用診断版のまま停止。CRC/連番完全性/回転は未検証。raw.local/firmware/tests/2026-11-06_all-bus-check/r03.jsonl。

## 2026-11-07 ID3原点設定完了（最新）
ユーザーのジグ固定/モーター24V OFF確認でID3 raw2297をzero2297/seq1として1回保存。全Flash事前退避、原点page CRC読戻し一致、ID3 SWD再起動boot7→8後info_flags7/steer_rad0/fresh/sample_errors0。電源完全OFF→ONと回転は未試験。中央はcentral_calibration_monitor/dev.21/build8d2ca860へ変更済み、GPIO2/8 LOW/coil無効/LED送信無効/電源ロック。CAN1 ODOM/CAN3 drive監視、LED CAN2監視はこの版に含まない。購読14000000以降。個体ログ.local/firmware/tests/2026-11-07_id3-zero/、詳細firmware/PROGRESS.md末尾。

最新ID3動作準備: 中央central-id3-motion0.1.0-dev.1専用固定試験版（wheel0/steer+5deg/2秒）、h heartbeat/a power/g START/s stop。初期motor_en0。ユーザー24V ON/ESTOP解除申告だが実測estop_n1、ID3 boot9/used1。trial-r01はpreflight拒否しa/g未送信、停止sのみ。動作/励磁なし。現在GPIO2/8 LOW、ID3 STOP latched、次はESTOP入力成立と既存used履歴切分。原点は保存済み2297のまま。詳細firmware/PROGRESS.md。

最新ESTOP専用診断: 中央はestop_input_v2へ変更（CAN無効/GPIO2・8 LOW）。GPIO3 HIGHを3秒再現、edges0/電源faultなし。補助入力GPIO4/5はRev1で省略のため診断根拠にしない。次はLOOP_RETURN対GND_CTRL_LEDとTP401対GND_CTRLを実測。詳細firmware/PROGRESS.md。

最新2026-11-07 LED連動: ユーザー指定で通常コンタクタOFF=白い呼吸、ON=通常、ESTOP=赤2連点滅へ変更。LED dev.4/build4b199493へSWD更新/読戻し一致。現中央central-id3-motion0.1.0-dev.2、GPIO2・8 LOW/START未送信、LED active15確認。ID3 boot11/reason8/used1で動作前の再準備が必要。OFF白実機確認済み、ON通常/押下赤の新版実機遷移は未試験。詳細firmware/PROGRESS.md最新節。

最新ID3試行: 中央central-id3-motion0.1.0-dev.6（購読23000000以降）。a時gate_active/permit/出力GPIO2 DRは1だがpin2入力読取り0、C620 feedback invalidでg未送信。sでOFF終了、gate_used1。ID3 boot11/reason7/used1、SWDはID3接続確認済み、reset/Flash変更なし。次はGPIO2実電圧/負荷切分。詳細firmware/PROGRESS.md最新節。

## 2026-12-13 駆動CAN更新の初回試験候補

初回のみST-Linkで常駐ローダーを入れ、以後は現行中央V2のUSBから更新する。配布候補は `firmware/releases/drive-can-maintenance-dev16/`。コマンド、対象識別、個体別退避、復旧条件は[初回試験手順](../../firmware/docs/DRIVE_CAN_MAINTENANCE.md)。ID1〜3とも導入済み（cbc11e52）。以後はUSB再配信を使う。旧配置の汎用書込みはローダーを消す。3基各100周期の無励磁確認まで完了。走行は未評価。再送・USB同期の修正と旧版復元ツールを含む `output/handoff/drive-can-maintenance-dev16-r3.zip` を使用し、展開後の drive-can-kit 直下で `sha256sum -c SHA256SUMS` を確認する。個体別の退避と復旧履歴は .local/firmware/deployments/ に保持。[試験記録](../../firmware/releases/drive-can-maintenance-dev16/evidence/RESULTS.md)

## 2026-12-13 J401 Classic CAN

中央V2 a2e11ebdからF405 dev10（5da344d6、config5）とLED dev5（79f7e366、profile 2）を更新できる。mini PCの `$ROBOT/.local/firmware/classic-can-20261213/classic-can-kit/` または `output/handoff/classic-can-20261213.zip` を使う。展開直下で `sha256sum -c SHA256SUMS` を確認。個体記録は非公開で、配備先の隣の `records/` から参照。旧配置の汎用SWD書込みを避ける。[初回導入・更新・復旧](../../firmware/docs/CLASSIC_CAN_MAINTENANCE.md)

### 2026-12-13 CAN更新の共通表示

現在は中央8506565f、LED dev7（cbd9aac1）。駆動3基はdev16、ODOMはdev10のまま。機体のテープは全宛先のCAN配信に連動する。LED用の新ツールは現在の版を照合して表示付き更新を自動選択する。mini PCでは `$ROBOT/.local/firmware/can-update-display-20261213/update-display-kit/` を使う。再配布は `output/handoff/can-update-display-20261213.zip`。個体情報は含めない。旧キットに含まれるLEDはdev5なので日常更新には使わない。[照合、書込みなしの確認、配信と復旧](../../firmware/docs/CAN_UPDATE_WAVE.md)

配布物のSHA-256は `62906e68ade938958456e9cf1b67af7003ecba9cc35fca94ca37372f22e7502d`。再梱包は `python3 firmware/scripts/package-classic-can-kit.py --indicator 出力先.zip` を使う。12/13にmini PCの展開版から全5宛先の表示を確認済み。
