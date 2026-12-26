# 10日間 自律シミュレーション進捗サマリー（2026-12-25〜）

- 更新時刻: 2026-12-26 00:02:42 JST
- 完了: **7 / 23** （失敗: 14 / タイムアウト: 0 / 依存スキップ: 2 / 実行中: 0 / 待機: 0）
- ディスク空き容量: 423.6 GiB
- 作業ディレクトリ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225`

| Day | 枠 | 系統 | ジョブID | 内容 | 状態 | 所要(分) | AIレビュー | 主出力 |
|---:|---|---|---|---|---|---:|---|---|
| 1 | 昼 | メイン | `day1_unit_baseline` | ホスト単体テスト一括回帰確認（自己位置・上半身・シム・SimSync・USB） | `done` | 0.5 | [詳細](reviews/day1_unit_baseline.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/day1_unit_baseline.log` |
| 1 | 昼 | メイン | `day1_04a_speed_sweep` | サプライ回収 04a 速度スイープ（0.05〜0.40 m/s、5 mm限界速度特定） | `done` | 4.9 | [詳細](reviews/day1_04a_speed_sweep.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day1/04a-speed-sweep.json` |
| 1 | 昼 | メイン | `day1_upper_homing` | 上半身原点出し ホスト試験＋PhysX検証 | `done` | 4.5 | [`pass_with_caveat`](reviews/day1_upper_homing.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day1/upper-homing-physx.json` |
| 1 | 夜 | メイン | `night1_lab_translation_120` | Lab 並進8方向 Optuna（120 rpm・3 m・F405横ずれ操舵ゲイン探索） | `failed` | 0.0 | [`blocked`](reviews/night1_lab_translation_120.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/night1/lab-translation-120` |
| 2 | 昼 | メイン | `day2_04b_05_pickup_braking` | サプライ回収 04b/05 カメラ＋オドメトリ結合・制動捕球 PhysX | `done` | 3.6 | [`needs_investigation`](reviews/day2_04b_05_pickup_braking.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day2/pickup-braking-04b-05.json` |
| 2 | 夜 | メイン | `night2_lab_ramp_120` | Lab 加減速ランプ Optuna（120 rpm・3 m・発進/制動勾配 50〜100 rpm/s） | `failed` | 0.0 | [`blocked`](reviews/night2_lab_ramp_120.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/night2/lab-distance-ramp-120` |
| 3 | 昼 | サブ | `day3_red11_short_physx` | 【サブ】Red11 短縮プラン（-185.8 mm）統合 PhysX 4球収納検証 | `failed` | 0.0 | [`blocked`](reviews/day3_red11_short_physx.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day3/opening-red11-short/summary.json` |
| 3 | 昼 | サブ | `day3_opening_margin_sweep` | 【サブ】開幕4球 投入余裕感度・第3トレンチ接続照合 | `skipped_dep` | - | - | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/track-c/trench-handoff.json` |
| 3 | 夜 | メイン | `night3_f405_high_rpm` | 定例 F405 高 rpm 直進（300〜1200 rpm・2ワーカー・12/06仮説追試） | `failed` | 0.1 | [`blocked`](reviews/night3_f405_high_rpm.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/night3/straight-f405-night/summary.json` |
| 4 | 昼 | サブ | `day4_opening_video_and_trench_turn` | 【サブ】Red11短縮 動画生成＋第3トレンチ旋回/後ろ向き進入 PhysX | `skipped_dep` | - | - | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day4/trench-turn` |
| 4 | 夜 | メイン | `night4_f405_high_rpm_2` | 定例 F405 高 rpm 直進 2日目（別シード・ホールドアウト追試） | `failed` | 0.1 | [`blocked`](reviews/night4_f405_high_rpm_2.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/night4/straight-f405-night-2/summary.json` |
| 5 | 昼 | サブ | `day5_trench_entry_suite` | 【サブ】開幕完了→第3トレンチ後ろ向き進入 境界条件検証 | `done` | 0.1 | [`needs_investigation`](reviews/day5_trench_entry_suite.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day5/trench-entry-red3.json` |
| 5 | 昼 | メイン | `day5_trench_lines_and_corridor` | 第3トレンチ木枠直線照合評価＋平行壁部分補正ゲインスイープ | `failed` | 0.0 | [`blocked`](reviews/day5_trench_lines_and_corridor.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day5/trench-lines-eval.txt` |
| 5 | 夜 | メイン | `night5_lab_translation_200` | Lab 並進8方向 Optuna 速度拡大（200 rpm・3 m） | `failed` | 0.0 | [`blocked`](reviews/night5_lab_translation_200.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/night5/lab-translation-200` |
| 6 | 昼 | メイン | `day6_drive_envelope_and_steer_delay` | 車輪・ステア同時回転数包絡（469 rpm・3 ms遅延）＋ステア遅延比較 | `failed` | 0.0 | [`blocked`](reviews/day6_drive_envelope_and_steer_delay.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day6/drive-envelope-469.json` |
| 6 | 夜 | メイン | `night6_lab_ramp_200` | Lab 加減速ランプ Optuna 速度拡大（200 rpm・3 m） | `failed` | 0.0 | [`blocked`](reviews/night6_lab_ramp_200.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/night6/lab-distance-ramp-200` |
| 7 | 昼 | メイン | `day7_upper_actuator_and_motion` | 上半身 動力学試験＋可動域・禁止領域グリッド照合 | `done` | 0.5 | [`pass_with_caveat`](reviews/day7_upper_actuator_and_motion.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day7/upper-actuator-dynamics.json` |
| 7 | 夜 | サブ | `night7_opening_side_push_sweep` | 【サブ】開幕側面押し パラメータ掃引（32シード・球散らばり分布） | `failed` | 0.0 | [`blocked`](reviews/night7_opening_side_push_sweep.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/night7/opening-side-push-32` |
| 8 | 昼 | サブ | `day8_pickup_and_deposit_bench` | 【サブ】球捕球ベンチ＋赤/青かご投入ベンチ＋曲線経路計算時間 | `failed` | 0.1 | [`blocked`](reviews/day8_pickup_and_deposit_bench.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day8/camp-deposit-both` |
| 8 | 夜 | メイン | `night8_lab_command_scale` | Lab 速度指令倍率 Optuna（24環境・30試行・マルチ方向） | `failed` | 0.0 | [`blocked`](reviews/night8_lab_command_scale.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/night8/lab-command-scale` |
| 9 | 昼 | メイン | `day9_central_sil_and_occlusion` | 中央安全契約 SIL（host CTest）＋大会木枠オクルージョン調査 | `failed` | 0.0 | [`blocked`](reviews/day9_central_sil_and_occlusion.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day9/timber-occlusion.json` |
| 9 | 夜 | メイン | `night9_lab_holdout_batch` | 最終ホールドアウト Isaac Lab ドメインランダム化一括採点（32環境・seed 2027） | `failed` | 0.0 | [`blocked`](reviews/night9_lab_holdout_batch.md) | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/night9/lab-holdout-32.json` |
| 10 | 昼 | メイン | `day10_final_summary` | 10日間総括・Astra最終ブリーフ＆実機再開チェックリスト生成 | `done` | 0.4 | - | `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/output/sim-review/ten-day-20261225/FINAL_AI_BRIEF.md` |

## 実機再開時の確認チェックリスト（AIレビュー集約）

- [ ] 低速・隔離環境で非常停止と駆動通信断時の電源遮断を確認し、物理停止は別に観測する。再接続・非常停止解除だけでは再始動せず、新規Options押下が必要なことを確認する。
- [ ] 上半身の原点出し、可動限界、下降経路の離隔を低速で確認してから、制動中の回収を段階的に試す。
- [ ] 実機のUSB/CAN、オドメトリ、LiDARのログを取得し、時刻・鮮度と自己位置推定をシムと照合する。設定候補は照合後に人が採否を判断し、自動反映しない。
- [ ] 原点、実カメラ、車体姿勢、吸着口の座標整合を、既知マーカーと床球を使って実測する。軸限界と干渉監視も確認する。
- [ ] 駆動出力を無効にした状態で、mini PCから上半身F405までの時刻・座標・運転世代を照合し、期限切れ・重複指令や通信復旧で意図せず動作しないことを確認する。
- [ ] 静止状態で吸着・持ち上げ・保持を確認し、中心ずれに対する捕球許容域を測る。その後、高いZでの低速制動追従から段階的に試し、誤差・相対速度・最小離隔を記録する。0.10 m/sはシム比較値として扱い、設定には自動反映しない。
- [ ] 非常停止と可動域を確認し、駆動出力を無効にした状態で各軸のセンサー極性、接触・解除の読値、原点未確立時の動作禁止を確認する。
- [ ] 作業域を確保し、監視下で低速・出力制限付きの原点出しを行う。安全な初期姿勢から反復し、軸別の接触・解除、停止距離、所要時間、終端座標の再現性を測る。
- [ ] 異常停止と通信断で駆動が停止し、復旧だけでは再始動しないことを確認する。原点確立後は既知マーカーなどの独立した基準で先端座標を照合し、人が結果を承認してから回収試験へ進む。
- [ ] 今回は引き継ぐゲイン候補がないため、実機設定は変更しない。
- [ ] 実機再開時は床・荷重・制御版を記録し、現行設定の120 rpm・3 m並進を8方向で測る。床の目印や右壁距離を独立基準として、F405推定と実際の横ずれを照合する。
- [ ] 再実行で別シード検証を通った候補が得られた場合のみ、同じ実機条件で現行と比較し、方向別の横ずれと停止誤差・ヨーを確認してから人が採否を決める。
- [ ] 原点出し後、複数のθ・R・Z姿勢でカメラ外部校正、露光時刻とodom・関節帰還の同期、球中心と吸着口の座標整合を実測する。
- [ ] アクチュエータ出力を無効にして、mini PCからF405までの目標鮮度・通信遅延を測り、欠測・期限切れ・通信復旧で下降や再始動が起きないことを確認する。
- [ ] 静止球で停止時の視認性と吸着・持ち上げ・保持の許容域を確認してから、人が承認した低速条件で制動時の追従と離隔を計測する。シムの速度・閾値は自動反映しない。
- [ ] 現行80/80 rpm/sを維持し、実機の制御版・床・荷重条件を記録して、120 rpm・3 mの基準走行を測定する。
- [ ] 再実行で別シード比較を通過した候補が得られた場合のみ、`day-tests.json` の条件で現行と実機比較する。実測の停止位置・停止時間・機首の振れ・輪速を照合し、人が採否を判断するまで既定設定は変更しない。
- [ ] 短縮版のシム結果を人が確認するまで実機設定には反映しない。
- [ ] 現物のキャッチャー取付高さと保持球底・かご縁の間隔を荷重下で測り、Red11短縮区間を低速で確認する。
- [ ] 所定の初期配置から4球の収納順・静止・最終保持を記録し、Red08・Red12〜15の位置を試験前後で照合する。
- [ ] 現行設定を維持し、機体・床・荷重・F405制御版と、比較に使うSimSync基準モデル版を記録する。
- [ ] 現場で確認済みの速度域から、前進・後退の輪速・電流・舵角と独立計測した車体速度・横ずれ・ヨーを照合する。シムの高rpm試験範囲をそのまま実機の許可範囲としない。
- [ ] 候補は別シードでのシム採点と実機での現行比較を分けて判断し、+0.48°や操舵設定を自動反映しない。
- [ ] 今回の失敗を理由にゲインやSimSync基準モデルを変更しない。現行の機体・駆動制御版、床、荷重を記録する。
- [ ] 現行設定で前後進の輪速・電流・舵角と独立計測した車体速度・横ずれ・ヨーを同期記録し、高rpm域の駆動系摩擦と接地滑りを切り分ける。
- [ ] 別シードのシム比較を通過した候補だけを人が確認し、対応する実機条件で現行との差を測ってから採否を決める。
- [ ] CAD・機体・制御の版を記録し、LiDARの実取付方位、yawの符号、後退指令の向きを照合する。
- [ ] 非常停止と中止条件を確認し、監視下の低速試験で各輪rpm、前後・横の位置誤差、木枠との最小離隔、停止姿勢を記録する。
- [ ] 車体停止後、かご縁の実測位置とアームの離隔・接触検知を確認し、持ち上げは別工程で試験する。シム候補は人手レビュー前に実機設定へ反映しない。
- [ ] 現場の木枠配置とLiDARの取付方位を照合し、既知姿勢で正面・側面のどの木枠面が点群に現れるか確認する。
- [ ] 低速後退時の点群・オドメトリ・基準位置を記録し、同じ実測ログで補正なしとシム候補の前後・左右誤差を比較する。ゲインは自動反映せず、比較後に採否を判断する。
- [ ] 今回は実機へ渡す候補がないため、現行設定を維持する。再試験で候補が得られても自動反映しない。
- [ ] 現場では床・荷重・制御版を記録し、現行設定の120 rpmから確認して200 rpmへ進む。3 mの各方向で床の目印などを独立した基準に使い、横ずれ・停止位置をF405推定およびシムと照合する。
- [ ] 実機の駆動基板・制御版、ゲイン、回転数制限を、再実行したシムの記録と照合する。
- [ ] 現行設定の低負荷・低速条件から、車輪・ステア同時指令時の各モーターの指令／実回転数、舵角、指令から応答までの遅延を同期記録する。通常上限と保護動作は区別して確認する。
- [ ] シムとの照合結果を人が確認するまで、ゲインや保護上限を実機へ反映しない。
- [ ] 今回は `day-tests.json` も採用候補もない。実機の既定勾配は変更しない。
- [ ] 再試験で候補が得られた場合のみ、機体・制御版、床、荷重を記録し、`day-tests.json` の速度・距離・各勾配で現行と候補を比較する。停止時間・停止位置誤差、横ずれ・ヨー、最大実輪速と停止失敗を確認してから、人が採否を決める。
- [ ] 非常停止と駆動遮断を確認した上で、低速・単軸で原点、座標符号、伝達比、実リミットスイッチの作動・解除と停止応答を照合する。
- [ ] 実機の干渉境界とグリッドの座標対応を確認し、十分な離隔のある側から低速で接近する。禁止指令が拒否され、指令が更新されないことを確認する。
- [ ] 代表荷重でのZ軸保持、各軸の追従・電流・温度、グリッパーのストロークと保持力を計測する。使用したCAD・制御版と実測ログを記録し、設定変更は人が承認する。
- [ ] 球の初期配置と床面条件を記録し、人が確認した押し条件で、退避対象球の停止位置と残す球の変位を実測する。シムの候補設定は自動反映しない。
- [ ] 実測した退避後の配置でRed04への回り込み経路を確認する。進路脇に回収候補がある場合は低位置LiDARでの検出とカメラでの確認を試し、候補がなければ回収せず進入できることを確認する。
- [ ] 実測した車体姿勢・静止球・木枠の位置をシム配置と照合し、接近終端だけでなく途中の車体・アームの離隔も確認する。
- [ ] 出力を無効にした状態で、経路不成立時に車体移動・アーム下降指令が出ないことを確認する。経路計算時間と1 ms制御周期への最大遅れは実機で別々に測る。
- [ ] 離隔を確認した配置で静止球の吸着・持ち上げ・保持を順に試し、赤・青かごへの投入は個別に確認する。シムの候補設定は自動反映しない。
- [ ] 今回の失敗を理由に実機の速度指令倍率を変更しない。現行倍率・機体・制御版を記録し、方向別の指令速度と実測速度を基準ログとして取得する。
- [ ] 再試験で候補が得られた場合のみ、現場で同じ床・荷重・方向の現行設定と比較し、速度追従、横ずれ、停止誤差を確認してから人が採否を判断する。
- [ ] 動力を安全に隔離できる条件で、操作入力途絶時の減速後電源OFFと、駆動1輪の通信途絶・非常停止時の即時遮断を区別して確認する。電源OFF時刻と物理的な静止時刻は別々に記録し、復旧だけでは再始動しないことを確かめる。
- [ ] 実測したLiDAR取付姿勢と木枠配置を記録し、西向きLiDARで後退進入時の点群を採る。正面・側方の木枠面が見える区間をシムと照合してから、自己位置補正への採用を判断する。
- [ ] 今回の未採点ジョブを根拠に実機設定を変更しない。再実行結果を現場へ渡す際は、USD・CAD・制御ライブラリの版を併記する。
- [ ] 実機の床・荷重・駆動版を記録し、対応する条件の走行ログで輪速・車体挙動をシムと照合する。候補の採否は人が確認する。

## 最終AIブリーフ

- [FINAL_AI_BRIEF.md](FINAL_AI_BRIEF.md)

## 失敗・スキップ詳細

### `night1_lab_translation_120` (`failed`)
- 理由: exit code 1
- ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/night1_lab_translation_120.log`
```text
    run_night(args)
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/campaign.py", line 243, in run_night
    asset, library = args.usd.resolve(strict=True), args.library.resolve(strict=True)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/posaka/.local/share/uv/python/cpython-3.12.14-linux-x86_64-gnu/lib/python3.12/pathlib.py", line 1240, in resolve
    s = self._flavour.realpath(self, strict=strict)
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen posixpath>", line 424, in realpath
  File "<frozen posixpath>", line 468, in _joinrealpath
FileNotFoundError: [Errno 2] No such file or directory: '/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/output/isaac-sim-2026-11-28-full'
```

### `night2_lab_ramp_120` (`failed`)
- 理由: exit code 1
- ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/night2_lab_ramp_120.log`
```text
    run_night(args)
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/campaign.py", line 243, in run_night
    asset, library = args.usd.resolve(strict=True), args.library.resolve(strict=True)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/posaka/.local/share/uv/python/cpython-3.12.14-linux-x86_64-gnu/lib/python3.12/pathlib.py", line 1240, in resolve
    s = self._flavour.realpath(self, strict=strict)
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen posixpath>", line 424, in realpath
  File "<frozen posixpath>", line 468, in _joinrealpath
FileNotFoundError: [Errno 2] No such file or directory: '/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/output/isaac-sim-2026-11-28-full'
```

### `day3_red11_short_physx` (`failed`)
- 理由: exit code 1
- ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/day3_red11_short_physx.log`
```text
# cmd: ['/home/posaka/isaacsim-env/bin/python', 'simulation/isaac_sim/opening_four_ball.py', '--library', '/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/upper-path/host/libupper_arm_path.so', '--plan', 'simulation/isaac_sim/opening_four_ball_plan_red11_short.json', '--output', '/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day3/opening-red11-short']

Traceback (most recent call last):
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/opening_four_ball.py", line 326, in <module>
    main()
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/opening_four_ball.py", line 285, in main
    args.output.mkdir(parents=True)
  File "/usr/lib/python3.12/pathlib.py", line 1313, in mkdir
    os.mkdir(self, mode)
FileExistsError: [Errno 17] File exists: '/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day3/opening-red11-short'
```

### `day3_opening_margin_sweep` (`skipped_dep`)
- 理由: dependency day3_red11_short_physx ended with failed

### `night3_f405_high_rpm` (`failed`)
- 理由: exit code 1
- ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/night3_f405_high_rpm.log`
```text
# cmd: ['/home/posaka/isaacsim-env/bin/python', 'simulation/isaac_sim/parallel_overnight.py', '--output', '/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/night3/straight-f405-night', '--workers', '2', '--cpu-threads', '2', '--until', '2026-12-26T05:50:00+09:00']

Traceback (most recent call last):
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/parallel_overnight.py", line 259, in <module>
    main()
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/parallel_overnight.py", line 255, in main
    run(args.output, args.until, args.workers, now.date().toordinal() * 100000000, args.groups, args.cpu_threads, args.max_workers)
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/parallel_overnight.py", line 97, in run
    raise RuntimeError(f"Worker {i+1} failed: {code}")
RuntimeError: Worker 1 failed: 1
```

### `day4_opening_video_and_trench_turn` (`skipped_dep`)
- 理由: dependency day3_red11_short_physx ended with failed

### `night4_f405_high_rpm_2` (`failed`)
- 理由: exit code 1
- ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/night4_f405_high_rpm_2.log`
```text
# cmd: ['/home/posaka/isaacsim-env/bin/python', 'simulation/isaac_sim/parallel_overnight.py', '--output', '/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/night4/straight-f405-night-2', '--workers', '2', '--cpu-threads', '2', '--until', '2026-12-26T05:50:00+09:00']

Traceback (most recent call last):
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/parallel_overnight.py", line 259, in <module>
    main()
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/parallel_overnight.py", line 255, in main
    run(args.output, args.until, args.workers, now.date().toordinal() * 100000000, args.groups, args.cpu_threads, args.max_workers)
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/parallel_overnight.py", line 97, in run
    raise RuntimeError(f"Worker {i+1} failed: {code}")
RuntimeError: Worker 1 failed: 1
```

### `day5_trench_lines_and_corridor` (`failed`)
- 理由: exit code 1
- ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/day5_trench_lines_and_corridor.log`
```text
# job_id: day5_trench_lines_and_corridor
# started_at: 2026-12-25T22:19:32.338209+09:00
# cmd: ['bash', '-lc', '"/home/posaka/isaacsim-env/bin/python" tools/localization/eval_trench_lines.py > "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day5/trench-lines-eval.txt" && "/home/posaka/isaacsim-env/bin/python" -m simulation.isaac_sim.localization_corridor_trials --gain-sweep > "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/day5/corridor-gain-sweep.txt"']

Traceback (most recent call last):
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tools/localization/eval_trench_lines.py", line 8, in <module>
    from .core import GridMatcher, Localizer, Odom, Pose, Scan, rotate
ImportError: attempted relative import with no known parent package
```

### `night5_lab_translation_200` (`failed`)
- 理由: exit code 1
- ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/night5_lab_translation_200.log`
```text
    run_night(args)
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/campaign.py", line 243, in run_night
    asset, library = args.usd.resolve(strict=True), args.library.resolve(strict=True)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/posaka/.local/share/uv/python/cpython-3.12.14-linux-x86_64-gnu/lib/python3.12/pathlib.py", line 1240, in resolve
    s = self._flavour.realpath(self, strict=strict)
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen posixpath>", line 424, in realpath
  File "<frozen posixpath>", line 468, in _joinrealpath
FileNotFoundError: [Errno 2] No such file or directory: '/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/output/isaac-sim-2026-11-28-full'
```

### `day6_drive_envelope_and_steer_delay` (`failed`)
- 理由: exit code 1
- ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/day6_drive_envelope_and_steer_delay.log`
```text
    main()
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/drive_envelope.py", line 254, in main
    args.usd = args.usd.resolve(strict=True)
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/posaka/.local/share/uv/python/cpython-3.12.14-linux-x86_64-gnu/lib/python3.12/pathlib.py", line 1240, in resolve
    s = self._flavour.realpath(self, strict=strict)
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen posixpath>", line 424, in realpath
  File "<frozen posixpath>", line 468, in _joinrealpath
FileNotFoundError: [Errno 2] No such file or directory: '/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/output/isaac-sim-2026-11-28-full'
```

### `night6_lab_ramp_200` (`failed`)
- 理由: exit code 1
- ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/night6_lab_ramp_200.log`
```text
    run_night(args)
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/campaign.py", line 243, in run_night
    asset, library = args.usd.resolve(strict=True), args.library.resolve(strict=True)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/posaka/.local/share/uv/python/cpython-3.12.14-linux-x86_64-gnu/lib/python3.12/pathlib.py", line 1240, in resolve
    s = self._flavour.realpath(self, strict=strict)
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen posixpath>", line 424, in realpath
  File "<frozen posixpath>", line 468, in _joinrealpath
FileNotFoundError: [Errno 2] No such file or directory: '/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/output/isaac-sim-2026-11-28-full'
```

### `night7_opening_side_push_sweep` (`failed`)
- 理由: exit code 1
- ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/night7_opening_side_push_sweep.log`
```text
Traceback (most recent call last):
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/opening_side_push.py", line 159, in <module>
    main()
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/opening_side_push.py", line 136, in main
    with args.output.open('w',newline='') as out:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/pathlib.py", line 1015, in open
    return io.open(self, mode, buffering, encoding, errors, newline)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
IsADirectoryError: [Errno 21] Is a directory: '/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/night7/opening-side-push-32'
```

### `day8_pickup_and_deposit_bench` (`failed`)
- 理由: exit code 1
- ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/day8_pickup_and_deposit_bench.log`
```text
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/ball_pickup_bench.py", line 237, in <module>
    main()
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/ball_pickup_bench.py", line 225, in main
    point = pickup(io,'blue')
            ^^^^^^^^^^^^^^^^^
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/ball_pickup.py", line 101, in pickup
    io.reposition(target)
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/ball_pickup_bench.py", line 192, in reposition
    raise PickupStopped('no clear approach pose or route')
ball_pickup.PickupStopped: no clear approach pose or route
```

### `night8_lab_command_scale` (`failed`)
- 理由: exit code 1
- ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/night8_lab_command_scale.log`
```text
    run_night(args)
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/campaign.py", line 243, in run_night
    asset, library = args.usd.resolve(strict=True), args.library.resolve(strict=True)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/posaka/.local/share/uv/python/cpython-3.12.14-linux-x86_64-gnu/lib/python3.12/pathlib.py", line 1240, in resolve
    s = self._flavour.realpath(self, strict=strict)
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen posixpath>", line 424, in realpath
  File "<frozen posixpath>", line 468, in _joinrealpath
FileNotFoundError: [Errno 2] No such file or directory: '/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/output/isaac-sim-2026-11-28-full'
```

### `day9_central_sil_and_occlusion` (`failed`)
- 理由: exit code 2
- ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/day9_central_sil_and_occlusion.log`
```text
/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/firmware/tests/drive_can_test.c:7:23: note: ‘f’ declared here
    7 |     drive_can_frame_t f;
      |                       ^
cc1: all warnings being treated as errors
gmake[2]: *** [CMakeFiles/drive_can_test.dir/build.make:76: CMakeFiles/drive_can_test.dir/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/firmware/tests/drive_can_test.c.o] Error 1
gmake[1]: *** [CMakeFiles/Makefile2:195: CMakeFiles/drive_can_test.dir/all] Error 2
gmake[1]: *** Waiting for unfinished jobs....
[ 61%] Linking CXX static library libdifferential_swerve_central_core.a
[ 61%] Built target differential_swerve_central_core
gmake: *** [Makefile:101: all] Error 2
```

### `night9_lab_holdout_batch` (`failed`)
- 理由: exit code 1
- ログ: `/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/tmp/ten-day-sim-20261225/logs/night9_lab_holdout_batch.log`
```text
                     ^^^^^^
  File "/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/simulation/isaac_sim/lab_batch.py", line 434, in main
    args.usd = args.usd.resolve(strict=True)
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/posaka/.local/share/uv/python/cpython-3.12.14-linux-x86_64-gnu/lib/python3.12/pathlib.py", line 1240, in resolve
    s = self._flavour.realpath(self, strict=strict)
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen posixpath>", line 424, in realpath
  File "<frozen posixpath>", line 468, in _joinrealpath
FileNotFoundError: [Errno 2] No such file or directory: '/home/posaka/.t3/worktrees/Differential-Swerve-Drive/t3-b16cabec-f51c966beb6962af/output/isaac-sim-2026-11-28-full'
```

