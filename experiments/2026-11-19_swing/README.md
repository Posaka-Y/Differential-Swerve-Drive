# センサーモジュール・スイング実験

2026-11-18実施。現在はF405 `odom-swing-0.1.0-dev.8` / `4d284207` / config5。
ジャイロ角度＋3輪並進、静止bias更新/yaw保持、補償積算、生値CANを実装・実機評価した。
左右は機体を真上から前方を向くと左J6/右J5、横輪J4。機体寸法と治具寸法は別。

- 現在地: [HANDOFF.md](HANDOFF.md)（先頭が最新、以後は時系列の旧記録）
- 公開データ・再解析: [published/README.md](published/README.md)
- 実験済みファーム: [portable release](../../firmware/releases/odom-swing-0.1.0-dev.8/manifest.json)
- 旧480mm・短腕400mm・90°取付は別条件で記録。取り付け/未接続エラーは正常評価へ混ぜない。

1.25rad/sまで段階試験と±45°連続90°横断を各3回実施。RAM欠測0。
静止ドリフトは旧版−0.61deg/60sから改善し、最終30sで+.009deg。
高速連続往復の融合yaw RMS平均.54/.64deg（1.0/1.25rad/s）、輪のみ1.19/1.06deg。
位置差は名目治具geometryを仮定した値。自由走行25mm精度、本番速度、全輪滑り検知を保証しない。
治具での取り付け探索はここで区切り、バネ・輪尺度補正は据え置く。

## ローカル実機操作

`raw/`は個体情報を含む元ログとしてGit対象外。公開ZIPの抽出で選定ログを復元できる。
Flash/原点情報は別個体へ流用しない。matrix実行にはローカルの保存原点と
`--serial <LOCAL_STLINK_SERIAL>`（またはODOM_STLINK_SERIAL環境変数）が必要。
CLIの既定はdry-run。中断はraw/STOP_REQUESTEDをラッチし、実角/電流/時刻/stall監視を維持する。
現在のオドメトリ出力は制御未接続であり、表示からモーター出力を生成しない。
