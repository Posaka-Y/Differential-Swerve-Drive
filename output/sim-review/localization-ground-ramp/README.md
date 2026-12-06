# 接地100 rpm実ログでの既存自己位置推定器の再生

100 rpm加速掃引3走のF405姿勢と水平化済みLiDAR生走査を、既存の `tools.localization.core.Localizer` と `GridMatcher` へ入力した。走行ごとに発進前の1秒（37〜39走査）の測距中央値から2.5 cm格子のローカル地図を作成し、以後は地図を固定した。地図生成に使った走査は補正に再利用しない。各走行の開始姿勢が座標原点。地図照合は約10 Hz、姿勢履歴はF405受信ごとに出力。[元ログ](https://github.com/Posaka-Y/Differential-Swerve-Drive/tree/c186470/logs/2026-12-02-ground)

| 開始時刻 | 出力姿勢数 | 採用／照合したLiDAR走査 | 融合位置とF405単独位置の差　中央値／最大 |
|---|---:|---:|---:|
| 00:14:41 | 4355 | 154／418 | 22／51 mm |
| 00:16:42 | 4360 | 168／419 | 33／55 mm |
| 00:18:00 | 4354 | 162／420 | 29／52 mm |

合計13,069姿勢。採用484／1,257、探索範囲を外れた判定581、重なり不足192。表の差は地図照合による補正量を含み、位置精度の実測値ではない。独立に測量した試験場地図への初期位置合わせ・外部基準との比較は未実施。時刻はF405とLiDAR双方のホスト受信系を使用。ビーム内時間差はゼロとして扱い、LiDAR取付は前方275 mm・横0・yaw 0を仮定した。

ローカル再生結果は `tmp/localization-ground-replay/` の走行別CSV.gz（単位 m・rad）と summary.json。再現はNumPy/SciPy環境で `OPENBLAS_NUM_THREADS=1 nice -n 12 python3 simulation/isaac_sim/replay_ground_localization.py tmp/localization-ground-replay`。[走行別集計](summary.json)
