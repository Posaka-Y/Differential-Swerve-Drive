# シミュレーション確認資料

試験の結果を見返すための図と比較資料をここに置く。

| 資料 | 内容 |
|---|---|
| [OB会のBlender上映映像](ob-20261219/README.md) | [本編88.4秒](ob-20261219/swerve-ob.mp4)・[30秒版](ob-20261219/swerve-30s.mp4)。12/19ジャイロ1 kHz、上半身固定、2 m/sの8の字と48レーン。11/30の開幕4球は車体・アームの計画軌道とPhysXの球・かごを再生。 |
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

## 開幕4球のPhysX統合試験（2026-11-30）

Isaac Sim 6.1.0で赤側15球とかごを同じステージに置き、2 ms刻み・接触オフセット2 mmで最後まで実行した。退避には側面を模した箱形車体を使用し、指令の最大速度は0.45 m/s。04への南側回り込みと後続の走行・アームは、退避後のPhysX上の位置を使って区分直線の計画軌道を再生した。足回り95区間・アーム24区間がCAD照合を通過した。

Red01〜03とRed05〜07は開始位置から最大1.91〜2.79 m移動した。保持対象のRed08とRed12〜15の位置変化は20 ms周期の記録で全て0 mm。かごの最大移動は0.39 mm。全4球が収納され、最後のアーム退避まで残った。

| 収納順 | 解放から静止判定まで | 解放時の球底・かご縁間隔 |
|---|---:|---:|
| Red04 | 1.24 s | 5.39 mm |
| Red09 | 1.40 s | 5.35 mm |
| Red10 | 1.26 s | 5.39 mm |
| Red11 | 1.10 s | 5.35 mm |

試験は111.60シム秒。球中心がかご内にあり、並進速度が25 mm/s未満の状態が0.25秒続いた時点で静止と判定した。球は吸着中に先端に追従させ、解放後はかごと球の接触をPhysXで計算した。後半の車体・アームは計画軌道に沿って動かし、吸着力・走行追従・実機の投入余裕は未検証。別試行の曲線経路ではRed09が12秒以内に静止基準へ届かなかった。

区分直線経路で静止待ち上限を12秒と既定の4秒にした2回は、投入時刻・判定結果と位置ログのSHA-256が一致した。

[再現手順](../../simulation/isaac_sim/README.md#赤側の開幕4球を同じphysxステージで確認) · [計画](../../simulation/isaac_sim/opening_four_ball_plan.json) · [集計](../../tmp/four-ball-entry/integration-six-repeat/summary.json) · [位置ログ](../../tmp/four-ball-entry/integration-six-repeat/trace.jsonl) · [曲線経路の試行](../../tmp/four-ball-entry/integration-six-long/summary.json)

- [右壁35 cmの実機・シム比較](surveyed-straight-35cm.html)　11/24実ログと20 rpm・3秒静止・測量壁で照合。低位置反転CADも標準／候補を各1走。

- [12月2日 浮上した3輪の実機・シム比較](float-sync-20261202.md)　±20 rpm・±45°でID別に同定し、舵候補と摩擦補償450を別走で検証。[波形](float-sync-20261202.png)

- [高速旋回時の自己位置推定](localization-mixed-cadence.md)　F405の10/20 ms混在・配送欠落、模擬LiDARの周期・位相・欠測・遅延を組み合わせた36条件。20 mm超過14→0件。

- [高速左旋回と後退制動での自己位置推定](localization-left-braking.md)　4.271/4.079 m/s、定時欠測と最大減速時の追加欠測。変更前後を同一入力の144条件で比較。

- [高速旋回の測距偏りとF405欠測](localization-bias-gap.md)　新規3乱数、3走路、斜入射面の−10/0/+10 mm偏りと最大減速時欠測。右旋回の最大28.620 mmを取得時点と外挿に分解。ROS CDR変換の欠測回帰も確認。

[差動スワーブの経路と速度配分](diamond-path-planning.html) — 開幕4球の8区間、減速後軸60 / 422.1 rpm、同じ終端・加速度条件で固定制限、区間別制限、非線形形状最適化を比較。記録配置のCAD干渉検査を含む。

[開幕経路の計算時間](diamond-runtime.html) — Ryzen 9 9900X、記録配置、8区間、60 / 422.1 rpm、固定形状・非線形形状最適化を各5回。初期化、生成、CAD判定、保存を分けて計測。

- [連続2走査での自己位置推定](localization-paired-scans.md)　3走路・6乱数・3測距偏りで計648条件。追加群のジグ誤差8通り、観測年齢と20 mm超過の対応も比較。

- [車体で押したボールの初動](ball-contact-direction.html)　平床、直進0.35 m/s、横9位置で単球を押し、水平50 mm移動時の方向を旧車体箱とCAD部品別で比較。

- [同じ木枠面が繰り返す測距誤差](localization-face-bias.md)　左の2走査を置換して超過を再現・除去。既存648条件、新規648条件、リブ列で符号を反転した216条件で偏りモデルの効果・警告の見逃しを比較。

- [独立した静止収録での木枠面別校正](localization-static-faces.md)　26面×2設置のROS CDRから角度帯の偏りを推定。3走路・2地図・4偏りの864条件、従来648条件、J4滑り0〜2%で評価。

- [駆動輪フィードバックとJ4横滑り](localization-drive-feedback.md)　平床の左右斜行・旋回を1 msで同時収録し、5開始時刻×4カウント減少率で駆動輪の横速度補正を比較。

- [駆動輪の進行方向を使った横滑り補正とLiDAR地図照合](localization-drive-map.md)　同じ左右の斜行に3乱数・2測量地図・受信遅延を適用。主432条件、追加288条件、駆動輪欠測と左走行の残差分解。

- [測距上限付近の木枠観測と左走行の位置ずれ](localization-range-cutoff.md)　4.950/5.000秒の南壁更新を切り分け、予測距離に60 mmの余裕を設けた場合を4 m上限の2,664条件と3.5/4.5 mの新規384条件で比較。

[赤側の第3トレンチ進入経路](trench-entry.html) — 開幕完了からの標準・開始姿勢ずれ・フロント位置ずれ・入口閉塞の4条件。60 rpm、3輪の初期舵角−90°、各1回。把持開始姿勢までの経路とCAD検査、生成時間を収録。

- [駆動輪の欠測中に進行方向を使える範囲](localization-feedback-gap.md)　20 ms遅延・毎秒200 ms欠測。既存斜行と振幅12°・1°・4°の新規Isaac走行、短いJ4滑りを含む1,440条件で比較。

- [横加速度でJ4の短時間滑りを補正する](localization-inertial-slip.md)　6物理軌跡で3軸比力とジャイロを再収録。主1,152条件で姿勢校正・誤差・遅延を比較し、10 Hzの対照と追加576条件で長い滑りを検証。

[第3トレンチの旋回位置をPhysXで比較](trench-turn.html) — 赤側の開幕終了XY、85°発進・90°把持待機。入口手前・進入直後・かご手前の3案各1走、1 ms接地駆動、100 Hz真値帰還。把持待機時間、CAD木枠離隔、グリッパー位置を比較。

- [第3トレンチの進入方位とLiDAR自己位置精度](trench-heading-localization.html)　赤側・30方位の入口測線、経路成立10方位×6乱数×2遮蔽条件の連続推定。60 rpm、測距上限4 m。

- [第3トレンチの前向き・後ろ向き進入](trench-axial.html)　赤側第3、CAD 90°と270°の生成経路を各6乱数・2遮蔽で連続再生。

- [壁までの距離を使ったJ4横測定輪の倍率推定](localization-wall-scale.md)　12°方向変更時の1.5秒滑り、新規2乱数・増減両符号の384条件、方向別の真値対照で、補正効果と無注入時の誤補正を確認。

- [同じ木枠を繰り返し観測したときの自己位置精度](localization-repeated-faces.md)　同一面の距離差、面ごとの地図ずれ、短い面の100 ms蓄積を比較。新規2乱数・900 msのJ4倍率変動を含む768条件で追試。

- [短い木枠の観測で位置補正が反転した理由](localization-sparse-residuals.md)　同一面の2観測を個別に外して再生。外れ値除去前の中央値・ばらつきによる重みを、既出2,880条件と新規768条件で比較。

- [最後の壁観測からの誤差と走査歪み補正後の反射点](localization-deskew-endpoints.md)　1.2秒滑りを含む768条件でX観測後の誤差を分解。個別ビームの距離・方位を保持して3群各768条件とROS CDRで比較。

[赤側第3トレンチへバック進入](trench-back-entry.html) — 開幕終了位置・CAD方位90°から入口外で旋回。LiDAR西向き・東へ後退、60 rpm、真値帰還の接地PhysX標準配置1走。入口通過・把持待機を採点。

- [壁が見えない区間のY誤差と、3輪の舵角を使ったJ4倍率推定](localization-steering-scale.md)　既出2,304条件でY観測前後を分解。新規768条件と舵角原点ずれを加えて、舵角併用による超過件数と最大誤差を比較。

- [X観測欠落中の誤差と駆動輪速度の利用](localization-wheel-speed.md)　1.4秒群768条件の誤差を方位・カウント・補正別に分解。周速度併用を5群各768条件と駆動輪側の換算誤差・一時的な滑りで比較。

- [駆動3輪が同時に滑る区間の周速度照合](localization-inertial-wheel-check.md)　受動輪前進量による棄却と、IMU・実舵角で確認した横速度への置換を比較。J4変動4群、駆動側の増減、2段階のIMU誤差で評価。
- [上半身なし台車の実測・GPU応答モデル・CAD物理再生](ground-r10.md) — 2026-12-02、修正後の20 rpm正逆・±45°ステア。r8/r9同定、r10検証。
- [950 ms試験で横速度の置換が位置誤差に与えた影響](localization-950ms-ablation.md)　周速度+1.5%の768条件で受信待ち、履歴、横速度真値を個別に再生。新規超過27条件と最大例の2区間を追跡。
- [追加接地9走と応答モデルの移動量比較](ground-sweep-localization.md)　10〜40 rpmの速度・加速度・長ストローク試験。6走で速度別係数を推定し、3走24区間と従来r10で検証。
- [50/60 rpm接地ログと固定モデルの比較](ground-50-60-validation.md)　リミッタ修正後の完走3走12区間、40 rpm係数の適用と停止前後を比較。
- [10〜100 rpm・加速度・旋回・ステアの追加照合](ground-sweep-20261203/README.md) — 上半身なし、各系列3走目で検証。ログ87b4e80。
- [100 rpm加速度掃引の追加照合](ground-ramp-100/README.md) — 上半身なし、50／100／200 rpm/sと段差の正逆3走。
- [100 rpm発進ピーク・独立LiDAR変位照合](ground-ramp-check/README.md) — 接地3走24区間、勾配3種と段差。
- [100 rpm実ログの自己位置推定再生](localization-ground-ramp/README.md) — 上半身なし3走、発進前ローカル地図・F405＋LiDAR。

- [2026-12-03 夜間シム](nightly/2026-12-03/index.html)・[AI向け詳細](nightly/2026-12-03/evidence.md)　F405の予定試験と追加比較。条件・基準・候補・資源判断を記録。

- [12月4日夜間枠の事前確認](ground-launch-night-preflight.md)　実機100 rpmの正逆・4勾配、3輪。2走で同定し、3走目の24ピークとLiDAR変位を照合。

- [12月4日夜間Labの並列数比較](lab-lateral-capacity-20261203.md)　RTX 5070 Ti・1 ms・F405横ずれ試験、1〜2プロセス・8〜128レーン。波形保存を含む実測。
- [接地走行の発進後のずれとLiDAR壁距離の照合](ground-wall-and-phase.md)　50/60 rpmの駆動区間分解、100 rpm加速度掃引と30 rpm斜行の壁法線変位、斜行3走の生スキャン往復照合。

- [過去の接地ログを使ったすり合わせ（2026-12-03）](historical-fit-20261203/index.html)　過去接地45走をSimSyncへ取り込み、距離往復の20／40 rpm・片道2 m、120／200 rpm・片道3 mの実機完走12走と照合。現行版の3条件で床摩擦0.35／0.45／0.60を比較し、帰着と走行途中の横ずれを評価。元ログはGitの接地ログブランチとSimSync、再計算スクリプトは `tmp/simsync-historical-fit-20261203/`。

- [固定LiDAR点群で帰着位置を照合](known-map-closure-20261203/index.html)　120 rpm・片道3 mの実機3走。1回目の出発時点群を固定地図にし、別走の開始と帰着をF405姿勢なしで照合。床目印と比較。走行中の自己位置精度は未評価。再現は `tmp/known-map-closure-20261203/`。

- [固定点群地図で3 mの往復を照合](known-map-route-20261203/index.html)　同日の取付変更後ログのみ。40 rpm・2 m地図の範囲制限と、別の120 rpm・3 m走で作成した固定地図による別2走の連続照合。F405は走行中の探索初期値、帰着は静止点群と床目印で比較。生ログはSimSync、再生用ファイルは `tmp/known-map-route-20261203/`。

- [2026-12-04 夜間シム](nightly/2026-12-04/index.html)・[AI向け詳細](nightly/2026-12-04/evidence.md)　F405の予定試験と追加比較。条件・基準・候補・資源判断を記録。

- [12月4日 接地35 cm往復の事前予測採点と床側再同定](ground-roundtrip-35cm-20261204.md)　片道35 cm・20 rpm・補正OFFの固定条件3走（`cf8ab9daf2844458a1296eabdc3f94b1`）。Run 1・2で床側換算（実効輪径66.69 mm・斜行角+0.96°）を再同定し、未学習Run 3で往路最大横ずれ誤差 −5.29→+0.13 mm、全区間Y RMSE 0.28 mmを確認。[波形](ground-roundtrip-35cm-20261204.png)
- [実機地図での35 cm指定座標候補](point-goal-route.png)　12月4日の最新15 mm格子と追加静止収録を使用。照合36/36採用、静止中央値 (3.100, 0.082) m、最大ばらつき3.3 mm。目標 (3.450, 0.083) m、未知領域を含めた地図上の通過余裕下限0.503 m、検査半径0.40 mは暫定。実機の指令は送信せず、再現用ファイルと比較ログは `tmp/point-goal/`。
- [20 cm指定座標の実機初走と地図原点への帰還候補](point-goal-real-and-return.png)　上半身なし接地、車輪指令上限12 rpm、目標 (3.292, 0.137) m。約5秒で到達判定、停止後の点群照合推定の目標差19.3 mm、電源OFFを確認。破線は原点までの地図上の計画で約3.28 m。実機の帰還走行は未実施。再現用データは `tmp/point-goal/real-run-14slzK/`。
- [地図原点への実機帰還](map-origin-return-real.png)　上半身なし接地、車輪指令上限12 rpm。約3.28 mの帰還を旋回・前進・方位合わせで126.5秒。停止後の照合推定で原点差62 mm・初期方位差−2.47°、電源OFFを確認。再現用データは `tmp/origin-return/real-run-mfl7qF/`。
- [同じ地図3 m区間の12 rpm実機往復基準](map-roundtrip-baseline.png)　折返し (3.000, 0.000) m、上半身なし接地。往路72.0秒／復路70.7秒、最大横ずれ18.7／33.5 mm。停止後に原点差69.7 mm・初期方位差−2.26°、電源OFFを確認。再現用データと集計は `tmp/map-roundtrip/real-run-29FtUN/`。
- [1 mごとの一周で収録した点群地図候補](map-survey-meter-candidate.png)　片道1/2/3/4 m各地点で旋回。第2地点で一度停止し、残り半周から再開。LiDAR 7,083走査・170キーフレーム。別の実機ログで最終旋回前後の見かけの変位40.5→13.6 mm。床の絶対基準は未評価。候補地図は `output/localization/2026-12-04-map/meter-stations-candidate/`、生ログと照合手順は `tmp/map-survey/combined-SC135K-6U1XoD/`。
- [壁面を揃えた点群合成と別の実機ログ2本での比較](map-wall-fusion-evaluation.png)　新点群を保持して旧地図から163点を補足。近傍初期値を共通化した場合の旋回前後の推定差は合成15.7／17.9 mm、新点群13.5／16.5 mm。開始時のみ地図とF405を合わせる条件も別に採点。評価版は `output/localization/2026-12-04-map/wall-fusion-candidate/`、条件や独立ログは `tmp/map-survey/fusion-build/`。
- [右壁6.820 mの現地測定とLiDAR単一走査の照合](right-wall-length-single-scan.png)　1 m間隔の旋回収録から右壁と手前・奥の壁面を同時に捉えた走査。走査中の動きはF405で補償し、地図姿勢は壁候補の抽出に使用。代表走査の交点間6.999 m、メジャー6.820 m。再現用スクリプトと抽出結果は `tmp/right-wall-6820/`。
- [マーカー設置後の原点帰還で収録した点群](marker-return-cloud.png)　約4 mから12 rpm上限で帰還。左は復路の374走査を描画、右は設置前の点群にもとづく差分のうち3つ以上の車体位置で見えた反射。LiDAR全6,897走査。生ログは `tmp/marker-return/real-NclhJe/`。
- [25 rpm直進・20 rpm旋回でのマーカー収録](marker-survey-calibration-check.png)　1 m刻み4地点、片道停止。2個が同時に見えた8走査の推定中心間距離1.990 m、P5–P95 1.969–2.033 m。20 rpmと25 rpmの直進時間も比較。[収録した点群地図候補](marker-survey-25rpm-map.png)　生ログは `tmp/marker-calibration/real-nc2xyL/`。
- [30 rpm上限の1 m直進とL字ホームの点群](home-lidar-30rpm.png)　地図X=0.970 mで直進を終え、12 rpm上限で一周。設置前の同地点の点群と比較し、描画383走査のうち133走査でL字候補の二辺を同時に抽出。停止時の電源OFFを確認。生ログ・再現用スクリプトは `tmp/home-lidar/`。
- [コの字配置の左90°その場旋回](u-shape-90deg-turn.png)　車輪指令上限12 rpm、LiDAR監視190°と旋回判定0.41 m。初回は地図姿勢更新による見かけの変位で停止。F405基準で残りを旋回し、実測合計88.4°、見える反射の最小余裕約46 cm。生データと再現スクリプトは `tmp/u-shape-spin/`。
- [コの字配置での正面合わせ・1 m往路・折返し](u-shape-roundtrip.png)　直進30 rpm、旋回12 rpm。1 m地点で折返し、奥の壁が始点から約32 cmにあったため復路開始前に停止。LiDAR 2,445走査。生ログと再現は `tmp/u-shape-roundtrip/`。
- [既存の2D占有地図とコの字の現在の点群](u-shape-map-overlay.png)　更新後の配置で2走目の1 m往復を重ねた。左が走行に使用する既存地図、右が始点まわりの現在の反射。再描画と生ログは `tmp/u-shape-repeat/`。
- [同じコの字配置での1 m往復3走の帰着差](u-shape-repeatability.png)　直進30 rpm上限・旋回12 rpm上限。初回は反射で停止後に再開、2・3走目は通しで完走。1走目の発進位置を基にF405と静止LiDARで照合。復路のLiDAR最小余裕44〜46 cm。生ログと集計は `tmp/u-shape-repeat/`。

- [2026-12-05 夜間シム](nightly/2026-12-05/index.html)・[AI向け詳細](nightly/2026-12-05/evidence.md)　F405の予定試験と追加比較。条件・基準・候補・資源判断を記録。

- [12月5日 Isaac Lab CPU小バッチ](lab-small-batch-20261205.md)　120 rpm・1.5 m、固定条件4組とOptuna各2試行・別シード検証。発進の上振れと停止時間、斜行・横移動の差を確認。
- [12月5日 Isaac Lab GPU復旧と並列数比較](lab-gpu-capacity-20261205.md)　更新後のCUDA小バッチ、CPU/GPUの1〜2プロセス・8〜128レーン比較、120 rpm・3 mの深夜Optuna条件。
- [12月6日 120／200 rpmの接地往復とPhysXの横位置差](sim-real-residual-20261206.png)　上半身なし、片道3 m、実機完走3走ずつとシム6走。120 rpmのLiDAR Run 2から選んだ有効舵角+0.48°は、Run 3の往路／復路横位置MAEを17.8／13.3 → 4.1／4.8 mmに縮めた。床の帰着横位置誤差は17.5→22.1 mm。200 rpmはF405比較で往路13.7→7.0 mm、復路17.1→21.7 mm。同じ補正の全速度への適用は保留。0.6〜2.7 mの6地点で比較。各輪の指令・実測、ヨー、採点と再実行スクリプトは [`tmp/sim-real-residual-20261206.qQjIwm/`](../../tmp/sim-real-residual-20261206.qQjIwm/comparison.json)。
- [12月6日 保存済み接地ログから求めた移動量換算](sim-real-roll-estimate-20261206.png)　120 rpm・LiDAR Run 2の0.75〜2.25 mの往復から有効換算径66.75 mmを求めた。標準PhysXの換算径は120 rpmで68.07〜68.10 mm。実測輪回転量に同じ係数を使うと、120 rpmの別走2区間の距離MAEは31.4→3.0 mm、200 rpmのF405基準6区間は35.4→7.5 mm。輪速・折返し・停止の集計と再現コードは `tmp/sim-real-log-ident-20261206.v9uNPT/`。[数値](../../tmp/sim-real-log-ident-20261206.v9uNPT/estimate.json)
- [12月6日 実測輪速・舵角・ヨーを使った全往復再生](sim-real-whole-replay-20261206.png)　120 rpmの別走を66.75 mmと有効斜行角+0.48°で再生。固定LiDAR地図基準の往路終端前後誤差71.4→11.5 mm、横位置MAEは往路22.1→7.8 mm、復路19.6→5.1 mm。床目印での帰着誤差は前後12.4 mm、左右2.0 mm。200 rpm別3走のF405では往路横15.3→4.2 mm、復路15.9→15.8 mm。この再生には実測輪速・舵角・F405ヨーを入力した。[数値](../../tmp/sim-real-whole-replay-20261206.QYDxI7/comparison.json)

- [2026-12-06 夜間シム](nightly/2026-12-06/index.html)・[AI向け詳細](nightly/2026-12-06/evidence.md)　F405の予定試験と追加比較。条件・基準・候補・資源判断を記録。

- [2026-12-07 夜間シム](nightly/2026-12-07/index.html)・[AI向け詳細](nightly/2026-12-07/evidence.md)　F405の予定試験と追加比較。条件・基準・候補・資源判断を記録。

- [12月7日 Isaac Labの後退直進でF405ヨーと真値を比較](lab-true-yaw-20261207.md)　2シード、計1,536走。後退1200 rpmの操舵候補で平均ピーク横ずれが100 Hzの8.03から1.24 cmへ改善。模擬IMUの更新間隔と角速度積分の誤差を併記。

- [実機3 m直動の横ずれと制御更新案](straight-control-diagnosis-20261207.md)　120／200 rpmの6往復の制御ログと、120 rpm実機2往復のLiDAR位置・方位を照合。

- [12月7日 コの字1.50 m往復のF405とLiDAR照合](u-frame-localization-20261207.png)　実機Run 3（直進50 rpm、左180°旋回2回、車輪上限60 rpm）。静止始終点の直接照合31/31走査で帰着差は前後−0.9 mm・左右−13.6 mm・方位+1.23°。F405は−1.2 mm・−20.2 mm・+0.31°。Run 2の固定地図でRun 3を778/829走査採用し、往路停止窓は0/8走査。生ログと再計算は `.local/sim-real-lab/u-frame-20261207/`。

- [12月7日 コの字1.50 m往復の折返し3方位と固定地図検証](u-frame-quarter-turn-20261207.png)　同条件2走、折返し0°・90°・180°で各3秒静止。1走目の地図を固定し、独立した2走目の静止走査を新旧地図で同条件比較。0°は従来67/67、新45/67。90°・180°は両地図で全走査採用。ID3のSWDを同時収録。生ログ・地図・再計算は `.local/sim-real-lab/u-frame-20261207/`。

- [コの字の奥へ向けた静止LiDAR点群](u-frame-inward-static-20261207.png)　12月7日、無励磁。反転後の80走査の中央値に奥面と左右面が写り、LiDAR原点から直線までの距離は奥186 mm、左右504・503 mm。図の対照はRun 5の復路停止時21走査。今回の生ログと再現コードは `.local/sim-real-lab/u-frame-20261207/inward-static/`。

- [コの字の三面で採点した奥向き直動往復](u-frame-inward-roundtrip-20261207.png)　12月7日実機、片道1.50 m・50 rpm、旋回なし。始点60走査と帰着62走査から三面照合61件。始点に対する帰着差X/Y/yawはLiDAR −4.8 mm/−1.1 mm/+0.045°、同じ静止窓のF405 −0.9 mm/+16.7 mm/+0.115°。ログと再現コードは `.local/sim-real-lab/u-frame-20261207/inward-roundtrip/`。

- [コの字の三面で採点した直動往復3走](u-frame-straight-repeat-20261207.png)　12月7日、各走1.50 m・50 rpm・旋回なし。各走の出発点からのLiDAR帰着XY距離は4.91／5.40／1.54 mm。帰着178走査中177走査で三面照合。再現コード・集計は `.local/sim-real-lab/u-frame-20261207/inward-roundtrip/`。

- [外で左90°・右90°を加えたコの字往復](u-frame-inward-spin-20261207.png)　12月7日実機、片道1.50 m・直進50 rpm・旋回30 rpm。帰着58走査中56走査で三面照合し、帰着差X/Y/yawはLiDAR −0.5 mm/+5.1 mm/+0.230°。生ログと数値は `.local/sim-real-lab/u-frame-20261207/inward-spin/`。

- [コの字往復の直動と外側逆向き旋回を各3走比較](u-frame-spin-repeat-20261207.png)　12月7日、片道1.50 m・50 rpm。旋回付きのみ外で左90°→右90°・30 rpm。帰着位置差は直動1.54〜5.40 mm、旋回付き3.14〜8.71 mm。帰着方位差は直動−0.030〜+0.124°、旋回付き+0.204〜+0.358°。再現コードと結果は `.local/sim-real-lab/u-frame-20261207/inward-spin/`。

- [コの字往復の旋回順を反転した各3走比較](u-frame-spin-order-20261207.png)　12月7日、片道1.50 m・50 rpm、旋回30 rpm。右90°→左90°で帰着の左右差は左0.55〜6.25 mm、方位−0.038〜+0.293°。直動および左→右の各3走と同じ三面採点で比較。生ログ・再計算は `.local/sim-real-lab/u-frame-20261207/`。

- [コの字の外で左右30 cmを加えた直動往復](u-frame-inward-lateral-20261207.png)　12月7日実機、片道1.50 m・直進50 rpm、横移動30 rpm、旋回なし。帰着の三面照合66/66走査、LiDAR帰着差X/Y/yawは−9.4 mm/+15.0 mm/+0.454°。生ログは `.local/sim-real-lab/u-frame-20261207/inward-lateral/`。

- [左右30 cm横移動を加えた往復3走のF405波形](u-frame-lateral-repeat-20261207.png)　12月7日実機、外側で左→右、片道1.50 m・直進50 rpm・横移動30 rpm。復路開始前のF405方位差+0.43〜+0.59°、静止LiDARによる帰着は左8.7〜15.0 mm。帰着時の三面照合189/190走査。再計算・ログは `.local/sim-real-lab/u-frame-20261207/inward-lateral/`。

- [左右45°の斜め並進を加えたコの字往復](u-frame-diagonal-route-20261207.png)　12月7日実機、1.50 m後退→左・右へ斜め各30 cm→約1.08 m前進。帰着の三面照合60/60走査、位置差9.2 mm・方位−0.14°。[三面点群](u-frame-inward-diagonal-20261207.png)　生ログと再計算は `.local/sim-real-lab/u-frame-20261207/inward-diagonal/`。

- [左右45°の斜め並進を加えたコの字往復の2走目](u-frame-diagonal-route-r2-20261207.png)　同じ1.50 m後退と左右斜め各30 cmを繰り返した。帰着三面照合62/63走査、LiDAR帰着位置差は約6.0 mm、方位−0.086°。生ログは `.local/sim-real-lab/u-frame-20261207/inward-diagonal-r2/`。

- [真横と斜め並進の各3走比較](u-frame-diagonal-repeat-20261207.png)　実機12月7日、片道相当1.50 m・途中各30 cm。斜めのLiDAR帰着位置差6.0〜9.2 mm、復路開始時のF405方位差−0.15〜+0.01°。真横は11.9〜17.7 mm、+0.43〜+0.59°。[斜め3走目の軌跡](u-frame-diagonal-route-r3-20261207.png)　生ログと再計算は `.local/sim-real-lab/u-frame-20261207/inward-diagonal/` と同階層の `inward-diagonal-r2/`、`inward-diagonal-r3/`。

- [後退2 mと斜め50 cm×4でコの字に帰着](u-frame-double-diagonal-route-20261207.png)　実機12月7日、左側へ2組のギザギザを追加、走行66.7秒。帰着の三面照合62/62、位置差6.6 mm、方位−0.38°。[始終点点群](u-frame-inward-double-diagonal-20261207.png)　生ログ・採点は `.local/sim-real-lab/u-frame-20261207/inward-double-diagonal/`。

- [後退2 mと斜め50 cm×4でコの字に帰着した2走目](u-frame-double-diagonal-route-r2-20261207.png)　12月7日実機、66.8秒で完走。帰着の三面照合64/64、位置差16.8 mm、方位−0.60°。生ログと採点は `.local/sim-real-lab/u-frame-20261207/inward-double-diagonal-r2/`。

- [2 m後退・斜め50 cm×4の各走の軌跡と帰着差](u-frame-double-diagonal-repeat-20261207.png)　実機12月7日、同条件3走。帰着の三面照合189/189、位置差6.6／16.8／22.8 mm。3走とも右へずれ、方位は−0.38／−0.60／−0.73°。[3走目の軌跡](u-frame-double-diagonal-route-r3-20261207.png)　再現コード・ログは `.local/sim-real-lab/u-frame-20261207/inward-double-diagonal/` と同階層の `inward-double-diagonal-r2/`・`inward-double-diagonal-r3/`。

- [ギザギザ3走の操舵収束と円並進の経路案](u-frame-steering-circle-20261207.png)　実機ログの2.5秒固定待ち15区間を評価。約45°の12区間中11区間で全3輪の収束を確認し、収束開始0.68〜2.17秒。別パネルは半径15 cmの円並進案。解析の数値と再現コードは `.local/sim-real-lab/u-frame-20261207/steering-response/`。

- [コの字15走の実施順と採点値](u-frame-run-order-20261207.png)　12月7日実機の奥向き1.50 m往復15走（直動・左右旋回・真横・斜め各3走）を `tools/localization/u_frame_score.py` で再採点。右図は1.50 m後退後の静止で奥面から測った距離とF405距離の比で、同じ後退区間なのに実施順に0.992→1.008へ単調に変化。条件を3走ずつまとめて実施すると、この経時変化が条件差に混ざる。台帳は `.local/sim-real-lab/u-frame-20261207/campaign-20261207.jsonl`。

- [半径15 cmの円並進を加えた実機コの字往復](u-frame-inward-circle-20261207.png)　12月7日、1.50 m後退→0.075 m/sの円軌道・一周13.38秒→前進帰着。円のF405制御・計測、帰着LiDAR三面照合59/59。位置差7.3 mm。生ログと再現コードは `.local/sim-real-lab/u-frame-20261207/inward-circle/`。

- [円並進2走の円軌跡と帰着差](u-frame-circle-repeat-20261207.png)　12月7日、半径15 cm、基準速度0.075 m/s。F405の円半径MAE 3.2／4.4 mm、LiDAR三面での帰着差7.3／15.8 mm。[2走目全軌跡](u-frame-inward-circle-r2-20261207.png)　ログと再計算は `.local/sim-real-lab/u-frame-20261207/inward-circle/` と同階層の `inward-circle-r2/`。

- [半径15 cmの円並進3走の比較](u-frame-circle-repeat-r3-20261207.png)　12月7日実機、基準速度0.075 m/s。F405の円半径MAE 3.2／4.4／3.8 mm、LiDARの帰着位置差7.3／15.8／15.9 mm。帰着の三面照合186/186。[3走目全軌跡](u-frame-inward-circle-r3-20261207.png)　生ログと再現コードは `.local/sim-real-lab/u-frame-20261207/inward-circle/` と同階層の `inward-circle-r2/`、`inward-circle-r3/`。

- [機体方位を保った8の字並進とコの字帰着](u-frame-figure-eight-20261207.png)　12月7日実機、半径15 cmの2輪・基準速度0.10 m/s。交点で操舵方向を切り替え、8の字19.65秒、全49.0秒で完走。帰着の三面照合60/60、位置差16.8 mm。ログ・再計算は `.local/sim-real-lab/u-frame-20261207/inward-figure-eight/`。

- [自己位置FB 50〜300 rpm 真横往復の比較](u-frame-pose-fb-ab-20261207.png)　12月7日実機の奥向き1.50 m真横往復10走（50 rpm `shadow` 1走、`on` 50→75→100→150→200→250→300 rpm）。ステア高応答化（270→360→480 °/s）、`steer` 早期完了（±1.5° 0.1 s）、折り返し `rest` 舵角保持、速度適応 `cross_kp` を段階適用し、所要時間 43.0 s → 9.78 s、最大補正角 1.0〜1.5°（飽和0回）。台帳は `.local/sim-real-lab/u-frame-20261207/pose-fb-ab/campaign.jsonl`。
- [新評価経路5種（box / spin_translate / zigzag / loop3 / sprint_brake）の帰着比較](u-frame-routes-20261207.png)　12月7日実機の `pose_fb=on` 5経路（150〜200 rpm）。`sprint_brake`（200 rpm・9.6 s）で LiDAR XY 2.42 mm、`box`（5.0 m・18.9 s）で 10.61 mm、`loop3`（4.8 m・19.6 s）で 12.62 mm。一方、`spin_translate`（総旋回360°）と `zigzag`（±45°連続）では F405 側に ~20 mm の並進ドリフトを分離確認。台帳は `.local/sim-real-lab/u-frame-20261207/routes/campaign.jsonl`。

- [0→90°操舵ステップの実機・Sim照合とSim制御版の更新](sim-steer-step-20261207.png)　12月7日実機の真横往復10走と経路2走（上半身なし接地）の最初の操舵ステップを、同じ中央ブリッジ版を組んだPhysX（上半身なし、操舵慣性0.003 kg·m²）と比較。270/360/480°/sの3版ともt50の差0.02 s以内、t90の差0.01 s以内。Simが約20 ms早いのは実機の指令→STATE往復遅れ相当。480°/sの行き過ぎ（実機2.1〜8.4°、Sim 0°）と静止後の残留0〜0.8°（Sim 0.04°）は未再現。これを受けてSim／Lab共通の制御ライブラリを `72640db` に更新。慣性・帰還遅れの掃引と解析コードは `.local/sim-real-lab/u-frame-20261207/sim-steer-step/`。

- [G²連続コーナー・ノンストップ軌道の実機7走比較（nonstop_box / box_spin / s_lane_change）](2026-12-08-trajectory-stack-real-runs.png)　2026-12-07〜08 実機（`claude/trajectory-stack` `592d1c0`、上半身なし接地・LiDAR外測採点）。C++ `rc_targets()` のモジュール配置を `canable-rc-alignment.json` + `--odom-yaw-sign` 由来（`ID1=60°, ID2=300°, ID3=180°`）に修正後、`nonstop_box`（0.45 / 0.75 / 1.00 m/s、最大294 rpm、最短7.03 s、LiDAR閉合 13.47 mm / -0.05°）、並進＋同時旋回 `box_spin`（0.45 m/s x2、LiDAR閉合 25.5 / 2.48 mm）、`s_lane_change`（0.45 / 1.00 m/s、最短6.47 s、LiDAR閉合 21.01 / 7.69 mm）の全7走を CAN エラー0で完走。同定プラント由来の先読み FF（`lead_time_s=0.075 s`, `kv_accel_ff_s=0.015–0.020 s`）により、0.45→0.75 m/s の高速化でも F405 位置追従 RMS が 19.5→17.4 mm に改善。生ログは `.local/sim-real-lab/u-frame-20261207/trajectory/`。

- [2026-12-08 夜間シム](nightly/2026-12-08/index.html)・[AI向け詳細](nightly/2026-12-08/evidence.md)　F405の予定試験と追加比較。条件・基準・候補・資源判断を記録。

- [2026-12-09 夜間シム](nightly/2026-12-09/index.html)・[AI向け詳細](nightly/2026-12-09/evidence.md)　F405の予定試験と追加比較。条件・基準・候補・資源判断を記録。

- [2026-12-10 夜間シム](nightly/2026-12-10/index.html)・[AI向け詳細](nightly/2026-12-10/evidence.md)　F405の予定試験と追加比較。条件・基準・候補・資源判断を記録。

- [2026-12-10 夜間Simゲインの実機比較と停止区間の波形](2026-12-10-nonstop-box-handoff.png)　`nonstop_box`、0.75 m/s、輪速上限280 rpm、G²コーナー、速度に応じたゲイン調整あり。A（現行）、B（T25）、C（T27）を各3走。先読み秒／加速度FF秒／位置P／方位P／減衰比は A 0.075／0.015／2.0／2.5／0.75、B 0.080／0.015／3.0／4.0／0.60、C 0.065／0.045／3.8／4.7／0.55。元のA2は停止区間でID3が0 rpm指令中に−164 rpmを報告し、ユーザー指定で比較から除外。再走A2Rを採用。生ログ・計画・採点は `.local/sim-real-lab/trajectory-20261210/`。

- [2026-12-10 box_spin高速化と固定障害物の回避試験](2026-12-10-box-spin-field-avoidance.png)　既存3.711 mのbox_spin、計画上限0.45/0.65/0.75 m/s、輪速上限180/280/280 rpm。高速2走は終端舵角を保持。障害物回避は後方1.0 mの円筒を24×24 cmの矩形でモデル化し、機体半径0.40 m・追加余裕0.18 mで左回りを生成。0.20 m/s・90 rpm・約2.62 m。現地目視で非接触を確認。生ログ・計画・採点は `.local/sim-real-lab/trajectory-extension-20261210/`。

- [2026-12-10 box_spinの補正込み並進速度上限](2026-12-10-box-spin-speed-cap.png)　0.75 m/s計画・280 rpm・終端舵角保持。補正込みの並進指令に0.75 m/s上限を入れた前後各1走。縦軸は指令値とF405位置100 ms差分。ID2の原点再校正を間に実施。帰着採点と生ログは `.local/sim-real-lab/trajectory-extension-20261210/`。

- [2026-12-10 ステアFF候補の300／600 rpm帯実機輪速](2026-12-10-drive-steer-ff-speed-bands.png)　駆動 `a9ee42c4`、同じステアゲインで加減速FFのみ0.5→1.0。300 rpm上限・2.15 mは完走、600 rpm上限・5.05 mは実輪速612〜619 rpmを記録後に位置誤差ガードで停止。現地確認で後方の走路余裕が不足しており、ゲイン比較から除外。生ログ・計画は `.local/sim-real-lab/trajectory-extension-20261210/`。

- [2026-12-10 600 rpm上限の短縮往路と復路停止](2026-12-10-straight-600-short-and-return.png)　駆動 `a9ee42c4`、実測5.0 mの走路で加減速0.95 m/s²。3.85 mの往路は実輪速ピーク559〜568 rpmで完走。逆向きの復路はID3の実舵角が指令から大きく外れ、約1.1 mで位置誤差ガードが停止した。計画と生ログは `.local/sim-real-lab/trajectory-extension-20261210/`。

- [2026-12-11 ID3浮上・正逆20 rpm](2026-12-11-id3-float20.png)　駆動 `a9ee42c4`、全輪浮上、舵0°、前進／後退各3秒。ID3は前進0 rpm、後退は中央値19.06 rpm。C620の帰還はraw値。生ログ・解析 `.local/sim-real-lab/trajectory-extension-20261210/20261211-000145-id3-float20-fTPMkN/`。

- [2026-12-11 ID3浮上・詰まり除去前後の比較](2026-12-11-id3-float20-retest.png)　浮上・同一ビルド `a9ee42c4`・正逆20 rpm各3秒。前進定速中央値0.00→22.12 rpm、モーター2帰還−4,031→−185 raw。接地は未再試験。生ログは `.local/sim-real-lab/trajectory-extension-20261210/`。

- [2026-12-11 夜間シム](nightly/2026-12-11/index.html)・[AI向け詳細](nightly/2026-12-11/evidence.md)　F405の予定試験と追加比較。条件・基準・候補・資源判断を記録。

- 2026-12-11 全コース1本目（第3フロント）の計画アニメーション：[後ろ向き進入＋90°回転して投入](full-course-front3-cycle-rear-turn-20261211.mp4)／[30°斜め進入で回転なし投入](full-course-front3-cycle-skew30-20261211.mp4)　真上視点。開幕は既存PhysXトレース `tmp/four-ball-entry/integration-six-repeat/trace.jsonl`（111.6 s、4倍速表示）。Red12の回収は未計画で字幕のみ。トレンチ進入は `trench_entry.py`（方位−90°で6.57 s、−60°で6.72 s）。把持・持ち上げ・青側ヘッドゾーン中央への運搬・下ろし・解放・投入・腕収納・退出は `front_carry.py` の運動学計画。各姿勢でCAD包絡の干渉とルール（フロントは自トレンチ内、トレンチ外で相手コートに入らない）を判定。投入は開幕のキャンプ投入と同じく、Z最上端で球の下端がかごの縁の5.4 mm上を通る。時間の見積もりは、走行0.75 m/s・0.95 m/s²の台形、腕はキャンプ投入と同じ速度。物理（把持接触・かごの揺れ・球の落下）は未評価。計画JSONは `tmp/full-course-20261211/`。

- [2026-12-12 夜間シム](nightly/2026-12-12/index.html)・[AI向け詳細](nightly/2026-12-12/evidence.md)　F405の予定試験と追加比較。条件・基準・候補・資源判断を記録。

- [2026-12-12 連続コーナー候補の再評価](nightly/2026-12-12/review.html)　3コース×2.04／3.06 m/s×摩擦0.45／0.65／0.80。201試行の基準・#176・#177と計画速度の確認。

- 2026-12-12 [第3フロント設置後の投入と木枠測位](front3-reach-lidar-1212.html)　後退進入、赤側、車体中心からかごまで東540 mmで横移動・旋回・解放位置を変更。低位置CAD、保持Red12、既存ホスト版プランナー。静止走査は180°・0.25°刻み、追加球3個、測距σ8 mm、5姿勢×2距離上限×256回。再現用 [腕](../../tmp/front-diagnosis-1212/arm.py)・[車体包絡](../../tmp/front-diagnosis-1212/detail.py)・[固定遮蔽](../../tmp/front-diagnosis-1212/scan.py)・[ランダム遮蔽](../../tmp/front-diagnosis-1212/random_scan.py) と [集計](../../tmp/front-diagnosis-1212/random.log)。リポジトリ直下、PYTHONPATH=.:simulation/isaac_sim で ~/isaacsim-env/bin/python を使用。

## 2026-12-12 第3フロントの探索・手先カメラ・θ反転

[カメラからの見え方と5通りの進入比較](front-sequence-1212.html)。赤側、Red12保持、既存の低位置USDとホスト版アーム計画。開幕終了スナップショットを用い、入口外の定位置から開始。前進後反転はかご中心の西750 mm・トレンチ中央で反転。4つのXと9つの南北ずれを組み合わせ、R 295 mm、同じ設置座標と球解放座標で比較。前向きの左25°はR 300 / 304 mmと把持角の追加候補で44配置ずつ追試し、別の60配置で確認。ログは [5案](../../tmp/front-sequences/transfer.jsonl)・[再探索](../../tmp/front-sequences/refine.jsonl)・[独立配置](../../tmp/front-sequences/holdout.jsonl)・[投影](../../tmp/front-sequences/projection.json)・[遮蔽と腕経路](../../tmp/front-sequences/camera.json)・[模擬輪郭](../../tmp/front-sequences/errors.json)・[移動確認](../../tmp/front-sequences/guard.json)。ログは端末ローカル。

再現はリポジトリ直下で、既存の `tmp/upper-path/host/libupper_arm_path.so` と `tmp/four-ball-entry/integration-six-repeat/trace.jsonl` を使用。

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
sim_python="$HOME/isaacsim-env/bin/python"
for option in --camera --refine --holdout; do
  "$sim_python" simulation/isaac_sim/front_sequence_trials.py "$option"
done
for trial in camera_trials transfer_errors footprint lidar_guard sequence_review; do
  "$sim_python" "simulation/isaac_sim/front_${trial}.py"
done
```

CAD、投影、模擬輪郭、LiDAR確認は独立試験。全工程でセンサー観測から動作させた結果ではない。実機の押し合い、網目の反射、吸着、把持・解放、動作追従は未確認。

## 2026-12-12 第3トレンチの正面進入・1球目の落下・木枠端

[経路と投入結果、前後位置の補正](front-forward-drop-1212.html)。同日手先カメラ試験と同じ機体・初期スナップショット。赤側、入口外でLiDARを東へ向け、まず車体旋回なし、必要なら直前に左10／20／25°を順に試す。撮影はR 300 mm、角度を12°ずらす。設置・収納後に東向きで車体中心を (4.318, 2.481) m、球解放を (4.803, 2.481, 0.387891) mに揃える。かご中心 (4.838, 2.481) m。MuJoCoの落下は最初の1球を自由なかごへ解放する別試験。センサー・把持・走行の閉ループ通し試験は未実施。

- [固定28配置](../../tmp/front-drop/forward.jsonl)、[独立60配置](../../tmp/front-drop/forward-random.jsonl)、[接近・退避余裕](../../tmp/front-drop/clearance.json)、[落下3855条件](../../tmp/front-drop/settling.jsonl)、[低速解放1024条件](../../tmp/front-drop/slow.jsonl)。
- [木枠端の静止照合](../../tmp/front-drop/validation.json)。正面180°、4.5 m、実際の機体横位置±20 mm・方位±1°、256乱数×6地点×3遮蔽。X 3.9 mは標準位置から正面のまま搬送する仮定、設置付近と投入位置はかごを定位置に置いた条件。両端を使えるかの幾何試験で、実機観測ではない。
- [12月7日実機ログの片道別集計](../../tmp/front-drop/legs.json)・[再計算](../../tmp/front-drop/legs.py)。上半身なし、50 rpm、1.50 m後退→前進3走。各静止区間の開始0.65〜2.55秒でLiDAR正面±9°の直線を当て、壁法線方向の距離差とF405の同方向の移動量を比較した。実機ログは端末内のみ。
- 再現はリポジトリ直下、上の手先カメラ試験と同じ環境。中間データは端末内の `tmp/front-drop/`。

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
sim_python="$HOME/isaacsim-env/bin/python"
"$sim_python" simulation/isaac_sim/front_forward_trials.py
"$sim_python" simulation/isaac_sim/front_forward_trials.py --holdout
"$sim_python" simulation/isaac_sim/front_dock_check.py
"$sim_python" simulation/isaac_sim/front_drop_trials.py
"$sim_python" simulation/isaac_sim/front_drop_trials.py --slow
"$sim_python" simulation/isaac_sim/front_wall_ends.py
PYTHONPATH=. "$sim_python" tmp/front-drop/legs.py
"$sim_python" simulation/isaac_sim/front_drop_review.py
```

## 2026-12-12　F405追従の実機ログ照合

- [条件を切り替える比較レポート](curve-validation-20261212/index.html)　現行・#176・#177の24レーン×4反復、計288走。元の円柱駆動輪と凸包測定輪、半径0.8 mの8の字を横加速度上限2.6／2.8／3.2 m/s²で走行。後退18 mで900 rpm維持を確認。摩擦は0.25〜0.45の5段階と0.65。12月11日実機3走との時間照合と、F405記録を直接入力した追従器の再生を区別した。[各走の集計・判定条件](../../tmp/f405-curve-validation-1212-pinned/)
- [実機ログとシムの同時再生・14秒](curve-validation-20261212/log-match.mp4)　横加速度上限2.8 m/s²、シム摩擦0.45、現行制御。実機F405、元のモデル、測定輪近似、駆動輪も球面とした既存の記録を同時刻で再生。停止後は判定時の表示を保持。
- [Isaac Labの24台並走・27.92秒](curve-validation-20261212/lab-parallel.mp4)　駆動輪円柱・測定輪近似での#176予備試験。24環境の30リンクを20 msごとに保存してRTX再描画。各車の初期配置を表示用にそろえた。モデル採用・制御評価に使わない。[並走の記録](../../tmp/f405-lab-parallel-1212-cylinder/)・[球面の現行設定の記録](../../tmp/f405-lab-parallel-1212-sphere/)

## 2026-12-12　トレンチの片側観測とF405の実機採点

- [8の字18走の軌跡再生・左右の壁を切り替える比較](f405-field-drift-20261212/index.html)　12月3〜11日の上半身なしの実機記録。8の字は半径0.8／1.0 m、初終端の静止時に片側だけで壁法線方向を補正し、反対側で採点。別経路5走、床の目印3走、1.5 m片道の距離倍率検証を併記。走行中の軌跡はF405のみ。外部補正の実機適用、ファーム変更、シムの物理モデル変更なし。
- [実機での追加試験案と再生方法](../../docs/testing/ODOMETRY_IMU_EVALUATION_PLAN.md) ／ [採点コード](../../tools/localization/f405_field_drift.py) ／ [床実測だけの採点](../../tools/localization/f405_floor_check.py) ／ [ローカルの走行別記録](../../tmp/f405-field-drift-20261212/runs.json)。

## 2026-12-12　フロントの縁と床球をカメラ1台で見る位置

[五つの取付候補と五つの姿勢を並べたCAD投影](front-camera-mount-1212.png)。現行のOV4689を1台だけ使う。赤側第3フロント、Red12保持。手先の2案は元の画面右方向と鉛直上向きに光学中心を移し、レンズを腕の先端側に傾けた。固定2案はLiDAR正面を前とし、車体中心から後ろ300 mm・右300 mm。床上665 mmは水平から下50°・左45°・ロール60°、800 mmは下57°・左35°・ロール60°。[競技規則v2の7.4・7.5](../../docs/KantouHaruRobocon_2027_Rule_2.00.pdf#page=9)では開始時700 mm角、競技中1,000 mm角。800 mmは収納方法が必要。665 mmも筐体、配線と支持具を含む外形は未確認。

- 現行の低位置LiDAR版USDとアーム順運動学、対角92°のピンホール、2688 × 1520の縦横比。移設前のカメラ部品をメモリ内で除き、機体と保持球の遮蔽を計算した。外径295 mm、高さ350 mmの上縁を0.5°刻みで採点。画像は中央寄りの代表例（車体90°、縁の角度−3°）。黄色は可視化の強調色。5行目の球はそれぞれの球を拾うために腕を出した時点で別々に判定した。開幕4球の各位置で3大円上の108標本の95%以上が見えることを仮の基準とした。
- [前回の正面進入28配置](../../tmp/front-drop/forward.jsonl)と[追加60配置](../../tmp/front-drop/forward-random.jsonl)で選択した8通りの腕・車体姿勢を使った。基準位置と中心を水平に20 mmずらす12方向を合わせて104条件。手先カメラは観察時に全周が見える案でも、反対側のグリッパーが縁の150 mm上に来ると全条件で画面外。車体固定はそこで狙う縁が両高さとも104条件で見えた。見える上縁の最小合計角度は665 mmで139°、800 mmで286°。対角86°の仮定ではそれぞれ73.5°、200.5°。開幕4球×13位置は対角92°で両固定案とも52/52、86°に狭めると41/52、49/52。
- 665 mm固定案では収納姿勢で狙う一点が隠れる。LiDARで粗く寄せ、収納から把持点の150 mm上へ直接移り、下降前に再観測する案。88配置の停止位置を変えず、撮影のためにキャッチャーを出す区間を省いた既存機体のCAD経路確認は88件通過。停止から下降完了までの計画時間中央値は9.02秒から5.29秒。画像処理の待ち時間や位置修正は含まない。時間方向の可視性は約50 msごと。仮支柱は床上140〜800 mmの鉛直線を水平5 mm間隔で調べ、4,623姿勢で想定軸の半径10 mm内に可動部・保持球との交差なし。支持具と車体の取付設計、フィールド全体との干渉保証は対象外。
- 斜視で縁の一点を高さ350 mmに逆投影すると、実高さが±5 mm違う場合の水平誤差は665 mm案で11.8〜14.0 mm。縁全体の姿勢推定や実写検出の誤差とは別。現行の真下向け円検出は斜視向けの補正が必要。押し合い中の追従、かごの傾き、他の球や相手、照明、レンズ歪み、実機把持は未検証。
- 端末内の[姿勢と投影](../../tmp/camera-mount-1212/views.json)・[反転と縁の見え方](../../tmp/camera-mount-1212/motion.json)・[短縮区間](../../tmp/camera-mount-1212/direct.json)・[画角と床球](../../tmp/camera-mount-1212/variation.json)・[縁の高さ感度](../../tmp/camera-mount-1212/sensitivity.json)・[仮支柱](../../tmp/camera-mount-1212/posts.json)。配列の順は[試験コードのMOUNTS](../../simulation/isaac_sim/camera_mount_study.py)で、比較図の列は0、1、2、4、8。

再現には上記の2経路ログと、同日の正面進入試験のホストライブラリ、開幕スナップショットを使う。以下はリポジトリ直下で実行する。先頭のstudyとoverheadは取付候補の探索用。

```bash
sim_python="$HOME/isaacsim-env/bin/python"
deps=tmp/camera-mount-1212/deps
uv pip install --python "$sim_python" --target "$deps" --no-deps embreex==4.4.0.post1
export PYTHONPATH="$deps" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
for test in study overhead validation post direct review; do
  "$sim_python" "simulation/isaac_sim/camera_mount_$test.py" || break
done
```

## 2026-12-12　手先カメラを残し、かご専用カメラを追加する場合

[姿勢切替と縁の見え方](front-camera-add-1212.html)。仮の追加案。前の1台試験と同じ第3フロント、Red12保持、車体停止後、腕を収納から直接把持点の150 mm上へ動かす。既設カメラと取付部を遮蔽判定に含め、両列とも同じ機体条件にした。左は床球と兼用したときの配置、右はかごに向けた候補。右はLiDAR正面を基準に後ろ225・右300・床上665 mm、水平から下21°、正面から左14°、ロール0°。レンズは既設と同じ対角92°の仮定。前回の試験と同じ8姿勢と中心13位置（基準と水平20 mmの12方向）。角度は縁の外周を0.5°間隔で調べた合計。

- 専用案では収納時・下降開始時に全周が104/104条件で見えた。狙う一点は縁の30 mm上で104/104、10 mm上で43/104。10 mm上で見える縁の合計は最小328.5°。途中の腕移動は基準8姿勢で約50 ms刻みに確認し、最小140°。同じ点を最後まで追える保証はない。開幕4球は各回収前の球中心が手先で4/4、専用で1/4。球の認識と把持、傾いたかごの測距、押し合い中の追従は未検証。
- 直行案と開幕経路で、支柱候補周辺の床上130〜700 mmに鉛直線を2 mm間隔で配置して17,100姿勢を採点。軸から最も近い可動部・保持球との交差標本は約39 mm先。部品やケーブル、支持具を含む全体外形、実機での干渉余裕は未確定。
- [評価コード](../../simulation/isaac_sim/camera_add_trials.py)・[表示コード](../../simulation/isaac_sim/camera_add_review.py)・[手元の集計](../../tmp/camera-add-1212/results.json)・[支柱候補の確認](../../tmp/camera-add-1212/post.json)。前項の入力と環境で `camera_add_trials.py`、`camera_add_review.py` の順に実行する。

## 2026-12-12　木枠上面と白線から第3トレンチ内の位置を補正

[5地点のカメラ画像と検出点](front-camera-timber-1212.html)。LiDARの観測を使わず、既知の木枠・白線と、初期ずれを与えた車体姿勢から1枚ずつ補正する試験。既設手先カメラは機体形状に残した。前項と同じ固定カメラ候補を車体中心から後ろ225・右300・床上665 mmに置き、俯角40°、左14°、ロール0°と仮定。赤側、第3フロントが中央、車体正面は青側。車体中心X 1.462 mから4.318 mまでの接近・運搬・投入前の移動を抽出。腕をその場で動かす全工程や帰路は含まない。

- [視野計算](../../simulation/isaac_sim/camera_timber_trials.py)。約10 mm間隔の290標本。木枠上面89 mmと白線上面0.3 mmを別々に投影。各線の中心が連続150 mm以上、画像上の長さ40 px・幅4 px以上を仮の基準とした。俯角40°で左右両方の木枠が290標本、さらに横材か横断白線も入るのが273標本。俯角21°では同時に226標本。木枠端の一点や模様は使わない。別のかご視野試験では俯角40°で対角86°と92°のどちらも、収納時と縁の150 mm上でそれぞれ104条件の全周が入った。単一のカメラで開幕の床球まで見る条件は課していない。
- [模擬画像での照合](../../simulation/isaac_sim/camera_timber_rgb.py)。672×380、対角92°、単純な色分け、ぼけと画素ノイズ、CADの腕と保持球、かごは不透明円柱。既知の初期姿勢周辺で色と幅から線の中心を検出。初期誤差は前後+40 mm、左右−30 mm、向き+2°とその符号反転の2通り。59枚×2、計118条件。俯角が既知の場合、3成分を更新したのは木枠のみ74件、白線併用108件。残りは前後を維持し左右と向きだけ更新。走行の成功率ではない。
- 初期校正は評価外の入口近く1地点の静止7枚で左右木枠の上面中心間隔1 mと平行性を利用。取付俯角を39.5°、40°、40.5°と変え、40°の仮値から推定。白線併用で3成分を更新したのは各111/118件。40°での画像中央240/672列を灰色で遮ると90/118件。別に初期Xを中央とヘッド境界の間隔±1.157 mずらすと68/118件が1 m以上ずれたまま照合を通過。既知のスタートと測定輪による移動履歴を前提にし、未知位置の復帰には使わない。実写、光沢、レンズ歪み、ロール、相手機体、画像遅延と実機F405の連続融合は未評価。
- [視野](../../tmp/camera-timber-1212/lines.npz)・[かごとの両立](../../tmp/camera-timber-1212/rim.json)・[画像照合](../../tmp/camera-timber-1212/rgb.json)・[遮蔽と取り違え](../../tmp/camera-timber-1212/stress.json)は端末内。再現は前項と同じホストライブラリ、USD、経路ログ、Isaac Python、embreexを使い、リポジトリ直下で以下を順に実行する。

```bash
export PYTHONPATH=.:simulation/isaac_sim:tmp/camera-mount-1212/deps OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
for test in trials rgb review; do
  "$HOME/isaacsim-env/bin/python" "simulation/isaac_sim/camera_timber_$test.py" || break
done
```

- [2026-12-13 F405追従の固定比較](nightly/2026-12-13/index.html)・[詳細](nightly/2026-12-13/evidence.md)　半径0.8 mの8の字・18 m直線、摩擦0.25〜0.45と0.65、現行・#176・#177。

- [2026-12-14 実機ログとシムの照合](nightly/2026-12-14/index.html)・[採点詳細](nightly/2026-12-14/evidence.md)　駆動 cbc11e52、測定輪3本、8の字5走。

- [2026-12-15 2 m/sの8の字・制御比較](nightly/2026-12-15/index.html)・[採点詳細](nightly/2026-12-15/evidence.md)　駆動 cbc11e52、未使用の外乱と鏡像で再比較。

## 2026-12-15 AK-Cameraの実測レンズ補正

[試験コード](../../simulation/isaac_sim/perception/test_ak_camera.py)と[実行条件](../../simulation/isaac_sim/perception/README.md#2026-12-15-軽量処理保持の表示とシム)。2688×1520、上限524.4 mm、球径65 mm。画素の往復変換、横定規、3位置の球、画面外のかごを確認した。歪みを加えたシム球の復元は各軸0.5 mm以内。実機の絶対誤差は未評価。

- [2026-12-16 2 m/sの8の字・制御比較](nightly/2026-12-16/index.html)・[採点詳細](nightly/2026-12-16/evidence.md)　駆動 cbc11e52、未使用の外乱と鏡像で再比較。

- [2026-12-17 2 m/sの8の字・制御比較](nightly/2026-12-17/index.html)・[採点詳細](nightly/2026-12-17/evidence.md)　駆動 cbc11e52、未使用の外乱と鏡像で再比較。

- [2026-12-17 上半身装着後の交差8の字 base と t420 の実機比較](fig8-upper-20261217/README.md)　0.8 m/s、各 2 本。LiDAR・カメラ・ODOM で帰着差。
