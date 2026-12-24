---
name: run-log-review
description: 走行ログ解析・試験の合否・中断原因・J4異常の確認に使う。
---

リポジトリ直下で B に試験ディレクトリまたは MCAP を指定。まず [試験方針](../../../docs/testing/TEST_POLICY.md) に従い、履歴・新規増分・現在の状態・未確認を区別する。

**入口は共通**。まず1回だけ実行し、表示された `tmp/log-review/` の出力を再利用する。生ログ全体を会話に貼らない。
```sh
uv run tools/review_log.py 233056 --baseline 231832
uv run tools/review_log.py "$B"
uv run tools/review_log.py upper-r
```
- 試験IDはHHMMSSまたはYYYYMMDD_HHMMSS。現作業ツリーとGit共通側の .local/logs、.local/firmware/tests を検索する。候補が複数なら日時・経路・直前の収録先で特定する。封印走は除外。新しいファイルの更新時刻だけで選ばない。
- V3はbagpackの eval_report.md と capture.txt。試験YAMLがあれば --spec を指定。safetyとquality、過去の累計と新規増分を分ける。差は今回−前回。中断はFAIL、UNKNOWNは未確認。収録開始からの秒と運動開始からの秒を区別。boot/epoch不一致のfullrateは混ぜない。USB dropped_batchesだけで1 kHz全点の連続性は判定しない。
- 停止時は windows/ と、bag/＋result.json 形式なら自動生成の diagnostics/summary.txt を先に読む。result.json欠落時もMCAPのphaseとreasonを確認する。原因が不足する場合だけ [駆動診断](../../../tools/trial_diagnostics/README.md)・[全周期記録](../../../docs/testing/V3_FULLRATE_CANONICAL.md) を参照。初回はSysIDを省略。必要な時だけ `python3 -m tools.bagpack eval "$B" --with-sysid --out "$(mktemp -d)"`。
- V3全周期記録が一致した場合は tx_windows.txt を確認。Ready基準、flagsとtx_lossesの「-」は未標本。旧版の損失は前回詳細tickからの増分で、発生tickを断定しない。0x97は判定時刻と指令番号で照合する。
- 駆動のバス異常・DriveLostは `uv run python -m tools.fullrate.bus_errors <試験>/fullrate ...`。局別TEC/RECの上昇区間と測位の保持時間を、過去走も並べて比較する。約20 msごとの標本なので0は無異常の証明ではない。
- 旧JSONLはsummary.mdとevents。必要な時だけ `python3 -m tools.runlog window "$B" odom_counts --t0 12 --t1 12.41 --cols j4,j5,j6 --max-rows 12`。
- 上半身Rは12/17のJ301版6e8ee084収録と保存BINの照合、空荷の未学習区間、overflow付き学習記録を除いた再評価を upper.json に保存。中央CAN向けupper_v3とは別系統。モデル合格と実機性能・配備を区別。ZやかごはこのR専用判定に入れない。
- 終了0は解析成功のみ。入力不明・依存不足なら原因を確認し、解析から実機を再始動しない。

走行ログ単独の回答では次の6行だけ返す。未掲載・未算出は不明。推定・J4×IMU欠測時はNumPy・SciPy環境を確認。

- 試験ID｜日付・試験名
- 版｜収録時に照合済みのFW・設定のみ
- 合否｜中断は不合格。完走でも基準や根拠不足なら保留
- 4成分｜①時刻・遅延 ②推定 ③計画・配分 ④ユニット追従（単位付き。欠落数から遅延を推定せず、最大位置差を④に代用しない）
- 異常｜時刻・対象・理由（原因の断定を避ける）
- 次の1手｜確認を1つ。自動再開禁止
