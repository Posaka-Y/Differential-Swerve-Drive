# シミュレーション確認資料

- [右壁35 cmの実機・シム比較](surveyed-straight-35cm.html)　11/24実ログと20 rpm・3秒静止・測量壁で照合。低位置反転CADも標準／候補を各1走。

- [上半身なし台車の実測・GPU応答モデル・CAD物理再生](ground-r10.md) — 2026-12-02、修正後の20 rpm正逆・±45°ステア。r8/r9同定、r10検証。
- [10〜100 rpm・加速度・旋回・ステアの追加照合](ground-sweep-20261203/README.md) — 上半身なし、各系列3走目で検証。ログ87b4e80。
- [100 rpm加速度掃引の追加照合](ground-ramp-100/README.md) — 上半身なし、50／100／200 rpm/sと段差の正逆3走。
- [100 rpm発進ピーク・独立LiDAR変位照合](ground-ramp-check/README.md) — 接地3走24区間、勾配3種と段差。
- [100 rpm実ログの自己位置推定再生](localization-ground-ramp/README.md) — 上半身なし3走、発進前ローカル地図・F405＋LiDAR。

- [12月5日 Isaac Lab CPU小バッチ](lab-small-batch-20261205.md)　120 rpm・1.5 m、固定条件4組とOptuna各2試行・別シード検証。発進の上振れと停止時間、斜行・横移動の差を確認。
