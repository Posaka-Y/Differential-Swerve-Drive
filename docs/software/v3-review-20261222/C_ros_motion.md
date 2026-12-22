# C　mini PC の ROS 2 運転・軌道・試験層（2ad15700、2026-12-22）

## 1. 担当分野の全体像

以下の Python ファイル名は ros2_ws/src/dsd_ros2/dsd_ros2/ 基準、launch/、config/、test/ はその一つ上から。B=central_bridge_node.py、P=bridge_policy.py、T=teleop_node.py、S=session_node.py、L=planner_node.py、Q=polarity_probe.py、A=trial_runner_node.py、M=mission_node.py。S・P・bridge_telemetry は独立プロセスではなく継承して使う。以下はコード確認。実機での発生は明記した場合のみ。

### 起動と運転権

launch/robot.launch.py:31-146,156-197。共通で dsd_central_bridge、dsd_localization、dsd_lidar_detector、dsd_world_model。実機では inspect 以外 dsd_teleop が付く。既定は sim=true の pipe、gamepad=false。実機は sim=false の serial。追加指定は field_map、urg_node2_nl、camera＋camera_detector、robot_state_publisher、monitor_api、upper_dm、rosbag。運転許可と出力を決めるのは中央。ROSの役割分担は送信者認証ではない。

|mode|追加ノードとRUN発行者|Bridgeの選択と操作|
|---|---|---|
|inspect|なし|HELLO/TIME_SYNCのみ。upper_dm不可|
|teleop|TeleopがARM→ReadyでRUN_TELEOP|teleop固定、実R1。任意で既検証キャッシュ復元のみ|
|field 経路なし|dsd_plannerは経路を出さずTeleopがRUN|auto_exclusive。最初のteleopまたはtwistを保持、タイムアウトで切替なし。twist単体はARMを出さない|
|field routeあり|dsd_plannerがRUN_PROBEとRUN_TRAJ（前者は実機新規校正時）|Bridge側はmission、Planner側はstandalone。実機中立Options一回、SILでは実R1等の心拍が別途必要|
|field use_mission=true|dsd_plannerが校正と軌道、dsd_missionだけがRUN_TRAJ|実機Optionsは校正まで。さらに /mission/event start が必要。既定collect、trench不可。mode:=missionはない|
|trial|dsd_trial が校正とRUN_TRAJ。既定config/trials/hold.yaml:1-3は0→0.15→0.30→0.15→0 m、各2秒。multi_presetまたはtrenchも可|実機は全てground。SILはmultiまたはtrenchだけ中立からR1生成、通常は実R1。multiと個別設定は排他|
|probe|dsd_polarity_probeが新規時RUN_PROBE、単独検証|実機Options→Readyで実R1保持。pipeかつgamepadなしならsim_auto_runで第5標本ARM可。DONE自体ではSTOPを出さない|
|別系統OB|tools/linux/ob_demo.sh:5-25 → tools/ob_demo.py:310-419|点検後manualのみTeleopを追加。rotationは専用run_trial、通常のtrialを経由しない。clear_faultはSTOP/CLEAR_FAULT限定|

### トピック実装表

qos.py:5-45。S=STATE、E=EVENTはいずれもReliable/Volatile/KeepLast10、C=CMD_STREAMは同1、L=Reliable/TransientLocal/1、D=BestEffort/Volatile/5、I=同1。★はdsd_msgs、未生成ならString(JSON)（contract_msgs.py:12-18,139-161,283-358）。周期は正常時の目安、入力依存はタイマー保証なし。B:57-141、bridge_telemetry.py:26-222、firmware/canonical/central_v3_app.cpp:319,394,675-718、S:45-61、T:124-137、L:70-120、A:29-31、M:149-164、polarity_probe_node.py:39-75、upper_dm_node.py:49-60による。

|名前|型・QoS・周期|発行→購読（担当層中心、記録・監視を省略）|
|---|---|---|
|/central/state|UInt64MultiArray S 100Hz、中央µs/epoch/state/applied/ROS ns/boot|B→T、S、L、probe、upper_dm、localization、非ground M|
|/odom、/tf、/tf_static|Odometry S 100Hz、TFMessage 標準動的/静的QoS|B→T、S、L、probe、M、upper_dm、localization、world_model。odom→base_linkと固定センサTF|
|/state/drive、/joint_states、/sysid/telemetry|DriveState★、JointState、String 各S 50Hz|B→S・probe・upper_dm、関節→T・MPC・RSP、sysid→記録。upper_dmも上体関節を発行|
|/imu/data_raw、/state/upper、/state/power|Imu S 有効な測位受信時、UpperState★ S 上体受信時（通常50Hz）又はDM 50Hz、PowerState★ S 10Hz|BまたはDM→監視・記録|
|/diagnostics|DiagnosticArray E 10Hz＋状態/電源/flags変化|B→S、監視|
|/cmd/teleop_input、/sim/probe_input|ByteMultiArray C 50Hz|T→B、ground/multi S、probe。後者はsim probe→pipe B限定|
|/cmd/teleop_twist|TwistStamped C 入力時|外部→B、base_link|
|/cmd/mode_req|UInt8MultiArray E 単発|T、S、L、A、M、probe→BとS、M、mission L、probe。STOPは複数元|
|/cmd/probe_twist、/cmd/polarity_mask|TwistStamped C 駆動更新時、UInt8 E 単発|Sまたはprobe→B。角速度をパッドへ合成|
|/state/polarity_ack、/state/polarity_probe|String E ACK毎、String L 相変化|B→S、probe。後者は単独probe→表示|
|/cmd/trajectory_chunk|ByteMultiArray C 最大50Hz|LまたはA→B、host-bin/3のペイロード|
|/trial/status|String E 校正・送信毎と終了時|A→記録、fieldでは出ない|
|/session/motion_state|UInt64MultiArray S 校正後100Hz|ground L→ground M|
|/mission/event、/mission/plan_goal、/mission/state|String E イベント、イベント、20Hz＋変化時|外部→M、M→L、M→監視|
|/mpc/obstacles|String E 入力時|外部円リスト→MPC L、標準launchに発行元なし|
|/cmd/upper_goal、/upper/drive_ok、/upper/ob_status|Float32MultiArray、Bool、String 各C 50Hz（目標は操作時）|T→BまたはDM、DM→TとB、DM→監視|
|/map、/scan、/initialpose|OccupancyGrid L 一度、LaserScan D センサ周期、PoseWithCovarianceStamped E 随時|field_map・外部地図、URG、外部初期値→localization。scanはlidar_detectorにも|
|/localization/pose、/localization/status、/localization/shadow_pose|PoseWithCovarianceStamped、LocalizationStatus★、PoseStamped E 有効odom毎|localization→ground/mission L、shadowは表示用（localization_node.py:52-76,146-178）|
|/perception/lidar_detections、/perception/camera_detections、/perception/targets、/viz/perception_markers|DetectedObjectArray★ E ×2、TrackedTargetArray★ E、MarkerArray I 検出毎|各detector→world_model→M、表示（world_model_node.py:292-313）|

Bは1ms読出し、1秒同期間隔。フレーム復号とHELLO照合後、低RTT標本最大180組から時刻差・ドリフトを推定しROS時刻へ変換。軌道と校正は中央µs、DDS鮮度はsource_timestamp＋入力age対実時間、監視は単調時刻を使う（B:190-193,288-385、tools/link/dsd_link.py:58-73,121-171、tools/dsd/telemetry.py:24-35）。連番・epoch・開始時刻はwireへ入る。control bagはMCAP、visionは圧縮追加、calibは生画像ほか。全速USBは別経路（bag_profiles.py:8-65、bridge_telemetry.py:45-54、tools/fullrate/capture.py:11-64）。

### Optionsから帰着まで（実機ground）

1. T:52-99,225-254,323-330。全解放中立を見てからOptions。Offで観測したbootと次epochを予約し、ゼロ軸の標本とARMを別トピックで発行。Ready/RUNでOptions解放の最初の標本はR1なし、次から中立心拍にR1を付加。押し続ける方式ではない。
2. P:221-252、S:104-118,164-214。BとSが各々Off→次epochを確認。SはReadyで診断と入力を検査し校正前poseをsurveyに保存。中央状態0/1/2/3/4/5はOff/Arming/Ready/Running/Stopping/Fault。Sが25ms毎にも監視。
3. Q:39-74,124-243,246-298、S:77-102。ホストboot、中央boot、定数・取付幾何のfingerprint、検証方式、verified、mask 0..7が一致なら再旋回なし。未一致はRUN_PROBE、BRAKE→SET→ACK→TRIAL→制動→SET→ACK→逆方向VERIFY→制動→RETURN→SETTLE。生rpmをmaskで反転し判定。検証後ファイルを原子的に差替え、最終SET/ACKを別に行う。再利用時もBRAKEと今回のSET/ACK必須。Bはpendingのboot/epoch/state_us/mask完全一致を確認、Sは同boot/epoch/maskかつ要求以後を確認。操舵原点や中央ODOMをリセットする操作ではない。
4. A:53-88、L:318-381。trenchはsurvey、他はACK後の姿勢を相対原点にする。基準開始を今+60ms、最初のchunkを今+40msから20ms×3区間、20ms毎更新。開始20ms前以降にRUN_TRAJ一度。中央はReadyで中立・R1・有効な軌道が必要、走行中も欠落で停止（central_firmware/src/control/central_rt_core.cpp:239-260）。
5. trialは時間または全保持完了、field単独は所要時間+0.2秒でSTOP。S:158-162はdoneを確定してSTOPを一度発行。中央の減速・電源OFFを確認した意味ではない。中止後は原因を解消しプロセスを再起動、新しい中立Options。Mは別途start→READY→RUN_ROUTE、collectは静止球優先・同色最近傍→APPROACH_BALL→外部arrivedでPICKUP＋hold、外部doneでSTOP（M:98-133,188-246,258-279）。
6. 重複状態はT.multi_session、P.ground_arm、S.approved/session、M.boot_id/epochと各自の時刻。R1鮮度もT/B/S/中央、極性はQ・B.pending/epoch・ファイル・中央、時程はS.start/nextとL.start_us/next_us。送信直前と最終出力の独立確認は維持し、ホスト内の理由・閾値を共有したい。

### 始動拒否・停止・抑止の一覧

「再」はground/単発で原因解消→再launch・新規Options。「待」は始動前に新しい有効標本を待つ。「破棄」はその指令を通さず、必ずしも即STOPしない。分類は機能単位。中央内部、独立した点検ツール全項目、上体単体の機械保護は範囲外。

|条件・値|作用と復帰|根拠|分類・理由|
|---|---|---|---|
|不正mode/route、multi＋個別、trench＋mission、sim自動probe＋パッド、非実機キャッシュ、burst保存先なし、inspect/模擬＋DM、設定不在|起動拒否、構成訂正|launch/robot.launch.py:31-73,90-102,173-198、B:47-56,146-185|必要、運転権・実機混線防止|
|速度等非正/非有限、回数1..100外、品質枠≧安全枠、角度0またはπ超、距離不足で台形不能、trench速度0.5/1/1.5以外|起動拒否、設定訂正|trial_scenarios.py:22-79、multi_trial.py:12-17、trajectory.py:144-148、mpc_planner.py:45-68|必要、無効な経路|
|HELLO role≠1、hash不一致、boot=0、実機probe/cache対象外build、時刻同期なし|STOP等を除き送信制限または状態非発行。版・通信修復|B:347-385、P:72-104|必要、異機種と時刻|
|OB点検中・inspect、clear_fault、rotation/manualで許可外の命令。rotation開始標本seq・40ms・中立・フラグ・64B一括書込不成立|拒否、再点検|P:72-104、B:214-229、tools/ob_demo.py:318-418|必要、点検と励磁分離|
|制御元不一致、trial/missionへRUN_TELEOP、teleop/twistへRUN_TRAJ、専用外RUN_PROBE、chunk長がCHUNK.size..240外|破棄、正しい元で再|P:110-118,221-296|必要、ただしC06|
|パッドなし・読出し失敗・軸範囲不正・○|STOP、待機許可なら1秒毎再探索、開始後groundは再。手動は中立と新規Options|T:131-147,196-223,282-288|必要、接続復帰で再始動しない|
|全解放中立なし、4軸正規化絶対値>0.2、他ボタン・十字キー併用、押しっぱなし|ARMなし、解放し再押下|T:52-63,90-99,256-321|必要、短押しはC03|
|ground開始後の再押下・他キー・十字・4軸、SYN_DROPPED、8回読んでも空でない|例外STOP、開始前は再探索、開始後再|T:264-280,303-305、tools/fullrate/multi_plan.py:163-193|必要、標本間も監視|
|multi_sessionなし、開始重複、中央時刻が未来/150ms以上前、ARM後Offのまま>150ms、4/5、解放後Off、非Offで別session|切断標本＋STOP、再|T:159-170,232-254|重複、SとPに共通の理由が必要|
|手動R1なし、L1中・解除後非中立、再ARM必要、DM許可なし/150ms失効|R1抑止、解放中立・許可復帰。groundではReady以後の許可欠落で再|T:85-98,177-185,248-254,315-319|必要、上体排他|
|Twistがbase_link外、時刻差[0,150)ms外、非有限または絶対値≥1e8、DM許可失効。上体目標5要素外、grip 0/1/2・home 0/1外、古い|破棄、新規指令|B:247-286、P:12-13|必要、形式・鮮度|
|上体操作は手動静止<0.01m/s、<0.02rad/s、関節とodom各150ms未満、L1立上り。原点は△＋中立1秒、標本間60ms以上で再計時|上体のみ抑止、静止後再操作|T:63-88,182-195,297-320|必要、相互排他|
|DMは25mm設定、Off観測、再起動・Off中motor_rx変化なし。状態/odom/車輪150ms未満、3輪faultなし・state&0xfc=60、≤12rpm・≤6°/sと本体静止100ms。目標60ms未満|異常時拒否、静止不足時は上体目標消去。走行許可はpowered＋DM静止、復旧後再|upper_dm_node.py:24-36,72-171、tools/upper_dm/controller.py:24-28,310-317|必要、走行中にも本体静止を要求する訳ではない|
|モード非単発またはDDS ageが[0,150)ms外（STOP除外）、pad長不正・未来・age込み≥150ms|破棄またはSTOP。Sの不正長は終了、ground再|P:221-240,289-318、S:63-70|重複、最後の送信時検査は残す|
|groundのARMがOff以外/未観測/二重、boot変更・次epoch不一致、途中Off、無承認Ready、校正前Running、走行後Ready、停止/故障|STOP、再|P:42-53,227-245、S:104-114,169-193|必要、古い許可排除|
|有効な中立＋R1なし、軸非ゼロ、解放・STOP、心拍150ms失効。Readyから初回のみ8秒猶予|校正中以降STOP、再|P:319-348、S:63-70,199-206|重複、初回待ちと継続監視を分ける|
|中央受信間>150ms、状態時刻差≥150ms、odom差>50ms、drive差>100ms、diag差>250msまたは未取得|STOP、再。Lの開始にはさらにodom差≤20ms|S:116-118,164-168,194-198、L:338|緩和・統合、開始待ちと失効理由の区別|
|駆動fault_code非零またはunit_state bit7、Central診断level≥2、bus_off≠0、degraded_flags全ビットいずれか|STOP、再|S:128-156,194-198、central_firmware/include/control/central_fusion.h:6-11|必要、flagsの内訳を表示。致命と不一致を同一視しない|
|実機multiのみ、peer_mask≠15、4boot欠落/変化、中央と駆動3＋測位tag組不一致。peer age≥250msでmask=0|STOP、版/現在の応答を確認後再|S:26-41,145-154、tools/dsd/telemetry.py:88-98|必要、累計エラーだけで止めない|
|ground RUN時に承認/心拍なし、Ready＋motor=1以外、SET未決、spin非零、FAST age≥100ms、probe二重、epoch=0・ACK極性とcache不一致|STOP、再|P:237-250|必要、校正完了と現epochの一致|
|SETに有効な心拍・新しいFAST・Ready＋motor・mask≤7・無回転・未決なしが必要。ACK不一致/状態失効、probe角速度>0.55、非base_link、非ゼロでACK前・未決|破棄、ACK待ち超過で再。spin更新150ms失効も停止|P:132-170,203-219,338-342|必要、誤極性防止|
|手動cacheなし、ACK待ち>400ms、復元中の入力失効/切断・○、motor消失、binding変更|復元取消/STOP。50ms間隔でSET再要求、RUN保留。校正後新ARM|P:42-67,181-219,253-268,305-312、Q:249-280|必要、手動で自発旋回しない|
|単独probeはR1なし/L1・○、状態・pad・drive・odom送信時刻150ms失効、drive差が(0,150)ms外、boot/epoch/状態変化、STOP。ground校正は新drive差が(0,100)ms外|待機中は待、作動中は中止、再。ground同一driveは読み飛ばす|polarity_probe_node.py:91-134,159-199、S:82-86|必要、独立標本|
|校正3輪不足、非有限、状態2/3外、移動>100mm・方位>45°、BRAKE 0.3秒後≤3rpm未達で>1.2秒、ACK>0.4秒|中止、再|Q:124-166、tools/linux/drive_polarity_probe.py:43-68|必要、範囲と静止|
|接線±6°・≤5°/s、整列後0.15秒捨て0.35秒窓≥6標本。指令≥12rpm、各輪≥max(8rpm,40%)、yaw判定4°/s。0.6秒で不成立なら推定（≥3°/s）や別mask。各TRIAL/VERIFY>2秒・候補終了・逆検証失敗|推定失敗は候補へ、それ以外中止、再|Q:81-85,182-243、tools/linux/drive_polarity_probe.py:43-105|必要、単発ノイズで断定しない|
|復帰±1.5°に>3秒、0.4秒整定後非静止または>3°、cache書込失敗|中止、再|Q:167-180,287-298|必要、再利用根拠|
|trial・standalone Readyが起点+50ms超、multiはnext超過≥80ms、非単調時刻・期限超・非有限|STOP、再。multi期限は60秒＋初回rest+6.5秒＋各脚(duration+rest+6.7秒)|A:58-74、L:342-353、multi_trial.py:45-52,65-69|必要、遅延RUN回避|
|通常trial誤差>0.35m/0.6rad既定、multi>0.15m/10°。品質0.03m/0.08rad超だけなら継続|安全超過STOP、再。fieldには同判定なし|trial_scenarios.py:23-31,95-101、multi_trial.py:36-38,72-86、A:75-81|必要、品質と危険を分離|
|multi静止は並進<0.01、角速<0.02、各輪<3rpm。始点以外到着1.5秒内に初静止なし、期限rest+1.5+5秒超|軽微な逸脱は連続静止取り直し、期限超STOP、再|multi_trial.py:87-110、tools/fullrate/multi_plan.py:15-47|必要、計測窓の成立|
|初期整定除外後に非静止>0.5秒、≥30rpm連続2標本、変位>5mm/0.5°、並進≥0.03m/s|STOP、再|tools/fullrate/multi_plan.py:43-85|必要、再回転の継続と単発を区別|
|折返しX誤差>50mm、帰着距離>30mmまたは方位>2°|STOP、再。最終回もaborted|multi_trial.py:95-105、A:45-51,73-81|緩和・統合、最終品質と次脚可否を分離|
|field trenchのanchor成立後FULL＋3軸拘束を失う、同時刻組/health差≥150ms|次の送信判定時も不成立ならSTOP、再。成立前は走行可|L:174-205,354-367|緩和・統合、C01/C02|
|mission入力のboot/epoch違い、古いbarrier、未来・150ms失効、IDLE＋Ready以外、非正速度/不正waypoint|破棄、新規event。stop無条件|M:98-120,212-246、L:31-44|必要、古い意図を排除|
|MのREADY≥150ms、active中央経過が[0,150)ms外、権限喪失、FAULT/STOPPING/OFF、セッション変更、done|STOPまたはFSMクリア、再|M:59-120,185-210|必要、監督権喪失|
|mission Lの不正・逆順goal、状態間隔≥150ms、停止・別session、初回odom差>20ms、map非FULL/時刻差≥150ms|破棄・待機・cancelでchunk停止。直接STOPとは限らず中央の軌道切れに依存|L:207-310|重複、Mとの失敗通知統合|
|収録先既存、非serial/inspect、非対応版、R10 burst|起動/予約拒否、保存先・設定訂正。運転中のUSB記録dropは終了時判定|B:146-149,195-207、bridge_telemetry.py:45-54、tools/fullrate/capture.py:11-64|必要、収録品質と運転条件を区別|

### 軌道と制御の分担、検証範囲

- trajectory.py:20-66,94-138,141-215。trenchとaxisは5次位置補間、straight・figure8は5次速度ランプ、一般waypointは7次位置補間、multiは0.25m/s²台形。wireのXYは端点位置・速度を結ぶ3次、方位は角加速度まで。5次式をそのまま中央に送る訳ではない。
- MPCは任意のfieldのみ。20ms×20段、既定差動余裕0.95、加速度9、jerk180、反復10、予算8ms。前回解と実測から未来基準を整形、解なし等はhold。予算超過とfallbackは別。中央200Hzで追従・配分を残す分担は妥当（mpc_planner.py:16-43,408-441,487-520,642-747、L:70-79,148-155）。MovingTargetReference、field_boundsは標準Lから使わず、半径既定0、/mapから障害物を作らない。collectは球の一時点へ向かうだけで自動把持・投入・到着判定なし。MPCを選ぶだけで壁回避にはならない。
- 2ad15700対親。旧trialの状態監視・原点をSへ、Bの許可判定・投影をPとbridge_telemetryへ分離。単独probeがRUN_TELEOPからRUN_PROBEに変更。手動cacheはARMに結合し復元のみ。groundではファイル保存後に最終ACK、失敗時は走らないがファイルは残る。mask一致拒否の旧エラーログは消失（親central_bridge_node.py:416-425、現P:247-249）。OBの制限・専用一括書込は残存。multi_trialとHold本体は差分なし。Mはgroundで購読元変更、Lは校正後だけMへ中継。
- /tmp専用HOME、ROSログ・TMPDIR、Jazzy、既存host SILを読取り、python3 -B -m pytest -p no:cacheprovider -q ros2_ws/src/dsd_ros2/test 相当。PYTHONDONTWRITEBYTECODE=1、pytest自動プラグインはlaunch_testingの旧hook不整合のため無効。**182 passed、19 subtests passed、lark非推奨警告2、52.86秒**。dsd_msgs未生成のString経路。実機・mini PC・再ビルドなし。test/test_ground_trial.py:36-50,64-203,295-367はrequire_peers=false、直接callback、合成FULLと1mm変化。field FFは8 mask、MPCは適用開始まで、両色0.5/1.0の壁距離・帰着通しはtrial。ground missionはlaunch配線確認と非ground統合試験を分ける。

## 2. 設計として良い点

- 1台のUSB所有者、セッション付きACK、明示的な再ARM、中央の最後の許可判断。校正の候補探索・逆転検証・整定を共用。
- V2由来の実測静止窓・再回転許容・保持期限を引継ぎ、次脚の先送りを禁止。旧惰行補正を中央に重ねない（docs/testing/V3_FULLRATE_CANONICAL.md:35-39）。
- 既存試験は配線、純粋ロジック、C++中央SILを分離。試験合格から実機の配置や非同期配送まで保証しない。

## 3. 課題（重大度は起きた場合の影響）

### C01 高　初期配置誤差を経路がそのまま引き継ぐ
確認済み。trajectory.py:149-160、L:338-365、test/test_ground_trial.py:285-306、ros2_ws/README.md:72-93。青(6.320,3.462)、赤(0.680,3.462)、両方+X向き。y=2.481→x=3.5→戻る→y=4.443→x=3.5→戻る→原点。homeは深さ計算に使い、絶対位置へ合わせない。初回のmap変換を逆変換してから同じ変換で戻すので最初の補正はゼロ。以降の変化だけ効く。遅れて初めてFULLになればそれまでのずれも基準に入る。
追加計算で既存rectangles、半径400mm、各線分600分割、追従誤差ゼロでも両色とも公称81.0mm→初期yaw 1°で31.6mm、±2°で−18.0mm。青+1°かつY−35mm、赤+1°かつY+35mmで−3.4mm。負は仮定上の重なり。実接触は未確認。
推奨は既存配置手順で公称と実測初期姿勢・外形から全経路の最小余裕を表示し、相対開始と地図固定目標の選択を明示。初回に全差を一括補正すると始動時に飛ぶため避ける。中。両色で配置・外形・追従誤差を振り、真値の掃引領域と帰着を検証。

### C02 高　自己位置未取得と取得後で動作が大きく変わる
確認済み。launch/robot.launch.py:86,130,159,188、config/field.yaml:6-8、localization_node.py:53-58,95-107,125-126、L:174-205,354-367。指定のmodeとrouteだけではsim。実機指定を足しても地図・URGは既定無効、外部配信がなく初期値も未指定ならodom開始。初回FULLなしでも61.615秒の全行程を走れる。成立後はPARTIALでも変換消去、次の更新までに再成立しなければ停止。短い欠落が更新間に復旧すれば停止しない。姿勢とstatusはodom毎なので150msは生スキャン寿命ではない。
推奨は起動時に使用中のmap、scan、初期姿勢、現在の走行基準と最後の観測時刻を表示し、地図補正ありの試験と相対試験を明示。全モード一律FULL必須や無期限の失陥継続は避ける。中。未取得・遅延取得・部分拘束・配信途絶・復帰を時系列再生し停止位置と再始動なしを確認。

### C03 高　短いOptionsが無言で消える
確認済み。T:52-62,137,225-254,259-280,304-310、tools/fullrate/multi_plan.py:163-206。90b2c48aでPad.check(True)撤去、b2ae74f3後に19c9b7d5で再撤去。現行に同ゲートなし。40ms判定を説明するdocs/testing/V3_MULTI_TRIAL.md:19は旧専用ホスト。押下イベントはPad.pressに残るが初回ARMはactive_keysのみ。模擬evdevで中立→同じreadに押下/解放、現在キー空を与え、press記録あり・ARM 0回、次に押下状態を与えると1回を再現。○と開始後の再押下はイベントも見る。
推奨は解放確認後の新規押下をイベント列から一度だけ消費し、同区間の他入力・切断・古い滞留を除外、拒否理由を通知。独立した二重時刻ゲートや長押し強制は再発・負担を招く。中。5/10/20msとポーリング遅延、起動時押下、再接続、再押下で回数検証。

### C04 高　通常trialの実機操作説明が一致しない
確認済み。docs/ARCHITECTURE_DECISIONS.md:31、docs/testing/V3_FULLRATE_CANONICAL.md:37、ros2_ws/README.md:99-107、launch/robot.launch.py:46-49,128-129、T:242-254,304-305、tools/linux/run_trial_eval.sh:25-30。実機通常trialも中立Optionsだけで校正・走行、物理R1は追加操作として中止し得る。現launchに台上用trial切替なし。親でもtrialはground、今回新しく広がったのはfield。OB旋回は別経路。
推奨は起動時に実操作・走行範囲・自動校正の有無を表示し、決定表・手順を揃える。全試験へ物理R1を戻すのは既決multiと矛盾。小。実機引数のlaunchテストで全組合せと表示を照合。

### C05 高　補正速度と終了判定が実際の追従余裕に結び付かない
実装確認、実害は推測。L:47-55,342-381、trajectory.py:184-215。指令点で毎回20mm・0.03radまで、50Hzなら1m/s・1.5rad/s相当、総量制限なし。基準速度には座標変換の時間微分が入らない。0.5m/sで20ms進む10mmの倍の補正が重なり得る。角0.4秒、奥と帰着1秒は固定待ち。fieldは実測逸脱・整定・appliedを見ず所要時間+0.2秒で終了。trialの既定350mm枠も81mmの壁余裕を表していない。
推奨は補正を時間・加速度に沿って既存基準へ連続合成し、実測誤差と停止時の余裕を記録。単純な閾値追加や速度だけ下げる案では補正段差が残る。中〜大。オフセット段差・遅れ・ドロップを入れたSILで切替点の位置速度連続性、真値最短距離、終端静止を比較。

### C06 高　fieldの手動排他は軌道とモード要求全体には及ばない
確認済み、別発行元混在時の実害は推測。launch/robot.launch.py:59,88-89、P:110-118,285-296、B:119-132。routeなしfieldはauto_exclusive。ownerはtwistとteleop間だけでRUN_TRAJとchunkを排除しない。別試験ノードを同じROS domainに残すと現epochの正しい軌道が通り得る。中央の有効時刻・R1等は別途必要。
推奨は手動fieldの発行可能種別を明示し、選択した運転元とRUN・chunkを一組で扱う。STOPは共通。全topicに個別ロックを追加するより単純。中。第二発行元をSILに置き手動中・Ready中の混入とSTOP受理を検査。

### C07 中　中止理由とOFF・品質判定を追跡しにくい
確認済み。P:120-124,192-197,231-250、S:158-162、L:122-129、A:36-51、bag_profiles.py:8-36。T例外は警告、probeは相表示、trialはstatusあり。fieldは理由のみwarning、Bの拒否はSTOPだけの場合がある。controlにpad、missionイベント、motion_state、単独probe状態がない。quality_passは逸脱回数だけなので途中abortでもtrueになり得る。firmware/PROGRESS.md:7の最終方位−2.28°は帰着2°で失敗し得るが通常品質枠0.08rad内。実ログの表示値は未確認。
推奨はARM受理/拒否、最後の適用seq、終了要求、中央Off確認、計測完了、品質を分け記録。解除できない一括FAILは避ける。中。ACK欠落、最後の帰着のみ枠外、STOP後の通信断で表示とbagを照合。

### C08 中　再編後の開始待ち・mission連携の試験不足
確認済み。S:194-214、L:107-129,247-310,336-343、M:152-155,188-205、test/test_ground_trial.py:338-367。Sはodom差50msまで通しstartを設定、Lは20ms以内までactiveにならず、その前はRUN期限判定に届かない。差30msが続けばReadyで待ち続け、解消後に起点を引き直す。missionではSとLが同じsessionを共有し、STOPを二つの購読で受ける。Mは校正後だけ状態を受け、初回holdを送ってから外部start待ち。hold適用確認とstartに同期点なし。実機での失敗は未確認。
推奨は開始時刻を軌道準備時に一度だけ決め、待ち理由とhold準備をMへ通知。固定sleepやRUN自動再試行は避ける。中。ground＋missionで実DDSの順序を変え、初回hold、早いstart、STOP、epoch変更、map失効を通す。

### C09 中　契約書と記録仕様のずれ
確認済み。docs/communication/ROS2_NODE_CONTRACT_V3.md:92-93,168,186,194,218-220、qos.py:19-38、B:86-141、T:124-126、tools/fullrate/capture.py:34-64。契約のBEST_EFFORT指令に対して実装はReliable。CentralState、TeleopInput、TrajectoryChunk、UpperGoal、ModeRequestのIDLが存在しても実配線は配列。IMUもSTATE。旧multiの記録異常中止（docs/testing/V3_MULTI_TRIAL.md:3）と標準sidecarの終了時検出は異なる。
推奨は実装表と将来IDLを分記し、収録欠損をその場で表示。QoSだけ切替えると互換性を壊す。小〜中。生成IDL有無両方で接続と記録再生、書込失敗時の通知を検査。

## 4. 未確認の懸念

- 実機の実効外形、初期設置誤差、実際の地図と初期値の投入方法、当日のFULL持続、USB・DDS遅延、制動距離、1.5m/s通し。過去ログのFULL比率を今回の停止確率へ換算できない。
- 手動cacheの50ms再送とACK遅延、単独probe待機中の未接続STOP後の復帰、MPCの現場計算時間。旧SILバイナリと実機版の同一性、現地のoverlay読込先は未照合。tools/linux/build_ros2_dev.sh:1-31はソース優先設定を表示する。

## 5. 初心者向けに図や例で説明するとよい点

1. 20msの読取り線の間に5msの押下を描き、イベントと現在状態の差を示す。
2. 時刻0で40〜100msの軌道を予約、40msでRUN、60msから出発。中央は5ms刻みで追従する。
3. 2.82m先の1°ずれは約49mm。半径400mmの円と壁余裕81mmを重ね、初回アンカーと絶対目標の差を示す。
4. 5往復目まで到達、位置16.7mm、方位−2.28°なら距離合格・方位枠外。帰着、計測合否、電源Offを別々に描く。
