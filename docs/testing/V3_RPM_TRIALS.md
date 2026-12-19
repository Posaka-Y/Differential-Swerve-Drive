# 4速度の回転同期試験案　2026-12-20

[30 rpmでの観測](../../output/sim-review/spectrum-20261220/README.md)で強かった成分がローター角に同期するかを調べる。対象は中央DEV9・駆動DEV6、[全区間1 kHz記録](V3_FULLRATE.md)。mini PCに停止計画9d88d0aと4速度のROSコピーを配備し、模擬試験まで完了。実走は未実施。

速度ごとに独立した試験ID。各回は前進0.8 m、折返し静止、後退0.8 mで帰着。基準軌道の加減速度0.25 m/s²、始点・折返し・帰着の静止各3 s。下表は上限到達を仮定した計画値。各片道で定速の両端を500 msずつ除いた時間を示す。

| 車輪上限 rpm | m/s | 理想1往復 s | 解析用巡航 s/片道 | 14次 / 28次 Hz |
|---|---:|---:|---:|---:|
| 15 | 0.0511 | 40.76 | 14.47 | 22.86 / 45.72 |
| 30 | 0.1021 | 25.52 | 6.43 | 45.72 / 91.44 |
| 45 | 0.1532 | 20.68 | 3.61 | 68.58 / 137.16 |
| 60 | 0.2042 | 18.48 | 2.10 | 91.44 / 182.88 |

## mini PC配備記録

mini PCの `~/Desktop/Differential-Swerve-Drive/.local/firmware/tests/ros2-checkout-AvI8mJbJ` を基準に記載。既設の tools/tape_cycle.py は9d88d0aとSHA-256一致。開始軸へ投影した進行速度×0.15秒で惰行を見込み、各脚の予定終了から最長2秒で寄せを打ち切る。静止判定は維持。result.json の leg_stops.out / back に t、remaining_m、vx_m_s、timeout を記録する。完走フラグとは別にtimeoutも確認する。

- ROSソース、Jazzyで再ビルドした trace-install の該当2モジュール、既存の ../fullrate-91fa9b2e/dsd_ros2 を更新。後者で0x19の全区間収録を維持。旧 install は未変更。通常は30 rpmのまま。
- 速度別コピーは rpm-stop-9d88d0a/rpm15、rpm30、rpm45、rpm60。選択例（環境設定だけで、起動しない）。新しいシェルで上記基準ディレクトリに移動して実行。

```bash
source /opt/ros/jazzy/setup.bash
source trace-install/setup.bash
export PYTHONPATH="$PWD/rpm-stop-9d88d0a/rpm15:$PWD:$HOME/Desktop/dsd-sync-20261216:$PYTHONPATH"
python3 -c 'from dsd_ros2 import roundtrip_node as r; print(r.__file__,r.TRIAL_RPM)'
```

- 停止計画11件、trace-installと全区間版でROSテスト各13件合格。4速度とも模擬の往復と記録器を通し、出力OFF、両脚の停止記録、時間打切りなしを一時ファイルで確認。実際の惰行量・静止精度・ID2の再発有無は未評価。
- 復旧用に before-9d88d0a/ros/ に更新前のROSソースとtrace-installを同じ相対パス、全区間版をfullrate/に保存。旧停止計画はbefore-9d88d0a/tape_cycle.py。復旧時は速度別コピーを外し、ROSと計画を対応する版にそろえる。

## オフライン生成とmini PC引継ぎ

[生成器](../../tools/fullrate/rpm_trials.py)に前回のROS 2往復ソースを指定する。開発PCで確認した元は隣接ツリー dev1-20261220（47a3175、9d88d0aをcherry-pick。tools/dev_drive.py等に作業中の変更あり）。コミットだけからの再現は未確認。生成時に走行プラン・Session・ROSノード3本の元ファイルのSHA-256と定数版を照合する。出力は新規ディレクトリのみ。

```sh
python3 -m tools.fullrate.rpm_trials ../dsd-worktrees/dev1-20261220 tmp/rpm-stop-9d88d0a-new
```

各 rpm15・rpm30・rpm45・rpm60 内に plan.json と dsd_ros2 を作る。各コピーで経路とSessionに同じ上限を渡し、0x19収録要求と速度表示、試験標本の trial_rpm_limit を含める。元の30 rpm設定は維持。前回のmini PC環境で使う際は選んだ1速度のディレクトリだけをPYTHONPATH先頭に置き、対象モジュールの読込先、plan.jsonのハッシュ、定数、Sessionの版、表示速度を照合する。前回の上書きコピーや古い30 rpmノードが優先されないことを確認する。

**実走前の未解決事項**　前回は帰着時にID2が静止条件を外れて中止。ID2の静止保持電流とローターの動きを調査し、今回の状態と走行再開の可否を[判断方針](TEST_POLICY.md)に沿って確認する。シミュレーションは前回の中止判定を解除しない。[閉路手順](ODOMETRY_CLOSED_TRIALS.md)に従い各往復の経路と停止余裕を事前確認し、各回は現地Optionsの新規押下1回で開始。速度間の自動起動なし。既存のR1・停止・中断条件を維持し、中止後は自動再開しない。

## 収録後の照合

試験ごとにTRIALをその試験ディレクトリ、RPMを該当速度に設定。復号は同じ試験フォルダへCSVを出力する。

```sh
uv run --no-project --with mcap python -m tools.fullrate.decode "$TRIAL"
uv run --no-project --with scipy --with mcap python -m tools.fullrate.speed_spectrum "$TRIAL" --rpm "$RPM" > "$TRIAL/speed-spectrum.json"
```

[解析器](../../tools/fullrate/speed_spectrum.py)は中央の許可・COMMIT連番と各局のブロック先頭を照合。往復とも一定の舵角・指定輪速・加速度ゼロを要する。1秒Hann窓、50%重複、1 Hz刻み。短すぎる場合や指令が分断された場合は不足として扱う。完走・出力OFF・エラーは結果に併記し、解析成功と走行合否を区別する。

各局・方向別に6 Hz以上の実測ピークと実ローター速度からの14・28次予測を照合。新着点だけの角度同期振幅1〜40次も確認する。前回と同じ冒頭追加1秒除外の最大次数は残り1000点未満なら未算出。15 rpmの28次と30 rpmの14次、30 rpmの28次と60 rpmの14次が重なるため、単一ピークの一致だけで結論を出さない。今回の実データでの再生確認は30 rpmの中止走に限定。
