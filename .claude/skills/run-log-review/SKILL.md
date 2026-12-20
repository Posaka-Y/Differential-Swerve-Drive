---
name: run-log-review
description: 走行ログ解析・試験の合否・中断原因・J4異常の確認に使う。
---

リポジトリ直下で B に試験ディレクトリまたは MCAP を指定。まず [試験方針](../../../docs/testing/TEST_POLICY.md) に従い、履歴・新規増分・現在の状態・未確認を区別する。

**V3 rosbag2 MCAP** は最初に次を実行する。
```sh
OUT=$(mktemp -d)
python3 -m tools.bagpack eval "$B" --out "$OUT" && cat "$OUT/eval_report.md"
```
既知の試験 YAML があれば `--spec "$SPEC"`、比較対象があれば `--baseline "$A"` を追加。safety と quality を別々に読み、WARN 履歴のみを現在故障と扱わない。差は今回 − 前回。異常時だけ windows/ の該当 CSV を読む。SysID は holdout の候補評価で、実機への適用や再始動の許可には使わない。終了0は集計成功。UNKNOWN は未確認。

**旧 JSONL** は試験ディレクトリを指定し、生JSONLは開かない。
```sh
OUT=$(mktemp -d)
python3 -m tools.runlog summary "$B" --out "$OUT" && cat "$OUT/summary.md"
python3 -m tools.runlog events "$B"
```
終了1は入出力・形式、2は引数を確認。0は集計成功のみ。要約とeventsで不足時だけ時刻・列を絞る例。
```sh
python3 -m tools.runlog window "$B" odom_counts --t0 12 --t1 12.41 --cols j4,j5,j6 --max-rows 12
```
次の6行だけ返す。未掲載・未算出は不明。推定・J4×IMU欠測時はNumPy・SciPy環境を確認。

- 試験ID｜日付・試験名
- 版｜収録時に照合済みのFW・設定のみ
- 合否｜中断は不合格。完走でも基準や根拠不足なら保留
- 4成分｜①時刻・遅延 ②推定 ③計画・配分 ④ユニット追従（単位付き。欠落数から遅延を推定せず、最大位置差を④に代用しない）
- 異常｜時刻・対象・理由（原因の断定を避ける）
- 次の1手｜確認を1つ。自動再開禁止
