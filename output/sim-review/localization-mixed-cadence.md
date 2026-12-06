# 高速旋回時の自己位置推定　2026-12-02

同じ走行・同じLiDAR走査を使い、受信済みF405から現在時刻までのXY外挿だけを変更した。20 mmを超えた高速取得の14条件はすべて目標内に入った。

| 配送・測距乱数 | 条件数 | 変更前の最大水平誤差 | 変更後 | 20 mm超過件数の変化 |
|---|---:|---:|---:|---:|
| 2201 | 12 | 21.799 mm | 15.457 mm | 6 → 0 |
| 5743 | 12 | 20.760 mm | 17.765 mm | 8 → 0 |
| 8111 | 12 | 19.554 mm | 19.118 mm | 0 → 0 |

各値は走行全体を1 msごとにシム真値と比較したピーク。高速右旋回、J4の1%滑りを0.5秒、斜入射リブの反射を半数欠測、模擬測距偏り+10 mmに既知量の補正を適用した。F405は100 Hzの取得から10〜12 ms間隔のポーリングで選択し、配送5〜15 msとバースト欠落を注入。各乱数でLiDARの3設定（20 Hzの2位相、40 Hz）× 全走査250 ms欠測の有無 × 補正遅延50/100 msを比較した。

従来は10 msと20 msが混在すると直近2点の平均速度で外挿し、加減速中の欠測で誤差が増えた。変更後は直近5点以内で連続する20〜30 msの区間を2つ取り、各区間の平均速度差から加速度を求める。履歴不足時には既存の予測を使う。通常取得の旋回3乱数では全時刻のXY予測が従来値と一致。前後左右を含む大会フィールド保存ログ60本でも、合計125,232時刻のXY予測が一致した。

## 再現

リポジトリ直下で実行する。NumPyとSciPy、および下記スクリプトから参照する保存済み試験データが必要。

```bash
export PYTHONPATH=.:tools/odom:simulation/isaac_sim/nav2:tmp/rib-calibrated
export SOURCE=tmp/rib-recovery/faster CADENCE=fast CORRECTION_MM=10
python3 tmp/mixed-cadence/generate.py
PRED=base RESULT=tmp/mixed-cadence/fast-before.json python3 tmp/mixed-cadence/score.py
PRED=mixed RESULT=tmp/mixed-cadence/fast.json python3 tmp/mixed-cadence/score.py
python3 tmp/mixed-cadence/field_verify.py
```

比較表の集計対象はJSONの delay が50または100の行。変更前後でピークが増加した条件は0件。[変更前の採点](../../tmp/mixed-cadence/fast-before.json) · [変更後の採点](../../tmp/mixed-cadence/fast.json) · [フィールド照合](../../tmp/mixed-cadence/field.json)

高速取得での改善量は同じ右旋回走路のシム再生で得た値。実機で20 mmの目標を判定するには、F405とLiDARの取得時刻を対応付け、走行中の独立位置基準と比較する必要がある。
