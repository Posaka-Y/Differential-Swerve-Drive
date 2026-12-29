# シミュレーション確認資料

試験の結果を見返すための図と比較資料をここに置く。

| 資料 | 内容 |
|---|---|
| [ドメインランダム化 走行回収 DR-PPO vs ルール対決](rl-dr-pickup-20261228/README.md)・[同時比較HTML](rl-dr-pickup-20261228/index.html)・[赤通常](rl-dr-pickup-20261228/paired_red_diagonal_normal.mp4)・[青通常](rl-dr-pickup-20261228/paired_blue_diagonal_normal.mp4)・[赤揺れ](rl-dr-pickup-20261228/paired_red_diagonal_recorded.mp4) | 12/28、開発288＋DRで3シードPPO学習し未使用288で対決。実測揺れ条件は全3シードがルール併用97件超（選定101件・平均102.33件・最大ずれ0.75 mm）、通常は120 vs 126件。3輪＋合成RGBの通常動球で最大ずれ−26/−47%（持上最大1.19 mm）。仮想吸着。 |
| [トレンチかご再計測・斜め把持・設置の3輪通し](trench-basket-20261228/README.md)・[確認HTML](trench-basket-20261228/review.html)・[動画](trench-basket-20261228/trench_basket_displaced_3wheel.mp4) | 12/28、Isaac Sim 500 Hz 3輪PhysX。低位置LiDAR網目かご再計測→斜め把持→設置→脱出。全16試行で成立11/11成功・異常5/5安全中止・失敗0、中心誤差中央値1.545 mm。仮想把持。 |
| [LiDAR部分観測EKF × 実機MCAP回帰](lidar-ekf-20261228/README.md)・[比較HTML](lidar-ekf-20261228/index.html) | 12/28、実機32 m 4トレンチ閉路MCAP 4本＋故障注入3条件＋12/18横往復＋合成5シナリオ。帰着XY最大57.9→13.9〜29.4 mm、外れ値RMS 74.3→11.1 mm、平行壁未観測軸誤更新 `<1e-12`。 |
| [停止中舵角不感帯＋中央R14/R15仮想SIL](r14-deadband-sil-20261228/README.md)・[波形HTML](r14-deadband-sil-20261228/waves.html) | 12/28、隔離候補不感帯（既定OFF）で216条件の再回転172→4件（摩擦≥650は0/144）、R14 5往復帰着0.85 mm/0.123°、5枚ARM異常注入・CTest 28/28・ARMゼロヒープ全PASS。 |
| [走行回収経路選択 C++17高速化・1 ms非同期SIL](rolling-cpp-bench-20261228/README.md)・[比較HTML](rolling-cpp-bench-20261228/comparison.html) | 12/28、288条件で Python 47.15 ms → C++17 0.756 ms（約62倍、最大5.334 ms、288/288一致）。1 kHz非同期SILで1 ms超過0回。 |
| [実機再開初日の一発同定パイプライン](reopen-calib-20261228/README.md)・[比較HTML](reopen-calib-20261228/comparison_report.html) | 12/28、転がり抵抗・捕球許容域・ジャイロ180°往復・カメラ-原点-吸着口のワンコマンド同定CLI（標準Python・MCAP対応）。合成リハーサル全4ゲート・17真値復元PASS。 |
| [10日間自律シム失敗5ジョブ原因特定・修正](ten-day-fixes-20261228/README.md) | 12/28、`day3`/`day6`/`day8`/`day9`/`night2`（＋`night9`予防）の根本修正とCPU検証記録。 |
| [散った球の走行回収](contact-20261228/README.md)・[6場面の比較](contact-20261228/index.html)・[実測揺れ付き動画](contact-20261228/reacquire.mp4)・[通常動画](contact-20261228/pickup.mp4) | 12/28、CAD 低部 48 部品の押し出し。LiDAR 複数球追跡、手元画像と3輪駆動。位置観測による比較288件＋未使用288件、静止球の前進・後退ログ2本による感度試験。平面床・仮想吸着。 |
| [52秒の内訳と初手の選び方](competition-pace-20261227/README.md)・[開幕比較](competition-pace-20261227/race.html) | 12/27、1〜4球先行の初設置と対戦成績。相手3群・各3,072試合、初回直行のCAD確認、開幕のZ速度を変えた場合の感度試験。 |
| [走行回収の残差 PPO](ppo-pickup-20261227/README.md)・[同時再生](ppo-pickup-20261227/index.html)・[赤側の比較動画](ppo-pickup-20261227/paired-red.mp4) | 12/27、腕 3 モデル各 4,096 試行と回収後の車体経路 184,320 案。数値 1,024 条件と赤・青の平面床 3 輪駆動で比較。吸着は仮想拘束。 |
| [開幕の戻り球を走行回収](run-pickup-20261227/README.md)・[等速](run-pickup-20261227/pass-red.mp4)・[赤](run-pickup-20261227/driveby-red.mp4)・[青](run-pickup-20261227/driveby-blue.mp4)・[軌跡再生](run-pickup-20261227/index.html) | 12/27、開幕4球後に低位置LiDARと手先RGBで再捕捉。平面床の3輪駆動で両色とも走行回収・仮想保持して進入。直行比較・元の干渉箱・観測誤差300試行を併記。 |
| [転がる球の追尾と回収](rolling-20261227/README.md)・[2視点の再生](rolling-20261227/index.html)・[動画](rolling-20261227/pickup.mp4) | 12/27、車体静止、手先 RGB 30 fps、12/17 同定の Z/R。PhysX 転動と合成画像 13 条件、初速 0〜60 mm/s の数値比較 5,600 回。吸着は仮想拘束。 |
| [次のトレンチの提案](match-20261226/advisor.md)・[観察と狙いの入力](match-20261226/opponent.html)・[対戦結果](match-20261226/advisor-results.html) | 12/26、5地点×4列×2種類の所要時間を各1,000試行で算出し別の4万回で確認。終盤の選択6方式と進入前の予想5方式をそれぞれ2,304試合で比較。操作支援のみ。 |
| [作戦盤で記録](match-20261226/opponent.html)・[スワイプ操作例](match-20261226/basket-swipe.gif)・[かごずれと経路](match-20261226/offsets.html)・[斜め把持の動画](match-20261226/offset-red.mp4)・[試験条件](match-20261226/offsets.md) | 12/26、操作例は赤・T2の駒を中央から赤陣に移して取消。実機指令なし。赤青4列の5,544配置、斜め把持のCAD136経路、球入り搬送のPhysX 96件、キャンプ20配置。低位置LiDARの合成走査で配置・遮蔽・荷姿を変えて再観測。観察は端末内、実機未適用。 |
| [春ロボ2027・180秒の作戦帳](match-20261226/README.md)・[18試合と終盤の判断](match-20261226/index.html)・[搭載と退出の観測](match-20261226/sensing.md)・[死角の操作](match-20261226/sightlines.html) | 12/26、12/23カメラ試行32から赤青各3本を平面接触で連続再生。高速[短縮版](match-20261226/possession-short-red.mp4)156.402秒、12/17のZ速度を使った[100点案](match-20261226/points-red.mp4)171.752秒。各1,000試合・8種の相手・3段階の外乱。実機追従と保持は仮定。 |
| [中央R11・駆動R5の収録と複数条件](r11-integration-20261221/README.md) | 12/21、仮想5枚ARM、1 kHz・200 Hz照合、模擬パッドの5往復と全16往復の理想入力。実機未配備。 |
| [旧低速PI台上試験とID3](r8-id3-20261221/README.md) | 12/21、実機2回とR3低速発進の静止摩擦500〜950 raw掃引。 |
| [中央R7候補・IMU途絶と非対称負荷](r7-imu-load-20261221/README.md) | 12/21、5枚ARM模擬50位相×2版、駆動3局の正逆360区間。 |
| [中央R6候補・共通駆動SIL](r6-onset-20261221/README.md) | 12/21、18.36 rpm・正逆×静止摩擦16値×9設定。低速始動と停止後の再回転、ARM異常注入。 |
| [R5台上の低速始動](r5-onset-20261221/README.md) | 12/21、実機3試験・R2駆動コードと旧SIL。18.36 rpm、355 ms、静止摩擦350〜500 raw。 |
| [hold実走の再回転12件](hold-trial-20261220/README.md) | 12/20、駆動A・30 rpm・0.3 m・5秒保持の実走2本。局別の時系列と成分の静的差引き。 |
| [停止保持Dの反証・外力と再発進](stop-d-20261220/README.md) | 12/20、4区間×17設定、途中外力96条件、15/30 rpm×5種。駆動単体SIL。 |
| [停止保持SIL A/D/E/F](stop-sil-20261220/README.md) | 12/20、実測60初期状態・17設定。再回転の時刻と新規発生、別ベンチで3往復。 |
| [停止保持の積分・摩擦と片側再回転](stop-hold-20261220/README.md) | 12/20 DEV6・7、20停止×3局の1 kHz記録とPI内訳。 |
| [C620単発RPMと1フレーム保留](rpm-spikes-20261220/README.md) | 12/20 DEV6、9走のMCAP・1 kHz再生と異常注入。 |
| [積分管理と静止摩擦補償](hold-20261220/README.md) | 12/20、4速度＋追加3走。反転時の駆動Iと保持時の操舵指令を分析。 |
| [駆動単体SIL・A/B/C](drive-hold-sil-20261220/README.md) | 12/20、DEV6基点。7走の指令×3局×3負荷、1許可3往復の合成試験。 |
| [M3508とC620の速度推定](c620-20261220/README.md) | 12/20、DEV6の4速度と別走30 rpm。CAN角度から返信速度を再現。 |
| [4速度の追従・回転同期・静止](four-speeds-20261220/README.md) | 12/20 DEV6・各0.8 m往復、15〜60 rpm、1 kHz。 |
| [定速区間の周波数・次数解析](spectrum-20261220/README.md) | 12/20、DEV6、1 kHz・30 rpm巡航、3局往復の輪速・電流・角度差分。 |
| [1 kHz定速区間の再同定](steady-ab-20261220/README.md) | 12/20、DEV6の30 rpm巡航。往復前後半と逆方向で独立・連成を比較。 |
| [駆動2軸の同定比較](drive-ab-20261220/README.md) | 12/20、接地往復2走で同定、128 MHz DEV5の30 rpm往復で20・100 msを検証。 |
| [OB会のBlender上映映像](ob-20261219/README.md) | [本編88.4秒](ob-20261219/swerve-ob.mp4)・[30秒版](ob-20261219/swerve-30s.mp4)。12/19ジャイロ1 kHz、上半身固定、2 m/sの8の字と48レーン。11/30の開幕4球は車体・アームの計画軌道とPhysXの球・かごを再生。 |
| [12/19 駆動3輪FKと測定輪の照合](odom-fk-20261219/README.md) | 12/18実機ログの再生のみ。上半身装着、駆動 cbc11e52、F405 dev.12/14。直交方向の取りこぼしは補えない（使っていない14脚のRMS：ODOM 8.8〜9.2、FK 10.1〜15.3 mm）。h2rのJ4急減は100 msの差で12.097 sに検出。 |
| [12/19 ジャイロ50 Hz・1 kHzの照合](imu-gyro-20261219/README.md) | 上半身固定、交差8の字2 m/s。入力とレーンが一致した180組の方位誤差、全条件成立、共通到達66組の帰着差。同じ角速度288走の再積分。 |
| [12/19 切替前の8の字](nightly/2026-12-19-50hz/evidence.md) | 2 m/s、上半身固定、駆動 cbc11e52、ジャイロ50 Hz。探索36候補・288走で区切り、[1 kHz試験と分離](../../docs/testing/NIGHT_SIM_WORKFLOW.md#gyro-20261219)。 |
| [12/18 測定輪とIMUの実機照合](odom-recal-20261218/imu-odom.md) · [時系列](odom-recal-20261218/imu-odom.html) | 上半身装着、F405 config6・dev.12/14。横・前後0.28 m/s、直進0.20 m/s、交差8の字t420 0.8 m/s。完走14本と異常7本で検証した診断案。 |
| [12/16 上半身Z・Rの実機モデル同定](upper-zr-id-20261216/README.md) | 汎用Z駆動 `d7b26c80`（60〜440 mm/s, 64窓）と汎用R駆動 `1b92d742`（150〜500 mm/s, 55窓）でロータ反射慣性 `armature`・Stribeck摩擦・端負荷増を同定。[実機vsシム波形比較](upper-zr-id-20261216/comparison.html)（Z速度RMSE `-93%`, R速度RMSE `-87%`）。 |
| [12/15 アームを最後まで引き低く固定した場合](upper-transfer-20261215/low-pose.md) | 駆動 cbc11e52、無積載で1.7 / 2.0 m/sの既存96走を再採点。T181の[向き別の帰着差](upper-transfer-20261215/low-pose.html)を追加96走で確認。 |
| [12/15 上半身を収納固定した8の字](upper-transfer-20261215/README.md) | 駆動 cbc11e52、収納2姿勢、無積載、1.7 / 2.0 m/s、4設定で192走。[姿勢別の成否](upper-transfer-20261215/comparison.html)と帰着差。実機未検証。 |
| [12/15 夜間の2 m/s制御比較](nightly/2026-12-15/README.md) | 駆動 cbc11e52、通常・鏡像、外乱78条件、4反復。[成否の比較](nightly/2026-12-15/comparison.html)と整定時の位置差を再集計。 |
| [12/14 制御ゲインを変えた8の字](control-screen-20261214/comparison.html) | 駆動 cbc11e52、2 m/sで48走＋192走、1.7 / 2 m/sと左右反転で96走。位置ゲイン2と3の[実機比較案・採点条件](control-screen-20261214/README.md)。 |
| [3輪の平行度と回転差](nightly/2026-12-14/parallelism.html) | 12/14、上半身なし、駆動 cbc11e52、記録指令の共通化と実効方向差の有無を40レーンで[比較](nightly/2026-12-14/parallelism.md)。 |
| [操舵軸の配置半径](nightly/2026-12-14/module-radius.html) | 12/13実機の左右90°弧の往復4区間を使い250 / 270 mmを照合。[算出方法と8の字の舵角・電流](nightly/2026-12-14/module-radius.md) |
| [8の字の右回転差](nightly/2026-12-14/yaw.html) | 12/14、駆動 cbc11e52、実機指令5走。発進5〜7.5秒の[輪速・舵角と車体運動の照合](nightly/2026-12-14/yaw.md)。 |
| [12/14夜間シムの結果](nightly/2026-12-14/index.html) | 駆動 cbc11e52、1 ms、735試行。[2.0 m/sの追従差](nightly/2026-12-14/cross20.html)と[照合結果](nightly/2026-12-14/results.json)。独立8の字で再現未達、候補比較は保留。 |
| [12/14夜間シムの予備試験](field-night-20261214/README.md) | 上半身なし、駆動 cbc11e52、実機の記録指令6走×6条件、1 ms刻み。[各輪の方向差と方位RMS](field-night-20261214/direction.html)。8の字5走は同定から除外。 |
| [外枠の固定地図と1サイクルの実機ログ](outer-frame-20261213/README.md) | 12/13、上半身なし。外周正逆2周、[低速4区間](outer-frame-20261213/frame-cycle.png)、3.85 m後退300〜600 rpm、旧8の字3走、[交差直線1.7 / 2.0 m/s](outer-frame-20261213/crossing.html)。駆動 cbc11e52、摩擦0.45で9走を直接再生。 |
| [地図からの経路シミュレーター](map-route.html) | 12/13、実測15 mm格子と大会USDの10 mm格子。仮半径400 mm・余裕50 mm・減速後軸60 rpm。基準から並進上限と軸上限を交互に上げる11条件を同じ経路で比較。始点・目標・障害物を編集し、迂回と第3トレンチ入口閉塞を確認。[再現条件](../../simulation/map_route/README.md) |
| [12/13測定輪と駆動輪のすり合わせ](odom-alignment-20261213.md) | 横移動のJ4倍率検証、旋回への適用確認、`cbc11e52`・摩擦0.45の記録指令再生。 |
| [始点に戻る測定輪試験の経路図](odom-closed-trials-20261213.png) | 前後1.5 m、左右1.0 m、半径0.8 mの左右旋回。各経路の帰着までを1試験とする。[経路JSON一式](odom-closed-trials-20261213.zip) |
| [方位補間変更前後の実機舵角](2026-12-13-arc-steer-ab.png) | 12/13、半径0.8 mの前進左90°・計画0.14 m/s・駆動 `cbc11e52`。各1走の2〜8秒、同じゲインで比較。 |
| [左旋回の舵振動](2026-12-13-arc-steer-oscillation.png) | 12/13実機、半径0.8 mの前進左90°、計画0.14 m/s。ID3の指令と実測、経路の方位補間と弧長比例のオフライン案を比較。 |
| [駆動輪の記録指令再生](drive-replay-20261213.png) | 12/11の半径0.8 m、横加速度上限3.2 m/s²の発進1秒。各輪のCOMMIT済み指令を摩擦0.45、1 ms刻みのPhysXに入力し、符号付き輪速・舵角を記録時刻で比較。 |
| [8の字の曲線減速比較](curve-slowdown-20261211/README.md) | 半径0.8 m、計画ピーク1.35／1.70 m/s。Isaac Labの摩擦3水準と簡易閉ループシムで比較。 |
| [開幕4球のPhysX統合試験](opening-four-ball-physx.mp4) | 全15球の初期配置から6球を退避し、同じステージでRed04→09→10→11の収納を確認。物理・計画姿勢ログの上面再生、2倍速。 |
| [開幕の足回りアニメーション](opening-drive-sequence.mp4) | 修正版、約32秒。01〜03・05〜07だけの押し出しはPhysXの記録。08・12〜15を残し、04の南側回り込みと04→09→10→11の停止・搬送を計画再生。 |
| [開幕の曲線経路の比較](opening-drive-curve-comparison.png) | 同じ回収・投入姿勢で区間内を短絡・曲線化。右図は11番を保持して戻る区間。押し出し後の配置で幾何チェック済み。 |
| [キャッチャーのCAD断面](catcher-section.png) | 取付を3 mm上げる前の、保持寸法109 mmと球底高さの照合。 |
| [旧案の退避と04の回り込み](opening-around-red04.png) | 旧案の上面図。前列の一部も退避させた条件。04を残して南から回り込み、04→09→10→11を投入する。 |
| [赤側4球・経路探索時の比較](four-ball-south-comparison.png) | 前列の一部も退避させた Red04 → Red09 → Red10 → Red11。同じ退出位置から約2.25 m。接触オフセット2 mmのPhysXで4球収納を確認。 |
| [赤側4球の経路](four-ball-route.png) | 脇球を退避した条件で、Red10 → Red13 → Red12 → Red11を回収する停止姿勢と搬送経路。 |
| [PhysXでの4球収納](physx-four-ball.png) | 赤側の先行案。標準接触設定でのかごの移動と、接触オフセット2 mm・初期静置2秒での4球収納を確認。足回り・アームは計画軌跡を再生。 |

試験条件と時系列の記録は [進捗](../../PROGRESS.md)。探索途中の波形と再現スクリプトは各試験の作業ディレクトリにある。

> 2026-12-12以前の比較一覧・詳細は [archive/README-2026-pre1213.md](archive/README-2026-pre1213.md) へ分離済み（全件保持）。

## 2026-12-15 AK-Cameraの実測レンズ補正

[試験コード](../../simulation/isaac_sim/perception/test_ak_camera.py)と[実行条件](../../simulation/isaac_sim/perception/README.md#2026-12-15-軽量処理保持の表示とシム)。2688×1520、上限524.4 mm、球径65 mm。画素の往復変換、横定規、3位置の球、画面外のかごを確認した。歪みを加えたシム球の復元は各軸0.5 mm以内。実機の絶対誤差は未評価。

- [2026-12-16 2 m/sの8の字・制御比較](nightly/2026-12-16/index.html)・[採点詳細](nightly/2026-12-16/evidence.md)　駆動 cbc11e52、未使用の外乱と鏡像で再比較。

- [2026-12-17 2 m/sの8の字・制御比較](nightly/2026-12-17/index.html)・[採点詳細](nightly/2026-12-17/evidence.md)　駆動 cbc11e52、未使用の外乱と鏡像で再比較。

- [2026-12-17 上半身装着後の交差8の字 base と t420 の実機比較](fig8-upper-20261217/README.md)　0.8 m/s、各 2 本。LiDAR・カメラ・ODOM で帰着差。

- [2026-12-18 2 m/sの8の字・制御比較](nightly/2026-12-18/index.html)・[採点詳細](nightly/2026-12-18/evidence.md)　駆動 cbc11e52、未使用の外乱と鏡像で再比較。

- [2026-12-19 2 m/sの8の字・制御比較](nightly/2026-12-19/index.html)・[採点詳細](nightly/2026-12-19/evidence.md)　駆動 cbc11e52、未使用の外乱と鏡像で再比較。
- [実機不在10日間・自律シミュレーション進捗サマリー（2026-12-25〜）](ten-day-20261225/SUMMARY.md)　メイン＋サブ23ジョブの自動実行・コンテキスト付き AI レビュー集約。[計画書](../../docs/testing/TEN_DAY_OFFLINE_SIM_PLAN_2026-12-25.md)
- [上半身 R 軸 SysID・40 mm 低位置 LiDAR 網目かご推定（2026-12-26）](sysid-lidar-20261226/README.md)　12/17 実機 74 キャプチャの R 軸再同定（`Actuators` 方向粘性符号修正・リミット接触前評価、ホールドアウト 1.203 mm / 10.221 mm/s）と 40 mm 網目かご混在画素シム・遮蔽耐性推定器（D9 修正含む）。
