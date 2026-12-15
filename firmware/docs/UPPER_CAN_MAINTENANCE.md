# 上半身F405のCAN更新と入力診断

2026-12-15に実機へ導入した [upper-can-dev1](../releases/upper-can-dev1/manifest.json) は診断専用。上半身のアクチュエーターを制御しない。

**機体の大元の電源による動力試験は中断中。** 上半身の装着後、24 V給電時に入力2系統の電圧低下・過大な電流表示と、Z軸24 Vコネクタ付近の発熱を記録した。大元の電源バスで逆接と現地申告。発熱部の交換・極性・保護の現地確認後、[コンタクタ試験](../PROGRESS.md#2026-12-15-逆接修正後のコンタクタとj401の通信)でJ401の2つのIDが各545件増加した。3.41秒で電流表示が診断用の停止条件に達し、負荷の切り分けまで一括給電を保留。[経過と測定条件](../PROGRESS.md#2026-12-15-上半身f405のcan更新と動力試験中断)

[グリッパー単体試験とR・Zの入力確認](UPPER_SERVO_BENCH.md)では、常駐ローダーはそのままで一時アプリに切り替える。

## 診断範囲

- mini PC → DaMiao DM-USB2FDCAN → 上半身 J301（PA11/PA12、CAN1）。Classic CAN 1 Mbps、標準11 bit。アダプターの設定は読出しのみ。上半身のロジックは5 V。旧診断の自発ハートビート、0x6E4エコーは廃止。現行版は照会に応答する。
- 上半身 J401（PB12/PB13、CAN2）は独立のモーター側。アプリは1 Mbpsで通常受信・ACK。受信済みの標準データフレームを最大24 IDまで記録する。各IDの件数と最終値は起動後の累積。1回の表示だけで現在の生存台数を数えない。異なるモーターが同じIDを使う場合は区別できない。
- 通常時のJ401へのデータ送信はない。明示したDMのIDレジスター読出しだけを許可する。ドライバーのEnable、制御、設定、保存、任意中継なし。サーボ、ファン、テープ出力も初期化しない。自動原点出しなし。
- 既存の[中央V2経由の更新](CLASSIC_CAN_MAINTENANCE.md)と同じパケットを使用。中央8506565fのClassic中継はnode 4と6のみ。上半身node 5は現状、上記直結。中央のリレー経由の更新・機体テープ上の進捗表示は未対応。

## 実機で押した端と入力の対応

SWDでPC0〜PC5を約165 Hzで同時に読み、各端を手動操作。6入力とも押下High・解放Lowの切替を観測。1点ずつ変化し、最後は全Low。機構の走行端、停止性能、断線検出は未試験。外部プルアップのため開路もHighになり得る。

| 機構での操作 | 実機の入力 | [設計表](../../hardware/upper-body-board/README.md) |
|---|---|---|
| θ時計回り（上から） | J502 / PC1 | J501 |
| θ反時計回り | J501 / PC0 | J502 |
| Z下限 | J503 / PC2 | J503 |
| Z上限 | J504 / PC3 | J504 |
| R収納 | J506 / PC5 | J505 |
| R伸展 | J505 / PC4 | J506 |

現物のθとRはそれぞれ設計の両端が逆。端子名の変更、配線の変更、制御への読替えはしていない。旧 `upper_limit_f405` のLow＝接点閉をそのまま機械的押下と解釈しない。原点出し実装に渡すビットは論理端の順なので、現状の生ビットを直接渡さない。

## Z系を外した切り分け

Zの24 V系で発熱の申告あり。未点検の機体に再通電しない。Z系と発熱部を切り離し、共通配線と残る負荷の健全性を確認してから、独立して保護した電源で1系統ずつ確認する方針。中央の動力リレーを操作する試験スクリプトはキットに含めていない。

ホストの `--watch 10` は上半身のJ301にだけ問い合わせる。J401で同じIDの受信件数と基板時刻の両方が進んだ場合だけ `progress` に含める。標準8 Bの0x201〜208かつ角度フィールドが8192未満の場合、[C610の返信仕様](https://rm-static.djicdn.com/tem/17348/RoboMaster%20C610%20Brushless%20DC%20Motor%20Speed%20Controller%20User%20Guide.pdf#page=9)に沿って候補ID・ローター角・rpm・電流rawを併記する。DMの要求応答は受信だけでは確認できない場合がある。ホストの `--dm-read` は別モードで、同一IDの複数台を同時に確認しない。

## 保守

初回のみJ201からSWD。以後の更新はJ301。個体UIDと退避はGit外。中央OFFで動力リレーが物理的に開いていることを現地確認し、ほかの中央USB利用・RCを終了して行った。ホストは更新時に中央V2のidle、motor_en=0、USB正常を読み、古い状態や不一致で中断する。論理値から実際の接点や端子電圧を判定しない。

1. 初回導入は `tools/linux/upper_can_swd.py` の退避のみで旧診断版と空き領域を照合する。書込みには整備条件の確認、同じ個体のUIDが必要。F405RG全1 MiB退避後、sector 0（16 KiB）だけ変更し、全域照合した記録を残す。既に導入済みの機体に初回手順を繰り返さない。
2. Linux x86-64、Python 3.12、pyserial、python-can、[メーカーSDK 1.1.0](https://github.com/dmBots/dm-device-sdk/tree/36a8b3971dc35608701d128f353a32cad3ee6cdb/C%26C%2B%2B/lib/v1.1.0/linux/x86_64)を使用。実機は34b7:6877、app v1.0.0.5、ch0、SP 75%。SDKライブラリのSHA-256を照合する。USBの一時ACLは再接続で失効し得る。SDKが再接続に失敗することがあるため、終了時に元のCDC接続を復帰する。低頻度の応答通知に約100 ms待ちがあり、実時間制御の性能は未評価。
3. 次の照会は動力OFFでロジックと接続条件を確認した場合の例。`ENROLL` は照合済みの初回SWD記録ディレクトリ、`SDK` は `libdm_device.so` のパス。現在の短絡調査中に給電を促す手順ではない。

```bash
REL=firmware/releases/upper-can-dev1
(cd "$REL" && sha256sum -c SHA256SUMS)
python3 tools/linux/upper_can_update.py "$REL" "$ENROLL" --sdk "$SDK" --limits
```

4. 通常はPINGでビルドタグとUIDを照合してから状態を取得する。アプリ配信には `--install --motor-power-off` が両方必要。BEGN前にUIDを照合し、DATAは16 Bずつ、DONE後にFlash CRC32再検証、RUN!後に1.5秒の無送信時間を置き、同じUIDとタグの連続した稼働時間を読む。タイムアウト時に自動復旧しない。RUN!後の応答だけが欠けた場合は、まず書込みなしで照会する。
5. 旧版復旧用に `upper_can_swd.py` の `--restore-from` で退避とUIDをオフライン検査できる。`--restore-uid` を伴う復旧は先頭16 KiBのみ書き戻しhaltで終了する。アプリ領域は残る。実機での復旧・電断は未試験。

F405RGのsector 3（0x0800C000）に長さ、CRC32、有効印DSDUPR01。sector 4（0x08010000）に上限64 KiBのアプリを置き、先頭+0x200の16 BをDSD-F405-UPPR-V1に限定する。別役割のイメージは消去前に拒否。更新対象はsector 3と4だけで、sector 11を含む他の領域に書かない。署名認証なし。信頼できる整備バス専用。

## 監視データ

[wire台帳](../../docs/communication/schemas/protocol-v2.json)の5分割。0x6B5にUPD1、0x6D5にUPA1またはUMN1。監視要求のpayload先頭12 BはUID。UMN1の先頭12 Bはマジック、非ゼロ照会番号、操作名。残る5語はlittle endian。

| 要求 | 引数 | 応答の5語 |
|---|---|---|
| PING | 0 | ビルドタグ、稼働ms、UID 3語 |
| STAT | 0 | 稼働ms、J401累積受信、ESR、FIFO溢れ、下位から各8 bitにID数・生Highマスク・10サンプル安定Highマスク |
| SLOT | 0からID数未満 | IDとDLC（上位16 bit）、累積数、最後の稼働ms、データ2語 |
| DIAG | 0 | J301 ESR・溢れ・送信失敗、除外数、J401の照会送信失敗 |
| LIMT | PC番号0〜5 | 生マスク、安定マスク、立上り数、立下り数、PC番号 |
| DMRD | 低16 bitが1〜15のDM ID、高16 bitが7または8 | 受理可否、要求累積、送信失敗累積、受理時刻ms、引数 |

DMRDは標準0x7FF・読出しのみ。受理とモーターの返信は別。ホストは受信数の増加、時刻、ID、レジスター、値を照合してから結果を返す。初期IDが同じ2台の分離識別、ID変更・保存はこの診断版の対象外。[DM-S3519-1EC説明書](https://github.com/dmBots/DM-S3519-1EC/tree/372bd0b5c4db577c7766c8c0ba1b7d371a9cac85/manual)の4、16〜18、21ページも参照。

### モーターID割当の注意

2026-12-15の外部給電でC610の0x201と、ID 1のDMの0x000が同数増えた。F405からモーターへデータを送らず、最終値は各82,701フレーム。[DM-S3519-1EC説明書](https://github.com/dmBots/DM-S3519-1EC/tree/372bd0b5c4db577c7766c8c0ba1b7d371a9cac85/manual) 7〜9ページでは、受信IDの下位8 bitが一致するとフィードバックし、速度モード宛先は0x200＋ID。C610のフィードバックIDと重なる。C610が1ならDMの受信ID 1を同一バスで運用する案は撤回。DMの返信先だけを変えてもこの重なりは消えない。フレーム長や運転モードは異なり、動作指令が実行されたことを示す観測ではない。

## ZだけのID設定用アプリ

`upper_z_setup_f405.elf` は通常ビルドから除外した一時アプリ。常駐ローダーと監視版へのID書込み機能の追加はない。F405のアプリ入替中は機体の動力と外部のモーター電源の両方を切る。中央リレーを使わず、発熱部を除外した独立・電流制限付き電源で、設定対象のDM 1台に限定する。物理的に同一IDのDMを複数つなぐとソフトから台数を判定できない。

- ビルドタグ `e8991d1a`（`47ccad43` の周期応答対応版）。J301の既存UID照合に加え、payload末尾の `Z012` を要求。通常時は自発送信せず、PING、STAT、SLOT、DIAGとBOOTに対応。監視版のDMRDや運動制御は含まない。
- `ZCHK` は引数 `0x00120002` に限定し、旧ID 1・返信ID 0と、ID 2への読出しが無応答であることを検査する。正常な場合だけ照合値を返す。接続確認済みのC610の静止時フレーム（0x201、8 B、角度8192未満、±5 rpm以内）と、ID 1でDisableかつ速度中立近傍のDMの周期応答を区別する。J401受信ごとに照合し、周期応答で設定返信が上書きされるのを防ぐ。未知の送信元・Enabled・受信溢れ・バス異常は中止する。
- `ZSET` は2秒以内に照合値が一致し、検査後の予期しない受信がない場合に1回だけ実行する。旧値を再確認し、返信IDを18、受信IDを2に限定して変更。両レジスターを再読出しし、一致したときだけ保存を1回要求。保存は全パラメーターに作用する。保存応答と両項目を確認する。明示的な仲裁負け以外は失敗時に再送しない。書込みの途中で止まった場合は一部だけ変わった可能性がある。
- `ZREP` で結果を照会する。応答5語は結果、段階、送信試行数、フラグ、ESR。段階12が完了。フラグbit0/1は各書込み応答、bit2は保存応答。別途、外部電源を切って通常版に戻し、再給電後に読出し直して永続化を判定する。個体ログはGit外へ置く。

## オフライン検証

```bash
cmake -S firmware -B firmware/build/upper-can -G Ninja -DCMAKE_TOOLCHAIN_FILE=cmake/arm-none-eabi-gcc.cmake -DUPPER_CAN_MAINTENANCE=ON -DODOM_CAN_MAINTENANCE=ON
cmake --build firmware/build/upper-can --target upper_boot_f405.elf upper_monitor_f405.elf upper_z_setup_f405.elf odom_can_f405.elf
python3 firmware/scripts/test-upper-arm.py firmware/build/upper-can
PYTHONPATH=tools/linux python3 -m unittest test_upper_can_update test_odom_can_update test_drive_can_update test_drive_can_recovery
```

実機版はArm GCC 13.2.1。命令試験はUnicorn 2でCAN、Flash、時間を模擬する。実ハーネスの動作や部品の損傷は判定できない。
