# Robot Health Monitor

ロボットの正常性（CAN バス健全性・INA228 バッテリー電圧/電流・駆動 3 ユニットの電流/温度/エラー/鮮度・F405 ODOM/IMU）を **読み取り専用** でリアルタイム監視する軽量モニターです。アクチュエーター指令や電源 ON / Flash 書込みは一切送信しません。

## すぐ起動する

- **Ubuntu デスクトップ / アプリ一覧**: `Robot Monitor` アイコンをクリック（専用ウィンドウが即起動）
- **コマンド**:
  ```bash
  ./tools/health_monitor/start.sh            # Central V2 USB 自動探索（待機中も画面起動）
  ./tools/health_monitor/start.sh --demo     # 機体未接続時のデモ波形＋異常テスト
  ./tools/health_monitor/start.sh --log .local/.../file.jsonl --replay
  ```

## テスト中の監視（USB 排他衝突の回避）

- **待機・単体点検中**: `USB 自動` で `/dev/serial/by-id/*Central_V2*` に接続し、`both` + `battery`（1 Hz）を自動取得します。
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
  ./tools/health_monitor/start.sh --headless --host 0.0.0.0 --port 8766
  ```
