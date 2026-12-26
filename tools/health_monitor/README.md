# SWERVE TRACE

SWERVE TRACE（スワーブトレース）はロボットの正常性（CAN バス健全性・INA228 バッテリー電圧/電流・駆動 3 ユニットの電流/温度/エラー/鮮度・F405 ODOM/IMU）を **読み取り専用** でリアルタイム監視する軽量モニターです。アクチュエーター指令や電源 ON / Flash 書込みは一切送信しません。

## V3 の停止理由と 3D 記録再生

[SWERVE TRACE の操作・判定根拠・対応形式](../../docs/software/V3_FLIGHT_RECORDER_AND_BLOCKER_UI_2026-12-26.md)。画面上端の運転状態を押すと「計測」「診断」「入力」を開けます。待機中や異常時は停止理由と再開条件を上端に表示します。電源・CAN・駆動・イベントの詳細は下にスクロールします。

- フォルダーから試験名、日付、ID を検索します。単一 MCAP を選んで「先頭から再生」を押します。JSONL は再生と追従を選べます。
- 「機体追従」「俯瞰」「全景」を切り替え、ドラッグで回転、ピンチかホイールで拡縮します。小窓を押すと地図と3輪の舵角図が切り替わります。U1〜U3 のボタンで対応する駆動ユニットを確認できます。軌跡の緑は FULL、黄は記録中の PARTIAL です。駆動の舵角が未受信・失効なら該当する車輪を灰色で表示し、参考向きと明示します。
- 上半身の記録が全編にないときは CAD の参考姿勢を表示します。「表示」のチェックを外すと非表示になります。「簡易」は従来の模式図です。WebGL 2 がない場合も切り替わります。
- 表の「舵角」「輪速」「電流指令」または再生バーの選択欄で、U1〜U3 の波形を切り替えます。波形を押すとその時刻で一時停止します。再生ボタン横の前後送りは 100 ms 刻みで、応答を待つ間の連打も加算します。波形の上の印で時刻を選べます。旗の「遷移・異常」に一覧、前後の異常、次の遷移、異常で停止をまとめています。
- 「表示」から CAD／簡易、LiDAR、軌跡、比較、視点のリセットを選べます。監視元は「表示」→「接続設定」で切り替えます。
- 同梱の [GLB](static/robot.glb) とローカルの Three.js で動きます。通常の起動に Node.js や CDN は不要です。[CAD 再生成手順](../../docs/software/V3_FLIGHT_RECORDER_AND_BLOCKER_UI_2026-12-26.md#cad-の更新)と[ライセンス](static/LICENSES.txt)を参照してください。

```sh
python3 tools/health_monitor/app.py --headless --log "$BAG" --replay
# 同じ記録をローカルと指定した VPN アドレスだけで共有する場合
python3 tools/health_monitor/app.py --headless --port 8776 --also-host "$VPN_IPV4" --log "$BAG" --replay
```

標準 API にない入力・走査の追加観測は同じ mini PC の V3 API 監視時に `--observe-ros` と `--observe-pad` で有効にします。自動往復では `--input-profile multi` で物理 R1 が不要なことを開始前から表示できます。これらは表示専用です。

## 相手機の観察

「表示」→「相手機の観察」で開きます。単独で使う場合はモニターと同じホストの `/opponent.html`、または[オフライン版](../../output/sim-review/match-20261226/opponent.html)を開きます。

- T1〜T4 の行で見えた動作を1タップします。「接地」「手離れ」「退出中」「退出」を個別に残せます。見失ったら「不明」にします。
- 「相手の狙い」→T番号で、進入前の「狙ってる」を記録します。黄色の点線の列は順位を下げます。進入・搭載、または10秒経過で解除され、直前の取消・履歴訂正も使えます。
- 予想を変える場合は右上の「狙い T3」などを押して選び直します。対象の列が未確認のときは確認の候補に留め、退出・得点・搭載を予想だけで記録しません。
- 上段に次の列と所要時間、次点が出ます。候補を押すと各列の理由が開きます。左のT番号を押して中央、相手得点、自分得点、途中、未確認を選べます。「退出」だけではかご位置を決めません。
- 「赤・開幕後」から自陣、自機位置、残り搭載権、残り秒を設定します。残り搭載権は手動です。時計は設定するときだけ動かせます。自機が列内で相手が同じ列に搭載したときは退出優先を表示します。[時間と優先順の根拠](../../output/sim-review/match-20261226/advisor.md)
- 終盤は設置と持ち上げの時間を分けます。「持上げ」は相手の得点と退出を確認し、残り搭載権が1以上で、ずれの記録が残っていない列に出ます。「時間勝負」は好条件なら届く目安です。
- 「かごずれ」→列→方向で相手の状態と別に記録します。「手前」は自陣側、「奥」は相手側です。戻ったら「定位置」を選びます。「作業失敗」で退出扱いにはなりません。
- 「直前を取消」「履歴・訂正」で修正できます。「新しい試合」で前の試合を残して各列を空にします。「履歴・訂正」→「全試合を保存（JSON）」で取り出せます。

記録する時刻は端末の時計です。観察は現在のブラウザーに保存し、URLのホスト・ポートやファイルを変えると別の保存先になることがあります。「一時記録」のときは画面を離れる前にJSONを保存してください。機体や[Android版](../../mobile/README.md#相手機の観察)への送信、試合シムへの反映、進入許可・自動始動はありません。

## Central V3 と ROS 2

リポジトリ直下から起動します。IP は mini PC の機体 LAN アドレスに置き換えてください。

```bash
# スマホのブラウザーのみ
python3 tools/health_monitor/app.py --headless --host 10.42.0.1 --port 8766 --v3-api
# Pixel アプリとブラウザーを同時に使う
python3 mobile/serve.py --ip 10.42.0.1 --central-v3-api --http-port 8766
```

- ブラウザーは `http://10.42.0.1:8766` を開きます。APK・CA は不要です。HTTP は平文で、同じ LAN の利用者が監視元を切り替えられます。信頼できる機体 LAN でのみ使用してください。
- Pixel 5a の既存 APK v0.5.0 は起動時に表示される公開 CA をアプリに読み込み、`https://10.42.0.1:8765` に接続します。再ビルドは不要です。
- `V3 API` は既定で `http://127.0.0.1:8780/api/v1/state` を 10 Hz で読みます。USB は開きません。API 停止時は更新中の `.local/firmware/tests/*/samples.jsonl` の最新値を表示し、API 復帰時に戻ります。電流は合計 I です。
- 単体点検は `--v3-usb [PORT]`（pyserial 必須）。API が稼働中または USB が使用中なら API 監視へ移ります。直接接続時は HELLO と TIME_SYNC のみ送信し、M1/M2 を個別表示します。ROS 2 起動前に「USB解放」を押してください。
- ログ選択から「先頭から再生」「追従」を選べます。CLI では `--log PATH --replay` が再生、`--log PATH` が追従です。
- 自動起動は下記インストーラの `--mode v3-api` が既定です。`v3-usb`、`v2-usb`、`demo` も選べます。HTTPS は 8765、HTTP は 8766 で、`--http-port 0` で HTTP を無効化できます。

## V2・デモ・ログ

- **Ubuntu デスクトップ / アプリ一覧**: `Robot Monitor` アイコンをクリック（専用ウィンドウが即起動）
- **コマンド**:
  ```bash
  bash tools/health_monitor/start.sh            # V3 API 待機（画面起動、USB 非占有。V2 は --v2-usb）
  bash tools/health_monitor/start.sh --demo     # 機体未接続時のデモ波形＋異常テスト
  bash tools/health_monitor/start.sh --log .local/.../file.jsonl --replay
  ```

## テスト中の監視（USB 排他衝突の回避）

- **待機・単体点検中**: `V2 USB` で `/dev/serial/by-id/*Central_V2*` に接続し、`both` + `battery`（1 Hz）を自動取得します。
- **走行テスト実行中**: `central_v2_rc.py` / `canable_rc.py` が USB を占有している間は自動で `.local/` 内の最新更新中 `.jsonl` へ追従切替し、テスト終了後に USB が空くと自動で Central V2 直接監視へ復帰します（画面上部から手動でログを選ぶことも可能です）。
- **mini PC で電源投入と同時に自動起動（SSH 不要）**:
  mini PC 側で初回に 1 回だけインストーラを実行します（ログインなしでも電源投入だけで HTTPS 配信が自動起動します）。
  ```bash
  ./tools/health_monitor/install-minipc-service.sh                 # LAN IP を自動検出
  ./tools/health_monitor/install-minipc-service.sh --ip 10.42.0.1  # 固定 AP IP を指定する場合
  ```
  解除する場合:
  ```bash
  ./tools/health_monitor/install-minipc-service.sh --uninstall
  ```
- **手動でヘッドレス起動する場合**:
  ```bash
  bash tools/health_monitor/start.sh --headless --host 0.0.0.0 --port 8766
  ```
