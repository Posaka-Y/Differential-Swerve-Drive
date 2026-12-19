# 4速度の回転同期試験案　2026-12-20

[30 rpmでの観測](../../output/sim-review/spectrum-20261220/README.md)で強かった成分がローター角に同期するかを調べる。対象は中央DEV9・駆動DEV6、[全区間1 kHz記録](V3_FULLRATE.md)。mini PCに停止計画9d88d0aと4速度のROSコピーを配備し、4速度で模擬試験済み。15 rpmの実走結果は末尾参照。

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

各局・方向別に6 Hz以上の実測ピークと実ローター速度からの14・28次予測を照合。新着点だけの角度同期振幅1〜40次も確認する。前回と同じ冒頭追加1秒除外の最大次数は残り1000点未満なら未算出。15 rpmの28次と30 rpmの14次、30 rpmの28次と60 rpmの14次が重なるため、単一ピークの一致だけで結論を出さない。実データでの再生確認は30 rpmの中止走と15 rpmの完走。

## 12/20 06:39 無励磁点検と解析準備

現地で24 V隔離・指令元停止を確認後、mini PCで ob-check-9m4lhsq9。常駐監視なしのため最初の既定API取得は終了1。点検専用の監視API 18780を使用し、10秒点検・中央版指定のAPI照合とも終了0。10秒集計は15 PASS・0 FAIL・5 SKIP。中央版は別照合でDEV9 91fa9b2e boot 34、駆動3台DEV6 d7b726bd boot 212/116/129、測位DEV2 9e08a46f boot 135。中央idle・motor_en=0、駆動CAN3損失と測位送信破棄・CAN1受信損失は観測窓で増分0。CAN1占有率、POWER_DIAG未取得による破棄、独立IMU valid、USBポート指定検査は未確認。終了時に前回と同じlibusbキャンセルまたはエラーの表示あり。原因未特定。終了後に中央USBの占有なし。

4速度の配備ハッシュ、各上限とPlanの読込先、1 kHz復号用依存を確認。mini PCの rpm-stop-9d88d0a/postflight に解析コードを配置。7テストと旧30 rpm中止走の再生で6区間のピークが一致。下記は収録後の解析専用で、基準ディレクトリから別シェルで使用する。

```bash
d="$PWD/../fullrate-91fa9b2e"
export PYTHONPATH="$PWD/rpm-stop-9d88d0a/postflight:$d/deps:$d:$PWD:$HOME/Desktop/dsd-sync-20261216"
python3 -m tools.fullrate.decode "$TRIAL"
python3 -m tools.fullrate.speed_spectrum "$TRIAL" --rpm "$RPM" > "$TRIAL/speed-spectrum.json"
```

前回のID2停止中、駆動時刻267290 msから20 msのM2平均指令−885 raw、返信−895 raw、回転−2 rpm。その60 ms後から20 msでは順に−89、−158、−160。M1は両窓で平均0 rpm。動き始めの前に保持電流があり、回転後は指令が弱まった。機械抵抗と制御の寄与は未分離。今回の無励磁確認は負荷時の再発確認を兼ねない。現地でID2の拘束・遊び、往復経路と停止余裕、周囲、上半身の隔離・支持、停止手段を確認し、試験の可否を判断する。今回は給電・走行なし。

## 15 rpm実走　2026-12-20 06:42

cross-cycle-20261220-064212-ac0ee402。前述の無励磁点検後、現地でID2の拘束・異常な遊びなし、経路と監視・停止手段を確認。センサーのみの064145-e4f4cb85は十字検出、MCAP再読込で欠測なし。現地で24 V接続、15 rpm設定・中央DEV9 boot 34 epoch 2、駆動DEV6、ID1反転、停止計画9d88d0a。Options 1回、R1保持で0.8 m往復。開始から約44.2秒。cycle complete、出力OFF確認、次走なし。物理的な24 V再隔離は別途現地確認。

- 往路16.38秒、停止判断時の残距離2.717 mm、速度+19.006 mm/s、timeout=false。復路17.88秒、残距離3.821 mm、速度−25.449 mm/s、timeout=true。復路は0.15秒の惰行予測を引くと約+0.004 mm残り、寄せ時間上限で指令をゼロにした。これは計算上の残差で位置精度を示さない。静止未成立による中断とは区別する。
- 各3秒の静止判定が成立。帰着静止の評価窓121標本で車輪速度絶対最大はID順0.230 / 0.383 / 0 rpm（/trial/sample）。前回のID2による静止判定中止は再現せず。原因解消の判定は保留。
- LiDAR帰着差は前後−0.566 mm、左右−4.515 mm、水平4.55 mm、方位+0.939°、fit ok。ODOMは−0.125 / −3.606 mm、+0.933°。閉路の暫定幅30 mm・2°以内。カメラのテープ移動は画像座標で+0.28 / +12.02 mm。座標と観測位置が違うので平均しない。
- MCAP必須欠測・比較配信断なし。旧任意current_burstは未収録。全区間1 kHzは50,785 / 50,755 / 50,783行、復号エラー・時刻飛び・指令投入失敗・FIFO破棄0。返信新着なし732 / 304,646点は保持値。生データは両PCの試験フォルダに保存。速度別解析を両PCで実行し6区間の各系列のピークが一致。
- 輪速の6 Hz以上最大ピークは往路ID順25 / 25 / 49 Hz、復路23 / 23 / 23 Hz。角度差分由来の輪速でも一致。定速部の冒頭を追加1秒除いた12系列の最大次数は14次が8、28次が4。回転同期仮説と整合するが発生源は未確定。次の条件を決める前に復路の時間打切りを考慮する。
