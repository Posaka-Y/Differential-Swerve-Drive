# 直進試験の最適化と制御レビュー

2026-11-22作成。状態はOptunaの候補生成・採点・レビュー・独立評価を合成ログで検証済み。
実機のOptunaキャンペーンは未開始。[自動直進試験](AUTO_STRAIGHT_LOOP.md)が実行・停止を担当する。

OptunaのTPEとSQLiteを使い、1回の手順で1候補だけ発行する。探索対象は既存PIのKp・Ki。
速度、片道距離、補正上限、前方余裕、片道期限の余裕、横ずれ停止、非常停止、操作者のOptionsと停止操作を
キャンペーン中は固定する。探索ツールはログと試験計画を読み書きする。
[Optuna TPE](https://optuna.readthedocs.io/en/stable/reference/samplers/generated/optuna.samplers.TPESampler.html)

## 準備と検証

専用環境を作り、`tools/linux/straight_optuna.example.json` を
`.local/`のキャンペーンフォルダーにコピーする。フィールド値は例。
回路・FW・校正・路面とタイヤ・始点・速度・電圧・温度を試験記録に残し、条件IDを固定する。
現行制御の識別は、
`PYTHONPATH=tools/linux .venv/bin/python -c 'from auto_straight import controller_fingerprint; print(controller_fingerprint())'`
で取得する。推定器や制御則の変更、試験条件の変更は新しいDBに分ける。

```bash
python3 -m venv .local/optuna
.local/optuna/bin/python -m pip install 'optuna==4.6.0'
```

下の `cfg` と `db` は固定したキャンペーンのJSONとSQLiteを指す。
シェルランナーで片道期限の余裕を指定する場合は `LEG_TIMEOUT_MARGIN_S` を設定し、
キャンペーンの `leg_timeout_margin_s` と揃える。
既存ランナーで生成計画を実行して、今の `runlog.py` でLiDAR付きの計測ディレクトリに変換する。

| 段階 | `straight_optuna.py "$cfg" "$db"` に続ける引数 | 証拠と判定 |
|---|---|---|
| 生成 | `propose <plan.json>` | 探索前に正常な基準5〜8本、その後も3〜6候補ごとに基準を再測定 |
| 記録 | `record <番号> <runlogディレクトリ>` | 計画、制御バイナリと主要ソースのSHA、タグ、ガードとログSHAを照合。両方向の完走、独立LiDAR、3輪の計測が揃った試行を採点 |
| 欠測時 | `void <番号> <理由>` | 記録不能を明示。閾値到達、異常、欠測は採点から除き、直ちにレビューへ |
| レビュー | `review <review-packet.json>` | 定期、異常停止、基準成績の変動時に実施。候補順位、左右・前後差、飽和、蛇行、輪速リップル、ソースSHAを添付 |
| 決定 | `ack <review-result.json>` | packetのstudy/cut/packet_sha256に、reviewer/findings/decisionを添える。判断はcontinue/validate/redesign。制御の欠陥が確認できた場合はcontroller_defect:trueとredesignを記す |
| 独立評価 | `validation-plan <別収録条件ID> <holdout.json>` | 候補を凍結し、基準と候補を3〜5組、AB/BAで交互に試験。探索に使った生ログは除外 |
| 比較 | `compare <holdout.json> <runlogディレクトリ>` | 全組改善し、中央値が事前の最小効果と基準のばらつきを上回り、各指標の非劣化条件を満たすとPASS |

直進中のODOM軌道横ずれピーク8 cm、LiDAR距離変化9 cmを採点の受入上限にも使う。
走行中のガード設定は試験側で維持する。Optunaでは失敗試行を目的関数の観測に使わないため、
停止原因をエージェントが制御・システム・操作者に切り分けてから次の判断を記録する。
路面・電圧・温度の変化はプログラムからは照合できないため、物理条件を現地ログで確認する。

## エージェントレビューから制御変更へ

1. レビュー用JSONと問題が出た区間の生ログを渡し、試行間のばらつき、前後差、開始過渡、
   定常偏差、修正量の飽和、車輪速と操舵の位相関係を確認する。ClaudeやAstraに
   原因仮説、反証に必要な追加計測、採用判断を記録してもらう。
2. パラメータのばらつきで説明できれば探索を継続する。安全範囲で残る偏差、飽和、
   過渡応答、振動が再現すれば制御の変更候補を立てる。
3. 制御変更は既存の再現ログと合成試験で反証してから候補版を作る。旧版を基準として、
   新しいキャンペーンで同じ評価指標と独立ログを使って比較する。
4. 新しい推定器を使う場合もキャンペーンを分ける。測定基準・停止時間・横ずれ・追従を、
   ソフトウェア版とハード条件を揃えて比較する。採用時は[FW更新手順](../software/FIRMWARE_RELEASE_MANAGEMENT.md)へ進む。
