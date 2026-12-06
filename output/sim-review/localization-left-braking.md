# 高速左旋回と後退制動での自己位置推定

2026-12-02。右旋回で採用したF405の位置外挿を、別の2走路のシム真値で検証した。左旋回の最高速度は4.271 m/s、後退制動は4.079 m/s。各走路で変更前後の推定器に同じF405取得・配送列、LiDAR走査、地図補正を与え、1 ms刻みで機体中心の水平位置を採点した。

| 走路 | F405の欠測 | 全走行の最大誤差（旧 → 現行） | 制動区間の最大誤差（旧 → 現行） |
|---|---|---:|---:|
| 左旋回 | 定時3回 | 16.418 → 14.005 mm | 4.600 → 4.191 mm |
| 左旋回 | 定時3回＋最大減速時 | 16.418 → 14.005 mm | 15.733 → 4.495 mm |
| 後退制動 | 定時3回 | 13.251 → 13.251 mm | 10.704 → 10.704 mm |
| 後退制動 | 定時3回＋最大減速時 | 16.134 → 13.251 mm | 16.134 → 10.704 mm |

各行36条件。旧・現行とも全144条件で20 mm以内。左旋回では全条件で走行ピークが下がった。後退では0.001 mmを超えるピーク増加が定時欠測で12条件、追加欠測で4条件あり、最大の増加はそれぞれ0.149 mmと0.096 mmだった。

## 試験条件

- F405は100 Hzの取得から10〜12 msのポーリングで最新値を選択し、配送遅延5〜15 msと順序を保つ待ちを付与。0.7、2.7、4.2秒付近に従来試験と同じ方法で欠測を注入した。追加欠測の中心は100 msで速度が最も落ちた区間の中央（左6.087秒、後退3.759秒）。制動区間の採点はその50 ms前から150 ms後まで。
- 3乱数 × LiDAR周期・位相3種（20 Hzの2位相、40 Hz）× 250 msの全走査欠測の有無 × 補正遅延50/100 ms。全走査欠測の中心は左が高速旋回中の2.581秒、後退が最大減速の3.759秒。後退の追加試験には両センサーの欠測が重なる条件を含む。
- 前回の測量地図、15〜30度の直交リブの半数欠測、同帯域への模擬偏り+10 mmと既知量の補正を使用。今回は既存の左旋回・後退のF405ログを使い、前回のJ4への追加1%滑りは注入していない。左旋回ログは時間調整済み。実機精度は未検証。

## 再現

リポジトリ直下でNumPyとSciPyのあるPythonを使用する。実行時の入力は保存済みのシム走行ログと測量・校正データ。シムを起動する必要はない。

```bash
export PYTHONPATH=.:tools/odom:simulation/isaac_sim/nav2:tmp/rib-calibrated:tmp/scan-phase:tmp/mixed-cadence
export LEAD=10 SEEDS=2201,5743,8111 CORRECTION_MM=10
for BRAKE_GAP in 0 1; do
    export BRAKE_GAP SOURCE=tmp/mixed-heldout
    if [ "$BRAKE_GAP" = 1 ]; then SOURCE=tmp/mixed-heldout/brake; fi
    mkdir -p "$SOURCE/data" "$SOURCE/scans"
    python3 tmp/mixed-heldout/generate.py && python3 tmp/mixed-heldout/score.py || exit 1
done
python3 tmp/mixed-heldout/summarize.py
```

[定時欠測の採点](../../tmp/mixed-heldout/scores.json) · [減速時に欠測を追加した採点](../../tmp/mixed-heldout/brake/scores.json) · [前回の右旋回](localization-mixed-cadence.md)
