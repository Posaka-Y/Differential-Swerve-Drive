# Labでの距離ランプのOptuna探索

```bash
~/projects/IsaacLab-6.1/.venv/bin/python simulation/isaac_sim/campaign.py night \
  tmp/lab-distance-ramp-120 --objective distance-ramp --cruise-rpm 120 \
  --distance-m 3 --envs 6 --trials 12 --device cuda:0 --wait-for-gpu 8 --monitor-every 0
```

発進と距離ベースの制動は実機ランナーと同じ式を使う。現行80/80 rpm/sと片側のみ50・100 rpm/sに変えた4条件を優先してから、両勾配を50〜100 rpm/sで探索する。候補は同じLabレーン・摩擦・トルク条件で評価し、探索後の現行比較は別シードで行う。停止時間・停止位置誤差・横ずれ・ヨーのスコアに加え、別シード比較では各レーンの停止失敗と最大実輪速の悪化も確認する。判定に使う許容差と各走の指標は `day-tests.json` と各 `*-sim.json` に保存する。制御設定への自動反映は行わない。

`--wait-for-gpu` はSimSyncの空き判定を使用する。待機期限は探索時間から独立し、`queue.json` に状態を記録する。同一ディレクトリでの再開には同じ設定とソースが必要。別の速度では新しい出力先を指定する。

日中の実機比較には `day-tests.json` の回転数・距離・各勾配を引き継ぐ。試験を登録したPCにあるシムのSQLiteと測定結果を参照し、mini PCの既定設定への反映は実機比較の後に判断する。

並進8方向の直進性を探索する場合は `--objective translation --envs 8` を使用する。120 rpmと3 mを基準に、制動と発進は80 rpm/sに固定し、F405の横位置で操舵角を調整するゲインを0〜100°/mで探索する。既定の基準は補正OFF。必要に応じて `--baseline-lateral-gain` で現行値を指定する。ゲイン探索と評価用の位置計測を分離し、実機ランナーと同じ操舵補正式を使用する。Labの物理速度域での再現性は実測と照合する。

[深夜Simの運用フロー](NIGHT_SIM_WORKFLOW.md)
