# D　自己位置・知覚・競技動作・監視　2026-12-22

指定版 2ad15700 の静的レビュー。以下 N＝ros2_ws/src/dsd_ros2/dsd_ros2、P＝ros2_ws/src/dsd_ros2、L＝tools/localization、H＝tools/health_monitor、R＝output/sim-review/nightly/2026-12-22/real-field-localization-replay.md、F＝simulation/isaac_sim/fields/kantou_haru_robocon_2027.usda。数値は既存報告から引用、地図セル数のみ独自に再集計。実機・生bag・ビルドには触れていない。

## 1　全体像

**中央が短周期の相対移動を測り、ホストが木枠に対するずれを見積もる。指令への反映は経路の種類で変わる。** 12/21の35.15 mは手動RCで測位を併走した記録。自律で木枠に沿って走り切った証拠にはならない（firmware/PROGRESS.md:8、ros2_ws/README.md:82）。

### 1スキャンから姿勢まで

1. 静的 /map は F:107–318 の床7.000×6.924 m、外周4本と内部3枠×4本（幅38、高さ89 mm）。内側外周面は x=0.038/6.962、y=0.038/6.886 m。内部枠はx=1.962〜5.038 m、y下端1、2.962、4.924 m。P/launch/robot.launch.py:82–89,130–142,156–188 の use_field_map、use_urg は既定false。N/field_map_node.py:39–67 が15 mm格子に重なるセルを100、他0で一度配信。N/localization_node.py:95–103 は軸平行mapで65以上占有、0〜25自由。L/core.py:140–176 は符号付き距離場と勾配を双線形補間、未知・外は0.30 m、勾配0。
2. /scan 約40 Hz。lidar_link の先頭ビーム時刻、取付は前方275 mm、上下逆なので角度の符号を反転。地図前は破棄、待ち枠は最新1本。/odom 約100 Hzで走査末尾を覆ったときに処理する（N/frames.py:57–79、config/robot_constants.json:27、L/adapters.py:26、N/localization_node.py:105–146）。中央bootを世代とし、履歴1秒、odom間隔>50 msで履歴と採用状態を消去。未来・逆順・履歴不足・先頭から>350 ms・odom鮮度>100 msなどを排除。ここでの「今」はodom stampなので実時間の配信停止監視とは別（L/core.py:267–275,317–358）。
3. **間引いてからdeskew**。有限かつ距離範囲内のN点を ceil(N/300) 間隔（最小1）で抽出。yawを連続化し、元のビーム番号iに対し t₀+iΔt のx,y,yawを線形補間。取付を加え、各点を一度odomへ移し先頭時刻の車体から見直す。予測は map_T_odom × odom_T_base(t₀)（L/core.py:360–377）。
4. 24点未満は棄却。予測周囲XY各±220 mm、yaw±10°、soft_l1尺度35 mm、解析ヤコビアン、各最小二乗 max_nfev=24。背面に40 mmを加え100 mmで頭打ちにした絶対距離平均が20 mm超なら、XY各0/±55 mm・yaw 0/±2.5°の27種を採点。最良が非ゼロなら再最適化し、成功して改善した場合のみ交換（L/core.py:178–217）。
5. 距離が max(45 mm,1.25セル) 未満を一致点とし、24点以上かつ60%以上が必要。RMS単独の棄却なし。ヤコビアン最小/最大特異値比≥0.08なら3自由度。未満ならXYの最大特異値が正かつ第2/第1≤0.05の直線壁だけ、壁法線方向とyawでゼロから再計算。再度一致数、縮約比≥0.08、縮約各上限の98%未満を要求。接線はodomに残す。共通でsolver成功、各成分が上限98%以下、並進ノルム≤220 mm、機体中心とレーザー原点が自由セル（L/core.py:218–264）。
6. FULLもPARTIALも差分の半分だけ予測へ足し、補正後の先頭姿勢 × 先頭odom姿勢の逆で map_T_odom を更新。これを最新odomに合成。棄却では変換を保持（L/core.py:378–411）。N/localization_node.py:23–47,146–184 はodomごとにshadow_pose、pose、statusを配信。最後の採用scan先頭から350 ms以内なら直近採用種別 FULL(2) または PARTIAL_WALL(1)、他は ODOM_ONLY(0)。部分時の法線/接線分散0.01/0.25 m²を回転、yawは拘束。LOST(3)の問題はD4。publish_tf=trueかつFULL/PARTIALでのみ map→odom TF。P/config/field.yaml:7–9 既定false。

### 初期化と制御への道筋

- 実機launchでは sim:=false、use_urg:=true、use_field_map:=true とし、params_file に field.yaml を引き継いだ設定を渡す。dsd_localization.ros__parameters 下に init_x、init_y（m）、init_yaw（rad）を実際の車体中心で指定。例は再生開始点 6.343、3.290、1.5415。これは211秒地点で、大会の開始位置には流用しない。未指定なら最初のodomをmap姿勢とみなす。どれか指定すれば残りは0、明示的全ゼロも有効。/initialpose（map、有効な四元数、有限値）で次のodomに再結合。boot未取得→初回確定は整合を保持、既知boot変更後は再初期化が要る（P/launch/robot.launch.py:25–37、N/localization_node.py:53–59,78–93,125–135、L/core.py:302–325）。
- 中央はJ4/J5/J6、IMU、駆動輪順運動学をCentralFusionに渡し、pose/twistを200 Hz制御に使用。橋がodom→base_linkを提供。LiDAR由来のmap補正を中央融合に再投入する経路は見当たらず、TFも座標関係の通知。旧F405試作説明と分ける（firmware/canonical/central_v3_app.cpp:350–386、firmware/canonical/README.md:7、docs/control/LOCALIZATION_FEEDBACK_ARCHITECTURE.md:5–9、docs/communication/ROS2_NODE_CONTRACT_V3.md:110–112）。
- missionのmap経由点だけ、同stampのodom・map姿勢・全軸FULLを組にし逆向きの odom_T_map を算出。開始時の変換はそのまま、以後20 msごと40 ms先の指令点を支点に最大20 mm・0.03 radずつ更新。FULL喪失時は計画取消、時刻差150 ms以上も同様。取消自体はチャンク更新の停止で、STOP送信とは別。collectはodom目標、通常の相対走行にもmap補正なし（N/planner_node.py:47–55,174–213,275–311、N/mission_node.py:166–178、config/robot_constants.json:40）。
- 実機fieldの単独 trench_cycle は校正前のsurvey起点。最初の新鮮なFULLまで相対走行、その時の関係を固定し、以後の変化だけを同じ上限で反映。固定後に失えばfinish。trialの同名経路はsurvey基準の相対評価。両者を混同しない（N/planner_node.py:338–367、N/trial_runner_node.py:53–74、ros2_ws/README.md:82–93）。現経路で二重補正の根拠なし。

### 実装と実証の境界

|機能・周期|入力→出力|到達点と根拠|
|---|---|---|
|LiDAR物体、scanごと|距離の連続群→円弧、球径65/かご径295 mm想定→base_link無色検出。移動時は最新twistでdeskew|実測の単体実績あり。0.2 m/s条件の検出率100%でも距離方向約2%の偏り、かご半径で中心約28 mm差。現ROS一貫精度は別。STATUS.md:20、L/lidar_objects.py:29–30,77–124、N/lidar_detector_node.py:18–112。N/perception_node.py:14–44 は旧可視化のみ|
|カメラ、track 1344×760/30 Hz、calib 2688×1520/15 Hz|V4L2→画像・内部定数、HSV円と銀縁の弧→球中心面・縁330 mm面へ投影|実機Z校正済み、実装あり。sim起動はsynthetic。任意姿勢の実かご未確認。STATUS.md:15、config/camera_calibration.json:11–50、N/camera_node.py:83–126,157–174、N/camera_detector_node.py:116–180、simulation/isaac_sim/perception/circle_detector.py:20–58|
|世界モデル、検出受信ごと|撮影時odom→同種・既知色整合、球80/かご180 mm以内で対応。α=.5、β=.25、静止<.05 m/s、寿命1.5秒→odomのID・速度・色|ROS実装、map統合なし。受信時に期限処理。実機混在追跡は未確認。N/world_model_node.py:117–231,289–313|
|mission、監視20 Hz＋イベント|Readyでhold先詰め、新鮮なboot/epoch付きstart→RUN応答→collectはhold→自色静止優先・近い順→球中心を一度送る|模擬trackからチャンクまでテストあり。arrivedは外部入力、PICKUPはhold、doneは停止。N/mission_node.py:92–133,164–204,240–279、P/test/test_planner_mission_integration.py:118–137|
|トレンチ往復|相対経路→チャンク|SIL・試験コード段階、実機完走未確認。P/test/test_ground_trial.py:314–351。かごの操作は別|
|上半身、DM 50 Hz|upper_goal→Z/R/グリッパ、θ入力は捨てる|旧統合機でZ/R同定とかご持上げ実績。独立DMはReadyかつ静止で動かす実装。mission接続は枠のみ。firmware/PROGRESS.md:399、STATUS.md:16、N/upper_dm_node.py:23–25,50–60,72–79,140–150|
|監視、HTTP要求時|map、軌跡、測位、中央、3輪、電源、上半身、診断→API→表示|実装・テスト済み。表示期限は中央/odom/駆動100、上半身DM150、測位/対象250、電源1000、診断2000 ms。N/monitor_api_node.py:24–34,145–161,238–246、H/app.py:48–67、H/index.html:611–625,734–759、firmware/PROGRESS.md:9|

## 2　残す設計

- 共通coreと実走再生、薄壁の裏面対策、部分拘束、odomと地図の分離。V2由来の校正・幾何・固定木枠を使い続けられる。
- 指令点基準の補正制限、boot/epochと時刻の照合、停止後に再開要求を使い回さない設計。異常歴と現在の観測を分ける試験方針を維持。

## 3　課題（規模は推奨案の実装目安）

### D1　高・確認済み・大　球中心への到達から収納までが未接続
根拠 N/mission_node.py:117–133,244–245,258–279、N/upper_dm_node.py:23–25,75–79,140–150、docs/communication/ROS2_NODE_CONTRACT_V3.md:91–92、docs/ARCHITECTURE_DECISIONS.md:43,54–61。契約記載の開幕4球・投入は現FSMにない。走行中のholdでは中央状態3のままならDMは目標を破棄。単に上半身送信を足しても動かない。

推奨は既定の赤Red04等1球から、既知位置へ予備接近→自色と孤立を再確認→吸着口オフセットで位置合わせ→既存Ready・車体と輪の静止100 msを満たす遷移→吸着・保持確認→搬送→共通map上のキャンプへ位置合わせ→下降・解放・収納確認。吸着I/Oと成功判定を先に確定。Ready制約の解除や球中心へ車体を直行する案は干渉と保持失敗を識別できない。Rule 2.00 §§2.5–2.8 の複数球・相手色・投擲・収納済み球への接触制約、キャンプ搭載禁止、収納回数とフロント搭載回数を状態化。確認は同一PhysXステージで誤色・空振り・落球・中止も含め、台上、次に単球閉路で終了時の収納と非再始動を確認。

### D2　高・確認済み・中　collectは標準設定で自色情報を得られず待ち続ける
根拠 P/launch/robot.launch.py:82–87,133–142,156–162、N/lidar_detector_node.py:49–55,76–81、N/mission_node.py:92–96,122–133,195–203。use_missionだけ有効でも内蔵カメラは既定OFF。外部色検出なしではUNKNOWNのみ。カメラONでも視野外の球を探しに行く目標がない。

推奨は既知配置から視野に入れる予備経路と「色入力なし／視野内候補なし」の表示。無色を自色扱いする代案は相手色を拾う。確認はカメラなし、赤青混在、遮蔽解除、対象移動で誤接近なし・再観測後の選択をテスト。

### D3　高・挙動確認済み、発生頻度未確認・中　FULL断続で地図走行を中断する
根拠 N/planner_node.py:174–186,207–213,278–282,354–367、R:3,21–23,46–59。PARTIALでもmap計画は即取消、fieldの固定後はfinish。固定前はFULLが一度もなくても相対走行しうる。動作中FULL率だけでは完走率が分からない。

推奨はまず既存再生に経路別の仮想取消時刻、連続非FULL時間、補正前後の指令差と木枠余裕を記録。余裕ある相対区間のみに最後の変換保持＋odomで短くつなぐ候補を現行と比較し、投入等の絶対位置が必要な区間とは分ける。全経路で無期限に保持する案はドリフトを隠す。実際に中止した後の自動復帰はしない。確認は壁1面、遮蔽、再捕捉、boot変更のSILで真値余裕・完走・停止後無指令を比較。

### D4　中・確認済み・小　LOST=0が配信断や再初期化待ちを表さない
根拠 L/core.py:319–331,389–411、N/localization_node.py:23–30,125–146,164–178、docs/communication/ROS2_NODE_CONTRACT_V3.md:207。coreはdegraded/lostを返さず、boot変更で早期return、odom断では発行自体なし。statusは契約40 Hzと異なりodom駆動。ODOM_ONLY時の残差0も測定値ではない。

推奨は受信側で未受信・期限切れ・boot変更・再初期化待ちを区別し、状態通知をodomから独立させる。scan採用時刻と直近棄却理由も併記。全棄却をLOSTとする案は350 ms保持と矛盾。確認はscan断、odom断、既知boot切替、/initialpose復帰を分け、古いFULLを現在値として表示しないこと。

### D5　中・確認済み・中　再生と現行の格子化が異なり、32回設定の採用根拠が不足
根拠 N/field_map_node.py:39–57、R:3–9,14–23,40–59、L/core.py:190–215,236–241。Fの16 extentを15 mmで独立集計すると中心包含9,538セル、現行の面積重複11,138セル。例としてx=1.962 mの木枠端は中心1.9575 mのセルにも重なる。記録時/map未収録のため実地の方式は未確認。

- 211秒以降の記録20,445時点FULL47.5%、動作（v≥0.05 m/s または |ω|≥0.1 rad/s）9,690時点67.2%。341秒以降静止がODOM_ONLYの65.8%。記録と再生モード一致98.01%。bagpackはnew_drops=8、incomplete=1でFAIL、駆動fault=0とは別。firmware/PROGRESS.md:8 の「走行中47.5%」とx下限3.00 mはRの動作集計・記録最小1.113 mと区別。
- 再生8,145走査のFULL採用2,327、部分320、低一致4,374、局所fit失敗1,076、弱幾何47、履歴不足1。終盤2,970中2,897低一致、中央値44.3%。終点(6.45,3.58)で面ごとの実測・予測重ね合わせと遮蔽有無を比較。静止そのものが原因とは未確定。fit失敗は全てsolver未成功、境界超過0。時刻ずらし・deskew省略の改善根拠なし。
- **既定24維持、32を第一候補**。同じ再生の動作FULL66.95→75.36%、fit失敗1,076→135、残差中央値17.20→18.26 mm、最大出力ステップ55.50 mm、記録との差最大79.6 mm。48では全区間FULL低下。50%化は急変増、範囲拡大は薄壁試験失敗。既存試験通過だけで絶対精度は示せない。
- 確認は/map実体と版を保存し同一格子・別走行で比較。mini PCで実機から切り離した同じROS構成、等速再生、カメラ・記録・監視併用。初回importと定常を分離し単調時計で受信、待ち、deskew、各fit/再探索、publishを計時。p50/p95/p99/最大、25 ms超の連続数、実効Hz、pending上書き、欠落、odom滞留、plannerの150 ms超を採る。40 Hzの平均予算25 ms、100 Hzのodomコールバックも同じ処理を待つ。R:40の26.1 msは先頭から処理odomまでのstamp差でCPU時間ではない。現時点の可否は未測定。
- 独立基準は練習場で無励磁の車体基準辺を固定木枠に手で軽く当て、中心までのオフセットと直交枠からの距離を巻尺で測る。別地点にテープ十字と方位線、車体前後2印の床投影を記録。閉路の始点・中間静止・帰着で推定を見ずに測り、再配置ばらつき、XY・yaw誤差、誤ロック、復帰時間を比較。走行中は固定動画と床印通過で補助。終点だけの一致は途中精度を保証しない。

### D6　中・確認済み・中　局所照合だけでは置き場所を一意に決められない
根拠 F:107–318、N/localization_node.py:53–58,82–93、L/core.py:190–216、docs/ARCHITECTURE_DECISIONS.md:43。誤初期値は探索範囲外でODOM_ONLYが続くか、似た枠で誤採用しうる。木枠集合は (7−x,6.924−y,yaw+π) で同形。例 (6.343,3.290,88.32°) と (0.657,3.634,−91.68°)。繰返し枠の間隔も1.962 m。

推奨は既存のチーム設定とスタートゾーン、決めた向き・置き印を事前分布にし、静止数走査で角と直交面から候補を絞り局所精密化。候補差が小さいときだけ既存/initialposeへ。全域の最良1件を自動確定する案は対称性を破れない。Rule 2.00 §2.1.3の完全進入を守る。確認は赤青、180°反転、隣枠、部分遮蔽で誤確定を数える。

### D7　高・実装確認済み、誤差量未確認・中　姿勢・時刻が不確かな検出にも通常の座標が付く
根拠 docs/communication/ROS2_NODE_CONTRACT_V3.md:156–158、N/lidar_detector_node.py:107–112、N/camera_detector_node.py:33–45,92–101,212–226、config/camera_calibration.json:38–50、N/world_model_node.py:54–65,164–175,202–224。契約の時刻指定TFに対しLiDAR物体は最新速度、関節は範囲外で端値、欠測時Z上限・Rθゼロ。Rオフセットと露光遅延20 msは未検証。世界モデルは最大250 ms端値、遅着でlast_seenが巻き戻り得る。新規は即stationary、既知色は無色更新で残る。

推奨は計測時刻を挟む履歴を使い、欠測・古い色・遅着を区別、色確認時刻を別管理。Rを数点で実測し固定標的の往復で時刻偏りを同定。全車停止を追加せず、不確かな検出は可視化と精密回収で用途を分ける。単純な対応半径拡大は別球混同を増やす。確認は赤青近接・入替・逆順配送・関節断・走行方向反転でID、色、位置誤差を測る。

### D8　中・確認済み・小　中央の理由は見えるがホスト側の待ち条件が追えない
根拠 N/monitor_api_node.py:285–315,346–376、H/index.html:611–625,745–759、H/telemetry.py:1163–1199、N/planner_node.py:122–125、N/trial_runner_node.py:40–51。地図、軌跡、残差、中央理由・異常は既設。mission、試験の極性段階、planner取消理由は監視API購読にない。V3のE-STOP表示はreason==6、USB_5Vは中央鮮度から生成され、接点・電圧の実測とは限らない。

推奨は上段に「要求→現在の段階→進めない直接理由→再開条件」を1行。例「collect待機・色画像未受信」「地図経路取消・PARTIAL・最終FULL経過」「極性逆転検証中」。boot/epoch、最後のチャンク、drive_ok、対象ID・色時刻、最新scan理由・採用経過を展開。実測/推定/不明と履歴/現在を分ける。警報の一律追加は原因を埋める。確認は通信失効、過去faultのみ、解除済み、色なし、再初期化待ちを模擬し各原因が画面だけで判別できること。

### D9　低・確認済み・小　静止時LiDARの支持点数と半径が落ちる
根拠 L/lidar_objects.py:119–124 が R、beams を返す一方、N/lidar_detector_node.py:78–90 は r、n を読むため既定半径・0点となる。移動時と品質比較できない。推奨はキー統一と静止/移動の共通変換。固定値で埋める代案は実測情報を失う。既知半径の円弧で両分岐の支持数と半径を検証。

## 4　未確認の懸念

- 終盤残差の方向別分布、人・かごの遮蔽と格子化の寄与、32回時のmini PC処理余裕、別経路の真値、FULL断続による実際の中断回数。再生のみで因果を決めない。
- 実機の吸着・保持センサー経路、θの現況、現V3でのカメラから収納までの実証、現場の監視画面での判断時間。旧版単体の実績と区別する。

## 5　初見向けの図解案

1. 走査中の移動をビームごとに戻す図。2 m/s×18.75 ms＝37.5 mm、周期25 msなら次の走査まで50 mm。
2. 壁1面の法線・接線図。法線に40 mmずれれば20 mm補正、沿う方向はodomを保持。採用1回後も350 ms、約35回のodom出力で状態が残る。
3. 同じ木枠が見える180°対称の2姿勢をD6の数値で並べる。残差17.2 mmは一致点から面までの誤差で車体中心の位置誤差とは別。
4. 球中心・車体中心・吸着口を分けた図。2 m/sで露光時刻が20 msずれると40 mm、直径65 mmの球の半径を超える。遅延設定値そのものを誤差と断定しない。
