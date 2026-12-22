# Project progress アーカイブ（2026-11）

## 2026-11-30 開幕4球のPhysX統合試験

- Red11の遠回りを再確認。現行の回収姿勢へ直行するとCAD包絡がRed11とRed12に重なり、保持後の直帰でもRed12に重なる。Red10投入姿勢からの直接回収は逆運動学上R約345 mmでシム上限305 mmを超える。現行は往復各0.980 m。同じ停車姿勢で既存の短縮候補は往路0.937 m・復路0.836 mが退避後の実ログ位置でCAD照合を通過。候補の11区間は統合PhysX未実施。
- 2 ms刻みの同一ステージでRed01〜03・05〜07を退避し、04の南側を回り込んで04→09→10→11を連続収納。Red08・12〜15の記録上の最大移動はすべて0 mm。足回り95区間とアーム24区間のCAD照合を通過し、最後のアーム退避時も4球を確認した。
- 退避は箱形車体の接触、後半は計画軌道・吸着中の球追従・解放後の物理接触で検証。曲線経路は09の静止判定が12秒以内に成立せず、通し試験には確認済みの区分直線経路を採用した。[動画・試験結果](output/sim-review/README.md#開幕4球のphysx統合試験2026-11-30)
- 区分直線の2回で全4球を収納し、位置ログのSHA-256が一致。既存のシム用Pythonテスト18件と上半身のホスト経路試験も通過した。
- 次は、足回りとアームの実機追従を入れて、かご縁で約5.4 mmだった投入の余裕を照合する。

## 2026-11-30 作業候補とオフライン検証

- Isaac Sim用のPython環境で自己位置推定・球検出14件とF405ログ解析32件がPASS。夜間直進試験とレビューの次回タイマーは12月1日00:00・00:05 JST。
- 開幕4球は、押し出し後の配置を使った足回り経路の幾何確認まで。次は同一PhysXステージで、確定順の回収・投入を接触込みで検証する。自己位置推定の実機側はLiDAR取付変換とF405との時刻対応の確認が次の作業。

## 2026-11-29 LiDAR＋F405の自己位置推定

- F405の連続オドメトリを予測に使い、LiDARと既知地図の照合で `map_T_odom` を更新する共通coreを追加。F405 CAN v2のデコード結果とROS LaserScanをSI入力へ変換するアダプターを作成。走査中の動き、平行壁、遅着・欠測・F405の世代変更をテストした。
- 既存PhysX往復ログ2,366姿勢で、模擬F405のドリフトとスキャンの60 ms遅延を入れて比較。944スキャン採用、位置RMSE 61.8→0.44 mm、yaw RMSE 1.91→0.014°。地図と走査生成が同一なので、実機精度とは区別する。
- 次は実機のLiDAR取付変換とF405–LiDARの時計対応を確認し、両センサーの同期ログで同じcoreを検証する。[入出力と暫定条件](docs/control/LOCALIZATION_FEEDBACK_ARCHITECTURE.md#lidarとf405を使う自己位置推定の試作2026-11-29)

## 2026-11-26 30 mm EDFのボール吸着確認

- 24 Vの6ステップで30,000 rpm指令時のボール吸着を確認した。35,000 rpm指令でも終盤の推定平均34,978 rpmに到達した。[吸着・高速6ステップ試験記録](docs/testing/QF1611_SUCTION_BENCH_2026-11-26.md)
- 30,000 rpmの再運転では基板過熱保護が作動した。残りはFOCでの吸着再現、CANファームの実機確認、繰り返し時の熱評価。
- 外部冷却を追加した6ステップ試験では40,000 rpm指令で終盤の推定平均40,117 rpm、基板最高41 ℃。再運転でも吸着は良好だった。ESC基板に風を当てる導風ガイドを検討する。

## 2026-11-23 機体中心とLiDARのTF資料

- 2026-10-28の全体URDFから操舵軸3点のXY平均を求め、機体中心と `base_link` の関係を[TF資料](docs/control/ROBOT_TRANSFORMS.md)に記録した。
- ユーザー確認のLiDAR下降量14 mmと筐体底面地上高25 mmを反映した。旧CAD原点を筐体底面とする設計値は地上約24.8 mm。
- 次は移設後のスキャンフレームのXYと向きを確認し、固定TFを設定する。

## 2026-11-18 600mm定規の簡易確認・治具評価の区切り（最新）

- 手動定規試験は配線長の都合で1m→600mmへ変更。ユーザー申告は「測定はかなり雑」。開始/到達のメッセージ時点をそのまま差し引くと到達後の動きが混在したため、移動前3〜6秒と移動後15〜21秒の低速/停止区間の中央値を事後比較した。到達後の具体的操作・物理基準との同時性は未確認で、正式校正に使わない。
- 暫定値: 左J6=610.04mm、右J5=609.74mm、推定前進609.64mm（600mmに対し+9.64mm/+1.61%）、横15.90mm、yaw変化+.968deg。左右輪差約.30mm。距離換算が概ね合う単発の簡易確認として保存し、+1.6%をセンサー固有尺度誤差と断定しない。公開要約`published/results/ruler-600mm-informal.json`、原本`raw/ruler-600mm-01/`（Git外）。以前の273mmはメッセージ時点までの後続動作を含む値で、600mm直進の評価値として採用しない。
- **今回の判断:** スイング治具と粗い定規確認で初期評価は区切る。現場での取付寸法探索・専用直線治具の新設を次工程の条件にしない。バネ/名目輪尺度は据え置き、測定に合わせた係数を焼き込まない。実験済み版dev.8/config5/4d284207を維持。
- **次のMVP:** URDF付きモニター（F405poseで機体、rawcountで輪回転、輪のみ/融合比較、時刻/validity/欠測表示、ログ再生）と中央G474の出力禁止受信。サス上下変位は未計測なので実際の跳ねの再現アニメとはしない。中央受信はboot/frame/config/連番/age/invalid処理まで確認してから位置制御へ接続。URDF/中央受信の実装は未着手。
- 正式な直進/斜行/旋回・繰返し・長距離ドリフトは実車が動く段階で走行試験と兼ねる。自由走行25mm目標は未検証。今回のドキュメント更新でファーム/実機操作なし。

## 2026-11-18 実験済みファーム・選定証跡をGit公開

- ユーザー依頼でF405 dev.8/config5/4d284207のソース・portable HEX/BIN・CAN仕様・受信表示・実験/解析ツールをコミット対象に選定。CURRENTのodometry参照を更新。画像は実験済み元バイトを保持しSHA256照合、ELF/MAP/Flash退避/個体原点は公開しない。
- 選定12系列の672ファイルをpublished/selected-logs.zipへ（約14.2MB）、実CAN区間をcan-evidence.zipへ（約4.9MB）。records.bin/CSVは元バイト同一、JSONから個体ST-Link IDを除き私有パスを相対化、元/公開hashをmanifestに記録。全元ログはローカルrawに保持。取付/未接続失敗系列は除外、r90g3固定bias driftは原因比較の診断として残す。
- 新規展開先でr45c1の実CAN比較を再実行し、全trial/static指標が公開集計と一致。ARM全build PASS、Python45test PASS。実機制御ツールはST-Link serialを--serial/環境変数入力へ変更し個体IDを固定しない。
- 治具での取り付け探索はここで区切り、バネ/尺度補正は据え置く。今後は中央G474受信・URDFモニター・実車並進評価へ進む。ユーザーが手動1m定規試験を開始予定、raw/ruler-1m-01/start.jsonに受信基準を保存済み。物理開始との同時性未確認、終点合図未受領で、本公開の精度結果には算入しない。モーター操作なし。

## 2026-11-18 0°通過の連続90°スイングr45c1完了（最新）

- user指定で原点停止を廃止し、低速で−45°へ→−45↔＋45を4横断→低速原点復帰。端で滑らかに減速反転、0°と端のdwellなし。profile continuous-sweep追加、旧profile維持。1.25rad/s/4rad/s²の定速区間は1横断約0.766s（約38点@50Hz）。native32tests PASS。manifest`config/experiment-conditions-continuous45-config5.json`。
- r45c1はS0(20s)、QC0.5rad/s1、C10 1rad/s3、C125 1.25rad/s3、S1(30s)すべて完了。RAM全missed0。F405はdev.8/4d284207/config5のまま、今回Flash変更なし。最終`raw/motor-home-r45c1final/stop-readback.json`原点誤差0deg、OFF/current0A/gain30/5/.02、回転ジョブ終了。
- 実配信融合pose対motor角のyawRMS平均:1rad/s融合.538deg/輪1.190deg、1.25rad/s融合.643deg/輪1.059deg。仮定治具軌跡に対する位置RMS平均14.74mm→22.56mm（1.25の各試行17.08..25.91mm）。時間合わせ/名目geometry条件付きで自由走行25mm目標達成の証明ではない。繰返し距離と時間が旧profileより長いので、前結果との差を速度だけの効果にしない。結果`processed/live-r45c1-final/`、集計`processed/continuous45-result-summary.json`。
- 高速域（gyro速度>指令80%）の100ms窓は1rad/s163窓/1.25rad/s121窓。全3輪とも予測の75%未満応答0。上下方向の11sampleSG差分RMS平均は約1.32→1.70m/s²（約28%増）。50Hzの帯域/alias/剛体加速度/tilt混在を明記し、浮きなしの証明にはしない。目視「目立つ跳ねなし」は直前r45h1でのuser回答、r45c1の直接観察報告とは混同しない。バネ交換を裏付ける証拠は現状不足。詳細`processed/contact-r45c1-fast-final/`。
- S1約30s yaw変化+.009deg、位置変化0/全輪count0。残りは輪尺度/配置/横輪応答と50Hzgyro位相の切分け。いきなりバネや輪係数を変更せず、定速/加減速/反転別残差、往復による系統誤差を評価する。GUIログ`.local/firmware/can-view/gyro-config5-live-01/`は稼働継続。
- ユーザーのURDF状態推定アニメ案を今後候補として記録: CANposeで機体、rawcountsで輪回転、wheel/gyro/RS02比較とvalidityを表示。サス上下は未計測なので実変位アニメとはしない。今回の実験評価を先行、URDF実装は未着手。

## 2026-11-18 高速試験範囲を±45°へ縮小（最新指定）

ユーザー「左右45°じゃたりん？ あんま配線に無理させたくない」により、次の高速試験は±45°を採用し、±60°高速案を撤回。1.25rad/s・4rad/s²は到達可能、定速約0.137s/約7点@50Hz。1.5rad/sは同じ加速度では到達不可（理想上限sqrt2 rad/s）。定常振動の十分な検証とはせず、反復してカウント不足/gyro・motor残差/目視を比較。計画processed/high-speed45-plan.json。今回モーター操作なし、前回clearance60終了時OFF0A。cascadeの新stage/guard実装と検証は未実施。

## 2026-11-18 r90g4全16動作完了・config5配備・±60°低速確認完了（最優先）

- **現F405: odom-swing-0.1.0-dev.8 / 4d284207 / config5。** 受理済みbias平均履歴を動作またぎで保持（未完了静止窓のみ破棄）。Kahan積算、HEALTH bit契約、atomic IMU反映、gyro飽和fault、静止yaw保持・窓bias更新・rawCANは維持。Flash16096B/16KiB、-Os/-flto。native自己test/遠方積算/100s静止温度ランプ後低速解除/長静止→動作→短停止のbias履歴/28ログreplay/ARM build PASS。実機boot56/selftest0/fusionfault0、画像一致・sector1..10不変。証拠`.local/firmware/tests/odom-gyro-config5-2026-11-18/`、個体現版`.local/firmware/deployments/odom-gyro-config5-2026-11-18/current.json`。CAN6stream受信、10秒smokeはqualitygap2/assembly2（MCUdrop0）ありstrict無欠落とはしない。portable CURRENT未変更。
- **config4/dev.7 r90g4は16動作＋S0/S1完了。** Q1、B0.2/F1 0.3/H05 0.5/H075 0.75/H10 1.0rad/s各3。RAM全missed0。実CAN pose対motor角の平均RMS(deg)は融合/wheel: .2=.461/.519、.3=.333/.683、.5=.183/.605、.75=.344/.406、1.0=.290/.385。条件付き位置RMSは速度別1.62..4.29mmで自由走行精度の証明ではない。信号時刻合わせ、50Hz ZOH/alias、少数CANgapが残る。最終解析`processed/live-r90g4-final/`、`yaw-comparison.png`。S0 drift−.003deg/60s、position0。config3旧値−.61deg/60sから改善。元bias履歴resetの弱点はconfig5で修正したため版間の結果を混同しない。
- Claude再確認でA1/A2/B3/B4/C3の修正を確認、C1追加指摘に基づきconfig5履歴保持。詳細`processed/claude-gyro-config3-review-20261118.md`とdisposition。実機/ARMbuildはClaudeに禁止、source/集計だけレビュー。A3=50Hz取得の遅れ/aliasは未解決。
- ユーザーが1rad/s超でのオムニ跳ねとバネ変更を検討。まず速度/加速度を切分ける方針。±25degでは1.25rad/sに約6rad/s2必要なので、±60degなら同じ4rad/s2で1.25rad/s定速約.347秒を確保できる。`processed/clearance60-speed-plan.json`は計画のみ。輪接地不良をカウント不足・motor/gyro残差・IMU振動・目視で比較し、ログだけで浮き断定/即バネ変更しない。50Hzで高周波接触振動を完全評価できない。
- **ユーザー明示「一旦低速でその範囲をみたい」→±60°低速確認を実行済み。** config5 r90g5はS0取得後STOPでQ1前に終了（残り未実施、全RAM回収）。`robstride_swing.py --clearance-scan`を追加し、savedzero/CSP/最大60deg/guard62deg/速度<=.1/加速度<=.1/current<=2A/最長180sに限定、通常30deg capは維持。今回は1.5A/.1rad/s、0→+60→0→−60→0、約86秒。CANとmotor記録、RAM単一captureの範囲外であることを明記。結果`raw/motor-clearance60-01/`と`processed/clearance60-result.json`。sequence完走、最終原点−.031187deg、OFF/current0A/gain30/5/.02確認。回転ジョブなし。
- **次の入力待ち:** user目視の接触/配線/接地確認をasync質問済み。回答前に高速±60degへ進まない。問題なしならまず1.25rad/s/4rad/s2の新stage/controller guard/manifestを設計・テストし、低速広角→1.0比較→1.25少数から段階取得。既存cascadeは25deg/1.0rad/sまでなので上限だけ無条件変更しない。現在GUIログ`.local/firmware/can-view/gyro-config5-live-01/`（通常整数raw10Hz）、STOPはclearance preflightへ退避済み、物理モーターOFF。腕/機体左右は既存記録、治具数値座標の符号不整合はconditionalのまま。

## 2026-11-18 config4/dev.7配備・段階試験r90g4実行中（最新）

- 現F405は**odom-swing-0.1.0-dev.7 / 48f546bc / config4**。静止輪情報でyaw保持＋bias更新、複数静止窓平均（最大15）、Kahan pose積算、HEALTH bit契約修正、IMU全値検証後反映、gyro raw飽和faultを追加。センサーtarget-Os/-flto、Flash16104B/16KiB。Cテスト（遠方積算・100s静止温度ランプ後低速解除含む）・28動作replay・ARM build PASS。現在buildを変更するとRAM fetch guardが変わるので**試験中にARMビルドしない**。
- 旧config3全Flash退避、新画像読戻し一致、sector1..10不変、boot55/selftest0/fusionready/fault0。証拠`.local/firmware/tests/odom-gyro-config4-2026-11-18/`、個体現版`.local/firmware/deployments/odom-gyro-config4-2026-11-18/current.json`。portable CURRENTは未変更。rawkind7を含む生値CAN保持。
- 静止60sで配信x/y/yaw全range0。通常raw10Hzの10sで6stream gap/CRC0。診断raw50Hz60sは組立失効7/posegap3があり無欠落とはしない。MCUdrop/fault/rejected0。動作GUIは通常raw10Hzで`.local/firmware/can-view/gyro-config4-live-01/`へ保存。
- ユーザー再開指示に基づきSTOPをpreflight-r90g4へ退避。manifest`config/experiment-conditions-angle90-gyro-config4-20261118.json`でS0/Q1/B3/F1(0.3)3/H05(0.5)3/H075(0.75)3/H10(1.0)3/S1を実行中。session50730。現時点S0/Q1/B3完了、F1に進行。S0全輪count0、yaw−0.003deg/60s、位置変化0。途中結果`processed/live-r90g4-baseline-01/`はF405実配信poseと実測motor比較（信号時刻合わせ、未校正geometry条件付き）。B融合yawRMS0.41..0.55deg、wheel0.48..0.55deg。CAN少数gapは記録し、RAM生ログ別保持。
- Claude指摘対応`processed/claude-review-disposition-20261118.md`。限定再レビューをTandem `local:swing-review-20261118`へ送信、cursor2387006（その後pollのcursorを優先）。READ-ONLY、実機/ARMbuild禁止。50Hz gyroのZOH遅れ/aliasは未解決として速度試験で評価。次は全試験完了→OFF/帰零確認→`analysis/evaluate_live_fusion.py`で最終比較→HANDOFF更新。処理中の停止指示が来たらraw/STOP_REQUESTEDを作り回収/OFF確認。

## 2026-11-18 F405融合config3実機化／静止ドリフト対策config4は書込み前（最優先）

- ユーザー確定: 機体状態推定はF405内→CAN、中央G474制御、miniPC表示/外部定位。生値配信を保持。左J6/右J5は機体を真上から前方に向いた定義。治具の元数値座標は符号不整合があり位置比較はconditional。
- **配備中は odom-swing-0.1.0-dev.5 / e734a566 / config3。** gyro yaw causal ZOH＋輪並進を1kHz、同じyawをJ4補正/SE2へ使用。bias確定前invalid、gyro age>50ms等でfaultラッチ。rawcount50Hz、未補正SI IMU50Hz、整数raw kind7/0x364は通常10Hz/OD2 flags3で診断50Hz。時刻/boot/config/連番/CRCを維持。通常帯域計画48.8%、診断56.48%。Flash16364B/16KiB。実機selftest0/fusion ready/fault0、画像一致・sector1..10保持、CAN6種類の通常/診断10秒各gap/CRC0。証拠`.local/firmware/tests/odom-gyro-config3-2026-11-18/`。dev.4のNOCP(main prologue vpush)はstartupでFPUをCより先に有効化してdev.5で修正、失敗ログも保持。
- r90g3: 新FWでS0/Q1/B3完走、F1-01はソフトウェア診断STOPで中断、残りF1/H05/H075/H10/S1未実施。全raw回収。最終`raw/motor-r90g3-F1-01/stop-readback.json`: mode0/current0A、原点−5.057964deg、gain30/5/.02。帰零なし。STOP_REQUESTED維持、matrix終了。
- **ユーザーが静止ドリフトを指摘。** S0は全輪count変化0なのに60秒でyaw−0.61deg/位置約2.1mm。固定bias .412014deg/s対し実測静止平均 .402100deg/s。`processed/drift-r90g3-S0.json`。wheel yawは診断比較のみでgyroへ戻していなかった。輪尺度未校正なので動作中の固定blendは採用せず、静止輪情報をbias/ZARUへ使用する修正を作成。
- **未配備候補 odom-swing-0.1.0-dev.6 / 608bcf7f / config4。** 100sample非重複の静止窓で連続bias更新、取得後はgyro-bias差0.2deg/s超の窓を拒否。静止成立中はyaw増分0をJ4補正にも使用。候補原点から各輪±2count超で1kHz静止解除。quality bit4=静止、diag46も表示、stationary_samplesは窓内0..99。全輪滑りの極低速回転との識別は外部基準なしでは不可能。yawを過去値へ戻す処理なし。センサーtargetだけ-Osへ変更してbuild hashに記録、Flash16320B/16KiB・RAM110200B/128KiB。native自己test、analytic twist、100秒thermal bias rampで静止yaw/位置0＋続く.01rad/s解除、28ログreplay、ARM all build、host codec6/experiment30test PASS。候補`output/firmware/releases/odom-swing-0.1.0-dev.6/`。**まだ書込み/実機検証なし。**
- GUI sourceは推定/補正gyro/独立wheel-only100msの3曲線へ更新したが、稼働中GUIは旧版。稼働記録`.local/firmware/can-view/gyro-config3-live-01/`、PID10540 parent（child未再確認）、CUA window16979104。最後のCUA呼出しは『physical Escapeでuser停止、同turnでCUA続行禁止』を返した。画面を閉じる処理は未実施。モーターは上記OFFのまま。再開時は実機状態/プロセス/STOPを確認し、旧liveを保存終了→配備版Flash退避→config4の対象/画像照合・書込み・自己test/CAN/静止ドリフト→新tagでS0/Q1/B3/F1/H05/H075/H10/S1を実行。manifest`config/experiment-conditions-angle90-gyro-config3-20261118.json`はe734a566指定なので**config4用に別版を作成しbuild guard更新が必要**。matrixはrequired_sensor_buildを動作前と各fetch後に照合する実装を追加済み。
- Claude独立レビューはユーザー明示依頼によりTandem既存session `local:swing-review-20261118`へ送信済み。READ-ONLY/source変更/ARM build/実機操作禁止、報告だけ`processed/claude-gyro-config3-review-20261118.md`へ許可。config4変更も追加通知済み。最後のcursor2090994、最後の確認では処理中。ポーリングは空text＋cursor、依頼を再送しない。生ログをAIへ読ませずソース/集計だけ指定。実機操作とレビューは分離。

> **Claude報告到着（19:55）:** `processed/claude-gyro-config3-review-20261118.md`を読取確認。原点付近の低速スイングを止める致命傷なし。一方、中央位置制御前に(1)float32の1kHz pose積算で遠方/累積yawの低速誤差、(2)HEALTHのstatus/error bitがDATA_MODELのencoder/IMU意味と不整合、を修正すべき。ほか50Hz ZOH/alias、IMU失敗時の部分バッファ、gyro飽和、bias窓更新のノイズを指摘。config4の静止ZARUと同じyawのJ4補正、viewer輪比較は妥当と評価。**config4書込み前にレビュー指摘の重要項目を照合・修正する。** C4の「初回bias確定後さらに2秒必要」は実装と一致するか要再確認（現コードはbias確定とstationary_validを同時セット）。

## 2026-11-18 J5復帰・90°r90d完了／機体左右をユーザー確認（最優先）

- **ユーザー明示定義:** 機体を真上から見て前方を向くと左=J6、右=J5。正本`docs/control/ODOMETRY_GEOMETRY.md`と確定事項へ追記。治具の内外とは別定義。r90d-Q1のcount幅J5=2887/J6=1720から観測上は右J5が外側、左J6が内側。前の90°治具記録の内外/向きが逆だった可能性があり、元の数値座標の実測確認は未了。
- **再取得完了:** ユーザーの手離し・再開OK後、r90dでS0 60s/Q1±5°/B±25°3回/S1 60s。全motion完走、全capture missed0。S0/S1のcount幅は1/1/0と1/0/0。BのJ5幅14803〜14811、J6幅8727〜8737で全3輪応答あり。100ms診断のB活動279窓で各輪低応答0（低応答の定義は期待比25%未満、精度校正の合格ではない）。
- **条件付き比較:** 新geometry`config/fixture-geometry-angle90-response-frame-20261118.json`はQ1から離散的な内外/向きを推定した別版、寸法100/380/220mmはfitせず維持。raw/batchの元geometryは改変しない。B3を固定モデルで評価し、yaw RMS平均はwheel-only0.4969deg、gyro角＋輪並進0.3457deg。条件付き位置RMSは2.033→1.292mm。各輪の換算角RMS平均J5約0.178deg/J6約0.297deg。自由走行25mm精度の証明ではなく、同期も信号合わせに依存。結果`processed/angle90-r90d-conditional-v1/results.json`、図`B-comparison.png`、再現`analysis/evaluate_angle90.py`。元配置のBで選択したモデル/尺度は凍結、新90°データでfitしない。
- **終了状態:** 正常終了後に保存原点へ帰零、最終誤差−0.002838deg、DISABLE mode0/current0A、gain30/5/.02復元。根拠`raw/motor-home-r90dfinal/stop-readback.json`。回転ジョブ終了。F405は4f4de930/config2、wheel-onlyのまま、今回Flash変更なし。r90a/b/cは診断専用として除外フラグを維持。
- **次:** 治具数値座標の向きを照合し、gyro角＋輪並進を第一候補に融合設計を具体化。固定blendが常に良いとは扱わず、静止bias/欠測/再起動/qualityと姿勢・横輪レバー補正を一貫して扱う。中央G474移植・位置閉ループは未実装。

## 2026-11-18 90°再試験・J5接続をCANで確認（最新）

- r90aはオムニ取付ミス、r90bはJ5未接続（ユーザー確認）で診断専用。各batchにevaluation-status.jsonを保存し、融合replayで正常評価への混入を拒否。r90bはQ1/B3を完走、J5全動作count変化0。固定モデルreplay結果は診断専用で、補正やファームへ反映なし。
- 接続済みとの申告後のr90cはS0/Q1/B-01完了、Q1でJ4=805/J5=1/J6=1760countの幅。J5がなお無応答だったため追加動作を停止。B-02はSTOPを検出しmotor出力開始前に拒否、MCU71点/missed0を保存。motorディレクトリ未作成によりbatch最後のverifyが失敗したが、別stop-r90c-j5-no-responseでDISABLE mode0/0A、原点−1.032007deg、gain30/5/.02を確認。帰零なし、ジョブ終了、STOPラッチ。
- その後ユーザー「きたっぽい」。既存CAN viewer decoded.jsonlで直近約2秒/100sample、J5count幅11411、最新age0.125秒を確認。J5通信復帰は確認できたが接地/正しい輪対応/幾何の合格ではない。J6実測投影は想定−380mmに対し約+224mmで、取付方向/輪対応は未確定。手回し後の手離し・再開確認待ち。
- r90c初期静止はJ4/J5/J6count幅6/1/4で厳密静止条件を満たさず、融合biasには使用しない。r90bは1/0/0で、解析に明示--static-count-range-limit 2を追加（既定0、配備FWの2count上限に合わせる）。gyroに応じた区間選別はしない。既存replay4test PASS。FWは4f4de930/config2・wheel-onlyのまま、Flash変更なし。
- CAN BODY viewerはPID38284/55672の稼働を今回ライブ確認。前の「viewerなし」は誤った状態記述として本節で訂正。次は完全な接続/手離し後、新tagで静止と低速を再取得して3輪応答・幾何を確認。融合ファーム化はその後。

## 2026-11-18 90°試験・オムニ取付ミス申告で明示停止（最優先）

- ユーザーの「一回とめて」によりr90a-B-02を中断。DISABLE読戻しmode0/current0 A、保存原点から−22.638924deg、gain30/5/.02復元。自動帰零なし。STOP_REQUESTED維持、試験プロセス終了確認。停止根拠`experiments/2026-11-19_swing/raw/motor-r90a-B-02/stop-readback.json`。
- r90aはS0/Q1/B-01完了、B-02中断（センサー726点/missed0）、残条件未実施。全て取り付け修正前の診断記録として保持し、正常取付の評価・融合の合否判定には使用しない。申告`raw/batch-r90a/incident-omni-mounting-error-stop.json`。具体的な取付ミス内容は未確認。
- F405は4f4de930/config2のまま、今回Flash変更なし。既存24動作のオフライン融合比較は`processed/fusion-replay-20261118-v1/`。Bだけで選択して独立21動作を評価した範囲ではgyro角度＋輪並進が第一候補（yaw RMS平均0.2505deg、wheel-only1.6794deg）。幾何仮定付き位置比較であり、自由走行25mm精度の証明ではない。融合ファームは未実装。
- 次はユーザーの取付修正・再開指示後、新tagで静止と低速確認から取り直す。J5/J6個別応答と固定済み融合候補を比較する。指示までは回転・帰零・STOP解除なし。過去の「GUI起動中」は最新確認ではなく、直近のプロセス確認ではviewerなし。

## 2026-11-18 高速寄りログ・F405更新・CAN機体状態表示（最新）

- **完了:** 取付変更後24動作セットを保存、0.5/0.75/1.0rad/s各3まで取得。基準は指令角でなく実測RobStride角。位相比較は開始時刻bracket内の信号合わせでハード同期ではない。全生ログ・非理想な応答を保持し25mm精度を認定しない。
- **実機:** F405 `odom-swing-0.1.0-dev.2`/4f4de930/config2へ更新、画像一致/selftest0/fault0/IMU47、50Hz静止250点missed0。旧Flash退避・他sector保持確認。RS02最終原点+.019845deg/OFF0A、回転ジョブなし。個体情報・backup `.local/firmware/tests/odom-swing-can-quality-2026-11-18/`。portable CURRENTは変更なし。
- **表示:** COM15 CANableで実受信、strict10秒で5kind全てgap/CRC/組立0。Windows低分解能monotonicによる誤失効をperf_counterへ修正し受信/描画を別process化。長時間liveには少数失効があり継続監視。機体x/y/θ/vx/vy/|v|/ωの数値・θ曲線を追加しGUI確認済み。起動中ログ`.local/firmware/can-view/quality-config2-live-body-01/`。終了は画面を閉じる。LiDAR/stashへ変更なし。
- **設計変更/次:** user中央MCUをG474へ変更。F405推定・中央G474位置/協調制御・mini PC外部定位の案を`docs/control/LOCALIZATION_FEEDBACK_ARCHITECTURE.md`へ記録。融合/中央移植/位置閉ループは未実装。左右輪軸と横輪中心の非一致は既存幾何式で扱える。最新入口`experiments/2026-11-19_swing/HANDOFF.md`。

## 2026-11-18 400mm IMU/ODOMログ取得・取り付けミス申告で明示停止（最新）

- **やったこと:** 400mm仮定配置でr400a静止60s/Q1±5deg、r400b Q2±15/Q3±25、r400c B5/E1を完走。輪の断続的な動作のユーザー観察で一度停止後、「止めずに機構特性として評価」の指示でr400dへ再開しE2セットを完走。その後ユーザーが取り付けミスを特定して明示停止、r400d-E-03を中断（r400c-E-02も先の停止による中断）。正常完走は動作11セット＋初期静止。全rawを保持し、修正前条件の診断資料とする。
- **現在:** 最終mode0/0A、gain30/5/.02、保存原点−10.940965deg。自動帰零なし、STOP_REQUESTEDラッチ、実行プロセス終了。中断MCU888点/missed0回収。具体的な取付ミス内容/修正は未確認、400mm系列を校正や機構固有性能の合格へ使わない。終了S1未実施。Flash書込みなし。入口`experiments/2026-11-19_swing/HANDOFF.md`。
- **解析/可視化準備:** r400a/b/c集計と`analysis/wheel_response.py`を追加。100ms窓でgyroが動いているのに輪countが小さい区間を診断（特にB04でJ6低応答43/94窓）。取付ミス判明により原因をローラー構造や一律尺度に確定しない。`tools/odom/`へ既存sensor-v2受信/CRC/世代/欠落監視と6panel CAN viewer候補を追加、codec4テストPASS。実CAN受信/GUIは未検証、環境`.local/firmware/can-viewer-venv/`。
- **次:** ユーザーの取付修正と再開指示後、原点/接地/干渉確認から新tagで再取得。今日のゴールはログ取得→CAN配信→CANable可視化→グラフ。現ロガーにも既存CAN配信があるため、その利用を先に検証し不要な全面改修を避ける。ユーザー指定によりログを先行しCANable接続/ファーム工程は後。LiDAR/COM14/stashへ変更なし。

## 2026-11-18 スイングHANDOFF再開・腕長400mm指定

- **最新指定を優先:** 直接の床投影測定は困難との回答後、ユーザー「今回は400mmとして進めて」。J4半径400mm＋既存相対配置を仮定し、全輪実測を開始条件から外す。未測定の取り付け誤差は残す。400mm新manifest（S0/Q1/Q2/Q3）と明示選択`--manifest`を追加しdry-run成功、既存matrixテスト3件PASS。旧480mm設定は保持、回転/停止ラッチ解除なし。未入力の実測JSON/`analysis/mount_geometry.py`は任意補助であり必須ではない。今後の実機確認は現在状態/原点/干渉の確認から。

- **追加方針（取り付け確認を先行）:** ユーザーが取り付け位置をもう少し確認してから試験開始すると指定。`SHORT_ARM_400_REVIEW.md`へ軸中心/各輪接地点X-Y/取付方向/接地とガタの実測手順を追記。全実測値は未受領。最終自己位置25mmは根拠未確定の希望値で、走行距離/外部補正間隔/判定条件は未定。まず配置の実測値と読み取り幅を記録し、予測輪変位への感度を評価してから新配置の低速試験へ進む。今回ハード操作なし。

- **やったこと:** HANDOFFから再開。腕長400mmを記録し、回転中心〜J4中心の定義確認と300mm→400mmの訂正を反映して別geometry計画版を作成。旧480mm試験19セットの角度幅比をB/E/V別に再集計し、400mmでの速度/加速度/50Hz収録点数を計算。詳細`experiments/2026-11-19_swing/SHORT_ARM_400_REVIEW.md`、再現script`analysis/short_arm_review.py`、結果`processed/short-arm-400-review-20261118.json`。
- **現在:** J4半径400mmはユーザー確認済み。改造後全輪座標は未実測。新geometryは実行用へ未接続、旧480mm raw/configは保持。B/Eとも横輪角度幅比約1.032・左右輪約.835・gyro約.989だが、時計同期/原因切分/校正は未了。モーター操作/Flash書込みなし、STOPラッチ維持。現在の実機状態は読戻ししていない。
- **次:** 全輪座標/原点/干渉を確認→旧データの時計対応/残差→400mm新配置の低速確認manifest設計。J4の4.273m/sを±25degへ収めると10.681rad/s/410.733rad/s²、加速区間2.04周期@50Hzとなり、旧matrix上限変更で実施しない。スイングの回頭評価と車輪の高速評価を分ける方向。別LiDAR/COM14/stashは変更なし。

## 2026-11-18 スイング試験の区切り・次回再開入口（最新）

- **まず読む:** `experiments/2026-11-19_swing/HANDOFF.md`。実機終了状態、19セットの索引、除外理由、コード/Flash/原点、次の作業を集約。ファーム側の最新詳細は`firmware/PROGRESS.md`。
- **やったこと:** RS02直接APIのカスケード＋F405 RAM記録を構築。±5/15/25deg、基準B5・独立E5、速度.1/.3rad/s各3で選定19セットを取得、全てMCU missed0。完走は理想駆動/校正合格ではなく、厳しい駆動品質目標の全項目PASSは0。生ログを保持。
- **現在:** 原点+.053866deg、motor OFF/current0A、gain30/5/.02復元。`experiments/2026-11-19_swing/raw/STOP_REQUESTED`をラッチ。高速試験未実施、加速度比較未完了。接触停止はユーザーが障害物と確認し除去後再試験完走。旧matrixをそのまま再開しない。
- **本番条件:** ユーザーの駆動輪68mm/1200rpm/機体半径270mmから周速度4.273m/s・純旋回の幾何上限15.824rad/s（151rpm）を算出。従来.1〜.3rad/sは初期低速確認に限定する。幾何上限への直ちの高速回転を要求していない。正本`HIGH_SPEED_REQUIREMENTS.md`。
- **次:** まず既存19セットの解析と試験仕様を見直す。追加指定は**治具剛性優先で腕を短くする方向（新長未定）**。短腕化後は全輪座標を再測定して新geometry版へ。旧480mm配置を書換えない。必要輪速度とgyro速度を分け、試験方式・計測周期・加減速/制動を具体化する。
- **保全:** commit/pushなし。元ローカル変更のstashを維持。別LiDAR作業/COM14/ログ状態へ本試験から変更しない。

## 2026-11-18 LiDARカゴ試験の区切り・再開入口

- **やったこと:** Windows/UTM-30LXで全1081点の表示/生ログ取得、前方180°表示、径240mm仮定の円フィットを実施。約1m配置→中心1027.8mm（時間内SD3.51mm、29/29支持）、約500mm配置→530.5mm（SD1.98mm、28/28支持）。参照距離へ寄せる調整なし。
- **現在の状態:** 静止カゴの粗位置を把握できることをユーザーと確認。走査断面の実径/傾き/中心距離の独立精測が未了で、約+30mmを校正値にはしない。円/中心のライブoverlayはソース実装済み・再起動表示検証未了。旧viewerの記録継続は停止確認していない。ファーム/RobStride動作の変更なし。
- **保存先:** 正本まとめ`docs/software/HOKUYO_LIDAR_SETUP.md`先頭。再現ソース`tools/lidar/`。生データ/解析/推定図はGit外`.local/lidar/`。1m/500mm条件の独立snapshotは同文書に索引。
- **次の作業:** 本筋はRobStrideデバッグ→ODOM–IMU移動量評価。LiDAR粗位置→ODOM/IMU移動追跡→上面カメラ最終合わせは構成候補で、実走統合は未検証。LiDAR再開時は走査高さの径と中心距離を実測して比較する。壁直線fit/既知マップ照合は将来候補として記録、今回は広げない。

## 2026-11-18 リモート更新の取り込み

### やったこと
- origin/mainをfetchし、mainをe7f6c37から6c3edbeへfast-forward更新した。
### 現在の状態
- 更新前のローカル変更はstash（codex-before-pull-2026-11-18）へ保存。復元時に4文書で競合したため、追跡済みファイルはリモート版とし、元の変更はstashに保持。未追跡4ファイルは作業フォルダへ復元済み。
### 次の作業
- ローカル変更が必要な場合、stashとの差分を確認して最新仕様へ個別に統合する。


## 2026-11-05 mini PC開発向けGit引継ぎ保存（最新）
- ユーザーがmini PC上でロボットへ接続してファーム開発を続けるため、ソース/USB・CANツール/通信仕様と検証済みportable HEX/BINをGit保存対象に整理。入口`docs/software/MINIPC_FIRMWARE_HANDOFF.md`、版一覧`firmware/releases/CURRENT.json`、役割別manifest/SHA256SUMS。sourceと元の検証済みbinaryを区別する。
- `.local/firmware/`の個体原点・全Flash退避・生ログ、build/venv、ELF/MAPと元の大量outputはGitへ含めない。現在Windows上の未commit基板/CAD変更は別作業として保持。GitHubに先行していた機構CAD commit3f98090とPROGRESS追記を保存側で引継ぐ。
- 次の端末ではmainをpullしAGENTS/両PROGRESS/引継ぎを読んで、出力禁止monitorで4基板を再確認。通信修正までの到達点は次節。miniPC DualSense入力adapter/本番session・運転許可統合は未実装で、初回から走行可能とはしない。

## 2026-11-05 CAN3欠落の原因修正・3枚同時通信PASS（最新）
- 原因は駆動G474の共有FDCAN1にもbench用DAR=1（自動再送禁止）が残っていたこと。正常な仲裁負けでSTATEが再送されず欠落。61Ωの終端抵抗値は正常で、CANableとの同時受信も共通欠落を確認。ID3だけ修正するA/Bで欠落0・旧ID2に欠落が残り、設定変更の効果を確認した。
- 駆動ID1/2/3を**0.3.0-dev.3/build189f01a4**へ統一。中央向けFDのみ再送ON、C620 bench再送OFF維持、INFO/bootのTX枠満杯時再試行を追加。制御/設定12sourceは旧版とhash一致。3枚とも全Flash退避・画像読戻し一致・原点/boot page保持・selftest/fault0・出力OFF/電流指令0。
- 同じTeensy **central-usb-monitor0.1.0-dev.4/build28efc1a1**で最終約1分: 駆動STATE合計**35,248件、3枚とも欠落/失効/拒否0**。ODOM pose欠落/組立error0、5kind fresh、USB実機13群PASS、中央overrun/TX失敗/USBdrop0。駆動CAN3 FD1M/2M、ODOMは今回user指定CAN2 Classic1M。回転/走行/本番運転許可は未実施。
- 原因/比較/修正の詳細`docs/communication/CAN3_RETRANSMISSION_FIX_2026-11-05.md`。raw/backup `.local/firmware/tests/drive-can-retry-2026-11-05/`、個体current `.local/firmware/deployments/drive-can-retry-2026-11-05/`。同定用保存先へ50Hz SI snapshot CSV11,796行とmetadataも追加（通信検証ログ、モーター同定ではない）。
- 次: mini PC DualSense→USB入力adapter、本番の中央operation_controller/駆動v2 session統合。今回のUSB入力は診断probeで、Teensy電源許可LOW固定。最大foreground受信時刻間隔35msがあり、IRQ時刻/専用制御周期を用いる本番30ms監視は別検証。以下の「CAN3未解決」「全3枚dev.1」は履歴で、本節を優先。

## 2026-11-05 CAN3終端61Ωをユーザー実測・抵抗値正常（追記）
- ユーザーがCANH–CANL間61Ωと報告。約60Ωの狙いと一致し、終端不足/過多を原因とする前提を外す。CAN3フレーム欠落自体はまだ未解決。次はCANable listen-onlyとTeensyの同時受信比較で、線上/送信側か中央受信側かを切分。最後の確認時モーター電源OFF、回転指令なし。

## 2026-11-05 Teensy USB/CAN初版書込み・CAN3欠落を調査中（最新）
- Teensy4.1に出力禁止USB/CAN monitorを実装・build・書込み。現版`central-usb-monitor-0.1.0-dev.4`/build28efc1a1、COM10。GPIO2/8 LOW固定、CAN送信は診断購読のみ、回転/電源ON要求なし。本番RC運転は未実装。
- ユーザー指定でODOMは今回CAN2のまま試験、本番設計のCAN1とは区別。駆動3枚はCAN3 FD1M/2M。USB不正JSON/分割/型/再送/token/150ms期限/開始拒否など13群の実機試験がdev2/dev3で成功。ODOMの分割受信を割込みring化し、dev3の55秒＋40秒でpose欠落/組立error0。
- **未解決はCAN3の駆動2/3フレーム欠落。終端異常が原因と確定したわけではない。** dev4計測は駆動1 gap0/最大6ms、駆動2に作成済み22frame欠落/最大79ms、駆動3に作成済み91frame欠落/最大391ms。失効後の後着は意図したラッチで拒否。受信の復活を安全条件の復活へ見せない。
- 終端設定/抵抗の実測値はまだ未報告、ユーザーが確認中。CAN ECR0は取得時点の値で、期間全体の物理層error0の証明ではない。受信キューの最大占有・送信タイミングも未切分。全4基板安定通信PASS/走行可能とはしない。
- 保存: `.local/firmware/tests/central-usb-monitor-2026-11-04/`、個体current `.local/firmware/deployments/central-usb-monitor-2026-11-04/`、候補版成果物`output/firmware/releases/central-usb-monitor-0.1.0-dev.{1,2,3,4}/`。仕様`docs/communication/TEENSY_USB_MONITOR_V1.md`、ホストツール`tools/usb/teensy_monitor.py`。次は終端結果の照合/キュー・送信の計測→CAN3安定確認→miniPC DualSense入力adapter。本番許可/駆動v2統合はさらに後。

## 2026-11-04 Teensy USB認識・mini PC直結操作の仕様整理（最新）
- Teensy 4.1はHID bootloader USB16C0:0478で認識。USBから他基板へ給電しているとユーザー申告。今回Teensyへはまだ書込みなし。
- ユーザー指定: mini PCに接続したDualSenseから、mini PC–Teensyシリアルでラジコン操作。USB CDCを操作経路に採用し、旧ESP32/Wi-Fi/CAN2必須経路を履歴へ。役割はmini PC=入力/機体速度要求、Teensy=3輪IK/軌道/運転許可、駆動=局所制御を維持。
- 将来の自律走行/Simにも同じ機体速度要求とcoreを使う実装案`docs/communication/MINIPC_USB_CONTROL_V1.md`を保存。JSON Lines・入力50Hz・状態50Hz・購読診断は提案段階でcodec未実装。既存Options/○/R1、中立保持/150ms途絶/再接続契約を引継ぐ。
- 次: USB wireの上限/型/版/sessionを固定してcodec/operation_controller試験→出力OFFのTeensy USB受信/応答→中央↔駆動の本番v2接続。現在の駆動3枚0.3.0-dev.1はbench版、本番運転通信は未完成。

## 2026-11-04 ID3も原点保存・制御版統一完了（最新）
- ID3へ原点ジグ/AMT22接続、初回DIP読戻し4で書込みを中止。ユーザーがSW3を1/2ON・3OFFへ変更後、DIP3を再読取りして続行。LED版全Flash退避→出力禁止commissionで原点保存/重複拒否→ID1/ID2同一`drive-closed-0.3.0-dev.1`/buildf9d6f57dを書込み。画像読戻し完全一致・原点page/CRC保持・再起動後ジグ0degを確認。
- ID3 selftest0/fault0/boot2、CAN STATE787/DIAG198、欠落/復号error0、出力OFF・電流指令0。ジグ装着中、START/回転試験なし。最新個体記録上は駆動3枚とも同じ制御版。ただしID2/3モーター試験と3輪同時試験は未実施。
- ID3個体証拠`.local/firmware/tests/drive-id3-control-2026-11-04/`、台帳`.local/firmware/deployments/drive-id3-control-2026-11-04/`、3枚の記録索引`.local/firmware/deployments/drive-control-current-2026-11-04.json`、要約`output/firmware/tests/drive-id3-control-2026-11-04/REPORT.md`。最終ST-LinkはID3、CANable COM11。次は保存済み中央/ラジコン統合、追加基板のモーター試験は別工程。

## 2026-11-04 駆動ID2へID1同一制御版・原点保存完了（最新）
- ユーザーがID1と同じ制御版0.3.0-dev.1を指定。最初のID3という呼称は、DIP読戻し2を報告後にユーザーが「2だった」と訂正。**今回の原点保存・制御書込み対象はID2**、ID3へ制御版を書いた扱いにはしない。
- 原点ジグ装着、出力禁止commissionで原点保存/重複拒否を確認後、ID1と同一release/buildf9d6f57dをID2へ書込み。全Flash退避・画像完全一致・原点page保持/CRC・再起動後ジグ0deg保持、DIP2/selftest0/fault0/boot3を確認。CAN STATE798/DIAG200、欠落/復号error0。出力OFF/電流指令0、START・回転試験なし。ジグ装着のまま。
- 個体記録`.local/firmware/deployments/drive-id2-control-2026-11-04/`、raw/Flash`.local/firmware/tests/drive-id2-control-2026-11-04/`、要約`output/firmware/tests/drive-id2-control-2026-11-04/REPORT.md`。CANable COM11使用。SWD単独保存経路の追加は未実装、既存CAN経路を使用。ID2モーターfeedbackは未取得で停止rpm実測の主張はしない。

## 2026-11-04 追加駆動2枚・書込み/起動/LED動作確認完了（最新）
- ユーザー呼称ID3→ID2の順で、STM32G474/512KiB認識・全Flash退避・LED専用ファーム書込み・停止読戻し一致・CPU Fault0を確認。両方ともユーザーがRUN正常点滅/ERR消灯を目視確認し、今回の動確完了。現Flashは両方`drive-led-0.1.0-dev.2`/build46f0c7b3（RUN 200ms ON/800ms OFF、COMM/ERR LOW）。
- ID3で発見したERR点灯は最小blinkのPB11未初期化を修正して解消。修正版をID2にも使用。導通テスター実測値は未報告、DIPのID・CAN・センサー・モーターは今回未検証。モーター等未接続というユーザー指定の範囲を維持。
- 2枚の個体結果/Flash backupは`.local/firmware/tests/drive-id{2,3}-initial-2026-11-04/`、版付き成果物`output/firmware/releases/drive-led-0.1.0-dev.2/`、要約`output/firmware/tests/drive-led-initial-2026-11-04/REPORT.md`。次は保存済みの中央/ラジコン統合へ戻れる状態。駆動ID1の制御確認版は0.3.0-dev.1を維持。

## 2026-11-04 追加駆動ID3・LED初期試験（最新）
- 接続基板はユーザー訂正でID3（DIP読戻しは今回未実施）。モーター等未接続、導通・書込み・LED確認だけの範囲。G474/512KiB認識、初期Flash全512KiB消去状態を退避。`drive-led-0.1.0-dev.2`（build46f0c7b3）を書込み、停止状態で全Flash読戻しと画像一致・先頭2KiB外不変・CPU Fault0を確認。
- dev.1のRUN正常点滅はユーザー目視済み。ERR点灯の申告を受け、回路図でPB11/R22/D10へ照合。未設定だったCOMM PB10/ERR PB11を出力LOW初期化するdev.2へ修正、GPIO読戻しLOW確認。修正後のRUN正常点滅・ERR消灯はユーザー目視確認済み。導通のテスター実測も未確認で合格扱いしない。ID2は未試験。
- 個体ログ`.local/firmware/tests/drive-id3-initial-2026-11-04/`、成果物`output/firmware/releases/drive-led-0.1.0-dev.2/`。中央の途中変更と駆動ID1の検証版は下記の保存状態を維持。

## 2026-11-04 ラジコン統合の途中保存・追加駆動2枚の初期確認へ（最新）
- ユーザー指示で中央側作業を保存し、完成した駆動ID2/3の確認へ切替。今回の範囲は**モーター等未接続で導通・書込み・基板LED点灯のみ**。AMT22/C620/CAN・原点保存・回転試験は今回の範囲外。ID2への接続切替待ち、追加2枚への書込みはまだ実施していない。
- 中央の新しい`operation_controller`をソース保存。Options開始/準備/中立待ち/減速停止/異常停止と入力token/連番/期限を実装途中。M7向け警告error付き単体コンパイル成功、動作テスト/本番adapter接続/書込みは未実施。旧status監視の時計周回後再fresh化を期限失効ラッチで修正、STM32全build/Teensy status monitor build成功、追加host testは未実行。
- 独立Claudeレビューで現ESP32実装が旧Bluetooth→UART単体試験版で、設計書のUDP→CAN→中央経路と未整合と確認。中央実行target/本番handshake/入力v2/○停止の接続は残件。現駆動ID1の実機検証済み版は下の0.3.0-dev.1、今回変更を書き込んだ扱いにしない。

## 2026-11-04 Isaac Sim用ログ取得完了・停止中（最新）
- 現Flashは駆動0.3.0-dev.1/buildf9d6f57d/boot57。同一snapshotの参照・電流指令・実測速度・生encoder・温度・受信ageを200Hzで記録。速度単体と操舵/複合の各90秒を完走、計37,229行、sample欠落/無効0。比較用の修理後90秒を含め計55,637行。
- SI CSV・生CAN・単位辞書・設定・共通制御core・hashを`.local/firmware/datasets/sim2real/2026-11-04/drive-sim2real-2026-11-04-v1.zip`へ保存、ZIPと内部hash検証済み。今後のnative試験は成功時にdataset自動export。空走条件でありKt/慣性/接地パラメータは未同定。
- 終了時に両motor0rpm/出力OFF、fault/selftest/IDENT送信drop0、control period最大1ms、原点Flash不変を確認。詳細はfirmware/PROGRESS.md最新節と`output/firmware/tests/drive-sim2real-2026-11-04/REPORT.md`。

## 2026-11-04 再開・修理後90秒連続運転成功／Sim用ログへ
- ユーザーが周期的な機構引っかかりを修正し再開指示。旧局所摩擦補償を無効にした駆動0.2.0-dev.2/builda28efa20/boot54で90秒を途中resetなしで完走。正逆500rpm・操舵±90deg、全目標受理、欠落/状態error0、最大29℃。終了時両motor0rpm/出力OFFを確認。
- ユーザーのIsaac Simモデル化用にログを継続取得する方針。最初の修理後90秒をSI CSV/metadata/hash付きでexport済み。現在は200Hz単一snapshotの参照・実電流指令・encoder・age記録を追加中。詳細/現Flash/成果物はfirmware/PROGRESS.md最新節。修理前の中断ログは別条件として維持。

## 2026-11-04 駆動・機構問題の申告で停止中（最新）
- ユーザー「機構に問題ありそう」「一旦止めて」で連続試験を中断。host停止＋STOP送信、両motor0rpm/出力OFFを読戻し確認。再始動・再試験は再開指示まで行わない。物理電源OFFは未確認。
- 現Flashは駆動0.2.0-dev.1/build756e7c1b/boot53、停止ラッチ中。90秒連続運転は中断で完走/PASS扱いしない。機構原因は未診断。ログ/停止証跡は`.local/firmware/tests/drive-continuous-2026-11-04/`。詳細はfirmware/PROGRESS.md最新節。
- 直前に41本の空走比較で軌道/FF/gain scheduleを改善、±45deg整定約0.5〜0.6s、行き過ぎ最大約1.4deg、±30rpm誤差RMS約2割減。証跡`output/firmware/releases/drive-closed-0.1.0-dev.5/evidence/`。実用速度の連続運転へ移ったところでユーザー中断。以降は機構確認を優先し、勝手に再開しない。

## 2026-11-03 運転・Sim-to-Real・版管理の設計基準（最新）

- ユーザー追加指定により、今回の設計一式を「重要ドキュメント・実装時の正本仕様」と明記。入口/各文書/ADRへ反映し、必読指定を維持。未確定・未実装の区別と次作業は下記のまま。

- 追加要望「ステア/rpm/センサー返り値を拡張性込みで設計」へ対応。`docs/communication/DATA_MODEL_V2.md`と`schemas/protocol-v2.json`へ周期軌道48byte/COMMIT24byte/状態64byte/診断64byte、F405のODOM/IMU/health/optional共分散・raw count、時刻/座標/invalid/atomic分割受信、軌道の区間開始値と補間式を定義。新定義10layout・15bus/IDの型幅/重複/長さを検査。関連作業時の必読にも登録。
- 独立Claudeレビューは運転/版管理/入口の3文書について完了、ツール拒否なし。RUN許可とRUNNINGの意味を明確化、中央側応答照合、独立ノード時計、HELLO capabilityを補足。R1固着検出のための追加操作は採用せず、通常入力と非常停止の責務を明記。後から追加したデータv2はCodexの静的検証のみで、独立レビュー/codec実装/実機試験は未実施。

- ユーザーより「操作が面倒になる変更以外は通常の内部設計を任せる」「Sim-to-Realを円滑に」「ファーム版/ファイル管理」「公開時の見やすさ」「今後の必読資料化」の指定。
- `docs/communication/OPERATION_AND_SIM_CONTRACT.md`へOFF/STARTING/READY/RUNNING/STOPPING/FAULT、停止優先、世代識別/handshake、周期/freshness、共通core/adapter、故障注入の受入条件を整理。停止中の取消/再開予約なし。GUIはDualSenseモードの必須リンクとしない。既存R1操作は接続無効と分離。
- `docs/software/FIRMWARE_RELEASE_MANAGEMENT.md`へ役割/基板/FW/通信/設定/build版、release manifest、immutable成果物、書込み/読戻し履歴、公開情報の分離を定義。`docs/software/README.md`を入口にし、AGENTS.md/CLAUDE.mdと文書索引へ必読登録。ローカル個体記録用`.local/firmware/`をGit除外。
- 現在は設計文書と機械可読台帳。周期wire/補間式は定義済み、非周期handshake・入力・設定wireは未割当。boot_id provider、codec、manifest/deploy自動化は未実装。150ms以外の新規監視値はhost/SIL初期値で実機評価済みではない。ファーム変更・ビルド・書込み・実機出力操作なし。
- 次: 残るhandshake/入力/設定wireと機体設定schemaを固定し、共通codecと状態機械のhost/SILテストへ進む。以下の時系列の「次」は本節で更新する。

## 2026-11-03 操作コンソールの基本方針

- スティック中立動作を合意: ホイール速度を減速してゼロ、最後のステア目標角を保持。モーター電源/運転許可は維持し、再入力で走行再開可能。○による減速停止→電源OFFとは区別し、異常停止条件を優先する。次は減速停止中の再入力/開始要求の扱いを決める。

- 減速停止時の姿勢を合意: 停止開始時の各輪ステア目標角を保持し、ホイール速度だけゼロへ落とす。正面復帰/X字整列なし。停止後の電源OFFで能動保持終了。次は通常のスティック中立と明示的停止/電源OFFの区別を決める。

- 原因別停止を合意: DualSenseのみ途絶かつ駆動通信正常なら全輪減速→電源OFF、減速未完了でも期限でOFF。駆動通信途絶/再起動なら全輪運転許可取消＋電源OFF、届くノードには停止送信。非常停止は既存ハード遮断。減速量・完了判定・期限は未確定。次は減速中のステア角の扱いを決める。

- DualSense途絶期限を合意: 有効な操作データが150ms途絶したら全輪停止処理へ移行し、中央へ接続無効を通知する。ゼロ速度送信だけで正常扱いを継続しない。復帰にはOptions新規押下が必要。150msは停止開始の判定期限。次は経路各段のfreshness/無効通知と通信異常時の停止方法を定義する。

- DualSense操作を合意: Options新規押下でモーター電源ON要求、中立/各輪準備確認後に操作可能。○は減速後に電源OFFする通常停止。接続途絶は全輪停止、再接続だけの復帰や押しっぱなし再始動は禁止。非常停止は本体専用ボタン。次は入力途絶期限と異常停止処置、ボタン要求wireを具体化する。

- 実装順序の追加指定: ディスプレー＋3キーは最後。それまではDualSenseで操作する（RealSenseとの発言は訂正済み）。次はDualSenseの明示的な電源ON/停止要求の割当と通信仕様を決める。スティック入力だけでARMする仕様には変更しない。

- ユーザー指定: ディスプレーで状態を可視化し、2〜3個の簡単なキーを備えたコンソールから操作する構成を基本とする。ADRへ記録。
- 追加合意: 「↑」「↓」「決定」の3キーを採用。ホームに通信/モーター電源/操作モードを表示し、モーター電源ON・操作モード・センサー/各輪状態・設定を選択する基本案で進める。電源ON後は同じ位置が「運転停止」、非常停止は既存専用ボタン、通常操作で多重確認なし。
- 安全設計の基本を守りつつ過剰に複雑化しない方針。次は開始/停止の詳細遷移と戻る操作をラリーで決める。接続方式・部品選定・実装は未実施。

## 2026-11-03 本番通信ルールの具体化を開始

- ユーザー報告: 最近発注した基板はすべて動作確認済み。これを受け、本番ファームの前提となる通信ルールを詰める。個別試験の範囲/数値とシステム統合試験は従来記録を参照する。
- 既存FD契約と中央ARM実装を照合し、`docs/communication/PRODUCTION_PROTOCOL_REVIEW_2026-11-03.md`へ未決事項・推奨案・受入試験を整理した。設計提案であり既存wire契約の変更/合意済み扱いはしていない。
- 主な残件: sessionと旧指令排除、1輪異常時の全体処置、ARM/RUN接続、各データ期限と停止方法、COMMIT欠落、ODOM/拡張の共通ルール。
- ユーザー合意: 駆動1輪でも通信途絶・再起動を検出したら全輪停止、初版は縮退運転なし。明示的な再ARM＋RUNで復帰する。ADRにも記録。
- 独立Claudeレビュー1回完了、ツール拒否なし。未定義の境界を確認。既存ESTOP/COMMIT時刻のsession流用案は採用せず、明示的な版付き方式を検討する。
- 次: 停止時の電流/電源処置を定義し、状態遷移→session handshake→期限→wire配置の順に確定する。ファーム変更・実機操作は本作業では未実施。

## 2026-11-03 夜間作業終了・次回はここから（最新）

### 実機の到達点と現在のFlash
- **中央Teensy 4.1:** `coil_bench_v1` (`central_coil_bench`) 書込済み。19V安定化電源、動力電源0でコイル励磁→非常停止押下によるGPIO2許可OFFを確認。ユーザーがコンタクタ動作音を確認。
- **終了時にCOM10で停止指令を送信し、motor_en=0 / estop_n=1 / used=1 / reason=1を確認**（uptime100535ms）。電源の物理OFFはユーザー操作。最大10秒、heartbeat300ms途絶でOFF、1起動1試行。通常運転ファームではない。書き込み/再起動だけではONにならず、新しいUSB h/aが必要。
- **駆動G474:** 最後の書込は `unit_fd_diag_g474.hex`。C620電流指令なし。C620はユーザー確認で未給電。新しい `unit_status_g474.hex` はビルドのみ、書込なし。
- **ODOM F405:** `odom_diag_f405.hex`のまま。今回変更なし。

### 今日確認したこと
- 中央USB CDCの起動・ログ取得。CAN3 Classic1Mbpsで駆動へ10/10返信一致。
- CAN3↔駆動FDCAN1のISO CAN FD nominal1Mbps/data2Mbps/BRSで、8/12/16/20/24/32/48/64byte各10回、計80/80全payload一致。両側ECR=0、駆動AMT22正常。ログは `output/bringup/central-fd-2026-11-03/`。
- 非常停止監視: 19V ON・解除でestop_n=0。コイル試験ではms12164にmotor_en=1→ms17814にestop_n=1/motor_en=0/reason=1。50msログなので遮断応答時間は未測定。
- USBが断続的に消失。初期化、途中書込失敗、9回らしき赤LED点滅あり。ユーザーが差し込み具合の問題を発見し復旧。最後の励磁/押下/終了時読取は成功。端子接触/配線固定の対策と長期安定性確認は必要。

### 通信ファーム開発の現在地
- ユーザーとCAN3駆動FD、CAN1センサーClassic、CAN2拡張、USB JSONの方針を再策定して合意。正式仕様は `docs/communication/COMMUNICATION_NAMING_AND_IDS.md` のFD実装契約。
- `firmware/include/protocol/drive_can.h` と `firmware/src/protocol/drive_can.c`: 32byte trajectory、8byte COMMIT、48byte statusの共通codec、pending/sequence/timeout/ESTOP受信判定、中央status freshnessを実装。`drive_can_test` はhost PASS。
- 中央 `central_status_monitor` はCAN3状態受信→USB JSON50Hz、無効/未取得値null、励磁OFF固定。**ビルドのみ・未書込**。駆動 `unit_status_g474` はDIP PC6〜8、状態200Hz、出力禁止、ビルドのみ。
- 本番のsession handshake、再起動からの復帰、全3輪の送信完了→COMMIT、局所補間、安全ARM/RUN接続、ODOM/USB操作経路は未完了。通信コアのCOMMITTEDは運転許可ではない。
- レビュー残件: `drive_status_tracker_fresh`は時刻差のみの期限判定のため、長時間無受信でuint32時刻が一周した場合の再fresh化防止をpollによる失効ラッチ等で補強し、長時間wrapのhost testを追加する。現時点で監視ファームを本番運転に使わない。
- 独立Claudeレビューは最初の設計照合中に中断し、完了結果なし。新仕様での最終レビューは未実施。

### 次回の順番
1. USBケーブルの固定/挿し込みを確認。コイル試験を再開するなら、動力電源0・19V/J403極性を再確認。
2. 非常停止ボタンを解除するだけで再励磁しないことを実機確認（**まだ未確認**）。今回ホスト単体テストでは確認済み。
3. 主接点の無電圧導通試験、ハードNC遮断をソフトOFFから独立させた検証、解放時間/クランプは別途。動作音だけを主接点遮断の保証にしない。
4. ユーザー指定により中央を優先。freshness長時間wrap修正・session設計・中央監視のhost検証を進め、出力OFFで正式状態フレームを受信する。
5. 11月中旬のURDF＋WebUI状態表示へ接続する。モーター駆動試験は今回未実施。

### 保存先
- `output/bringup/central-2026-11-03/`、`output/bringup/central-fd-2026-11-03/`、`output/bringup/central-estop-2026-11-03/`。
- ソース/ビルド設定/テストの終了時控え: `output/bringup/central-handoff-2026-11-03/`。
- Git commit/push未実施。既存の多数の基板/CAD変更を保持。以前の「最新」「現在Flash」記述より本節を優先。


## 2026-11-02 最終到達点（ODOM＋駆動基板の初期診断成功）

- **ユーザーの所感：「めっちゃ最高のきぶんやで！！」** 自作基板でセンサ/通信が実際に動いた節目として保存。
- **ODOM：** MCU書込/実行、三輪AMT102のカウント変化と物理対応、ICM-42688-PのSPI識別、USB-CANとのClassic1Mbps双方向10/10返信一致を確認。
- 三輪は **左縦=J6・前進＋、右縦=J5・前進−、接線方向=J4・右旋回相当＋**。1回転count/距離換算/静止揺れの原因は未確認。IMUはID識別まで、加速度・角速度未読取。
- **駆動：** G474書込/実行とRUN点滅、AMT222A読取（位置変化あり、約1.2万回時点エラー0）、中央CAN Classic1Mbps 10/10返信一致、C620のID1/ID2それぞれ約1kHzのフィードバックを確認。ID修正前の「ID1のみ」は解消。両方rpm0/27℃、CAN ECR0を観測。
- **現在のFlash：ODOM=`odom_diag_f405.hex`、駆動=`unit_diag_g474.hex`。** ODOMはエンコーダ＋IMU識別（CAN試験後に復帰）。駆動はAMT22＋中央CANベンチ返信＋C620受信/ACKのみ。モーター電流指令・実駆動は実施していない。
- 次回：ODOM静止安定性/各輪1回転count、駆動DIP・5V監視・HSE等の残項目を確認しつつ、他基板の組立/単体試験を先行。11月中旬のURDF＋実機状態WebUI表示へ、最小通信経路→表示→精度調整の順に進める。中央CAN FD/本番制御/安全動作の統合試験は別途必要。
- 詳細実測は`firmware/PROGRESS.md`。診断画像/ソース/ログは`output/bringup/odometry-2026-11-02/`と`output/bringup/unit-2026-11-02/`に保存。Git commit/pushは未実施。以下は作業中の時系列記録で、現在の状態は本節を優先。

## 2026-11-02（次回再開用：ODOM実機確認・11月中旬目標）

- **追加完了：USB-CANとのClassic CAN 1Mbps最小試験も10/10返信一致で成功。** heartbeat10、PC error frame0、HSE起動確認済み。試験後は同時診断へ戻して実行確認。詳細とACKエラー履歴は本書/firmware進捗末尾。以下の未完「CAN」は本番通信統合・長時間評価を指す。

- **目標は2026年11月中旬、URDFモデルを作り、実機の状態をWebUIへ表示すること。** ユーザー申告。具体的な締切日と表示項目は未確定。既存Fusion/URDF・差動ビューアーの成果は下記10/21記録を参照。
- ODOM基板の製作・通電・ST-Link接続を実施。MCUの書込/照合/実行、AMT102三輪のカウント変化、ICM-42688-PのSPI識別値0x47を確認。全機能/精度の評価完了ではない。現物版はV2想定で、版の明示確認は未了。
- **現物対応：左端縦輪=J6/TIM4・前進で正、右端縦輪=J5/TIM3・前進で負、接線方向輪=J4/TIM2・右旋回相当方向で正。** 右端は差替えなしとユーザー確認済み。右端=J4という途中の仮判定は撤回。
- 電源経路で一時LM66100出力約2V/PWR消灯の申告、ST-Link VTrefも約1.4Vへ低下。その後ユーザーが復旧、VTref約3.26V・CPU実行を再確認。修理箇所/原因は未申告で、IC故障とは断定しない。
- 現在のFlashは`firmware/build/debug/odom_diag_f405.hex`（AMT102＋IMU識別の同時診断）。RUN点滅、COMMはカウント変化時、ERRはIMU失敗/例外。IMUの加速度/角速度はまだ読んでいない。詳細は`firmware/PROGRESS.md`末尾と先頭の再開情報。
- **次の順序：静止カウント安定性＋各輪1回転countを確認 → 他基板の組立/電源/SWD単体試験 → 最小ファームで測定値→中央→USB→WebUIを通す → URDFへ反映 → 精度/融合を調整。** 完成版ファームの作り込みより、他基板の実装問題を先に洗い出す方針でユーザー了承。
- 未完：非操作チャネルの小振幅揺れの原因、PPR/DIP設定とx4カウント照合、車輪径/取付座標、IMU生値・軸方向、CAN、他基板の今回の実機確認。URDF自体とライブ位置/姿勢/関節状態の通信は別に実装する。
- 再開時は配線/給電を確認して`firmware/scripts/doctor.ps1`、`probe.ps1 -Target stm32f4x`から。通常`flash.ps1`はG474用なのでODOMには使わない。今回のソース・実測ログ・書込画像を保存済み、Git commit/pushは未実施。

## 2026-11-03 中央Teensy初期診断
- ユーザー確認: Teensy取り付け済み、USB給電のみ、CAN3に駆動基板接続。PTC実装/ジャンパ、VUSB-VIN切断の実状態は未確認。外部給電は追加していない。
- central_firmware/platformio.ini と bringup/main.cpp を追加。PlatformIO teensy 6.0.0、Arduino Teensy 1.162.0。production coreをリンクしない独立診断。
- central_diag_v2を書込済み。USB COM10から500ms周期JSON/uptime進行を確認。GPIO2 MOTOR_PWR_EN=LOW固定、GPIO7 RUN 100ms/秒、GPIO8 ERR LOW。モーター制御指令なし。
- CAN3 TX31/RX30 Classic1Mbpsで、0x6e4要求10件→駆動unit_diag_g474の0x6e5返信10/10全8byte一致、0x6e6 heartbeat 3件、送信キュー拒否0。CANハードウェアエラーカウンタは未測定。
- 入力GPIO3/6/9/32はすべてHIGH。ESTOP_LOOP_OK_N未成立。入力pullupありのため、fault HIGHだけで回路実装/正常を認定しない。
- USBコマンド t で1起動1回の有限テスト。現在テスト終了、CAN受信継続。CAN FDは未試験。次は両端の診断ファームをFD設定に合わせるか、安全入力/残CANポートの検証。
- 成果物と実測ログ: output/bringup/central-2026-11-03/。USB初回書込はPROGRAMボタン操作、2回目は自動移行成功。

## 2026-11-03 CAN FD実機成功（最新状態）
- 中央CAN3↔駆動FDCAN1でISO CAN FD、仲裁1Mbps/data2Mbps/BRSを確認。8/12/16/20/24/32/48/64byteを各10回、80/80件の全byte/length/FD/BRS/sequence一致。中央bad=0、enqueue reject=0、ECR=0。駆動RX/echo/FD/BRS各80、最後のlength64、ECR=0、FIFO loss観測0。
- 中央はcentral_fd_v1、駆動はunit_fd_diag_g474.hexに更新済み。GPIO2 LOW固定、電流/回転指令なし。C620 CANはClassicの受信/ACKのみ。ユーザー確認: C620は未給電、今回RX=0は想定通り。
- 駆動AMT22 good=2025、parity/transfer errors=0、current valid=1のスナップショットを取得。
- ST-Link一時未接続/基準電圧0→ユーザー再接続後3.26V/CPU応答復旧。両側Flash書込/実行確認済み。
- FDは独立benchターゲット。firmware/src/platform/fdcan_fd_bench.cとinclude/platform/fdcan_fd_bench.h追加。既存Classicドライバ/production target不変。中央platformioのdefaultはClassicのまま、FDには-e central_fd_diagを明示する。
- USB tで1起動1回80件、10ms間隔stop-and-wait。500ms返信なしで新規要求停止（HW再送を停止するものではない）。現在は試験終了・受信待機。再試験には再起動必要。
- ビルド: firmware/scripts/build.ps1全ターゲット成功、PlatformIO FD成功。既存GNU-stack linker warningあり。
- 保存: output/bringup/central-fd-2026-11-03/。未確認: CAN1/2、安全入力の物理操作、外部電源/分配、C620同時受信、長時間/高負荷、5Mbps。次は安全入力/残ポートまたは状態データのUSB配信へ。モーター実駆動はしていない。

## 2026-11-03 正式CANファーム着手・最新設計の照合待ち
- ユーザーから最近のChatGPTセッションでCAN設計を決定済みとの指摘あり。ユーザーが内容を探して貼付予定。既存7/31仕様を最新と決めつけない。
- 今回作成したcodec/pending/commit/timeout/48byte status案はoutput/firmware-drafts/can-2026-11-03/へ未適用下書きとして退避。正本へのoffset追記とCMake登録を撤回。最新設計と照合するまで採用しない。
- 下書きhost testはZig0.16.0でPASS。ツールはfirmware/build/host-tools内。これは最新仕様準拠や本番制御安全性の証明ではない。
- 実機書込なし。中央central_fd_v1、駆動unit_fd_diag_g474の80/80 FD診断成功状態を維持。C620未給電。

## 2026-11-03 USB再認識・非常停止入力診断へ切替
- PROGRAM短押し後にUSB VID16C0/PID0478(HalfKay)を正常認識。central_estop_inputをbuild/upload成功。CAN未使用、GPIO2励磁許可LOW固定、GPIO3等の入力だけを100ms周期USB配信。
- 起動後COM10は列挙されたが、初回読取でClearCommError/デバイスがコマンドを認識できません(Win error22)となりログ取得失敗。実行継続は未確認。USB通信線の完全断線とは断定できず、通常起動時の電源/USB接続安定性を切分け中。
- コイル励磁なし、非常停止押下/解除の入力確認も未完了。中央の現在Flashはestop_input_v1（以前のFD診断から変更）。

## 2026-11-03 Teensy初期化後もUSB未認識
- ユーザーがPROGRAM長押し初期化を実施、赤点灯後オレンジ点滅を確認。初期化後のプログラム実行はユーザー観察で確認。
- その後PROGRAM短押し実施との回答を受けたが、WindowsでVID16C0機器なし、LoaderもWaiting for Teensy deviceのまま。central_estop_input再書込は行われていない。待機プロセスを中断。
- 現在Flashは初期化後の標準点滅プログラムと考えられる（ユーザー観察）。以前のestop_input_v1保持記述より本項を優先。元ファームだけが原因とは判断できず、USB物理経路/PC側/Teensy側を切分け継続。非常停止試験は未着手、コイル励磁なし。

## 2026-11-03 USB復旧・入力専用ファーム実行確認
- 赤LED点灯時にHalfKay VID16C0/PID0478を正常認識。central_estop_input書込成功後COM10で50行/約5秒のJSON連続受信に成功、uptime5091→9991ms。
- 現在Flash=estop_input_v1。GPIO2 motor_en=0、estop_n=1、edges=0、rearm_n/usb_fault_n/pwr_fault_n=1。監視ループ成立は未確認。19V電源/ボタンの現在状態は未確認なので、入力HIGHの原因は断定しない。
- USB差し込み状態に伴う認識変化と途中書込失敗あり。9回らしきLED点滅はユーザー申告、今回復旧したが接続の長期安定性は未確認。
- ログcentral_firmware/build/estop-recovery-upload.logとestop-recovery-input.jsonl。コイル励磁/主接点遮断試験はまだ未実施。

## 2026-11-03 コイル励磁・非常停止入力によるOFF成功
- ユーザー確認: スイッチ/19V安定化電源/コンタクタ接続、動力電源0。解除後estop_n=0を確認。
- central_coil_bench( coil_bench_v1 )を書込。最大10秒、USBheartbeat300ms途絶/USB切断/ループ開放/電源fault/host stopでOFF、1起動1試行・再自動励磁なし。通常ARM/RUNの代わりではない。
- host単体テストPASS（停止条件/一回制限/拒否指令持越しなし）、PlatformIO build/upload成功。Zig初回C++runtime構築で多数のvendor nullability warningsあり、テスト実行自体はPASS。
- 実機ログ: ms12164 motor_en=1 estop_n=0 → ms17814 motor_en=0 estop_n=1 reason=1(ループ開放)。約5.7秒のON観測。50ms周期ログのため遮断遅延/接点開放時間は未測定。
- ユーザーが反応とコンタクタの動作音を確認。主接点の電気的開放や負荷遮断、CPU停止時のハード遮断の独立検証は未実施。音だけを主接点遮断保証としない。
- USB通信は今回の励磁/押下中に途切れず。接触問題の長期安定性は未評価。
- 現在Flash=coil_bench_v1、used=1、励磁許可OFF。次は解除だけで再励磁しないことを実機確認し、主接点の無電圧導通試験へ。

## 2026-11-03 LED基板U101発熱の初期調査
- ユーザーがLMR51606XDBVRの強い発熱を申告。hardware/led-can-nodeの保存済み回路図からネットリストを再出力し、U101全6ピン、BOOT 100nF、分圧118k/22.1k（約5.07V）、L101 33uH、5V負荷がLDO/CAN/AHCTであることを確認。テープ電源はVIN_24V_IN直結でBuckを通らない。
- 現行ERC0、DRCはシルク文字高さ7件、未配線0、回路図等価性0。レポートはWindows TEMPのled-heat-{netlist.xml,drc.json,erc.json}。回路/PCB変更なし。
- PCBの入力2.2uF群がU101から離れ、IC周辺の表層GND銅箔/放熱配置は改善検討余地あり。ただし発熱原因とは未確定。実装部品/半田/実測温度/入力電流/出力電圧/製造版との同一性は未確認。
- 次: 入力電圧、C104両端の約5.07V、C114両端の3.3Vを確認して過負荷・実装不良・スイッチング異常を切り分ける。急激な発熱時は連続通電を避ける。

## 2026-11-03 LED基板2枚目 SWD接続確認
- 1枚目はU101交換後に発熱消失、C104出力0V、CB対GND約5V、L101両端0.7Ωとのユーザー報告。故障原因未確定。2枚目は5V/3.3Vありとの回答後、ST-Link接続。
- doctor実行。probe.ps1はF3非対応のため同等のOpenOCD読み取りをstm32f3x.cfgで実施。ST-Link serial 001C00363033511735393935、SWD50kHz、報告電圧3.2816V、CPUID 0x410fc241、DBGMCU_IDCODE 0x10016438、Flash size register 0x0040（64KiB）。Cortex-M4応答確認。
- Flash先頭16byteはFFFFFFFF x4。全領域の未書込確認ではない。Flash書込・消去・ファーム起動なし。OpenOCD終了済み。
- 次: F303K8の専用診断ファームを用意し、既存Flash退避後にRUN表示とSRAM進行を確認。その後テープ型番/信号仕様を確認して低輝度点灯へ。既存G474用HEXを流用しない。

## 2026-11-03 LED基板2枚目 初回診断ファーム成功
- led_diag_f303独立ターゲットを追加。F303K8用64KB Flash/12KB SRAM、内部HSI8MHz、ポーリングSysTick。PA5 PWR常時点灯、PA2 RUN 200ms/秒、PA3 COMM消灯、PA6/PA7 LOWでテープ出力禁止。CAN未使用。
- Flash全65536byteをoutput/bringup/led-2026-11-03/flash-before.binへ退避。全byte FFを確認。build.ps1成功、688byte書込/照合成功。RAM magic=4c454431、ms=1289→2799、fault=0、GPIOA ODR=0x20でPA7 LOW確認。OpenOCD終了、CPU実行継続。
- ユーザーが「ついたー」と基板LED点灯を確認。点滅周期の目視確認は未取得。テープ点灯は未試験。
- 保存ログ: output/bringup/led-2026-11-03/{backup.log,build.log,flash-verify.log}。次はRUN点滅の確認とテープ型番/色順/制御IC/電源接続の確認後、低輝度点灯試験。1枚目の電源故障原因は未確定。

## 2026-11-03 600mm WS2811テープ 初回有限点灯試験
- ユーザー申告: 630LED/m、24V WS2811系FCOB RGB、長さ600mm、基板へ接続済み。区画数/色順/現物の正確な型番は未確定。
- tape_test_f303独立ターゲット追加。HSI PLL64MHz、PA6 AF2 TIM3_CH1、TIM3_UP DMA1 channel3（ST RM0316 Table79で確認）、800kbps、0/1 high=20/40 ticks、80ticks周期、256周期ゼロ末尾。64区画分送信し先頭の1色のみ8/255、他はゼロ。3色を各2秒、間に消灯500ms、最後に消灯フレームを送信してPA7 LOW/タイマーDMA停止。1起動1回、CAN未使用。
- 元Flash全64KBをflash-before-tape.binへ退避。MCU ID 0x438 guard、build.ps1成功、1340byte write/verify成功。RAM magic54415031、uptime10586→11589、frames8、stage4、fault0、DMA ISR0x700/remaining0、RCC CFGR0x0038040a、done1。GPIOA ODR0x20（PA7 LOW）、TIM3 CR1=0を確認。
- CPU/DMA完走は確認。実波形のオシロ測定、テープの発光/色順/全消灯の目視は回答待ち。出力禁止だけでテープのラッチ済み発光が消える保証はないため、消灯フレームを先に送っている。リセット/再給電すると有限テストが再度始まる。
- ログoutput/bringup/led-2026-11-03/tape-{build,flash}.log。先のLED診断ファームled_diag_f303.hexも維持。ST本サイトPDF取得は応答待ちで中断、STマニュアル抜粋のミラーで表確認。ハード配線変更なし。

## 2026-11-03 600mmテープ全体 低輝度点灯成功
- 前段の先頭区画点灯と最終消灯をユーザーが確認。続行依頼でTAP2へ更新し、全送信区画へ同一単色16/255、3色各2秒・間500ms消灯・最後に消灯する有限テストを実施。先頭区画版HEXはoutput/bringup/led-2026-11-03/tape-first-pixel.hexへ保存。
- build.ps1成功、1360byte write/verify成功。RAM magic54415032、frames8、stage4、fault0、DMA remaining0、done1、PA7 LOW/TIM3停止。ユーザーが「ついた！」と点灯を確認。全区画均一性・色順・今回の最終消灯・電流/温度は未確認。
- 現在Flash=tape_test_f303 TAP2。1起動1回、約9秒で消灯フレーム送信/出力禁止。再起動で再実行。ログtape-full-build.log/tape-full-flash.log。CANは未使用、1枚目の電源故障は未解決。

## 2026-11-03 色順確認のため明るさ増加
- ユーザー依頼でTAP3へ更新。600mm全体、単色64/255（約25%）、各バイト色3秒、間1秒消灯、約13秒で消灯フレーム送信/出力禁止。起動ごとに1回。
- build.ps1成功、1360byte write/verify成功。magic54415033、frames8、stage4、fault0、done1、PA7 LOW、TIM3停止を確認。ログtape-color-build.log/tape-color-flash.log。色順のユーザー回答待ち。

## 2026-11-03 テープRGB色順を実機確認
- ユーザー依頼でTAP3を再起動して有限試験を再実行（Flash再書込なし）。ユーザーが順に赤→緑→青を確認。送信byte順0/1/2はR/G/Bに対応し、この現物の色順はRGBと確定。
- ログtape-color-repeat.log。以後この600mmテープの色指定はRGB順を使用する。

## 2026-11-03 600mmテープ アニメーションと最大輝度の区画試験
- ユーザーのアニメーション/最大輝度依頼によりTAP4を書込。虹流れ（RGB合計最大64）→全体明滅（最大128）→追光（先頭最大255、尾64/16）の各8秒、40fps、最後に消灯フレーム/出力禁止。全白最大負荷試験ではない。追光範囲は暫定9区画、正確な現物区画数は未測定。
- tape_effects.hとhost testを追加。全モード/320phase/64pixelの輝度上限・消灯・尾の範囲・最大255を検査、Zig cc実行PASS。build.ps1成功、1672byte write/verify成功。
- RAM magic54415034、frames962、stage4、fault0、done1、DMA remaining0、PA7 LOW/TIM3停止。自動試験完走確認。実際のアニメーションの見え方/発熱/電流はユーザー確認待ち。現Flashは1起動1回のTAP4、再起動でデモ再実行。
- ログtape-animation-build.log/tape-animation-flash.log。RGB単色確認版をtape-rgb-confirmed.hexとして保存。

## 2026-11-03 映えるアニメーション TAP5
- ユーザーの再デモ依頼で、青紫/ターコイズのオーロラ、ピンク/シアンの流れ、金色のきらめきを各8秒の40fpsで実装。smoothstep波形で区画間の明るさを補間、各場面の先頭/末尾0.5秒をフェード。RGB合計は各区画160以下、終了時に消灯フレーム/出力禁止。
- host testは全6モード/320phase/64pixelの上限とフェード端ゼロをPASS。build.ps1成功、2084byte write/verify成功。RAM magic54415035、frames962、stage4、fault0、done1、PA7 LOW/TIM3停止を確認。見た目はユーザー回答待ち。
- 現Flash TAP5、1起動1回。前版はtape-animation-v1.hexとして退避。ログtape-showcase-build.log/tape-showcase-flash.log。CAN未使用、現物区画数/電流/温度の実測未了。
- 2026-11-03 追記: ユーザー依頼でTAP5を再生（reset runのみ、再書込なし）。frames962/fault0/done1で消灯処理まで完走。ログtape-showcase-replay.log。

## 2026-11-03 LED基板 ↔ CANable Classic CAN送受信成功
- ユーザーがJ301 H/L/GND接続・両端終端ONを確認。CANable gs_usb SN003800394633500E20303035 Interface0正常、未使用Interface1はPnP Errorのまま。追加ドライバ操作なし。
- 専用can_test_f303ターゲット追加。PA11/12 AF9、HSE8MHz、Classic1Mbps/SP75%、6E4要求を6E5へecho、6E6 heartbeat。ハートビートは要求受信後1500ms以内のみで対向なしの無制限送信を避ける。PA6/7 LOWでテープ出力禁止、CANの自動再送なし。既存F405用host scriptは同じ診断プロトコルとして流用。
- build.ps1成功、1500byte write/verify成功。内部silent loopback成功、HSE起動成功、通常モードphase3/fault0。
- CANable試験10要求→10返信全8byte一致、heartbeat11、errorFrames0、USB送信echo10（基板返信と区別）。事後MCU RX10/TXOK21/TXFAIL0/ESR0/FIFO overrun0/echoDrop0、PA7 LOW。最小双方向通信成功、CAN FD非対応のClassic試験。長時間/高負荷試験は未実施。
- 現Flash=can_test_f303、PCのCANable試験はfinally stop済み、基板は要求待ち・テープ出力無効。アニメーションへは戻していない。TAP5 HEXはtape-showcase-confirmed.hexに退避済み。
- ログoutput/bringup/led-2026-11-03/can-{build,flash,roundtrip,after}.log。次はCAN受信コマンドを色/明るさ/アニメーションへ接続する設計・実装。

## 2026-11-04 LED表示v1
- ユーザーのLED仕様v0.3を優先し、通信/表示仕様をdocs/communication/LED_STATUS_V1.mdへ保存。コンタクタ上流給電を維持。実機調整で通信断は橙の奇数/偶数区画交互点灯に確定。
- LED基板へv1（FW0.1.0-dev.2、led-bench/1）を書込み・照合し、CANable全19表示状態と通信復帰を確認。ユーザーが交互点灯を目視採用、表示時約0.04Aと報告。初版本番v2統合/電池計測連携は未了。
- 詳細・検証限界・成果物はfirmware/PROGRESS.mdの同日記録。旧版を残してrelease manifest、source/config/artifact hash、ローカルdeployment履歴を保存。次は区画数/表示調整と中央連携。

## 2026-11-04 LED末端の点灯範囲修正
- 末端未点灯の申告によりLED v1 dev.3へ更新、暫定点灯対象9→12区画（+3）。交互点灯/輝度は維持。write/verify・実行確認済み。詳細はfirmware/PROGRESS.md。末端の目視確認待ち。
- dev.3目視確認追記: ユーザーが末端まで点灯したことを確認。12区画設定で採用、現Flash=dev.3。

## 2026-11-04 ODOM推定出力まで完了
- 受領寸法・既確認の輪符号から機体中心のx/y/yawと速度を計算し、F405へ0.1.0-dev.3を書込み済み。CANableでpose約100Hz/IMU約50Hz/health・品質・raw各10Hzを復号、10秒でCRC/CAN/連番欠落0。車輪手操作・実走精度は未確認。
- 異常count/取得周期は積算拒否とpose invalid、gyroとの旋回差は浮き/滑りの疑い情報。IMUはraw実測と診断まで、poseは輪のみ。FW/codec/寸法・品質設計の入口はdocs/communication/ODOMETRY_STATE_V1.md。成果物と詳細はfirmware/PROGRESS.mdの最新記録。
- 現在ODOM Flash=dev.3（build ac71d16c）、CANable停止・購読待ち、推定とIMU取得は継続。次は中央/USB/WebUIへの接続と精度/融合評価。

## 2026-11-04 ODOM静止試験
- 傾斜姿勢で有効60秒を取得。3輪count/pose変化0、通信欠落/エラー0。既存bias差引き後のgyro単独積分は約0.84°/分。wheel poseには融合していない。温度24.41〜25.03℃、候補bias未適用。
- 詳細はfirmware/PROGRESS.mdとoutput/firmware/tests/odom-static-*/REPORT.md。古いUSBバッファの混入を検出して初回試行を除外、drain後の記録で評価した。次は温まってからのbias再取得と別記録での評価。

## 2026-11-04 暖機後gyro再ゼロ点取得
- F405だけ再起動し既存2秒の自動biasを取得、別60秒で残留gyro drift約0.84→0.43deg（今回約49%減）。wheel pose/count変化0、通信エラー/欠落0。FWはdev.3のまま、boot5、原点リセット済み。
- 残留偏りはあり、次の候補は取得窓を長くして別記録で評価。詳細firmware/PROGRESS.md、要約output/firmware/tests/odom-warm-zero-*/REPORT.md。

## 2026-11-04 机を離した180秒の静止観測
- 10秒hands-off待ち後3分取得、3輪count/pose変化0、通信エラー/欠落0。最初20秒でbias候補を求め、独立60秒で約0.045deg/分、次の60秒で約0.040deg/分を観測。候補未適用・FW dev.3不変。
- 20秒平均温度幅は約0.05℃のみなので温度補正式は作らない。前の0.84/0.43deg/分は机/接触の外乱混入疑いがあり、純粋な温度ドリフトと扱わない。
- 結果output/firmware/tests/odom-isolated-*/REPORT.md、詳細firmware/PROGRESS.md。次は20秒ゼロ点取得のFW採用と別起動検証を候補とする。
## 2026-11-04 駆動初版とCAN FD実機確認
- 駆動G474 unit1へ出力禁止の立上げFW `0.1.0-dev.1` を書込み・照合。本番CAN FD 1M/2M/BRSの状態約200Hzを確認し、ジグ固定中に原点保存、再起動後0度と保持を確認。二重保存/古いboot/未ARM保存を拒否。
- CANableはFD対応CDC/slcanへ更新、全読戻し一致、FD8〜64byteの往復80/80一致。旧gs_usbホストtoolのbackend変更は残件。
- 現版はモーター指令を送らない。本番運転handshake/軌道追従/局所制御統合と実運動検証は未了。ユーザーがジグ取り外しを申告、電源OFFでの取り外しを案内。完了は未確認。
- 仕様 `docs/communication/DRIVE_COMMISSION_V1.md`、成果物 `output/firmware/releases/drive-commission-0.1.0-dev.1/`。詳細・次の作業はfirmware/PROGRESS.mdの同日記録。

## 2026-11-04 駆動の実動作確認成功（最新）
- ユーザーの「動作まで」と前回空走試験を再利用する指示により、7月31日の既存unit_controllerと不変のFlash既定（current4000raw/steer60rpm等）を自作G474＋CAN FDへ接続。raw pulseからのやり直しは終了。共通設定を一箇所へ抽出し元initializer全文一致を検証。
- unit1を浮かせ、wheel30rpm指令→減速停止と、steer相対+45deg→保持→停止を実機確認。両試験とも最終rotor両0・出力OFF、通信欠落/CANerror0。steer最終誤差+0.087deg、過渡overshoot8.261deg。旧host profile/FF未接続のため、前回の追従性能再現/精度合格とは区別。
- 現Flash=`drive_closed_g474` FW0.1.0-dev.1/build aacc66b0/boot7。原点Flash全2KiB不変、fault/AMTerror0、自己test0、観測max tick1ms。購読停止後は停止ラッチ、ゼロ指令継続。詳細/検証限界はfirmware/PROGRESS.md最新節、仕様docs/communication/DRIVE_CLOSED_BENCH_V1.md、成果物output/firmware/releases/drive-closed-0.1.0-dev.1/。
- 次は旧host profile/FFとWebUIをFD/slcanへ接続して同じ操作で使えるようにする。本番epoch/中央3輪/接地は未統合。closed adapter追加独立レビューは結果待ち、初回raw pulseレビューのみ完了。他基板への書込みなし。

## 2026-11-18 Windows上のLiDARカゴ可視化・接続確認
- 目的: RobStride/ODOM-IMU評価準備と並行し、実物カゴの2D走査を表示して見え方を確認。自動検出/制御接続は今回の範囲外。
- WindowsのPnPでHokuyoの同梱INFと一致するVID_15D1/PID_0000をCOM14、Status OKとして確認。測距応答・型番・点列表示は未確認。COM13等の他機器ポートは開いていない。
- UrgBenriPlusは通常のインストール先/登録/実行中一覧とDesktop/Downloads検索で本体を発見できず、リポジトリ内はマニュアルのみ。メーカー最新版配布はログイン画面へ遷移。開発元SourceForgeからの取得も実行ファイルにならず、ダウンロード候補を実行していない。
- 作業用保存先はGit外 `.local/lidar/vendor/`。取得失敗ファイルはインストーラとして使用しない。
- 次: メーカー配布のUrgBenriPlus本体を取得してCOM14で接続し、連続点列を確認。ユーザーがカゴを配置し、高さ/向き/距離を変えて生データと条件を記録する。

## 2026-11-18 メーカーソフト不要のWindows LiDAR表示・実機確認
- 前節のインストーラ待ちは解消。既存Python3.11/pyserial3.5/Tkと同梱公開SCIP2.0仕様で`tools/lidar/hokuyo_viewer.py`を実装。自動USB識別、機器情報/パラメータ取得、GD約10Hz、checksum/echo/点数検査、2D表示、終了QT、生ログ保存に限定。
- COM14のVV/PP/IIでUTM-30LX・センサー正常・初期IDLEを確認。有限3秒試験で28scan×1081点、checksum error0、センサー時刻前進、最後の有効1077点。仕様のdecode既知値と破損checksum拒否も検査。GUIのLIVE40scan/1077validの点列を画面確認。
- 現在GUIを起動したまま。raw保存先`.local/lidar/20261118-161643-197807/`。有限試験は`.local/lidar/20261118-161556-395858/`。`.local/lidar/`を今回.gitignoreへ明示追加。生wire/全距離/メタデータを保存。ファーム/RobStrideポート操作なし。
- 次: ユーザーが実物カゴを配置し、走査高さを縁/側面へ合わせ、カゴ有無・距離・向きを比較。現点列のどれがカゴかは未確定、自動認識/距離精度/ODOM統合は未検証。起動と停止・データ形式は`docs/software/HOKUYO_LIDAR_SETUP.md`へ追記。

## 2026-11-18 LiDAR点密度・回転調整・前方180度表示
- ユーザー指示で前方180°を初期表示に変更。画面上を表示前方として±90°、全270°へ切替可。生ログの全1081点は保持。実機機体の前方と一致する校正は未実施。
- GD約10HzからMD連続(cluster1/skip0)へ変更。有限試験3秒で89scan、各1081点、checksumエラーなし、センサー時刻前進、時刻差ベース32.54Hz、QT正常応答を確認。GUI実表示20.3Hz、前方最新702点/有効1071点、0.25秒5scan重ね描き3510点を確認。40Hz無欠落の検証ではない。
- 半径5mへ拡張、表示点数/実効Hz、回転±90°/微調整、逆さ付け用左右反転を追加。過去点は暗色、最新は明色。重ね描きは空間分解能向上ではなく、動く物/センサーには残像が出る。Trail0で最新のみ表示。
- 現在新GUI起動中、raw保存先 `.local/lidar/20261118-162440-719293/`。有限試験 `.local/lidar/20261118-162418-706218/`。前版は窓を閉じて終了済み。次は物体を動かしセンサー前/左右との対応を実測する。回転だけで一致するか/逆さかは未確定。

## 2026-11-18 LiDAR正面に物がないという申告・切分中
- ユーザーが「LiDAR正面に物がない」と申告。取付角度だけが原因とは扱わない。同梱SCIP仕様4頁の方向図を再確認し、AFRT540/ARES1440の式は図と整合。
- 最新生ログでstep540=159mm、正面±5度は概ね159〜178mm。再起動GUIでもfront raw153mm。描画回転前の生距離が近距離を返す事実は確認したが、物理対象との対応・距離の正しさは未確認。遮蔽物/走査面の傾き/物理正面の認識差/取得側の問題をまだ確定しない。
- 誤解を減らすためTrail既定を0（最新1scan）へ戻し、ステータスにfront raw mmを追加。GUI再起動、前方180°/回転0/反転OFF/Trail0/1scanの画面を確認。現在保存先`.local/lidar/20261118-162753-710207/`。
- 次: ユーザーによる走査窓高さの周辺確認と既知対象の配置で、生距離と方向を対応付ける。カゴ検出・機体校正は保留。

## 2026-11-18 カゴ中心距離約1mのユーザー申告・短時間記録
- ユーザーがLiDAR中心〜カゴ中心を約1mと報告（概数、独立実測ではない）。中心距離と手前表面の測距を分離。
- 最新約9.96秒285scanの全1081点を`.local/lidar/evaluations/20261118-165214-center-approx-1m/`へ抜粋保存。front step540は中央値905mm、標準偏差4.72mm、5〜95%898〜913mm、有効距離コード率100%。summary.jsonに条件と限界を保存。
- これは固定正面rayの繰返しで、カゴ全体の検出率/中心位置精度ではない。カゴROIの独立ラベル/円fit/直径確認は未実施。次は同距離で縁と網面の走査高さを比較、または別距離で再現性を確認する。

## 2026-11-18 直径240mm仮定のカゴ中心推定
- ユーザー指定「底面径約240mmの円柱」を仮定し、tools/lidar/basket_center.pyへ固定半径円推定を実装。センサー正面±15度/100〜5000mm、既知半径2点候補、手前反射条件、15mm支持点、soft-L1最適化。期待距離1mは推定に使わない。10点/45度支持弧/残差RMS10mmの仮受入条件。一般的なカゴ認識ではない。
- 保存済み約1m条件の10秒データを10scanおきに29例推定し、29/29支持成立。中心距離中央値1027.8mm・時間内SD3.51mm、横位置中央値右37.4mm、半径残差RMS中央値6.45mm。真値の独立精測ではなく精度保証ではない。径200〜280mmで最終scan推定距離1008.6〜1045.5mm、ROI/支持許容差の感度も保存。
- 証拠は`.local/lidar/evaluations/20261118-165214-center-approx-1m/`のcircle_fit_initial.json、circle_fit_sensitivity.json、circle-fit-240mm.png。PNGを目視確認済み。合成既知中心3位置、背景混入、全無効の幾何テスト3件PASS、viewer構文検査PASS。
- GUIへ黄色円/中心十字/距離/支持点/残差/fitログを実装済み。ただしWindows画面操作がDwmFlush desktop composition disabled/coordinate geometry unavailableで失敗し、稼働中旧ビューアを閉じられず、新GUIの再起動/画面検証は未実施。現稼働版に中心表示があるとは扱わない。実装ソースは保存済み。
- ユーザーと、実際の走査高さ（オフセット）での径情報があれば仮定を改善できると確認。底面径と走査断面径は別。カゴのテーパー、LiDARの傾きによる楕円断面は未測定。次は走査面高さ/径/傾きと中心の独立実測を記録して誤差を評価する。

## 2026-11-18 カゴ中心約500mm条件の比較
- ユーザーの配置完了「おいたでー」後に新規10秒を取得。稼働中viewerログから抜粋する`tools/lidar/evaluate_basket.py`を追加。センサーポートの再操作なし。reference500mmは結果比較のみ、中心推定へは入力しない。
- 約9.95秒276scanの全点を保存、前回同様10scanおき28例を径240mm/ROI±15°/支持許容15mmで推定。28/28で仮受入条件成立。中心距離中央値530.51mm、時間内SD1.98mm、範囲524.61〜534.98mm、横位置中央値左18.83mm。支持点中央値71、半径残差RMS中央値6.16mm。最終scan正面414mm。
- 前回約1m条件1027.82mmと、両条件とも概数参照から約+30mm。真値/断面径を独立精測していないため、誤差校正値とは扱わず補正しない。最終scanの半径100/120/140mmで中心508.3/529.9/551.4mm。径仮定への依存は残る。
- 保存先`.local/lidar/evaluations/20261118-165657-094800/`。scans/metadata/fits/summary/radius_sensitivityを保存。ライブoverlayは前節同様再起動未確認で、旧viewerの記録を継続。次は走査高さでの実径と中心距離を精測し、固定オフセット/径仮定の影響を分離する。

## 2026-11-18 LiDAR再接続
- 旧viewerはUSB ClearCommErrorで取得停止。Hokuyo VID15D1/PID0000がCOM14へ再認識されたことを確認し、既存SCIP viewerで有限3秒の再接続試験を実施。86scan、最終有効1081点、errorsなし、正常終了。
- 取得停止済み旧viewer PID54432を終了し、現行viewerをPID39200で起動。新ログの1081点/scanと最新データage約0.03秒を確認。画面の目視確認は未実施。
- 有限試験`.local/lidar/20261118-180352-391912/`、ライブ保存先`.local/lidar/20261118-180402-299440/`。径240mm仮定の中心overlayを含む現行ソースで起動。実径/中心精度の検証は従来どおり未了。次は表示と対象配置を確認する。


## 2026-11-20 中央V2・上半身基板の設計データ共有

- 中央V2の現行KiCad回路図・PCB・BOM、上半身のKiCadプロジェクト、各設計仕様とr0.1裸基板製造データを整理。中央V2 Q501はVishay Si4491EDY-T1-GE3。r0.1の製造ZIPは2026-11-07の試作版。
- 中央V2のUSB DFU書込みとRUN LED点滅を実機で確認。Classic CAN 1 MbpsはCAN1/CAN2を個別に各10/10で確認。MATEK I²CはID応答未確認、接続時の給電挙動とハーネスを切り分け中。詳細は firmware/PROGRESS.md の2026-11-20記録。

## 2026-11-28 (ローカルのGit同期)

- やったこと: 手元の追跡ブランチのCAD更新 `3f98090` をmainに取り込んだ。
- 現在の状態: 既存のローカル変更を保持。GitHubは認証が通らず、リモートの最新コミットは未確認。
- 次の作業: GitHub認証後に `git pull --ff-only` で追加の更新を確認する。

## 2026-11-28（全体URDFのLinux側取り込み）

- やったこと: デスクトップの `URDF/differential_swerve_description` から、受け渡しZIPの収録範囲にあるROS 2パッケージ65ファイルを `exports/urdf/differential_swerve_description/` にコピー。コピー元とSHA-256が一致。
- 現在の状態: URDFは `base_link` を根とする22リンク・21 continuousジョイント。URDF/Xacroから参照されるメッシュとXacro includeの存在を確認。デスクトップにある生成済みUSDは今回のインポート対象外。
- 次の作業: 使用先での読み込みと表示を検証する。Git共有時は約248 MiBの車体DAEと既存のSTL除外ルールへの対応が必要。

## 2026-11-28（Isaac Sim 6.1で全体URDFからUSDを再生成）

- やったこと: 前回の `~/projects/urdf_test/isaac-sim/CLAUDE-HANDOFF.txt` と `SIM_FINDINGS_REPORT.md` を確認。10月28日版と同一のURDFをIsaac Sim 6.1のURDF Importerに渡し、ROSパッケージのパスを指定して変換した。車体はフリーベース、自己衝突OFF。11月27日の別Fusion出力ログは孤立リンクで検証FAILのため、今回の入力には未使用。
- 現在の状態: Isaac Simで開く入口は `output/isaac-sim-2026-11-28/differential_swerve_physx.usda`。同じフォルダの `differential_swerve/` を相対参照する。PhysXバリアントを保存し、駆動輪の箱状コライダーを前回試験と同じ半径34 mmの球（車輪ローカルZ=-27 mm）に置き換えた。22剛体・22外観メッシュ・21回転ジョイントの両端と参照ファイルを再読込で照合。ヘッドレスPhysXで仮の水平面に載せ、60 Hzで3秒後に21自由度を取得し、駆動輪3輪の床との距離は絶対値で0.001 mm未満だった。球は横方向に実際のトレッドより張り出す。
- 次の作業: 走行用のシーンで差動連動、オドメトリ、センサーを検証する。今回のUSDは資産単体で、前回の制御レイヤーとフィールドは未接続。

## 2026-11-28（上半身込みのFusion出力をUSD化）

- やったこと: 直前のUSDは足回り版。デスクトップで別に見つかった11月28日Fusion出力 `URDF_description`（検証PASS、30リンク・29ジョイント）を `exports/urdf/URDF_description/` にコピーし、88ファイルの一致と58個のメッシュ参照を確認。Isaac Sim 6.1で変換し、PhysXを選択した入口 `output/isaac-sim-2026-11-28-full/differential_swerve_full_physx.usda` を保存。
- 現在の状態: 30剛体・29ジョイント（固定1・可動28）、旋回/Z/R/グリッパーの形状と関節の種類・上下限を照合。駆動輪は新版URDFの円柱状STL由来のコライダーを保持し、球は使っていない。平面テスト3秒でPhysXは28自由度を認識。オドメトリ輪・スライダーの当たり判定が床に触れ、駆動輪2番は約33 mm浮いた。検証用シーン上だけでオドメトリ系の当たり判定を全て切ると3輪とも接地した（床との差は0.003 mm未満）。作成したUSDでは当たり判定を保持。
- 次の作業: オドメトリスライダーの初期位置・下限・ばねと床からのクリアランスを見直し、3輪の荷重と低速での転がりを確認する。上半身の実機相当の駆動・走行試験は未実施。

## 2026-11-28（上半身付きUSDの接地調整と低速試験）

- やったこと: `output/isaac-sim-2026-11-28-full/differential_swerve_grounded_physx.usda` を別レイヤーとして作成。駆動輪の円柱状STL（半径45.73 mm）を、外観トレッドに合わせた半径34 mm・幅24 mmのPhysX円柱に変更。測定輪は外観から求めた半径29.14 mmの円柱状メッシュ（凸包）に変更。測定輪スライダーは全ストローク27.5 mmを維持し、水平面で接地する位置を中心に上17.5 mm・下10 mmへ配置。ばねは従来試験の仮値500 N/m・5 N·s/m、接地位置で250 gf相当のばね力。PhysXのarticulation sleepThresholdを0に設定。
- 現在の状態: Isaac Sim 6.1 / PhysXで上半身付き28自由度を認識。水平面で駆動輪の法線力49.8〜67.7 N、測定輪3.87〜3.92 N（平行にそろえた+X姿勢）を確認。車輪へ直接0.5 rad/s相当を指令し、3秒で+Xに36.3 mm、+Xから35度に29.0 mm進んだ。35度試験の横ずれ0.42 mm、走行末の駆動輪3輪の床との差は0.003 mm未満。車輪速度は約0.23〜0.31 rad/s。試験用ドライブは試験シーンにのみ設定。
- 次の作業: スライダーの実測ストローク・ばね力を照合し、差動駆動とフィールドをつないで評価する。測定輪のローラーによる横方向の自由度は今回の円柱状当たり判定では再現していない。上半身の動作試験は未実施。

## 2026-11-28（GitHub認証・リモート確認）

- やったこと: gioで開いたブラウザーのデバイス認証を完了し、GitHub CLIのキーリング保存とGitのHTTPS接続を確認。GitHubで全状態のPRを検索し0件。origin/mainをfetchした。
- 現在の状態: ローカルmainは3f98090、origin/mainは1a27499で12コミット先行。作業ツリーへの取り込みは未実施。リモートに駆動閉ループ、中央USB/CAN診断、オドメトリの追加がある。
- 次の作業: ローカル差分を整理してからリモートの更新を取り込む。

## 2026-11-28（実機の足回り制御をIsaac Simへ接続）

- やったこと: `simulation/isaac_sim/` を追加。Gitの中央ツイスト配分・操舵軌道を200 Hz、STM32の `unit_controller.c` を1 kHzで実行。USDの操舵軸位置・車輪半径・符号を読んで仮想回転数をフィードバックし、C620電流指令を操舵・駆動関節トルクに換算する。操舵・駆動のPhysX速度上限はSTM32設定から取得。上半身は試験中だけ可動範囲内で保持。
- 現在の状態: 上半身付き・接地調整済みUSDで3秒ずつ試験。0.10 m/s指令で車体+Xに146 mm、+Yに162 mm。+0.40 rad/sで32.1°旋回、並進約2 mm。指令末の実値は0.080、0.088 m/s、0.260 rad/s。ゼロ指令2.5秒後は前進残速0.0027 m/s・横移動残速0.0001 m/s・残留旋回0.010 rad/s。中央ホスト試験・STM32ホスト試験はPASS。起動時設定を共有後もSTM32のDebug BINは同じArm GCCでバイト一致。
- 次の作業: モーターのトルク定数・反映慣性、測定輪の横方向摩擦を実機で照合し、速度追従と停止距離を詰める。試験は平面でのヘッドレス実行。CAN、実機への書き込み、上半身の動作制御は未接続。起動手順は `simulation/isaac_sim/README.md`。

## 2026-11-28（GitHub mainの取り込み）

- やったこと: `main` を `3f98090` から `1a27499` へfast-forwardし、12コミットを取り込んだ。更新が重なった62ファイルの元データは `.git/before-pull-2026-11-28-nkytt2_g/` に退避。
- 現在の状態: ローカルとorigin/mainは同じコミット。Isaac Sim向けのローカル設定変更と進捗追記を再適用。STM32ホスト試験2件とSim制御ライブラリのビルドは成功。
- 次の作業: Linuxの中央ホストビルドは `firmware/src/protocol/drive_can.c` の符号付き・符号なし比較が `-Werror` で失敗する。確認時だけ `-Wno-error=sign-compare` を指定するとホスト試験2件が通過した。

## 2026-11-28（最新RC制御とROS 2 Jazzyランナー）

- やったこと: GitHubから実機RCブランチ `claude/drive-control-2026-11-16` の `6a7fdfa` を取得し、Isaac Simのビルド入力に固定。中央 `rc_targets`・`yaw_feedback` と、STM32の `drive_rc_configure`・`drive_rc_alignment_scale`・`unit_controller` を使用。600 rpmの共通指令上限。旧シミュレーター用設定コピーを廃止し、現行mainのSTM32起動時設定に復帰。
- ROS 2: upstream文書のmini PCローカルランナー仕様を確認し、Isaac Sim同梱Jazzyを使う `simulation/isaac_sim/run_ros2.sh` を追加。既定はDDSドメイン96・同一PC内。`/dsd_sim/cmd_vel`、`/dsd_sim/odom`、`/dsd_sim/clock`、`/tf` を接続。最新指令が250 ms途切れたらゼロ速度指令へ遷移。起動手順は同ディレクトリのREADME。
- 現在の状態: 別ROS 2プロセスから0.16 m/sを指令。2.7秒時点で前進585 mm・速度0.197 m/s、送信停止後5.0秒時点で残速の絶対値0.0013 m/s。250 ODOMフレームとTFを受信。単独試験で横移動333 mm・その場旋回52.8°（各2秒）。上流中央8件、STM32 10件のホスト試験はPASS。
- 次の作業: 接地向け電流FFとシミュレーターの摩擦・モーター定数を照合し、速度の上振れを調整する。実機USB/CAN、F405・LiDAR融合、上半身の動作制御は今回のランナーから未接続。

## 2026-11-28（ROS 2 TFを上半身付きURDFに更新）

- Ubuntu引き継ぎコミット `5ba8522` 内の11月28日版 `URDF_description/urdf/URDF.urdf` と作業ツリーのSHA-256一致を確認。ROS 2ランナーはこのURDFの名前・親子関係とUSDのジョイントを照合し、可動28本の姿勢をPhysXから配信。車体固定リンク `base_link → 139` は `/tf_static`。機体中心の `odom → base_link` は `/dsd_sim/odom` と同じ高さ・3D姿勢・時刻を使用。
- Jazzyの別プロセスから横移動を指令し、TF全30本（odomから機体まで1＋機体内29）を確認。odomからグリッパーまでの探索、駆動輪の回転、R軸の初期位置0.125 m、OdometryとルートTFの一致を確認。
- 次はLiDARとIMUをセンサーとして追加するときに取付TFを確定する。11月28日版URDFに単独のセンサーリンクはなく、今回の配信には含めていない。座標は `docs/control/ROBOT_TRANSFORMS.md` に追記済み。

## 2026-11-28（Isaac SimでOptunaとQ学習の比較ベンチを追加）

- `simulation/isaac_sim/rl_optuna.py` は実機由来の足回り制御に渡す速度指令の倍率をQ学習し、Optunaで学習率・割引率・探索率を探索する。倍率は0.55〜1.25、停止指令はゼロ。既存のPhysXベンチを再利用し、SQLiteの試行履歴・Qテーブル・基準との比較を保存する。
- `--quick --trials 1 --episodes 2` で実際のIsaac Simを使う一連の処理を確認。検証スコアは0.792→0.332、未使用の反対方向指令では両方0.771で改善を確認できず。成果物は `tmp/isaac-rl-smoke/`。ROS 2ランナーの起動も再確認済み。
- 次は学習条件を増やして横移動・旋回・逆方向で評価する。現在のQ学習はIsaac Sim直結で、Isaac Labのタスク登録には未接続。

## 2026-11-28（Isaac Lab 3.0 Early Accessを導入）

- 既存Isaac Sim 6.1と対応するIsaac Labタグ `v3.0.0-EA`（`ae37b02`）を `~/projects/IsaacLab-6.1` に導入。専用 `.venv` へIsaac Sim 6.1.0.0、RSL-RL 5.4.1、Optuna 5.1.0をインストール。
- RTX 5070 Ti上の `cuda:0` でテンソル演算を確認。Isaac Sim PhysX上の `Isaac-Cartpole` 8環境をRSL-RLで1イテレーション実行し、`model_0.pt` を保存。起動ログは `tmp/isaac-lab-cartpole-smoke.log`。
- 次は差動スワーブの制御・USD・報酬をIsaac Labの独自タスクに接続する。現在の差動スワーブ用Optuna試験は別途Isaac Sim直結で動作確認済み。

## 2026-11-28（接地摩擦を振ったOptuna探索）

- Isaac Sim直結のQ学習ベンチに `--friction` と `--holdout-friction` を追加。各指令を複数の仮の接触係数で走らせ、検証では最悪の係数条件の平均スコアをOptunaで最小化する。係数と条件別スコアをSQLiteとレポートに記録する。
- PhysX上で学習・検証の係数0.05、0.85と未使用の係数0.40を使い、前進軸のみ1試行を完走。検証の最悪スコアは0.75031→0.48135。未使用の係数と逆方向を組み合わせた評価は両方0.71249。実機の同定値と学習の汎化は未確認。成果物は `tmp/isaac-rl-friction-smoke/`。
- 次は床・機体構成を記録して、接地時の車輪速度・電流・操舵と独立した車体速度を同期取得し、滑りが出る境界から摩擦の探索範囲を絞る。

## 2026-11-28（12月中旬の運用に向けた改善ループ案）

- ユーザー予定は12月中旬から本格運用。Sim-to-Real／Real-to-Simで実機ログを回す段階はその先。先行準備として、シムの探索結果をCodexが読み、次の試験条件を提案する流れを検討。
- 初期案は `report.json` とOptunaの試行集計をCodexに渡し、比較に使った試行・仮説・次の指令や探索条件をJSONで受け取る。ローカルランナーが許容範囲と試行予算を検証してから次のシム試験を実行する。探索中に参照する検証条件と、採否に使う最終評価条件を分ける。
- 最初の題材は、仮の摩擦を振った試験で検証スコアが改善し、未使用の摩擦と逆方向の組み合わせでは差がなかったケース。摩擦・指令方向を一つずつ変えて差の要因を切り分ける。API呼び出しと自動実行の実装は今後。

## 2026-11-28（Codex提案からシム比較まで2ラウンドを接続）

- `simulation/isaac_sim/codex_loop.py` は既存のOptuna試行と比較スコアをログイン済みCodex CLIへ渡し、指定した候補から選んだ次の試験と理由をJSONで受け取る。ローカルで候補を検証し、同じ物理条件で倍率1.0と保存済みQ方策を比較する。元のUSD・制御・シムコードのハッシュも照合する。
- 実際のCodex呼び出しとIsaac Simで2ラウンド完走。摩擦0.85で方向だけ反転した試験は0.72937で同点。前進のまま摩擦を0.40にした試験は0.76269→0.46909。成果物は `tmp/isaac-codex-loop-verified/`。
- 今回は既存方策を固定した診断。次は方向と摩擦の組み合わせを増やし、同じ形式で探索設定の次候補を提案・再学習する。採否に使う評価条件は診断ループから独立させる。

## 2026-11-28（並列探索と制御改修を繰り返す運用像）

- ユーザーの狙いは、多数のシム試行でスコアを下げ、頭打ちの兆候からCodexが仮説を立て、制御ロジックの変更案を複数試し、その結果を次の探索へ戻す流れ。前項の2ラウンド試験は診断と実行を接続した段階。
- 案として、Isaac Lab内で摩擦・指令・乱数シードの異なる環境をバッチ実行し、Optunaの試行と制御改修案をランナーが管理する。制御案ごとにコミットと独立した試行履歴を持たせ、同じ計算予算・シード・評価条件で現行制御と比較する。
- 固定の検証条件でスコア推移を追い、最近の完了試行での改善が再試験のばらつきより小さくなった段階で、条件別の追従・停止・電流・操舵ログをCodexへ渡す。採否用の最終評価条件は探索・診断から独立させる。
- 現状の差動スワーブは1環境ずつIsaac Sim直結で実行。次はIsaac Labに実機Cコア付きの差動スワーブ環境を接続し、直結の基準と照合してから、RTX 5070 Tiで環境数ごとの処理量を測る。摩擦の範囲は引き続き仮値として扱う。

## 2026-11-28（実機制御をIsaac Labの並列ベンチに接続）

- `simulation/isaac_sim/lab_batch.py` で既存USDを1つのIsaac Lab PhysXシーンに展開。各環境がピン留めした実機由来のC/C++制御状態を個別に持ち、1 kHzのバッチ呼び出し内で中央200 Hz・ユニット1 kHzを維持する。C ABIのバッチと単体呼び出しは、3種類の指令で250周期の電流出力が一致した。
- 前進0.16 m/s・摩擦0.85の1環境では旧ベンチ0.75031、Lab GPU 0.75346、Lab CPU 0.82047。GPUの停止距離は旧0.03960 mから0.04059 m、ピーク電流は3513から3721 raw。旧ベンチとの照合はこの前進1条件で実施。
- RTX 5070 Tiで1・8・32・64環境が完走し、駆動・停止の計測区間で約179・1413・5333・10470環境ステップ/秒。CPUは1環境約3844、64環境約24989環境ステップ/秒。同じ64環境のスコアはGPUとCPUで差があり、同一条件を割り当てた環境間の最大スコア幅はそれぞれ0.114と0.182。集計は `tmp/isaac-lab-batch/`。
- 次は同じバックエンド・環境配置で候補と基準を評価するOptuna接続と、反復測定から頭打ちを検出する集計を追加する。現時点の並列ベンチは固定制御を測る段階。

## 2026-11-28（Isaac Labのドメインランダム化）

- `lab_batch.py --randomize` は各環境に接地摩擦とC620電流→トルクの換算倍率を割り当て、指令は前後進・左右移動・左右旋回を均等に配置して大きさを振る。初期範囲は摩擦0.25〜0.85、トルク倍率0.90〜1.10の仮値。シード・範囲・実際の環境別条件をJSONへ保存する。
- CPUで24環境を同じシードで2回走らせ、条件とスコアが全件一致。別シードで条件が変わること、GPUでも同じ条件の24環境が完走すること、従来の摩擦固定ケースの全指標が一致することを確認。CPU/GPU間には同じ条件でもスコア差がある。結果は `tmp/isaac-lab-randomization/`。
- 次はOptunaの候補間比較で環境配置とシードを共用し、別シードの評価結果を使って頭打ちと汎化を確認する。実測同定後に探索用の物理範囲を見直す。

## 2026-11-28（夜間探索・昼の実機試験・Real-to-Simを接続）

- `simulation/isaac_sim/campaign.py` を追加。Optunaで速度指令倍率を並列評価して試行をSQLiteに保存し、Codex CLIが途中・エラー時・終了時の集計を監視する。別シードの同一配置で最良候補と基準を比較し、日中用の試験指令・計測テンプレートを出力する。
- Real-to-Simは日中の前進・横移動・旋回の基準ログで摩擦とトルク換算倍率を絞り、独立の後退ケースで旧レンジの中央値との改善を確認する。承認条件を満たした範囲を翌晩の `--calibration` へ渡せる。
- 短縮試験で2候補の並列探索、実際のCodex途中・終了レポート、日中用8指令の出力を確認。模擬計測では摩擦0.85・トルク倍率0.90を選び、後退の誤差が0.01971→0.000077に低下。新しい範囲で翌晩相当の短縮探索も完走。成果物は `tmp/isaac-campaign-verified/` と `tmp/isaac-campaign-next-verified/`。
- 8時間連続運転と実機ログでの同定は未実施。現在は昼の操作・ログ入力を手動で行い、夜間は速度指令倍率を探索する。将来の制御コード改修の自動比較は次の段階。

## 2026-11-28（夜間探索を起動し、実機モーションCSVの集計を追加）

- 22:43 JSTに `dsd-campaign-20261128-night.service` を開始。シムはCPU、1候補24環境、2候補同時、探索時間上限8時間。30波ごとおよび開始・終了・エラー時にCodexが監視する。出力先は `tmp/campaign-20261128-night/`。初回監視と探索が進行していることを確認済み。
- `simulation/isaac_sim/summarize_real.py` を追加。指令開始と同期した車体位置・速度のCSVから、シムと同じ50 ms刻みで追従・停止RMSと停止距離を集計する。繰り返しごとのばらつき、CSVハッシュ、床と機体構成を残す。
- 模擬の8試験×2反復で期待値と一致し、欠測ログをエラーとして検出。生成したJSONをReal-to-Simへ渡してシムによる再同定処理の完走を確認。実機操作と生ログの同期は現場作業。

- ユーザーがPC作業を続けるため、夜間探索サービスを停止。SQLiteに完了28試行を保存し、中断2試行は再開時に失敗扱いへ移す。再開はユーザーの指示待ち。

## 2026-11-28（上半身の旋回・スライド干渉プレビュー）

- 11月28日全体URDFにはθ/Z/Rの関節TF・上下限と上半身の粗いコリジョン箱があり、物理リミットJ501〜J506の取付TFは未収録。既存の足回りベンチは上半身を保持する。
- `simulation/isaac_sim/upper_motion.py` を追加。URDFの箱と `base_link` 基準の禁止箱でθ/Z/Rの指令経路を照合し、上下限または干渉で拒否した場合は直前姿勢を保持する。関節状態と仮想リミットを含むJSON、運動学プレビューUSD、任意の可動域サンプルを出力。物理スイッチの取付が分かれば親リンク付きのUSDフレームを追加できる。
- 例題では始終点とも離れている旋回が途中で仮の禁止箱に触れるため拒否。Zを100 mm上げて旋回すると通過。R=0.505 m指令はスライド板とグリッパーの既存箱が干渉するため拒否。範囲外の旋回も拒否。Isaac Simで生成USDの読み込みと時間変化を確認。成果物は `tmp/isaac-upper-motion/`。
- 隣接リンクのガイド・支持部は粗い箱同士が重なるため判定から除外。実機の可動域を決めるには、実スイッチとストライカーの取付座標、隣接リンク用の細分化したコリジョン、PhysXでの動的追従を詰める。夜間探索は停止中。

- 追確認でAH74505の筐体と `PLUNGER_OP_NOMINAL` の形状を全体USDから抽出。車体 `139`・昇降支柱 `z_frame_3`・昇降板 `aluminium_plate_2_1` に各2個、合計6個。各プランジャの親リンク座標と形状の出典は `tmp/isaac-upper-motion/switch-meshes.json`。独立したURDFフレーム、J501〜J506への確定対応、作動点は別途確認。

- AH74505の押し面と移動部品の形状をCAD上で照合しJ501〜J506を割り当て。Zの初回接触はJ503 −157.242 mm、J504 +201.508 mm。Z上側では昇降板の部品12が `z_striker`（+306.508 mm）より早く触れる。RはJ505収納 +306.336 mm、J506伸展 −66.690 mmで、CAD接触間は373.026 mm。RのURDF座標は伸びると減る。
- 上半身のシム用ガードとPhysXの別オーバーレイへZ −156〜+200 mm、R −65〜+305 mmを反映し、6個のCADプランジャ面フレームを追加。θは部品8の接触からJ端を照合したが、原点と連続角範囲の制限値は確認待ち。実機スイッチの導通点は要実測。成果物は `tmp/isaac-upper-motion/reconciled*.usd*`、数値とCAD出典は `simulation/isaac_sim/upper_limits_2026-11-28.json`。

## 2026-11-28（CADのモーター・伝達から上半身の動力学試験）

- FusionとUSDからθ/ZにDAMIAO DM-S3519-1EC、RにM2006 P36＋C610、グリッパーにDS3225 270°を確認。θの外部伝達は32歯→90歯、Zは3 mmピッチ32歯の固定ベルトモデル、Rはモジュール1・36歯ラック。メーカー出力軸の定格に外部効率0.90を仮定し、軸の連続上限はθ8.86 Nm、Z206 N、R50 Nとした。
- `simulation/isaac_sim/upper_actuator.py` に固定車体でθ/Z/Rへ力・トルクを入れる試験を追加。可動域・禁止箱の経路確認、5 msの制御、1 msのPhysX積分、速度に応じたトルク制限、重力補償、位置・rpm・トルクのログを用いる。粗いCADプロキシの自己接触は元モデルと同様に無効にし、干渉ガードで経路を判定する。
- 定格速度相当の20%設定でZ 100 mmが1.10 s、θ 65°が0.80 s、R 140 mmが1.20 sで整定。規定外のR 340 mm指令は拒否し、残る復帰を含む5指令が完了。PhysXの50 Hzログと再生USDは `tmp/isaac-upper-actuator/`。
- 実機データは未照合。効率、粘性抵抗、制御ゲインは試験用仮値。DS3225は5 Vの仕様を記録し、ホーンからURDF直動スライダーへの機構が未確定のため試験中は保持。夜間探索は停止中。

## 2026-11-28（グリッパー0/1とRスライダーのカメラ）

- ユーザー指定でサーボをDS3225 180°版に修正。URDFの60 mmストロークを維持し、0→0 mm、1→−60 mmに割り当てた。位置ドライブで両端を往復し、経路判定にはグリッパーの実際の位置も使う。PhysXのログで0→−60→0 mmを確認。
- CADからWaveshare OV4689 4MP USB Camera (A)を確認。レンズ面の座標と光軸を元にRリンクへ下向きRGBカメラを追加。公称92°を対角画角として扱い、画像の上下と実機画角の校正は保留。
- Isaac Simではカメラ付きUSDを生成。ヘッドレスRTXの継続取得では空フレームが出たため、MP4は同じUSDをBlenderの別プロセスでレンダリングした。672×380、8 fps、46枚をデコードし視点変化を確認。成果物は `tmp/isaac-upper-camera/`。

## 2026-11-28（φ65 mmボール、かご、カメラ円検出）

- 公開時の見通しを優先し、新規のフィールドと認識コード、レイアウト、使用方法を `simulation/isaac_sim/perception/` にまとめた。シム全体の入口は `simulation/README.md`。動画・画像・試行成果物はGit管理外の `tmp/` に保存。
- フィールドUSDにφ65 mmボール3球と、内寸150×150 mm・高さ75 mmの仮のかごを置いた。OV4689の既存カメラ軌跡で46フレームをレンダリングし、OpenCVによる橙色マスクと円形度で候補を検出。28フレーム・42件の検出があり、42件の中心が対応するCAD投影の10 px以内、最大4.72 px。3球目は今回の動作では検出に至らず、途中フレームで機体に隠れることを確認。実機の色しきい値は現場映像で調整する。
- ユーザー指定で注釈付き動画と画像を生成し、`xdg-open` で既定アプリに渡した。成果物は `tmp/isaac-perception/`。

## 2026-11-28（シム開発の区切りとローカル保存）

- 再開入口は `simulation/README.md`。11月28日版のURDF/USD、足回りとROS 2、Isaac Lab並列探索、夜間キャンペーン、上半身のリミット・駆動シム、OV4689とφ65 mmボール検出までを保存。
- 夜間探索はユーザー指示で停止中。完了28試行、中断2試行。自動再開の予約なし。次はユーザーの再開指示に合わせて探索を継続し、実機検証では独立した車体速度と指令の同期ログを使う。カメラのライブROS 2配信と実機画像での認識は後続。
- シムと生成済み成果物のローカルチェックポイントは `~/projects/DSD-session-checkpoints/2026-11-28-isaac/`。元作業ツリーのステージングは行っていない。

## 2026-11-28 関東春ロボコン2027の競技フィールドUSD

- フィールド図1.00とルール2.00から、7.000 × 6.924 mの床、木枠、テープ、白いφ20 mmプラント30枚、サプライ30球、キャンプ2個、フロント4個を作成した。[フィールドUSDと寸法](simulation/isaac_sim/fields/README.md)
- 床はロンリウム想定で静摩擦0.60、動摩擦0.50。かごは指定品N-7876の公称外径295 mm、高さ350 mm、質量750 gを反映し、底径と網目は商品写真から概算した。
- USDの配置・物理材質の読み戻し、俯瞰と商品写真に対する形状照合、Isaac SimのPhysXで床への接地とフロントへのボール落下を確認済み。次は車体シーンへ参照して走行・把持を評価する。かごの実寸モデルが入手できた段階で差し替えられる。

## 2026-11-28 競技フィールドでOV4689のかご・ボール円検出

- 前回のOV4689付き上半身動作USDと競技フィールドUSDを合成し、フィールド全体の相対位置を変えた3視点を同じカメラ軌跡でレンダリング。RGBから赤青ボールの円と第2フロントの開口縁の円を検出した。かごは画角に収まらないため、銀色の弧から画面外の中心も推定する。
- 各46フレーム（672 × 380、8 fps）で、赤37件／23フレーム、青37件／23フレーム、かご6件／6フレーム。USD投影との最大中心差は順に3.42、4.09、12.34 px。旧橙色検出のJSONは変更前と一致。動画・画像・計測結果は `tmp/isaac-competition-perception/`、再現手順は[カメラ認識試験](simulation/isaac_sim/perception/README.md)。
- 次は、他の視点と実カメラの映像で、かごの短い弧・ボールの遮蔽・照明変化に対する検出を評価する。

## 2026-11-28 円検出映像のかご配置を修正

- 元の3視点はかごと機体のCAD境界が重なるため撮り直した。かご用は同じカメラ取付位置でZ=195 mm、R=295 mmから旋回するPhysX軌跡を生成。赤青は元の腕軌跡を使い、フィールドの向きを変えた。
- 全収録姿勢のCAD境界箱と全かごの外径円柱を照合し、合成時に5 mm未満を拒否。修正版の保守的な最小隙間はかご視点18.8 mm、赤青視点は各317.8 mm。旧版3視点が拒否されることも確認した。
- 新映像はかご8件、赤青各38件。USD投影との最大中心差はかご20.09 px、赤4.25 px、青4.66 px。動画・俯瞰画像・計測結果は `tmp/isaac-competition-perception-clearance/`。実カメラでの評価は次工程。

## 2026-11-29 夜間のIsaac Lab探索を再開

- ユーザーの指示で00:33 JSTに `dsd-campaign-20261128-night.service` を再起動。入出力モデルと制御ライブラリのハッシュを前回設定と照合し、同じ `tmp/campaign-20261128-night/study.sqlite3` を使用した。
- 前回の完了28試行を引き継ぎ、中断した2試行は失敗として記録。再開後の最初の2試行で完了30まで進んだ。CPU・1候補24環境・同時2候補、探索は再開から最大8時間。終了後に別シードで基準と最良候補を比較する。

## 2026-11-29 夜間探索完了と別シードの比較結果

- 08:34 JSTに正常終了。完了3,988試行で最良は試行3490の速度指令倍率0.750148（探索範囲0.75〜1.25）。前後・左右・ヨーの通常指令を一律に掛け、追従誤差は元の目標に対して算出。摩擦0.25〜0.85とトルク換算倍率0.90〜1.10は試験条件として振った。
- 別シードの同一24条件のペア比較で、倍率1.0→0.750148は総合スコア0.5810→0.3646（37.3%減）、正規化した追従RMSの平均0.574→0.482（15.9%減）、停止中速度RMSの平均0.373→0.281（24.8%減）、停止指令後0.5秒の平均XY移動量19.6→14.5 mm。20/24条件で各条件のスコアが改善し、両設定とも失敗0。試験データは `tmp/campaign-20261128-night/holdout-*-sim.json`。
- 倍率は探索下限付近。実機の検証は未実施で、比較指令と計測テンプレートは同フォルダーの `day-tests.json` と `day-measured-template.json`。

## 2026-11-29 駆動基板のステア制御ゲインを優先

- 上位指令倍率に先立ち、STM32駆動基板のステア角・角速度ループを調整する方針。Isaac LabにRC制御コミット6a7fdfaaの `unit_controller` を1 kHzで呼ぶ試験を追加。同じ操舵軌道を入力し、停止・回転の両条件で角度と電流を測った。
- 16候補×6条件を選別し、独立10条件で角度RMS 1.411→0.338°、平均整定0.578→0.483 s、最悪整定0.788→0.608 s。最悪オーバーシュート0.172→0.099°、ピーク4000 rawは両方同じ、平均飽和時間0.473→0.474 s。候補は角度P 5.5、動作中角度P 3.5、角速度PI 180/50、制動P倍率1.5。
- 車体レベルの別24条件では倍率1.0で総合スコア0.581→0.574、車体速度追従RMSはほぼ同等。旧シムAPIの電流出力は合成入力2,000サンプルで従来ライブラリと一致。候補はシムで再現済み。実測ログと比較し、次に実機の低速操舵で段階的に確認する。成果物は `tmp/isaac-steer-tune/`。

## 2026-11-29 ステアの速度帯別ゲインでセンサー遅延時の追従を改善

- 前回のステア候補を基準に、加速・制動フィードフォワードと速度帯別の角速度Pをシムで比較。固定の角速度P=180では、3 ms遅延を入れた一部の条件で操舵後の振動が残った。候補は角速度P=92（0 rpm）→128.8（60 rpm以上）を既存のスケジュールで補間し、動作中角度P=4.9、制動フィードフォワード=0.50、制動時P倍率=1.35。
- 新規12条件（遅延0〜3 ms）の比較は、平均追従RMS 0.453→0.360°、整定9/12→12/12、共通9条件では平均0.410→0.401 s。平均電流飽和時間0.603→0.352 s、最大4000 raw。最悪オーバーシュート0.759→0.848°。飽和時間は各軌道の評価窓だけを集計するよう修正し、従来10条件は再実行で0.448→0.449 s。
- 新候補と再現条件を `simulation/isaac_sim/` に保存。波形と比較ログは `tmp/isaac-steer-feedforward/`。実機のセンサー遅れ・振動を計測し、同じ基準で候補を比較する。ファームへの適用と書込みは未実施。

## 2026-11-29 車輪・ステア同時指令のひし形包絡の検証

- ユーザー指定で、ステア単軸から車輪・ステア同時指令へ評価対象を変更。固定車体のPhysXで全3ユニットに、モーターA/B座標の7×7点を正負両方向で入力した。現行操舵90 rpm枠とモーター上限で決まる全包絡を切替可能。後者はシム内だけ341.1 rpmまでの操舵指令を試す。
- 角速度、車輪PI、定常摩擦FF、飽和時の積分戻しを調整。3 ms遅延、ステア0.12/車輪0.07 N·mのモデル負荷で、通常422.1 rpm包絡47/49、保護469 rpm包絡43/49が追従・整定・回転数条件すべて通過。両包絡とも49/49で整定。保護包絡ピーク468.7 rpm、電流上限4000 raw。
- 保護包絡の未通過は純駆動正逆とその近傍。純駆動1364 rpm指令は負荷あり約1128 rpm、接触無効・無負荷でも定速2秒を通じて4000 rawに達し約1145 rpm。次は高回転域のトルク換算と回転抵抗を実測に照合し、純駆動側を詰める。候補は固定治具用。実機の上限・ファーム書込みは未変更。ログと分布図は `tmp/isaac-steer-max-rpm/`。

## 2026-11-29 高回転のシム剛体上限を修正・49点再検証

- 7月7日の空走ログを再集計し、純駆動実測が正逆約1363 rpm、終盤の差動電流指令約197〜231 rawであることを確認。旧PhysX治具の約1145 rpm頭打ちは、車輪剛体の既定角速度上限で再現。治具内で剛体上限に数値上の余裕を与え、同じ制御・同じ4000 raw上限で無負荷約1365 rpm、定速飽和率100→0%を確認。
- 修正後の車輪FF倍率0.10で、保護包絡469 rpmの7×7点が3 ms遅延・モデル負荷を含め全49点通過。別の負荷・遅延条件および1.2秒ランプでも各49/49、最大モーター回転数468.9 rpm未満。純駆動の負荷あり定速平均±1363.25 rpm。通常計画包絡も49/49。空走500〜約1363 rpmの7比較点で、等価抵抗0.04 N·mのモデルと実機電流指令の差は約20 raw RMS。
- 結果は固定治具のシム評価。新候補の実機接地・連続高負荷は未検証。次は同じ試験条件の実測電流・速度から負荷モデルを詰め、包絡上の点間を移動する軌道も評価する。ログと合否マップは `tmp/isaac-envelope-high-rpm/`。

## 2026-11-29 右壁基準の直動試験をUbuntuのPhysXでリハーサル

- 共有実機記録 `ad76bab` から、20 rpm・35 cmでの往復完了と、45 cmの往路で単発欠測から復帰し折返し待機で連続2欠測停止した経緯を確認。Ubuntuには最新の現地生ログが未同期。
- `simulation/isaac_sim/right_wall_straight.py` で実機側の試験状態機械・壁フィット・方位保持・並行操舵を使い、接地したPhysX機体のSTM32制御へ各輪の目標を入力する。舵合わせ、折返しと帰着の静止待ち、障害物・欠測時の判定とゼロ指令を記録する。試験計画とログはケース別に保存。
- 20 rpm計画の4ケースはすべて期待どおり。35 cmは始点前方3.3 mmで往復完了。45 cmの往路1欠測はF405で継続し25 ms後に復帰して往復完了。折返し待機中の連続2欠測は2枚目を受けた周期で停止し、復路指令ゼロを維持。前方障害物は26.9 cmで検知、5 ms後に指令ゼロへ移行。集計と比較図は `tmp/right-wall-straight/review-2026-11-29/`。
- 共通ランナーの既存44テストを通過。既存のTwist経路は旧ブリッジと合成入力2,000周期の電流出力が一致。実機操作・書込みなし。次の現地試験では現地プロファイルと生LiDAR/F405ログを使い、右壁フィットの棄却と励磁OFFの読戻しを照合する。

## 2026-11-29 右壁直動の実機地図をIsaac Simに取り込む経路

- ROSの地図YAML・PGMから、メートル単位の床・占有セルの衝突形状を持つUSDを生成する。直動ランナーに地図上の機体始点と機体基準LiDAR取付を入力し、同じ占有グリッドから模擬スキャンを生成する。観測がないセルからは反射を作らない。
- 10 mmの合成地図で、原点オフセットと90°のコース方位を使った3 m・4.5 mの静止照合を確認。13地点・19地点で右壁を追跡し、前方を塞いだ地図は試験前の照合で検出。座標、未観測、占有セルのUSDへの変換に関する単体3件を通過。
- 同じ合成地図をPhysXへ配置した35 cmの往復は、計画の往路20 rpm・復路10 rpmで完了。帰着は始点前方4.2 mmで静止。3 m・4.5 mは静止スキャンの照合まで。成果物は `tmp/real-to-sim-course/`。
- 実機地図の本体と走行ログはUbuntuで未確認。次はMini PCの地図ペアでUSDを生成し、保存した床印の機体姿勢・LiDAR取付を使って、3 mの始点と折返しの実測スキャンを照合する。手順は `simulation/isaac_sim/README.md`。

## 2026-11-29 Isaac Simのキーボード手動走行

- ユーザー指定でキーボード操作に切替。追従カメラ付きのIsaac Sim画面から、Spaceを押しながらWASDで並進、Q/Eで旋回する。Space解放とフォーカス喪失で指令ゼロ。
- 接地したPhysXの同じ足回り制御を使って起動。機体の表示、キー入力による走行とゼロ指令への復帰を確認し、手動操作用にウィンドウを残した。再起動手順は `simulation/isaac_sim/README.md`。
- 初回の画面上で日本語IMEが走行キーの連打を文字として拾っていたため、手動走行ウィンドウをX11のキー状態の直接取得に変更。追従中の動きを読めるよう床の1 m目盛りを追加。再起動後に入力で位置が変化し、停止指令へ戻ることを確認した。
- 上下バウンドと前進時の舵角について、キーボード操作を共通の並行操舵・旋回軌道に接続。前進は全輪0°、3輪が±5°に揃ってから駆動。駆動タイヤは同じ中心と半径34 mmの球接触で近似した。
- 同じ旋回→前進および横移動→前進の入力で、車体Zのピーク間振幅は8.43／9.40 mmから0.1 mm未満。全輪の前進舵角±5°到達は0.38／0.50秒（シム時刻）。別走行の実リンク軸と角速度を検証し、舵角は各+0.04／+0.04／+0.06°、全輪+233.8 rpmで機体+Xへ転動。実機のLiDAR正面は機体+Xと一致する記録を確認。比較ログは `tmp/isaac-keyboard/`。
- 11月28日版USDのHokuyo光学窓と背面形状を外形図と照合し、正面はCADの−Yと確認。キーボードの走行座標をCADから−90°回して、Wと全輪の前進舵をLiDAR正面に揃えた。各ホイールの実リンク軸・回転を確認し、前進時の転動方向の前方成分はいずれも+1.0。画面の緑矢印は同じ正面を示す。
- 手動走行に限り接地更新を10 ms、駆動基板コアは同じ観測に対して1 ms×10回・平均トルクとした。GUI計測は5 ms版の約0.3〜0.4×から起動後の実操作で1.00×に到達。直進0.5 m/sまで約0.30秒、停止入力から0.05 m/s未満まで約0.38秒（シム内）。5 msの接地比較で摩擦係数0.20→0.75は加速約0.05秒、停止約0.07秒の差。ログは `tmp/isaac-keyboard/`。
- キーボードの車輪指令上限を画面のスライダーで0〜600 rpmに可変化。W＋E/Qは共通の並行操舵＋ヨー混合で右/左カーブ、W＋D/Aは斜め移動。旋回分を含めた3輪指令は同率で縮小する。
- PhysXで右カーブ200 rpm設定時に前進0.710 m/s・右回頭30.06°/s、曲がったまま80 rpmへ落としたときに前進0.271 m/s・右回頭11.37°/s。左カーブ、前右への斜め移動、右その場旋回、0 rpmへの変更も確認。全サンプルで各輪の速度指令は設定値以内。ログは `tmp/isaac-keyboard/curve-rpm-probe.log`。
- ユーザー指定でキーボード操作の車輪指令上限を1200 rpmに拡大。床を160 m四方へ広げ、Rで始点・速度・操舵制御をリセットできる。
- 同じ前進入力を3秒間与え、600 rpm指令で前5.42 m・右0.34 m・ヨー−1.99°、1200 rpm指令で前7.92 m・右0.47 m・ヨー−2.35°。最後の0.5秒の各輪平均は600 rpm指令で648.8〜649.7 rpm、1200 rpm指令で1253.3〜1268.6 rpm。車輪指令の上限は両ケースとも確認済みで、PhysXの実回転には上振れが残る。計測は `tmp/isaac-keyboard/straight-{600,1200}rpm.json`。
- キーボード並進に既存RCランナーと共通のネイティブ方位保持を接続。PhysXのヨー角・角速度から補正を計算し、並行操舵ミキサーへ渡す。曲線入力・停止で解放し、次の並進開始時の向きを取り直す。右カーブ後の再捕捉、停止、後退、Rリセットを確認。
- 3秒の前進比較で、600 rpmの帰着右ずれ34.1→13.2 cm、最終ヨー−1.99→+1.06°。1200 rpmで右ずれ46.5→9.9 cm、最終ヨー−2.35→+0.53°。全サンプルで車輪指令は設定上限以内。方位保持はシム姿勢による比較で、右壁を使った横位置補正や実機データ照合は未実施。出力は `tmp/isaac-keyboard/heading-hold-{600,1200}rpm.json`。

## 2026-11-29 夜間試行に高速直動の方位保持を追加

- ユーザー操作で方位保持の不足を確認。600/1200 rpm、前後進、試験用の摩擦2条件で、方位保持なし・現行・ネイティブヨー角速度フィードバック等の候補を比較するバッチを `simulation/isaac_sim/heading_hold_trials.py` に追加。走行中の最大ヨー・最大横ずれ・加速中の車輪速度差を採点し、別の摩擦3条件で再試験する。
- 600 rpm・摩擦0.35の予備試験では現行の方位保持によって最大ヨー偏差2.63→1.08°、最大横ずれ5.1→17.7 cm。方位と横位置は両方で改善を判定する。候補はキーボードの走行設定に未反映。夜間用の全条件バッチは未開始。

## 2026-11-29 接地キーボードシムのアーム操作

- Space＋U/JでZ、I/KでR、O/Lでθ、Gでグリッパーを操作。WASD/QEの足回りと同時入力できる。Rは足回りとアームを初期姿勢へ戻す。CAD上半身プロファイルの可動範囲と干渉チェック、定格から求めた力上限を使う接地PhysX位置ドライブで実装。
- 接地PhysXでZ上昇・上限、Rの伸長、θ旋回、グリッパー両方向、走行しながらのZ上昇と目標のリセットを確認。キーボード画面に操作キーと実際の関節位置を表示。
- ユーザー指摘により、11月28日版シム用上半身プロファイルのグリッパー範囲を0〜+60 mmに修正。手動操作、固定台の動力学試験、およびPhysX出力の範囲が同じプロファイルを使う。接地試験と固定台試験で+60 mmに達して0 mmへ戻ることを確認し、手動画面を更新した。
- 手動アームでθ−166°、Z−94 mm、R+3 mm、グリッパー+60 mmの姿勢を確認。粗い衝突箱では通ったがUSDの詳細メッシュではRレールと車体の交差を再現した。昇降板・Rレール・グリッパーと車体の詳細メッシュを指令前に経路照合し、Z位置ドライブの自重による約9 mmの沈み込みを見込んで15 mm低い位置も検査する。
- 同じ姿勢へZを下げ直す接地試験で、Rレールを車体から約11.6 mmの間隔で停止し、上げる入力で退避できることを確認。結果は `tmp/isaac-keyboard/chassis-mesh-guard-final.log`。

## 2026-11-29 夜間の直進試行をF405と駆動基板の調整へ変更

- F405は手元のCの方位推定コアを使い、模擬ジャイロの50 Hz、50 Hz＋時定数20 msのLPF、100 Hzを比較。駆動基板は現行、ステア候補、車輪PI・定常FF・積分戻しの2候補とその組み合わせ。中央の方位保持は現行値。前後進・摩擦2条件・600/1200 rpmの144試行に続き、別の摩擦条件で選出結果を確認する。
- 600/1200 rpm前進の予備36件は終了コード0、車輪指令の上限違反0。100 Hz＋ステア候補の1200 rpmでは最大ヨー4.08→1.01°、横ずれ44.3→8.2 cm。600 rpmの横ずれは6.4→10.5 cm。1200 rpm時の観測ピークは1278→1287 rpmで、観測回転の上振れが残る。独立条件と実機は未検証。予備結果は `tmp/straight-f405-monitored-final-smoke-165656/`。
- Codex App Serverを既存のChatGPTログインで接続し、進捗・終了時の日本語要約を受信。実行中の集計値を2分ごと、10分間進捗が止まった時点、終了時に渡す。シムが候補を決め、失敗と要約をローカルファイルに残す。
- ユーザー指定で夜間試行を11月29日22:00から同日24:00（11月30日00:00 JST）へ変更。旧タイマーを停止し、`dsd-straight-f405-20261130-midnight.timer` の次回起動時刻を確認した。出力は `tmp/straight-f405-20261129-night/`。次は本試行が独立条件でも直進性を改善したか、観測回転の上振れも含めて確認する。実機ファームの書込みは未実施。

## 2026-11-29 上半身基板での先端経路生成を検討

- 上半身F405が先端目標を受け、車体との干渉を避けるθ・Z・R経路を生成する構成を検討。既存URDF/USDからリンク別の簡略衝突形状を用意し、基板側は直接経路と退避姿勢を経る候補の全区間を判定する案。既存シムで確認したのは手動指令の干渉ガードまで。
- 次は既知のRレール干渉姿勢を含めてシム上で簡略形状による経路判定をUSD詳細メッシュに照合し、F405上の最悪計算時間を測定する。経路生成は今回未実装。

## 2026-11-29 自己位置推定の平行壁走行で改善ループ

- 模擬走行の前後進・4乱数種で従来の全26走査棄却を再現。壁法線変位・yawに限定した再照合を追加し、部分補正を状態に明示。全104走査で部分補正を採用。
- 横位置RMSEは43.3 mmから5.4〜7.7 mm、yaw RMSEは1.19°から0.158〜0.180°。壁沿い位置は直接補正できず、RMSE 19〜20 mm。次は地図と実壁の形状差を含む同期ログで部分補正を評価する。
- 部分補正ゲイン0.5・0.75・1.0を比較。独立ノイズでは1.0が最良だが、別seedの走査単位の相関誤差2条件では横位置RMSEの最悪値が順に14.9、17.0、20.3 mmとなり、初版ゲイン0.5を採用した。再現は `python -m simulation.isaac_sim.localization_corridor_trials --gain-sweep`。

## 2026-11-29 上半身先端経路のシム照合

- URDF/USD由来の簡略形状で先端XYZから経路を生成するCコアを実装。低い位置での直接旋回を拒否し、Zを上げた3区間の迂回を生成して詳細メッシュで照合した。F405向け出力なしベンチはビルド済み。次は基板での計算時間測定と実機の座標・追従余裕の確認。詳細は `firmware/PROGRESS.md`。
- 接地PhysXで0.35 m自動往復を新規実行し、帰着・停止を確認。走行ログを60 ms遅延で再生し、944走査採用、位置RMSE 0.44 mmを再現。走行指令は既存ランナー、自己位置推定はログ再生で評価。走行・比較・ゲイン試験ログは `tmp/localization-physx-zGBSyc/`。

## 2026-11-29 上半身3軸の原点出し

- Z上端→R収納→θ時計回りで二度当てする共有Cコア、モーターCAN換算と速度PIを実装。模擬CAN閉ループで3軸原点出しと異常停止を確認、F405ライブラリをビルド。次はJ401実受信と原点・保持条件を照合する。詳細は `firmware/PROGRESS.md`。

## 2026-11-29 夜間直進試行の監視をResponses APIへ移行

- 予約済みサービスが読む監視スクリプトを更新。進捗・停滞・終了の集計を同じ形式で送り、模擬APIで日本語要約の保存と未完了応答のエラー記録を確認。
- 次は作成済みキーを夜間サービスから参照可能にして、既存の予備試験結果で実APIの要約とモデル利用権限を確認する。

## 2026-11-29 大会フィールド上の自己位置推定・走行検証

- 関東春ロボコン2027のUSDに接地した車体を、第3トレンチへ赤・青側から閉ループ駆動。2回実行し同じ結果を確認。木枠のみの地図とフィールド衝突形状への模擬LiDARで、位置RMSEは赤56.1→6.0 mm、青57.7→4.8 mm。
- 往路0.85 mの終端整定に両側とも未達。16秒時点で目標との距離は赤52 mm・青114 mm、復路未実施。初期位置の水平走査を85.5→95.5 mmにすると木枠反射250→0本。次は終端制御と実走査高さを検証。詳細は simulation/isaac_sim/fields/README.md、ログは tmp/competition-localization/verified.json。

## 2026-11-29 大会フィールドの車体経路生成の進め方案

- 第3トレンチ入口の既存往復試験を基準に、直線の速度計画と終端追従を先に評価し、その後に車体外形を考慮した複数区間へ広げる案を整理。今回は相談のみで、実装・追加試験・設計確定はなし。
- 次の試験案は赤青で同じ条件を用い、沿線・横方向の誤差、指令と実速度、各輪の操舵応答を比較すること。

## 2026-11-29 競技シーケンスの作戦検討

- ルール2.00とフィールド図1.00から、キャンプ収納による搭載回数、フロントの完全進入、相手搭載時の退出を整理。内側2本を候補に、初回収納後すぐ運ぶ案と先に2回収納する案を比較する段階。作戦は未確定。
- 次は球とフロントの受け渡しに使える作業姿勢を確認し、初回20点の成立時刻と2本目までの時間を比較する。

## 2026-11-29 開幕4球・端トレンチ案のリードタイム分解

- 開幕の床上での球寄せ、キャンプ1〜4球の収納、5球目の携行、端のフロント搭載・完全進入・着地、球収納、退出を観測イベントに分解。球寄せの有無と収納数、対象トレンチの比較条件を分けた。中央にあるフロントへの事前収納はルール2.00 §2.7.8で不可。球を先に運ぶ場合の保持または仮置き方法は未確定。
- 既存の低速走行ログは競技タクトの根拠に使わない。次は同じ初期配置で寄せあり/なしの連続4球試行を採り、各収納時刻、寄せ後の球位置、車体の移動、失敗復帰を記録。かごを端で運ぶ作業は別計測し、最終的に出発姿勢をそろえて接続する。作戦・機構変更の決定なし。

## 2026-11-29 足回りの曲線追従を検討

- 手動PhysXの並進＋旋回実績と、大会フィールド試験の目標点追従・並行操舵分岐を確認。経路上の位置と車体方位から毎周期の車体速度を生成し、既存3輪配分へ渡す案を整理。相談のみで実装・試験・設計確定はなし。
- 次の試験案は、低速の直線→90°カーブ→直線を同じ経路で方位固定・接線追従の2通りで走り、横ずれ、方位誤差、途中最低速度、各輪の操舵追従を比較すること。

## 2026-11-29 開幕4球・端トレンチ案の相互レビュー

- 作戦、計時、ルールの3担当が互いの案を検討。開幕は4球収納の成立時刻を連続で採り、別試行で2球後の離脱と実際の先着時刻を比較する。寄せの効果は初期配置・使用球をそろえた寄せなしと比較。4球は搭載4回分で、搬送途中の再搭載にも1回を使う。次の球のためプラント側へ戻る走行と重なる場合は、まとめ収納で節約できる区間だけを計上する。
- リンク原点の水平到達だけでは据え置き投入の可否は決まらない。床で保持した球を同じ姿勢でかごの縁越しに運ぶ場合、モデルのZストローク356 mmに対し縁高350 mmで名目差6 mm。球底・指・縁・車体の実位置を含めて一連の動作を確かめる。
- 端で球先行・後送を比較する共通終端は、同一フロントが相手側ヘッドに完全進入して接地、自球1個収納、機体が退出し次の走行に移れる状態。仮置き時に相手が先に搭載した枝では退出を優先し、残った球・権利・時間を別集計する。試合用作戦は未決定、追加の実機走行・計時なし。
- 赤側の未移動Red10〜13を対象に簡易平面探索。赤キャンプ中心(1.787, 3.462)m、候補旋回軸x=[1.25,1.63), y=[3.08,3.70)mを10 mm、yawを5°刻み。全15球と公称かごを置き、車体20 mm格子の全高投影に5 mm余裕を課した。投入点を中心、旋回軸側へ60/75/90 mmずらす4条件で候補0。仮軸(1.4375,3.387)mでは角度を1°刻みで振っても投影格子とかごの距離が少なくとも約62 mm不足。上下のすき間・実TCP・寄せ後の球配置を未評価。寄せ後の1停止と短い1回の車体移動を含む2停止を次の比較候補とした。

## 2026-11-29 Simと実機を往復するアプリの要件整理

- 日常操作で端末入力・手動転送・設定の転記をなくし、同じ試験の準備、実機での明示開始、記録の取込み、シムでの再試験、結果比較までをつなぐ要件案を整理。既存の運転・再接続契約を前提とする。
- 今回は要件の相談段階。次は最初に往復させたい作業を選び、その作業で人が押すボタンとアプリが引き受ける処理を具体化する。

## 2026-11-29 固定台PhysXで上半身3軸の原点出しを検証

- モーターCANと固定台USDの重力・慣性を閉ループで接続。Z上端押下時の落下を再現し、重力保持を残して追加の押し込みを制限するようF405共有コアを修正した。
- 端近傍4.409秒、Z上端押下15.882秒、R伸長・グリッパー開35.033秒で3軸の二度当てと退避が完了。既知のRレール干渉姿勢は開始前に棄却。詳細は `tmp/upper-homing/verified.json`。次はCADのθ接点連続角（約−359.6〜−90.4°）と従来プランナーの運転域（−270〜0°）の整合。スイッチのヒステリシスとオーバートラベルは仮定値、実機への書き込みなし。

## 2026-11-29 第3トレンチ往復の終端制御と接触モデル比較

- 目標距離22 mmでゼロ指令、25 mmで再接近するbrake制御をシムランナーの既定にした。円筒タイヤでは赤13.96秒帰着・真値誤差8.3 mm、青は折り返しのみ。青の復路ではゼロ指令中も残速・車輪回転があり、停止保持に失敗した。
- 同じ制御・条件で既存の球接触近似を使うと赤8.30秒、青8.29秒で帰着、真値誤差15.8、16.9 mm。接触形状を切り替えて比較可能。水平木枠反射は初期点の高さ88.5 mmで250本、89.5 mmで0本。次は荷重時のLiDAR取付と実タイヤの減速・停止ログを照合する。試験ログ tmp/competition-settle-1VXtld/、再現は simulation/isaac_sim/fields/README.md。

## 2026-11-29 実測を基準にしたSim-to-Realアプリの要件

- ユーザーの優先事項は、同条件の実機・シムログの差分、エージェントによる実験計画、実環境に合わせたシムの改善。実機の反復ばらつき、ログの同期・有効性、調整に使わなかった条件での再検証を評価要件として提案。
- 要件整理段階。最初の対象案は駆動1ユニットのステア応答。次は比較に使える既存実測を棚卸しし、初回実験の条件と評価量を決める。

## 2026-11-29 原点出しと通常運転のθ座標を統一

- CAD接点の連続角を採用し、通常運転をJ501/J502の各1°内側（−358.6〜−91.4°）に設定。F405用の生成モデル、キーボード、固定台とUSD出力に同じ範囲を適用した。キーボードの初期θは−180°。
- PhysXの端近傍条件で4.409秒の原点出しから、新規XYZ指令を共有C APIへ渡し、約−356.8°から−210°までの経路を詳細メッシュで確認。以前の3条件の退避姿勢も再照合した。5経路・200姿勢の回帰とF405ビルドが通過。次は実機のスイッチ作動点と停止距離から余裕量を照合する。

## 2026-11-29 大会シムのLiDAR走査面を5 mm下降

- 大会フィールドの模擬LiDAR既定値を床上80.5 mmへ変更。静止ピッチ±0.25°で木枠反射は188→247本、196→230本。水平は250本。
- 同条件の0.85 m往復では4条件中3条件帰着。円筒青は折返し後の整定未達、位置RMSEは6.36→10.10 mm。球接触では赤青とも従来同様に帰着。詳細は simulation/isaac_sim/fields/README.md、走行ログは tmp/competition-height-MBZ3mD/。次は円筒青の棄却スキャンを同一軌跡で高さ比較する。実機取付は未変更。

## 2026-11-29 開幕の自陣キャンプへのサプライ投入

- 開幕の収納イベント列に沿い、保持済みの自球1個から縁越え、静止解放、収納確認、退避までを実装。既存の上半身Cプランナーと大会USDの球・かごを接続した。1〜4球を指定でき、同じ球の二重計上を防ぐ。
- 赤・青とも4球収納。収納確認の累積は赤6.43/16.92/29.34/40.55秒、青6.43/16.92/29.34/40.43秒。4球目退避まで赤44.23秒、青44.11秒。球ごとの集球・移動・再駐車を含まない投入ベンチ値。模擬吸着とキネマティックなアーム追従、MuJoCoの自由落下と球・かご接触で確認。異常系と明示復帰を含む7試験通過。
- 次は収集後の保持・停車観測から投入開始へ接続し、実TCP・吸着解除と収納観測を照合する。再現手順は `simulation/isaac_sim/fields/README.md`、4球試験は `tmp/camp-deposit/result.json`。実機書き込みなし。

## 2026-11-29 Sim-to-Real実験室の初版

- Ubuntuのデスクトップから起動するローカルアプリを追加。保存済み実機の空転階段試験と固定治具Isaac Simを定速指令で対応させ、回転数と差動電流指令を可視化する。Codexが正転5条件から次の車輪抵抗を計画し、シム実行後に逆転2条件の検証結果と履歴を表示。対応ログ2件の取り込み・再起動後の再表示に対応。
- 実機7月7日ログと保存済みの0／0.03／0.04 N·mを比較。GUI用経路でCodexが提案した0.044 N·mを新規実行し、正転／逆転のRMSは30.2／37.9 raw。従来の0.04 N·mの19.7／20.4 rawより悪化。Playwrightでログ取込後の基準シム実行、モデル切替、数値表示、狭幅レイアウトを確認。
- 実機出力なし。定速区間の照合まで。次はmini PCからの実測自動取得、制御版と開始時刻をそろえたステア過渡波形の比較、独立反復でのばらつき評価。

## 2026-11-29 実験室の起動・終了をデスクトップ操作に統一

- GTK/WebKitの専用ウィンドウでアイコン起動、二重起動時の再表示、×での終了に対応。待機中に閉じると内部サーバーも終了する。実験中の終了操作では実験を続けるか画面に戻るかを選ぶ。
- 実際のランチャーから起動し、二度起動してもウィンドウが1枚であること、待機中の終了後にポートが閉じ、再度起動すると履歴が戻ることを確認。実験中の閉じ操作は今回の実走確認対象外。最初の対象は固定治具での車輪空転。次は実測ログの自動取得とステア過渡応答の比較。

## 2026-11-29 赤側キャンプへの4球投入を動画化

- 既存のキャンプ投入ベンチに描画用コールバックを追加。USDの機体形状、経路生成器のアーム姿勢、MuJoCo上の球とキャンプの位置を使い、機体全景と開口部の拡大を同じ時刻で表示する。
- 赤側4球を各球の保持引き継ぎから退避まで等速で収録。収納確認は6.43、16.92、29.34、40.55秒、最後の退避完了は44.23秒。動画は `output/camp-deposit/red-camp-deposit.mp4`。床からの回収とキャンプまでの走行は今回のベンチの範囲外。次の接続点は回収側からの保持引き継ぎ。

## 2026-11-29 実験室のデスクトップショートカット

- デスクトップの既存ショートカットをアプリ一覧の登録内容と同期し、実行権限・信頼済み設定とランチャーからの起動を確認。次回は「Differential Swerve 実験室」をダブルクリックして再表示できる。

## 2026-11-29 SimSyncへ改名

- アプリ名をSimSyncに統一。ウィンドウ、画面ヘッダー、アプリ一覧、デスクトップのショートカットへ反映し、更新したショートカットからの起動を確認。
- 現在の対象は車輪の空転試験。直動・並進・旋回などを段階的に追加する方針を記録。次の試験を追加する際は、比較する実機ログ・シム条件・評価値を決める。

## 2026-11-29 キャンプ投入のボール保持機構を訂正

- かご用グリッパーで運んでいた前回の動画を訂正。伸縮リンク反対端のVortex Catcherを使う配置で、球中心の目標からアーム経路を再計算。退避時はキャンプ上で上昇し、開口から離れてから引き継ぎ高さへ戻る。
- 赤青とも4球収納。赤側は28.85秒で4球目を収納し、32.12秒で退避。赤側動画を同じパスに再出力。保持位置はUSD形状からの仮定で、次はキャッチャーに球が収まる実際の深さと解放応答を照合する。

## 2026-11-29 反転LiDARのジグ死角・正面180°試験

- 大会シムで前方軸まわりに反転、床上80.5 mmを維持。既知初期姿勢・球接触・前方180°で赤青とも往復。270°同軌跡との比較は red 10.9/7.5 mm、0.112/0.047°、採用54/91（全92走査）、blue 4.5/6.6 mm、0.213/0.065°、採用57/84（全87走査）。
- 平行壁だけでは壁沿い位置を補正できないことを回帰確認した。次は実ジグで測った死角を --blind-sector に入れ、側方移動・後退・長距離経路で検証する。

## 2026-11-29 反転LiDARの支柱角度を設計前に比較

- simulation/isaac_sim/field_jig_survey.py で大会木枠地図の24地点×8方向を静止評価。各姿勢で共通の測距ノイズと初期ずれ（+60 mm、−40 mm、+3°）を与えた。
- 1走査で完全補正を採用し位置25 mm・方位1°以内に入ったのは270°で184/192、前方180°で157/192。前方180°からさらに幅20°を遮ると、中心角0°で143、+45°で152、−45°で151、+80°で139。木枠のみ・単一シードでの比較。
- 次はジグ候補の複数支柱を同時にマスクし、横移動・後退でF405予測と融合した際の最大誤差と復帰時間を比較する。

## 2026-11-29 SimSyncとmini PCの実機ログ回収案

- 現在のSimSyncは空転試験の正転・逆転ログを画面から手動で取り込める。Codex CLIが正転5条件の誤差から次にシムで試す車輪抵抗と理由を提案し、Isaac Sim実行後に逆転2条件でも比較する。試験の種類・回転数・反復回数まで自動で計画する機能は未実装。
- 次の候補は、mini PCが実験ごとに生ログをローカル保存し、SimSyncがSSHで記録済みの試験を回収する構成。コード・試験手順・設定の版はGitで管理し、生ログはGit外に置く。SSH接続や自動転送はまだ設定・検証していない。
- 次の作業は、mini PCの実際のログ保存先・形式・記録終了の判別方法を確認すること。空転試験1件で、試験ID・受理指令と時刻・FW/設定版・終了理由を照合し、転送中断後も重複なく取り込んで比較画面に表示できる流れを試す。

## 2026-11-29 曲線追従に先立つ足回りの基本動作評価

- 各輪の追従性・応答性を基盤として、直進とその場旋回を先に成立させる方針を確認した。今回は評価順の整理まで。制御変更・追加試験は未実施。
- 次は接地したシムで低速の前進・後退を同条件で繰り返す。3輪の目標／実舵角・目標／実回転数と車体位置・方位を同じ時間軸で見て、駆動の立ち上がりと横ずれの発生時刻を照合する。走行中の横ずれと減速後の停止位置誤差を分けて記録する。
- 続いて左右90°のその場旋回で角度の行き過ぎ・停止角誤差・車体中心の移動量を測る。両方の基本動作に再現性が出た段階で、一定速度・一定半径の円弧へ進む。

## 2026-11-29 開幕作戦の再開地点

- 開幕4球から端トレンチへ向かう案を第一候補とし、2球で出る案も比較する。球はVortex Catcher、かごは伸縮リンク反対端のグリッパーで扱う。赤青とも保持済みの球から4球収納するシム試験が成立。赤は4球目収納28.85秒、退避32.12秒。床からの回収・球寄せ・走行を含む開幕全体と実機の所要時間は未計測。
- 再開時は同じ初期配置で、寄せあり／なしの床球回収を既存の収納ベンチへ接続し、各収納・離脱・端のフロント初搭載まで計時する。2球で離脱する試行も独立に実行する。5球目を保持したまま反対端でかごを運べるかは、両方を積んだ姿勢と退出まで照合する。

## 2026-11-29 Windows切替前の引き継ぎ（夜間直進試行）

- 11月30日 00:00 JSTの予約をUbuntuのユーザーsystemdに保存。11月29日18:57 JST時点で、タイマーは有効・待機中、本試行は未開始。予定時刻にUbuntuでタイマーが稼働していれば開始する。予定時刻にWindows側にいるなどで起動を逃した場合は、Ubuntuに戻ってから出力先に実行結果がないことを確認し、`systemctl --user start dsd-straight-f405-20261130-midnight.service` で開始する。出力先は `tmp/straight-f405-20261129-night/`。
- 監視の要約先をResponses APIへ移行し、模擬応答で日本語要約の保存とエラー記録を確認した。夜間サービスの認証に使う `~/.config/dsd-night-monitor/api-key` とユーザーsystemd環境の `OPENAI_API_KEY` は未設定。設定まではシムが進み、監視ログに認証エラーが残る。
- ユーザーはAPIクレジットの付与を確認済み。次は新しいCodexチャットでOpenAI DevelopersのOpenAI Platform接続を確認し、クレジット対象の組織のプロジェクトキーをサービスから参照できるようにする。その後、既存の予備試験結果に `--report-only` を実行し、実APIの日本語要約とモデル利用権限を確認する。

- 投入シムの検証記録は `tmp/camp-deposit/catcher.json`、修正版動画は `output/camp-deposit/red-camp-deposit.mp4`。状態遷移テスト7件の成功を再確認。球の保持深さと解放応答は実機照合待ち。

## 2026-11-29 反転LiDARジグの設計再開地点

- 床上80.5 mmでの静止評価から、正面を空ける支柱位置の候補は左右45°。各側を1本ずつ遮って比較した段階。評価コードは `simulation/isaac_sim/field_jig_survey.py`、姿勢別結果は `tmp/competition-jig-survey/static.json`。
- 収納から展開までの最小すき間は未計測。CAD変更前に、反転LiDARと左右の仮支柱を置き、展開途中で最も接近する部品の組み合わせ・展開角・すき間（mm）を記録する。その形状で左右同時遮蔽時の横移動・後退とボール再検出を評価する。

## 2026-11-29 LiDAR低位置版の車体リンク取込み

- Windowsデスクトップの20:58版からリンク139の表示・衝突メッシュ、質量・慣性を現行URDFとXacroに反映。Hokuyoの赤い窓形状の上下端中央はbase_link基準で46.0 mmから11.5 mm。全29関節と既存の足回り設定を保持し、メッシュ参照を照合した。
- Ubuntuデスクトップ直下に今回コピーされた10月版フォルダとZIPをゴミ箱へ移動。次は既存の接地・駆動調整を引き継いだUSDに新車体を反映して走査面の床上高を確認する。

## 2026-11-29 低位置LiDARで木枠裏面への誤照合を低減

- 大会ランナーに低位置版USD、取付XY (0, −275) mm、水平走査面39.8 mmを反映。高さは接地シムと反転CADからの推定。共通推定器が木枠の裏面に合ったとき、面法線と光線を使って別の局所解を比較する。薄い木枠の角の回帰テストを追加し7件成功。
- 正面180°の静止192姿勢で、1走査で位置25 mm・方位1°以内まで補正できた姿勢は157→174。初期誤差を姿勢ごとに変えて145→171。左右45°の仮支柱を同時に遮る場合は149→163、変動条件で138→163。
- 第3トレンチの赤青0.85 m往復は両側で帰着・停止。既知姿勢開始では新旧推定器の同一走査上の位置RMSEは同じで赤11.4 mm、青9.9 mm。ログは tmp/localization-lowered/ の red-final.json、blue-final.json、final-static-{old,new}.json。次は実機の床上走査高さ・ピッチと木枠スキャンを取り、横移動や後退で補正が途切れる区間を確認する。

## 2026-11-29 低位置LiDARの接地USDと視野検証

- 新しい車体をPhysX USDへ変換し、既存の接地設定を引き継いだ。平床静置の投光中心は旧85.3 mmから新39.8 mmへ下降。リンク139で正面±90°が通る。フィールド赤青の開始点で前上がり1°の木枠反射は80.5 mm試験条件の77/181本から148/181本。
- キーボード・上半身の既定モデルを更新。旧・新のCADリミット設定とモデルの組み合わせを照合し、新USDでホーム姿勢と既存の経路テストが通った。夜間直進試験は従来モデル。既存制御で前進・横移動・旋回を新旧各1回比較。新モデル前進時の横ずれ58.9 mm、2.5秒の停止指令後の平面速度2.26 mm/s。
- 次は実機で荷重時の投光面高さと視野を測定し、可動部・配線の遮蔽を照合する。[測定条件と数値](simulation/isaac_sim/README.md#反転lidarの取付と視野2026-11-29)

## 2026-11-29 低位置LiDARで床球と木枠を同時評価

- 単一LaserScanから65 mm床球の断面に合う反射群と中心候補を返す検出器を追加。赤青24静止視点で、旧80.5 mmは球反射0件。床上39.8 mm・0.25°刻みは延べ211/315件、1 m未満101/122件、誤検出10件。真値は1本以上当たった球。検出中心の95%誤差9.5 mm。実機未検証。
- 同じ走査で球候補を木枠照合から除外する比較を実施。0.25°で完全補正採用13→21件、位置RMSE 30.2→33.8 mm。走行の既定には採用せず。球検出と既存定位のテスト9件成功。結果は tmp/low-lidar-balls/paired.json。次は複数走査で球の中心を追跡し、誤検出と木枠誤照合が生じた姿勢で改善を確認する。

## 2026-11-29 床球が木枠を遮る影響を分離

- 赤青24静止視点で球だけをレイの対象から外した対照を作成。床上39.8 mmで球に隠れた木枠は延べ3,695/16,220本。露出角50 mm以内140/830本、その他の面3,555/15,390本。
- 各視点8反復・同一ノイズの1走査比較で、球なし／真値で球反射を欠測化／球ありの位置RMSEは21.0／23.7／29.3 mm、完全補正採用は180／156／107件（各192）。角付近のみの欠測は21.0 mm。評価コードは simulation/isaac_sim/timber_occlusion_survey.py、結果は tmp/low-lidar-balls/shadows.json。
- 次は球が密集した視点で、連続スキャンとF405予測を使って、補正を保留した時間とその間の位置ずれを測る。実機では荷重時の走査面・反射欠落も照合する。

## 2026-11-29 F405の連続予測と球列の壁補正を横移動・後退で比較

- F405融合Cコアに模擬3輪カウント・50 Hz gyroを入れ、低位置TFで同時刻の大会フィールド走査と比較するベンチを追加。指定軌跡は横0.60 m→後退0.45 m。結果 tmp/f405-ball-row/trench.json。
- 尺度+1%の位置RMSEはF405のみ赤5.0／青7.2 mm、通常融合12.6／14.0 mm。+3%ではF405のみ16.6／18.8 mm、通常融合12.9／14.3 mm。補正を2秒保留した間の最大絶対位置誤差は全条件で21.4 mm以内。許可後の最初の走査は全条件で採用。既知初期姿勢・模擬入力・シム評価で実機性能は別。
- 次はF405のTFで過去スキャンを現在へ移し、同じ木枠のずれが複数走査で続く場合に補正する方式を比較する。実機融合・書込みは未実施。

## 2026-11-29 F405で機体の横移動と方位起因のコース横ずれを分解

- tools/odom/motion_components.py で実CAN decoded.jsonlを世代・有効な連続区間ごとに解析できるようにした。コース基準の初期方位を外部から与えたときは初期方位、走行中回頭、機体横移動の寄与を分離。未指定時は開始機体軸のみ。直進シムの試験サマリにもPhysX真値由来と明示した同じ分解を追加。
- F405実装への合成カウント・ジャイロ入力で前進、横移動、後退、その場旋回、混合運動を照合。公開config5 CANログ48,265点・20区間で横ずれ寄与の和と端点投影が一致。実CAN上の確認は分解の内部整合性で、既知初期方位を与えた実車自由走行の精度は未検証。
- 保存済み直進シム（training-50hz_stock-01、走行3秒）の初期機体軸からの右ずれ209.3 mmは、機体の横移動108.1 mmと、回頭しながら前進した寄与101.2 mm。次はコース初期方位・開始終了時刻を記録し、実車の前進／後退／純横移動の寄与を同じ基準で照合する。

## 2026-11-29 低位置LiDARとアーム伸展途中の干渉

- 詳細CADでθ = −270°・Z = −156 mmを評価。収納端から約144 mm伸びるとアルミ角パイプ・ファンブラケットが取付台に接触する。約321 mmで最後の支柱接触が解消。両端だけでは見落とす。
- Z下限の10,125姿勢中、LiDAR周辺との距離5 mm未満だった623姿勢はホスト版Cコアがすべて拒否。同じθでZ = −60 mmなら、R全ストロークが詳細CADの5 mm余裕と15 mm下方ずれ条件を通過した。実機未検証。次はキャッチャーに球を保持した状態で、展開中の球と配線を含む余裕を照合する。[部品・経路・測定条件](simulation/isaac_sim/README.md#収納から伸展する間のlidarとのすき間2026-11-29)

## 2026-11-29 接地PhysXの3測定輪でF405運動分解を検証

- 独立した測定輪関節からJ4/J5/J6のカウントを生成し、F405融合C実装に1 kHzで入力して車体真値と比較。シムに継承されていた測定輪速度1 rad/sを試験内で解除。開始方位はコースに対して+2°、各軸3秒駆動。前進の実横流れ0.48 mmをF405は0.29 mmと推定。初期方位寄与は24.71／25.16 mm。純左移動594.3／595.1 mm。前後距離には10〜13 mmの差が残る。
- その場旋回を独立に再試験。実角67.39°に対し推定67.43°だが、J4の期待234.8 mmに対し11.4 mmしか転動せず、横移動を右224.0 mmと誤推定した。J5も期待93.1 mmに対し1.0 mm。結果はシム限定。実機の輪係数・ファームは変更なし。
- 次は旋回中の各測定輪の接地荷重・接触点相対速度を取り、オムニ輪の横滑り表現と転動方向のすべりを分けて検証する。

## 2026-11-29 旋回時のJ4転動不足を接触形状で切り分け

- 低位置USD、1 ms物理、3秒旋回。J4の車輪中心変位を瞬間の転動方向に投影し、関節角の変化×半径と比較。標準凸包では中心235 mmに対し転動約11 mm、床反力は10 ms間隔の全300点で3.4 N超。輪が接地したまま転動方向に滑る。
- J4の接触形状だけを同中心・同半径の球に置換し、同じ指令で中心236.8 mm／転動235.0 mmに改善。J5は中心94.4 mm／転動0.8 mmで追従しない。球形は原因切り分け専用。実物のローラー・摩擦や荷重を再現したことにはならない。比較ログ tmp/f405-ground-motion/cause-{baseline-exact,j4sphere}.log。次は測定輪の転動方向とローラー方向の接触を別に表現して3輪同時に照合する。

## 2026-11-29 オムニ測定輪の平床接触を修正

- 低位置版の共通接地ランナーに3測定輪の方向別接触を実装。床反力と接触点の転動方向の滑りから摩擦を求め、自由なローラー方向には加力しない。受動関節角をF405へ入力。旧凸包との比較は --legacy-contact。床から浮かせて3輪とも床接線力ゼロを確認。
- 1 ms物理・各3秒の最終試験で、旋回中の期待／測定転動距離はJ4 251.47／251.30 mm、J5 99.49／99.47 mm、J6 −101.79／−101.74 mm。機体横移動は真値−0.14 mm／F405−0.65 mm。前進・後退・左移動の主軸距離誤差は3.82／3.86／3.31 mm。データ tmp/f405-roller-contact/final.json。
- 10 ms物理の比較も完走したが、並進中に50 Hzジャイロ積算と真値に最大約6°の終端差がある。精度評価は1 msで行う。次は実機の各輪距離・荷重条件と照合し、実物の横ローラー抵抗を見積もる。今回の摩擦係数は仮値で実機未検証。

### 2026-11-29　Nav2 AMCLとF405の大会シム再生試験

赤・青の球列脇で横移動後に後退した各6.6秒の記録を、ROS 2 Jazzyのnav2_amcl 1.3.13で再生。F405を全方向運動モデルの入力にし、既知の角材地図と前方180°の低位置LiDARを使用。simulation/isaac_sim/nav2/amcl.yaml にビームスキップ設定を保存。各ログ×3初期・欠測条件×2レーザーモデル×3起動。初期誤差36 mm・1°かつ2秒欠測の場合、位置RMSE（赤/青、mm）はF405単独34.1/43.3、従来法21.7/20.5、AMCLビームスキップ15.6/11.6。正確な初期姿勢ではF405単独3.3/2.6に対してAMCLは15.0/8.7。次は長距離・旋回と実機記録で地図・取付TFの偏りを評価する。

### 2026-11-29　AMCL観測地図の角材表面を細分化

10 mmの塗りつぶし格子から5 mmの表面格子へ変更。角材内部は未知として自由空間から除外。AMCL標準のビームスキップを継続し、尤度場の距離上限は0.20 m。地図受信と初期姿勢設定を待って再生を開始するよう修正。赤/青各6.6秒の同一ログで新旧を再比較。位置RMSEは初期ずれ36 mm・1°＋2秒欠測で15.6/11.6 mmから7.9/7.1 mm、正しい初期姿勢では15.0/8.7 mmから7.2/4.1 mm。逆向きの初期ずれ＋同じ欠測でも新設定は7.5/5.3 mm。球候補除去だけでは赤側の改善は僅少。次は別の軌跡と実測ログで評価する。

### 2026-11-29　スマホからの機体監視・指示の要件案

状態・操作元・停止理由の一覧、通信区間ごとの鮮度、3輪と自己位置の詳細、指示の受付から完了までの追跡を整理。競技向けの候補は目標地点・対象球の指定、回収・収納・離脱の指示。スマホを監視端末として使う場合と運転の操作元にする場合で、切断時の挙動を区別する。今回は要件案の列挙まで。次は初版で扱う指示と操作元を決め、シムで切断・二重送信・停止結果の表示を確認する。

追加依頼を受け、3担当で論点をレビューし、docs/software/MOBILE_ROBOT_OPERATIONS_REQUIREMENTS.md に要件書を作成。実機監視・シムでの移動指示に加え、切断・操作権競合・遅着取消を含む受入試験12件と競技規則第2.00版の関連条件を記載。次は共通データを実装し、シムで移動指示から再接続後の到着結果照会までを結合試験する。

### 2026-11-29　AMCLの別軌跡検証（赤・青通路と正逆旋回）

f405_ground_motion.py に --corridor を追加。物理1 ms、低位置LiDAR 10 Hzで各28.6秒を新規収録し、前回と同じAMCL設定で再生。正しい初期姿勢で最大位置誤差（赤/青）はF405単独31.8/85.7 mm、AMCL 8.7/12.4 mm。初期ずれ36 mm・1°、旋回中13〜15秒を欠測させてもAMCL最大9.0/13.6 mm。全4条件で初回スキャン以降の10 Hz評価点に20 mm超過なし。関連単体試験12件成功。次はLiDAR取付TF・地図の実測偏差の感度と、実機ログ・外部基準による照合。

スマホ実端末をPixel 5aとして要件書に反映。既存アクセスポイント経由とmini PCがアクセスポイントになる構成の違いを追記。方式の選定・端末接続試験は未実施。

### 2026-11-29　F405と壁スキャンからLiDAR取付TFを校正

calibrate_lidar.py で赤通路の69組の走査とF405だけから平面取付TFを推定。推定初期値に±(8 mm, 6 mm, 1°)を与え、取付真値からの残差は両方とも約2.3 mm、0.06〜0.07°。青通路の別記録で正逆のずれと通常・旋回欠測の4条件を比較。補正後の水平位置最大は14.3〜14.9 mm、方位RMSE 0.09〜0.14°。正方向のずれでは位置RMSEが約5 mmから約9 mmへ増え、逆方向では約14 mmから約9 mmに低下。最悪の20 mm超過は0.4秒から0秒。次は別収録反復と実機での再現性、F405自身の姿勢誤差・時刻ずれの影響を評価する。

### 2026-11-29　LiDAR補正間の100 Hz位置評価

通路ログの初回補正以降、赤・青、通常・旋回欠測の各2851点を10 ms刻みで再評価。直近の10 Hz推定を保持した場合の水平誤差最大は37.4〜39.9 mm、補正時刻以降のF405相対運動を合成した場合は8.8〜13.6 mmで20 mm超過なし。即時に補正を利用できるオフライン比較。走行速度は10 ms平均のピーク0.35〜0.38 m/s。次は計測から制御までの遅延・走査内の時刻差を含めて高速条件を評価する。

### 2026-11-29　取得時刻を使ったLiDAR補正遅延試験

latency_replay.py で赤青の通路ログ、通常・旋回欠測の4条件にAMCL出力遅延を付与。100 Hz制御時刻で、地図姿勢を受信時のF405に対応付けた場合の水平最大誤差は0/25/50/100 msで13.61/21.04/26.98/43.47 mm。取得時F405と対応付けた場合は13.61/13.55/13.53/13.46 mm。初回到着以降、10 Hz補正間を100 Hzオドメトリで更新する再生比較。時計同期・F405伝送遅延・走査歪みは未モデル化。次は高速走行時のビーム時刻とF405のageを含めて評価する。

### 2026-11-29　Pixel 5aアプリ基本設計

画面、機体内Webサービス、実機USB監視・シム実行の境界、指示API、結果照会、障害時の復旧を docs/software/MOBILE_ROBOT_APPLICATION_DESIGN.md に記載。現行実機は出力禁止モニター。初回実装は保存ログを使ったPixelの3輪表示から始め、次にUSB監視とシム移動を結合する。設計段階で、実装・Pixel実測は未実施。

### 2026-11-29　高速合成走行での時刻・走査歪み比較

矩形室のピーク4.273 m/s・加減速と方位変化を含む軌跡で、実Nav2 AMCLを再生。100 Hz合成オドメトリ、LiDAR結果50 ms遅延、時計ずれ0、F405の古さ10 msで最大101.2 mm。走査歪み補正で82.6 mm、10 msの等速度予測も入れて44.2 mm。理想瞬時走査でも41.7 mm。時計ずれ+2/+5 msでは両補償ありでも53.0/63.4 mm。現設定はこの高速試験で20 mm未達。運動ノイズalphaを全て0.0005にした比較では時計ずれ0の両補償で29.2 mm、共通設定には未反映。次は観測可能な壁の方向と運動モデル・粒子分布を分けて評価。実機・高速PhysXの結果ではない。

### 2026-11-29　最高速までの自己位置精度を目標化

幾何上限4.273 m/sまで水平誤差20 mm以内を目標に設定。矩形室の同じ加減速軌跡・時計同期・歪み補正・F405 age 10 msの速度予測で、スキャン10/20/40 Hzを比較。標準AMCLの100 Hz制御時刻での最大誤差44.2/48.1/46.1 mm。運動モデルalphaを全て0.0005とした候補は29.2/30.4/28.8 mm。1軌跡・各1試行で、各周期でノイズ系列の時刻対応も変わる。高速域は未達。次は前壁の見える範囲と方向別誤差、別軌跡での再現性を確認。

### 2026-11-29　Pixel 5a向けAndroid監視アプリ 0.1.0

mobile/android にネイティブ画面、同梱の合成ログと端末JSONLの再生、HTTPSによる3輪の監視を実装。mobile/bridge.py が出力禁止モニターのUSBまたは記録を読み、mobile/serve.py が機体LANの読み取りAPIを起動する。署名済みAPKは output/mobile/dsd-monitor.apk。Android 13エミュレータでインストール・サンプル再生・公開CA選択・HTTPS接続を確認し、変換処理の自動試験8件が通った。通信試験の入力は再生データ。次は実Pixelへのインストールと機体Wi-Fi、対象の出力禁止Teensyを使った実測。移動・地図指示は後続。

### 2026-11-29　最高速の壁方向別評価とビームモデル比較

同期済み・歪み補正・50 ms後に補正到着・10 msのF405先読みで水平誤差を100 Hz採点。Nav2 beam＋小さい運動ノイズの候補設定を保存。ピーク4.273 m/sの合成軌跡で前壁が最初から見える／途中から見える6ケース（各距離ノイズ3系列）は最大8.6〜9.1 mm。側壁のみでは12.4〜20.3 mm、最悪条件の進行方向19.7 mm・横5.0 mm、20 mm超過0.04秒。既存赤青通路に適用すると初期ずれ＋欠測時の最大が25.3/27.8 mmで悪化。共通設定の採用は保留。次は初期整合と追跡を区別し、前壁のない区間で進行方向補正を与える条件を検証する。

### 2026-11-29　側壁区間の並進補正と測距輪スケール感度

走査から局所壁法線を抽出し、観測可能な方向へAMCLの並進補正を射影する再生評価を追加。高速合成・同期済み・距離スケール+0.3%の既存9ケースでは20 mm超過なし。前壁可視の結果を維持し、側壁のみの最大は各系列16.3/16.4/16.3 mm。別ノイズで測距輪スケールを±0.3%、+1%とし時計ずれ0/+2 msを組み合わせ、+1%では未達。既存低速の標準AMCLに後処理した4条件は最大8.7〜13.6 mm。高速候補と低速標準の統合運用・物理高速ログ・実機の距離スケール確認は今後の検証。

### 2026-11-29　コンソールホルダー用の横画面 0.2.0

Pixelを左右どちらにも横向きで装着できるよう変更。上段に監視状態、中央に3輪のダイヤルと数値、下段に操作を配置し、LAN設定はダイアログへ移した。署名済みAPKを更新し、Android 13エミュレータで上書きインストール、90度・270度回転、横画面の表示と設定の開閉を確認。実ホルダーでの固定・視認性は未確認。

### 2026-11-29　前壁で推定したF405距離倍率を別走行へ適用

両端で同じ前壁を観測した直進から距離倍率を推定する校正ツールを追加。地図・走行真値不要。前壁あり、距離ノイズseed 1763で推定した倍率を側壁のみの別ノイズ2981の5.13 m合成走行へ適用。最大速4.273 m/s、10 Hz補正、F405 age 10 ms、時計ずれ0/+2 ms。固定倍率誤差−0.3/+0.3/+1%の6条件で水平最大誤差が校正前15.8〜51.8 mmから校正後5.2〜6.8 mmに低下。別途、既存の低速PhysX通路ログでは前進と後退の端点間距離をF405が0.476〜0.506%短く見積もった（真値との差の診断のみ）。次は高速接地で一定倍率と加減速依存の滑りを分ける。実機係数への反映なし。

### 2026-11-29　横画面コンソールの4機能とAndroid 0.3.0

3輪詳細、F405の車体並進・旋回速度、バッテリーの対応表示、次シーケンス候補の端末内選択を追加。旧ログ・旧APIで任意項目が欠ける扱いと拡張契約を基本設計に記載。Android 13エミュレータで候補選択と速度詳細を確認し、模擬APIのvx=0.3・vy=0.4から0.50 m/s、残量未設定の電圧23.75 Vを表示。ブリッジの自動試験10件合格。現行の実機USBはバッテリー未配信。実Pixel・実機測定およびシーケンス送信／実行は後続。

### 2026-11-29　下向きカメラの画像から残留振動を推定する予備試験

かご視点の既存静止画 basket.png を水平方向に 2 exp(−1.5t) sin(2π·5t) px ずらし、60 fps相当の120枚で基準画像からの特徴点変位の中央値を評価。主周波数5.0 Hz、水平変位RMSE 0.0082 px。理想的な画像平行移動の試験。次は停止姿勢でカメラの3D位置・角度に既知の減衰振動を与え、静止したフィールド特徴からの推定と照合する。

### 2026-11-29　高速PhysX接地の頭打ち修正と前後25 m試験

測定輪は関節上限を引き上げてもPhysX剛体の既定5729.58°/sが残り、車体4.04 m/s時に生カウント相当が2.955 m/sで飽和。測定輪の剛体上限を既存の関節上限7500 rpmに合わせて再試験。±4.273 m/s指令で車体ピークは両方向4.076 m/s、4 m/s超各4.5秒、各約25.24 m。区間距離誤差は加速を含む0〜2秒−0.56%、2〜6秒−0.48%、ゼロ指令後−0.38%。低速試験からの倍率1.005を独立適用し、実F405コアの100 Hz姿勢とPhysX軌跡に沿った仮想矩形室LiDARをNav2に入力。50 ms補正遅延＋10 ms古いF405の予測で水平ピーク13.92/13.91 mm。未校正・50 ms補正遅延・F405即時なら122.13/108.61 mm。高速旋回、障害物、速度上限4.273 m/s到達、実機確認は残る。

### 2026-11-29　上限付近のZで床球を探索して捕球するシーケンス

合成RGBで指定色の円を検出し、撮影時のカメラ姿勢で床球中心を推定。停止・再観測後に既存Cコアで吸着位置への経路を判定し、届かない場合だけ車体を寄せる。運動学ベンチでは0.48 mの赤球で車体移動0 m、0.78 mの青球で探索を含む車体移動0.30 mを経て模擬保持を確認。両条件の停止後の中心誤差は1 mm未満。古い画像、見失い、許可喪失、保持未確認の停止試験も実施。次はPhysXのカメラ映像・車体制動・障害物回避で評価し、実機の保持確認手段を照合する。

### 2026-11-29　高速接地軌跡の切返し旋回と欠測

4.273 m/s指令に±0.5 rad/sの正弦波旋回を付与したPhysXログ2本を収録。旋回区間の実速度4.067〜4.077 m/s、方位変化幅26.3〜27.2°、横変位約2.7 m。30×8 m仮想室の歪み補正LiDAR、距離倍率1.005、F405 age 10 ms予測と50 ms後のAMCL補正で通常走査の水平ピーク16.2/14.9 mm。2.5〜4.5秒を欠測すると204.8/133.6 mm。欠測末期の横誤差は約32〜37 mm、復帰後6.5秒付近の進行方向ずれが最大。0.5秒欠測でも両側で20 mm超過。次は復帰時に観測方向が増えた際のAMCL絶対位置と壁残差を突き合わせ、補正が急変する理由を検証する。

### 2026-11-29　捕球時のコリジョンエリアとF405の演算範囲を確認

既存Cコアは機体内の自己干渉・車体干渉を直接経路とZ退避経路で判定。捕球ベンチの車体直進は外部障害物未照合。走行時の上半身張り出しと停止後のアーム掃引域を含む禁止領域の要件を認識試験READMEに追記。F405実機の経路計算時間は未測定。次はフィールド照合付きの捕球試験と、F405の出力なしベンチでの計測、制御・通信との同時実行評価。

### 2026-11-29　高速旋回後の前壁による補正検証

左右の2秒欠測ログの6.5秒で、各軸に対応する壁点と地図の距離中央値がAMCL候補で14→206 mm、12→131 mmと悪化することを確認。方向別補正に壁残差を用いた任意の採否判定を追加。初回位置合わせは対象外。初回を含めた試作では赤低速の初期ずれ試験が21 mmに悪化したため修正し、低速4ケース（10 Hz評価）8.7/9.0/12.4/13.6 mmに復帰。高速（100 Hz）0.2/0.5/1秒欠測6条件の最大は18.9 mm、2秒欠測は左204.8→46.7 mm・右133.6→39.3 mmで目標未達。次は観測消失中の方位と横変位の積算誤差を切り分ける。

### 2026-11-29　相手機の観察入力とAndroid 0.4.0

コンソールに試合単位の相手機の手入力を追加。第1〜第4トレンチの進入・退出と作業失敗を時刻付きで端末に保存し、履歴で誤入力を取り消せる。自機の次シーケンス候補とは独立。Android 13エミュレータで第2トレンチ進入、球回収失敗、訂正、再起動後の履歴を確認。次は実端末とホルダーで操作性を評価し、作戦側へ観察を伝える範囲を決める。

### 2026-11-29　高速LiDAR欠測の横ずれを分解・模擬ジャイロ取得周期を比較

欠測直前2.4秒から4.4秒までの地図y誤差寄与は50 Hzで左/右それぞれ機体並進−1.2/+1.3 mm、相対方位+34.9/−34.4 mm。初期位置・方位も別集計。1 ms生カウントと模擬角速度を新規記録し、同一F405コアに再入力（50 Hz全姿勢が記録と一致）。2.5〜4.5秒欠測・100 Hz採点の全軌跡最大は左/右で50 Hz 46.7/39.3、100 Hz 21.2/25.9、200 Hz 14.0/35.9、500 Hz 11.9/21.1、1000 Hz 14.2/21.2 mm。200 Hz右では開始方位の寄与−12.9 mmが相対方位寄与−16.9 mmに加算。欠測開始を2秒/3秒に変えた200 Hz右も最大34.5/29.3 mm。次は欠測開始前の壁による方位拘束の精度と実IMUの標本化条件を確認。ファーム・CAN周期は変更なし。

### 2026-11-29　フィールドの禁止領域を考慮した探索・捕球

運動学ベンチで高さ付き静止障害物とCAD外形を使い、探索・接近の定方位平行移動を全区間で検査。直接通れないときは拡張矩形の角を経由し、捕球姿勢も候補から選択する。1.72 m先の球を置いた直線閉塞ケースで1.626 m走行して模擬捕球。競技USDの木枠・かご・対象外球の54箱を使うBlue08試験は0.263 m走行し、停止後の推定中心誤差0.58 mm。画像は対象球1個を投影した合成RGB。F405との共有Cコアで近傍箱に対するアーム掃引を判定し、出力なしベンチをビルド。次は実機計時、走行の制動・追従余裕と複数球・遮蔽を含むカメラ試験。

### 2026-11-29　壁の方位補正と3輪由来の相対旋回の比較

高速切り返しのLiDAR線分を地図の壁面方向と照合し、F405方位との差を0.5秒中央値で反映。200 Hzで可視時の方位RMSEは左0.134→0.046°、右0.105→0.049°。2.5秒から2秒欠測では最大14.4/26.4 mm。別比較として同じ生カウントから既存odom_stepで3輪方位・並進を再計算したところ12.5/16.4 mm。欠測開始を2.0/2.5/3.0秒に変えた左右6条件中5条件で20 mm以内、右2.0秒開始で21.3 mm、超過0.13秒。低速の標準AMCL比較は最大8.7〜13.6 mm。シム比較のみ。左右測定輪の相対スケール差・滑りへの感度を未確認であり、次はgyroと3輪の差が走行方向・速度でどう変わるかを検証。

### 2026-11-29　高速欠測時の片輪スケール差と過渡滑り感度

約4.07 m/s切返しの左右ログにJ5のみ全区間+0.1%／欠測中0.5秒だけ−1%のカウントずれを注入。壁方位・方向別補正あり、2秒LiDAR欠測。3輪方位の水平最大誤差は固定275.0/270.1 mm、一時644.6/650.3 mm。200 Hz模擬ジャイロでは固定20.7/27.2 mm、一時22.3/28.1 mm。ジャイロ区間を車輪で補間する試作は両条件・両方向で一律の改善なし。片輪固定ずれでは逆側走行の50 Hzジャイロと車輪だけで相対倍率を校正し、3輪方位の最大を22.5/25.6 mmまで低減。20 mm目標は未達。実機へ未適用。次は固定差の共通距離倍率との同時補正と過渡不一致区間の個別推定を評価する。

### 2026-11-29　片輪一時ずれの因果検出と方位補正の比較

左右の約4.07 m/s切返しで、逆側ログから相対倍率を校正し、過去80 msの車輪旋回と模擬ジャイロ積分を比較。しきい値0.075 rad/sでJ5−1%の0.5秒擾乱を50 Hzで40 ms後、200 Hzで25 ms後に検出。正常ログ・校正済み固定差では両方向とも検出なし。J6で開始時間と継続時間を変更すると、50 Hzで±1%は40 ms、−0.5%は60 ms、−0.2%は未検出。不一致窓の方位積分を因果補正し、同じ校正済み3輪入力のガードなし比較に対しJ5滑り時の全軌跡水平ピーク左643.0→20.9 mm、右648.3→25.9 mm。超過0.10/0.69秒。正常入力でも右22.4 mmであり、実機採用や全域合格は未判定。次は共通並進スケールと滑り中の並進誤差、欠測前の方位再現性を切り分ける。

tools/vision/camera_vibration.py に動画解析と静止画デモを収録。かご画像の水平振動と独立にエンコードした垂直振動動画で5 Hzを回収し、許容0.5 pxでの整定は両方0.883秒。実機映像は未検証。

## 2026-11-29 暫定最新の機体モデル

- URDF・接地USD・対応する進入禁止領域を `exports/urdf/CURRENT.json` から参照する。Git LFSで車体表示メッシュを管理。別ディレクトリへの展開で全65メッシュ参照、USDの11レイヤー、LiDAR周辺の7コライダーを確認した。次は実機の荷重時寸法との照合。

### 2026-11-29　最高速合成軌跡と高速接地ログで壁面並進補正を比較

AMCL後の壁面並進補正を再生オプション化。ピーク4.273 m/sの同期済み合成軌跡、前壁が最初から見える／途中から見える／側壁のみ、各距離ノイズ3系列で、100 Hz評価の水平最大誤差は各4.0〜4.8／3.7〜5.3／15.8 mm。約4.07 m/sの左右切返し接地ログ、LiDAR 2秒欠測・50 ms遅延では、正常7.5/10.6 mm、一時J5−1%で13.7/24.4 mm、J5固定+0.1%で26.1/10.6 mm。未達2条件とも復帰後6.64秒の前後方向が支配的。低速赤青通路4条件の走査時刻での最大16.3〜17.9 mm（従来標準AMCL 8.7〜13.6 mm）。共通設定には未採用。次は欠測復帰後の前後補正と4.273 m/s接地条件を検証。実機未適用。

### 2026-11-29　壁に沿う方向の補正を除いた比較

--track-walls で初回以降の並進をF405予測と対応する地図壁の法線だけで更新。約4.07 m/s・2秒欠測の固定差左は6.5秒時の地図X誤差25.0→1.8 mm、全区間最大26.1→11.4 mm。正常左右6.5/10.4 mm、J5固定差左右11.4/10.3 mm、一時滑り左右13.3/21.3 mm。右滑りの残差は4.54秒（再観測到着直前）、20 mm超過0.26秒。最後の補正からこの時刻までの真値による分解では機体並進由来が地図XYで−9.2/+1.8 mm、初期・相対方位由来の合計−5.3/−14.8 mm。最高速4.273 m/sの合成9条件は最大3.8〜15.8 mm。一方、低速青通路では最大20.2/20.5 mmで従来手法から悪化。共通設定へは未適用。今後は欠測中の方位ドリフト、低速での再捕捉と実機時刻整合を評価する。

### 2026-11-29　最新スキャン方位と履歴中央値の比較

壁追跡時の方位オフセットの履歴を0/0.5/1/2秒で比較。最新スキャンのみでは約4.07 m/s接地切返し（LiDAR 2秒欠測）の正常・固定差・過渡滑りの左右6件が最大7.6〜19.6 mm。滑り左右は18.7/17.9 mm。別LiDAR距離ノイズseed 219/751で走査とNav2 AMCLを再生成した滑り左右4件も16.6〜19.3 mm。0.5秒中央値に比べ右滑り3系列は改善、左滑り3系列は悪化。低速赤青通路4件は走査時刻の最大9.6〜11.4 mm。ピーク4.273 m/sの合成9件は100 Hz最大3.3〜16.0 mm。既定は変更せず。今回のノイズ変更は同一接地軌跡であり、実ジャイロ・時計ずれ・接地の再現性は未検証。次は走査/オドメトリの時計誤差と滑り・欠測の複合条件を評価する。

### 2026-11-29　固定時計ずれと片輪滑り・LiDAR欠測の複合試験

約4.07 m/sの左右切返し、J5−1% 0.5秒、LiDAR欠測2秒、結果遅延50 ms、F405予測10 ms。seed 834、最新壁方位で走査歪み補正・AMCL・取得時刻基準を一貫してずらし、±0.5/1/2/5 msで再生。左右の悪い方の水平最大は負側で19.92/21.21/23.91/32.43 mm、正側17.47/16.35/15.51/18.59 mm。同じ誤差が符号で相殺されうる。別のピーク4.273 m/s合成3室・seed 405では±2 msで8.7〜15.8 mm。定速4 m/sの理想入力でも±5 msが逆符号の前後誤差20 mmになることを検算。時計は定常偏差のみで、実機同期精度は未測定。次は非同期時計のオフセット・ドリフトを実際に観測できるログ経路と時刻精度を確認する。

### 2026-11-29　実F405ログでの時刻可観測性と到着間隔の再生

公開スイング記録のホスト開始ブラケット78件は幅81.3〜208.4 ms（中央値91.3 ms）。内部encoder_us/imu_usとCAN 0x304のcapture_us/host_sは存在するがLiDARとの共通時刻を決める対応観測は確認できず。CAN config4/5の到着ばらつきを右切返し4.07 m/sのF405軌跡に写し、2フレームXY速度予測を100 Hzで再生。取得間隔50 ms超で区切った8秒窓で、最速伝送時間0 ms仮定でも同時刻F405との差が20 mm超の窓はconfig4が5/40、config5が1/49。各窓最大の中央値2.2 mm、全窓の最大128.3/22.6 mm。絶対時計ずれ、実車の自己位置誤差、現行Teensy経路の遅延ではない。このPCにHokuyo固有USBリンクなし。次は実LiDARとF405を同時記録する経路で同期とフレーム鮮度を個別に確認し、遅延時の予測誤差を評価する。

### 2026-11-29　同一ホストでのLiDAR・F405ベンチ記録経路

tools/odom/capture_scan_pose.py を追加。ROS LaserScanを元の走査時刻・ビーム間隔・全測距値ごと保存し、コールバック開始時刻を既存CANビューアの最終フラグメント受信と同じホスト時計に載せた。F405取得時刻と世代・連番も保持する。ROS 2 Jazzyの実pub/subと模擬CAN分割フレームで、42走査と65姿勢を記録、19走査が姿勢受信区間内。CDRから無限遠を含む距離列を復元、スキャン未配信では重複0を検出。実センサー・本番Teensy経路は未検証。次は同時記録に共通の運動イベントまたは時計対応観測を加え、センサー間の時刻差と不確かさを別途評価する。

### 2026-11-29　壁方位での時計ずれ識別限界

100 Hz F405方位と壁方位で一定時刻差を推定し、無観測・角速度変化不足を除外した。約4.07 m/sの左右滑り＋2秒欠測では真の時刻差0に対し左右とも−5.6 ms。±2 msを歪み補正と時刻ラベルに入れ直すと、左−7.6/−3.7、右−7.6/−3.6 msで相対変化は追えた。欠測・同距離ノイズのまま真値方位と理想瞬時走査を使う診断では左+0.3/右+0.1 ms、真値方位と歪み補正走査では−1.4/−2.3 ms、F405と瞬時走査では−3.9/−3.3 ms。50 Hz模擬ジャイロでも欠測有の左右3ノイズ系列は−4.9〜−5.6 ms。絶対同期には未採用。次は走査時刻の独立観測と方位源の動的誤差を分けて測定する。

### 2026-11-29　有効測距範囲と欠測復帰時の初回補正

mini PCの過去のHokuyo設定記録にある2 mとシム6 mを含め、測距時・歪み補正後・ROS LaserScanで同じ距離上限を使用。約4.07 m/sの左右切返し＋J5過渡滑り＋2秒欠測、30×8 m室中央開始、同じノイズ。2/3/4/6 m上限の100 Hz水平最大（左/右）は38.7/98.0、26.9/48.0、67.1/78.3、18.7/17.9 mm。2 mでは取得有効60走査中24回で支持軸ゼロ、残り36回は1軸のみ。初回支持は4.5秒、右では直前45.6 mmから初回補正時92.0 mmへ。正確な初期位置を仮定して初回AMCL並進を抑え、F405方位を壁照合の初期値に使った診断は2 mで27.8/48.5 mm。ピーク4.273 m/s合成3室は2 m上限・欠測なしで最大12.2〜17.4 mm。短距離設定の実機への適否や現行設定は未確認。次は初回観測以前のドリフトと復帰時の観測可能軸を別々に扱う。

### 2026-11-29　PhysXで同色2球の遮蔽探索・制動・低速の寄せ直し

Z上限付近での探索に、木枠で部分遮蔽された同色2球の合成RGBを接続。PhysX 1 ms、カメラ20 Hz、処理遅れ50 ms、7速度×2撮影位相で評価。0.2 m/sは停止後に対象を失い、0.4 m/sは2条件とも同じ球を再取得して木枠とのすき間20.5〜31.7 mmを確保。試した0.5〜1.0 m/sは木枠の保守的な衝突形状または禁止境界へ侵入。全14件中12件再取得、対象の取り違え0。0.4 m/sで追加した寄せ直しは、微速からゼロ指令に替えた際の約22 mmの戻りを考慮して停車候補を選び、再静止・再観測後にアームを駆動。2位相で寄せ移動95.7/84.9 mm、最小すき間8.97/8.85 mm、吸着口の球中心誤差0.36/0.30 mmで5 mm以内100 msを達成。位置合わせの試験で球の吸着・持ち上げは未評価。次は床摩擦・自己位置誤差・対象配置を変え、寄せ直し時の離隔と保持移行を検証する。再現手順はsimulation/isaac_sim/perception/README.md、結果はoutput/pickup-braking/。

### 2026-11-29　壁が初めて見えるまでの並進・方位と模擬ジャイロの整合

正しい開始姿勢から4.5秒、J5一時滑り付きのF405予測の地図XY誤差を分解。左の機体並進由来は(−10.5,−6.2) mm、相対方位由来(+4.0,−19.8) mm、合計半径26.8 mm。右は各(−12.4,+2.1)、(−11.5,−42.9)、合計47.3 mm。左右の高速PhysX走行を再実行し、従来ログとの真値列完全一致を確認。剛体姿勢と角速度の全軸を各物理tickに保存し、真の機体並進と1 kHz角速度台形積分の組合せで方位だけを検査。4.5秒の水平誤差は左12.61／右49.89 mm、方位差−0.072／−0.224度。世界Z、機体Z、水平面へ投影した前方向の角速度の3通りが同値（水平差0.001 mm未満）。投影軸の選択や単純な高周期化で説明できず、シム出力の姿勢と角速度に残る不整合を確認。実機ジャイロの誤差とは異なる。次は接触解法と離散姿勢増分の関係を検証し、独立したセンサーモデルで再評価する。

### 2026-11-29　接触解法による角速度整合差と初回壁補正の再検証

TGS 12/2の左右同じ直進開始2秒で角速度積分が姿勢より0.152°遅れ、右3.502秒で−0.342°。1 ms刻み±3 msの時刻比較は左右とも0 msで最小RMSE。最高速指令を保ち、接触解法だけを変えて左右各1回再収録。4.5秒での角速度由来水平誤差（真の機体並進、左/右）はTGS 12/2で12.6/49.9 mm、TGS 12/8で17.8/54.7 mm、PGS 12/2で8.0/7.4 mm。PGS実到達は約4.08 m/s。別軌跡なので実機一致は未確認。反対側ログで輪倍率校正、J5一時滑りと2秒欠測込みで100 Hz採点。6 m測距の水平最大はTGS 12/8で16.2/18.2 mm、PGSで14.0/13.3 mm。2 mのPGSでは初回壁補正（4.5秒）で右18.7→100.7 mm。既知初期位置からF405予測＋観測壁だけで補正する --trusted-seed を実装し、PGSの2 m最大が66.6/107.2→14.2/18.8 mm。元TGSの同条件27.8/48.5 mmは未達。既定は変更なし。次は初期ずれがある場合の一壁再捕捉とシム・実機での運動再現性を評価。

### 2026-11-29　初期方位ずれを含む一壁再捕捉

2 m測距・片輪滑り・2秒欠測の約4.08 m/s切返し。開始XY既知で方位に±0.2°を注入し、初回に壁法線距離と開始点からの回転感度で積算変位を補正する --align-start を比較。初回補正の到着4.55秒以降の100 HzピークはTGS/PGS左右8条件で10.3〜16.9 mm。最悪のTGS右−0.2°は152.1→16.9 mm。別LiDARノイズseed 219のTGS左右4条件は11.6〜16.3 mm。一方、補正到着前を含む全区間ピークは主試験で20.5〜99.5 mm、全域20 mmには未達。初期Xを+30 mmずらすと壁接線方向の誤差が残り、復帰後も20 mmを超える条件がある。次は発進前に拘束可能な初期姿勢と、初回壁観測前の方位・並進精度を別々に検証。実機には未適用。

### 2026-11-29　床球回収の最終目標を全軸協調に決定

吸着口と球の相対位置・速度を基準に、足回りXY・旋回とアームθ・R・Zを協調させる方針を決定事項に保存した。現在のシムで確認済みなのは再静止・再観測後の位置合わせまで。次はZを探索高さに保持し、制動中にθ・Rで車体の動きを補う試験を行う。比較条件と評価量を simulation/isaac_sim/perception/README.md に記載した。

### 2026-11-29　静止時の壁数と高速区間の精度

発進点近くに有限の側壁と直交面を合成し、走行中も同じ地図・有限壁への遮蔽込み走査を使用。2 m測距、静止11走査、初期誤差(+30,−15 mm,+0.2度)。静止ノイズ3系列で、無壁はランク0、一壁は2（接線の+30 mmが残る）、二壁は3で水平誤差3.7〜4.2 mm・方位絶対誤差0.044〜0.053度。約4.08 m/s・J5過渡滑り・2秒欠測・取得時刻補正の全区間ピークは二壁PGS左8.4/右23.0 mm、TGS左33.7/右51.5 mm。右PGSピークは復帰直前4.54秒。左PGSの通常Nav2再生経路でも8.396 mmを再現。仮想壁の追加は光学モデル上の試験条件。実機の壁配置・測距バイアス・性能は未確認。次は発進点の壁を離れてから再捕捉するまでの相対方位・並進ドリフトに注目。

### 2026-11-29　発進ジグの初期姿勢再現性とF405方位源の感度

ユーザーは発進姿勢を再現するジグを検討中。寸法公差の確定や機構の変更はなし。既存の約4.08 m/s・2 m測距・発進点に追加壁なし・J5過渡滑り・2秒欠測の左右ログで、初期位置/方位を別々にずらし、同じ生入力をF405 SILで再生。既知位置の壁追跡と初回積算変位補正あり。開始誤差ゼロの左/右水平ピークはPGSで50 Hz native 20.7/29.0、輪方位の不一致補正14.2/18.8、輪間補間＋50 Hzジャイロ積分12.1/14.3 mm。TGSはそれぞれ35.4/46.0、26.9/48.0、23.8/55.5 mm。PGSの輪間補間では初期XまたはYの±5 mmを単独注入した最悪16.6/19.0 mm、初期方位±0.05度を単独注入すると18.4/22.0 mm。いずれも公差感度で、ジグの実測値ではない。実機では地図上の発進基準姿勢と、繰り返しセット時のXY・方位の分布を別に測る。

### 2026-11-29　低位置LiDARの球列遮蔽と断片化した壁の方位

ジグで開始姿勢が一致する仮定、既存の片輪滑り・2秒欠測・2 m測距・約4.08 m/sの左右接地ログ。復帰側の壁手前に直径65 mmの静止球31個を0.30 m間隔で置いた光学ストレス試験。39.8 mm高さの円断面で先に当たる球だけを描画し、同じ測距ノイズで球なしと比較。球が有効走査の壁ビーム約16%、単一走査で最大約29%を遮蔽。TGSの最大は左右26.9/48.0→39.7/67.3 mm、候補球の除外だけでは同値。同一地図壁に一致する走査片を集約して方位推定すると左右26.9/48.0〜49.6 mm。右の別ノイズでは超過時間が3.71→4.86秒に悪化し、共通設定へは未採用。PGSは全条件14.2〜19.1 mm。別途、4.273 m/s合成走行・左右反転なしの3室×2ノイズ、2 m測距・側方静止球16個・欠測なしは除外＋結合で13.3〜17.4 mm。実機・移動球は未検証。

### 2026-11-29　トレンチ進入直前に床球を回収する作戦候補

低位置LiDARの複数走査を撮影・取得時刻の車体姿勢で共通座標にそろえ、入口へ向かう経路から拾える球を選び、カメラで色と中心を再確認する案を検討。床上で寄せる場合はルール2.00の搭載・投擲の定義と§2.5.4を区別する。既存のLiDAR中心精度は静止球での評価。次の比較候補は自然に転がった球の回収と方向を付けて床上で寄せた場合の回収率・進入までの所要時間。作戦採用・動球追跡試験は未実施。

### 2026-11-29　固定軌跡の速度域比較と低速片輪滑り検出

左右TGS/PGSの生カウントと角速度を速度1/2/3/4.273 m/s相当に時間伸縮し、同じ経路位置付近に2秒欠測を置き、その中でJ5−1%を0.5秒注入。ジグ初期誤差ゼロ・2 m測距・球列と壁片結合。1 m/sで固定しきい値は4/4件で未検出、水平ピーク124.8〜173.5 mm。80 ms平均前後速度に比例し下限0.025 rad/sの試作では4/4件40 ms後に検出し9.6〜31.3 mm。無擾乱の速度4点×左右×解法で誤検出0。最高速相当は15.1〜49.5 mmで4件中1件のみ20 mm以内。別にPGS右を速度指令1/2/3 m/sで接地から再実行し、100 Hz真値ピーク1.213/2.321/3.399 m/s。全区間ピークは固定83.1/26.1/22.5 mm、可変3.7/27.2/22.5 mm。実機採用なし。低速での見逃し対策が接地再走行でも再現した一方、中高速の残差と実機滑り・ジャイロ雑音での識別は未確認。

### 2026-11-29　開幕の側面押しで退出路を作り、進入経路上の球を条件付きで回収する案

前項の作戦意図を修正。初期位置で機体を囲む床球を、球が床に接したまま機体側面で押し、機体が抜けられる幅を作るのが第一目的。退出後に低位置LiDARで押し出された球を再観測し、トレンチ進入経路からアームが届く自色球だけをカメラで確認して回収する。適した球がなければそのまま進入する。次のシムでは同じ開幕配置で側面押し後の退出可否をまず採点し、その上で道中回収の有無による保持球数と進入時刻の差を比較する。作戦候補であり、側面押し・動球回収は未検証。

### 2026-11-29　単一輪滑りの側識別と前後移動量補正

同じ80 msの車輪/ジャイロ不一致から、両輪の旋回成分を除いた速度と直前の共通前進速度の傾向を比較。最初の方法は加速開始時に128件中6件の左右誤識別があり、80 ms中の予測速度変化が左右差の半分以上なら側識別を見送るようにした。PGS右4走行・8開始時刻・J5/J6・±1%の128件で56件識別、72件保留、誤識別0。別開始時刻・0.31秒・−0.5/+1.5%の128件で65件識別、59件保留、4件不一致未検出、誤識別0。速度指令を変えた独立PGS右走行の水平最大は可変しきい値のみ→前後補正ありで1.213 m/s 3.7→2.1、2.321 m/s 27.2→25.7、3.399 m/s 22.5→19.4 mm。最高速4.273 m/s相当の時間伸縮試験は球除外・壁片結合でPGS左15.1→9.8/右20.1→13.8、TGS左37.0→33.3/右49.5→49.8 mm。方位源・接地条件への依存は継続。実機係数・ファームは変更なし。

### 2026-11-29　開幕の側面押しと道中回収を最終ビジョンとして保存

ユーザー指定により、退出路を作り、その結果を見て進入動作のついでに拾う一連の動作を長期目標に位置付けた。簡略形状による予備シムに着手した段階で区切り、押す角度や速度の採用は保留。将来この作戦を検証するときは、シムと実機で接触後の球の進行方向・転がり距離のばらつきを照合する。

### 2026-11-29　床球回収の基本方針

通常の対象は位置が既知で静止している自色球とする。既知位置を接近目標に使い、捕球時の相対位置はカメラで確認する。次の全軸協調シムも静止球を基準に、制動中の車体の動きを補償する。開幕に押した球の道中回収は将来の選択肢として扱う。

### 2026-11-29　2.32 m/s無観測区間の方位分解と実ジャイロ静止残差の重畳

右PGS・2 m測距・2.321 m/s走行では有効な壁ビームが全区間ゼロ。前後補正後の最大25.7 mm時点6.72秒で、真値による地図XY分解は機体並進(+0.98,−0.18) mm、相対方位(+5.49,+24.97) mm。通常区間の方位を50 Hzジャイロ積分と輪で0/50/100%比較し、同走行の最大25.7/22.7/19.7 mm。100%でもジャイロ取得間は1 ms車輪予測。実F405スイング r90g3-S0 の静止gz_rawから先頭5秒平均を引き、後続8秒×6窓を順番に重畳。ピーク1.21/2.32/3.40 m/sで最大1.2〜3.2／15.8〜24.0／6.6〜12.9 mm、20 mm以内は6/6・3/6・6/6。実走振動は含まない。4.273 m/s時間伸縮試験（追加静止雑音なし）は100%でPGS左右8.4/6.8 mm、TGS左右24.3/58.7 mm。既定は変更せず。次は壁の見えない区間でのジャイロ残留バイアスと、車輪側の低周波方位誤差を実ログで区別する。

### 2026-11-29　実機スイング往復角度で方位源を独立比較

公開r90g4動作16試行×4区間。各停止区間の中央1/3のモーター実測角中央値の差を基準に、F405輪カウント差とS0静止平均除去後の実ジャイロ積分を比較。ホスト開始ブラケット中央/両端での角度差変動はジャイロ最大0.038度、車輪0.032度。正/負方向の符号付き誤差中央値は車輪−0.713/+0.589度、ジャイロ−0.156/+0.012度。動作プロファイル単位で全反復を除外し他プロファイルだけで校正した車輪旋回倍率で、未使用区間RMSが0.667→0.328度、最大1.057→0.720度。静止バイアス除去後のジャイロ単独RMS/最大0.251/0.585度、校正輪と半々は0.271/0.541度。固定具での5/25度往復、保持間の角変位評価。走行中の絶対姿勢や並進精度を検証したものではなく、係数は実装へ反映せず。次はこの角度誤差の再現性を独立した実走条件で照合する。

### 2026-11-29　発進ジグの位置・方位ずれを最高速相当で同時評価

4.273 m/s時間伸縮・球列・2 m測距・2秒欠測・片輪滑り・50 Hzジャイロの既存左右ログを固定し、推定器の初期XYだけを半径3 mmの4方向、初期方位を各±0.03度／±0.10度に設定。ずれゼロで既存4ピークを再現。PGS左右の走行中水平最大はゼロで6.8〜8.4 mm、±0.03度で7.0〜14.9 mm（16/16が20 mm以内）、±0.10度で20.8〜34.0 mm（0/16）。TGS左右はずれゼロで24.3／58.7 mm、±0.03度でも10.0〜69.8 mm（4/16）。ジグの取り付け精度・再現性は未測定。次は発進位置を繰り返しセットし、地図基準の平均ずれと繰り返しばらつきを分けて評価する。

実スイングr90g4で学習した車輪旋回倍率1.024784を固定し、別の運動条件r45h1（7試行28区間）とr45c1（7試行42区間）へ適用。モーター実測との角変位RMSは0.928→0.329度／1.890→0.314度。連続スイングの折返しはモーター実測極値で照合し、同期ブラケット端での車輪角変位の変化は最大0.280度。取り付け変更や自由走行での再現性は未検証。係数は解析のみ。

### 2026-11-29　道中回収の段階目標を保存

通常回収は既知位置の静止球を基準とする。将来の道中回収は、開幕に押した自色球が進路脇で止まった後に見つけて拾う段階から始め、ゆっくり転がる球を減速中の全軸協調で拾う段階へ進める。この2段階を設計決定事項に記録した。

### 2026-11-29　最高速相当・壁補正前の方位誤差と実ジャイロ倍率

4.273 m/s時間伸縮、ジャイロ50 Hz、既知発進姿勢。TGS右はF405単独で2.92秒に半径20 mmを超え、初回壁取得4.40秒の補正到着直前4.44秒で水平58.7 mm。地図XY分解で機体並進(−3.27,−2.48) mm、発進後の相対方位(−14.77,−53.46) mm。ログ角速度をシム姿勢差分由来の角速度に置換する診断を追加。左右×接地解法2種の全区間最大7.1〜9.7 mm。実スイングr45c1の応答倍率0.996047と静止残差6窓を合成すると最大27.1 mm、20 mm以内21/24条件。別スイングr90g4から得た倍率補正1.00299で最大16.0 mm、24/24。補正は実測r45h1/r45c1でも角変位RMSを0.288→0.239度／0.383→0.236度に改善。元のPhysX角速度に同じ倍率を掛けた対照ではTGS右58.7→67.0 mm。シム真値由来角速度は原因切り分け専用。走行振動・姿勢変化・初期ジグ誤差を含む実走精度は未検証。次は実走中に外部位置または既知壁から独立に方位を照合できる区間で残差を評価する。

### 2026-11-29　壁から独立に実走前後のF405相対方位を照合する解析を追加

tools/odom/wall_turn.pyで同時収録のCDR LaserScanと0x304を読み、同一壁面の法線から停止間の角変位を測る。正立・上下反転を明示し、球などの短い前景、短すぎる壁、停止中の動き、CAN欠番・世代変更を検査。実ROS 2シリアライザを使った合成収録（壁距離1.2→1.5 m、2 mm測距ノイズ、4ビームの前景、真の角変位−25/0/+25度、正立・反転）で注入したF405誤差+0.35度を+0.318〜+0.363度として回収。短い壁区間は6条件すべてで棄却。このPCの既定ROSドメインに観測時点で/scanはなく、実走同時収録は未評価。次は実走で同一平面が見える停止区間を使い、測定の繰返しばらつきと走行後の方位ずれを比較する。

### 2026-11-29　最高速相当で有効測距2〜6 mを比較

4.273 m/s相当の時間伸縮ログ、左右×PGS/TGS、ジグ初期誤差ゼロ、50 Hzジャイロ、球列・一輪滑り・2秒欠測・壁片結合の同一条件。光線生成・球除外・歪み補正で同じ有効測距を適用。測距ノイズ2系列（834/219）で2/3/4/5/6 mの全走行ピークの最悪値は61.8/58.7/68.9/29.9/19.5 mm、半径20 mm以内は5/8、6/8、5/8、6/8、8/8。6 mでさらに4系列を加えたところ計20/24条件、最悪22.5 mm。実機で6 mの壁が安定して測れるかは未確認。次は超過した走査で壁方位・並進補正と欠測中のドリフトを分けて評価する。

### 2026-11-29　最高速相当で壁観測を失う時刻と長さの影響

4.273 m/s相当、6 m測距・2秒欠測で超過した4条件は全て壁補正の再到着直前4.44秒に最大。最悪22.5 mmのTGS左を欠測前の最終走査2.30秒基準で分解すると、初期XY(−3.18,−4.32)、機体並進(+2.13,−1.82)、その時点の方位ずれによる変位(−5.24,+17.34)、以後の相対方位(−3.27,+9.20) mm。過去0.2/0.4/0.8秒の壁方位オフセット中央値は最悪25.7/29.4/32.3 mm、既定の単一走査を維持。

球・片輪滑り・50 ms遅延・ジグずれゼロの同一入力で、左右×接地解法2種×ノイズ6系列の24件を再生。6 mで追加欠測なしは24/24で20 mm以内、最大7.7 mm。欠測開始1/2/3/4/5秒を個別に試すと、0.5秒欠測120/120・最大8.9 mm、1秒欠測120/120・最大14.8 mm、1.5秒欠測106/120・最大25.3 mm。同じ軌跡の再生条件数で、独立実走の成功率ではない。2 mでは追加欠測なしでも6/8・最大44.7 mm。次は2 mでも走路近傍の既知面が見える実フィールド条件で、連続して方位が拘束される間隔と精度を測る。

### 2026-11-29　サプライ回収のマイルストーンと最初の全軸協調試験

docs/software/SUPPLY_PICKUP_MILESTONES.md に既知の静止球、実機での回収、開幕の退出と停止球の道中回収、動球回収までの判定項目・証拠・未検証範囲を整理した。04aはPhysXの既知固定XY、Z保持、θ・Rの100 Hz補償と軸固定を比較。制動1.8秒間の最大水平誤差は0.05 m/s指令で31.82→2.24 mm、0.4 m/s指令で61.87→38.46 mm。各1試行でカメラ・オドメトリ誤差なし。次は中間速度で区間最大5 mm以内の範囲を調べてから、撮影時刻の球位置とオドメトリに接続する。実機設定・ファーム変更なし。

- 2026-11-29 23:14 JST、11月30日0:00のF405直進性比較タイマーを再起動し、systemdで active/waiting と次回時刻を確認。既定USD・共有ライブラリ2本を読み込み確認。本試行は開始時刻待ち。

### 2026-11-29　既知木枠面を候補にした大会フィールド高速区間の照合

大会USDの木枠面を事前抽出し、F405予測から各光線の最初の交点を計算する試作を追加。短い木口は遮蔽計算のみ。0.4 m以上の面を候補に、端から25 mm以内・予測距離と離れた反射を除き、残ったビームの面に沿う広がりで方位に効く面を選ぶ。独立した法線が見える場合は2面を使用。取得できた面名を記録。真値は路線配置・光線生成・採点に限定。

2 m測距、39.8 mm走査高さ、角材・30球・6かご初期配置（かごは円断面近似）。4.269〜4.273 m/sピークの既存時間伸縮ログ0.6秒・弦長2.56 mをトレンチ手前へ配置。2陣営×左右旋回×2接地解法×3ノイズ×初期XY半径3 mmの4方向×方位±0.03度。無欠測192条件では旧方式最大13.49→既知面7.32 mm、0.3秒欠測192条件では10.94→9.50 mm。無欠測で区間内に到着した5走査の方位観測は旧1〜5回→全件5回。代表赤ではBay1_Northの北面を継続使用、進入2走査はBay1_Westの西面も使用。近接物と車体中心の最小距離0.308 m。外側通路5.1 mでも試したが球・かごとの余裕が小さく視界の参考のみ。30×8 m室・6 m測距・2秒欠測の既存24条件に同方式を単独適用すると20→19件が20 mm以内、最悪22.5→26.3 mmで全域置換は未採用。実機走行と加減速込みの大会全経路は未検証。次は大会路線の複数区間で候補面の連続性、地図寸法誤差、球の移動・ジグずれへの耐性を確認する。

### 2026-11-29　図面と現物の木枠区画ずれ・ジグからの事前照合

大会トレンチ2.56 m、約4.27 m/s、2 m測距、0.3秒欠測、走行開始誤差(+3 mm,0,+0.03度)。赤Bay1／青Bay3の区画を物理側だけで剛体移動し、無補正地図のビット一致を確認した。左右・接地解法・陣営・ノイズ3系列・正負の48条件。X/Y各5 mmずれは最大14.0 mm、各10 mmと0.2度の同符号ずれは36/48が20 mm以内、最大29.4 mm。位置既知のジグから区画の直交2面を静止12走査で照合し、区画中心の並進と回転を保存して使う試作を追加。校正時は走行時と逆の初期誤差(−3 mm,0,−0.03度)、別ノイズ・一つの校正用軌跡を使用。陣営・物理ずれの符号別に計4つの補正値を固定し同じ48条件に適用すると48/48、最大12.13 mm。実機未確認。別々の木枠の傾きや反り、2面を同時に見られない現場配置は未検証。次は区画の剛体変換で説明できない局所ずれによる誤補正と、走行中に使う面の選別を確認する。

### 2026-11-29　木材一本だけがずれた場合の事前測定

物理側の区画の長辺材または進入側端材だけを地図Y方向±10 mm・中心回り±0.4度ずらした（符号4通り）。赤青トレンチ約2.56 m、2 m測距、最高4.27 m/s相当、0.3秒欠測。材別に面の法線方向ずれと傾きだけをジグ上の12走査から推定し、観測できない接線方向は補正せず。走行時と逆のジグ誤差、校正3ノイズ系列を使用。同じ配置・校正系列では1回の補正を左右・接地2解法・走行ノイズ3種に使い回した。単一走査の強度基準をそのまま静止校正にも使うと長辺材の方位が得られず一部29.4 mm。静止反復数に応じた基準で両材を照合し、材別補正は計576条件すべて20 mm以内（最悪12.50 mm）。区画剛体補正は同条件最悪14.89 mm、無補正最悪28.42 mm。保存済み材別補正の読み戻しで採用面・ピークが一致。一本ごとの剛体ずれを対象にした光学再生であり、材自体の曲がり、実機ジグ上のスキャンでの再現性は未確認。

### 2026-11-29　Isaac Lab並列試験用にGPUを解放

23:22 JST、ユーザー指定の12時開始の並列試験を優先。本作業からは、試験終了の連絡までIsaac SimやGPUジョブ、高負荷の並列再生を起動しない。完了したPGS単発の短距離試行（4.273 m/s指令0.85秒、ゼロ指令2秒）は tmp/field-stop/short.json に保存。真値ピーク2.565 m/s、移動約2.577 m。TGS短距離試行は本作業のプロセスだけを終了（exit 143）。次は保存済みログを使用した発進〜減速の自己位置評価。実機・最高速全域の達成は未確認。

### 2026-11-29　保存済み短距離PGS走行を発進から減速後まで採点

GPUを使用せず低優先度CPU 1コアで再生。0.85秒の4.273 m/s指令と2秒のゼロ指令の接地ログをトレンチ手前の2.577 mへ配置、途中の姿勢リセットなし。実到達ピーク2.565 m/s・2.85秒、同じ生カウントと角速度を時間伸縮したピーク4.272 m/s・1.712秒。別走行の輪倍率・片輪−1%の過渡滑り・10 ms予測、木枠2 m測距・初期(+3 mm,0,+0.03度)。赤青×測距ノイズ3系列×無欠測／0.4〜0.9秒欠測／0.7〜1.2秒欠測で各18条件。100 Hz水平最大は2.565 m/sで10.70 mm（0.18秒）、4.272 m/s相当で10.23 mm（全条件0.25秒）。同一条件のF405単独最悪は10.34／10.53 mm。短い直線では両方20 mm内でLiDAR追加の改善幅は小さい。高速度相当のピークは欠測前。実機の加減速能力・曲線経路は未評価。次は記録済み旋回ログで方位を拘束する観測面の有無と比較する。

### 2026-11-29　最高速旋回の壁位置・壁方位補正を独立比較

保存済み30×8 m室、時間伸縮ピーク4.273 m/s相当、6 m測距、球遮蔽・2秒欠測・ジグ誤差ゼロ。左右×接地2解法×ノイズ6系列を単一CPUで再生。伝播を共通にし、既知面の照合結果を反映する成分だけを変更。走行中20 mm以内／最悪はF405単独6/24・71.74 mm、壁方位のみ17/24・66.33 mm、壁法線方向の位置のみ18/24・52.71 mm、両方19/24・26.33 mm。両方の補正量を半減すると18/24・30.45 mm。姿勢3変数の共分散を伝播するEKFも単一の仮定雑音設定で18/24・32.33 mm。大会区画で有効だった既知面方式を長い室内の既定には採用せず。次は初期位置誤差・実機壁配置を含むログで、欠測前に方位を拘束する基準長と観測残差を評価する。

### 2026-11-29　実機収録形式から材別補正までの接続

F405/ROS同時収録の静止窓を抽出して材別地図補正に入力するCLIを追加。LaserScanの開始角・角度刻み・本数・有効距離・上下反転符号を使用し、同一ヘッダー時刻の重複を除外。1コアCPUで実ROS 2 CDRを往復する合成361ビーム×12走査、真のBay1_North法線+10 mm・角度−0.4度に対し+10.66 mm・−0.372度。保存値を独立した最高4.273 m/s相当・赤側TGSの2.56 m再生（0.3秒欠測）に渡すと最大21.81→5.22 mm。F405が9 mm動いた窓は棄却。校正時はジグ姿勢・TF既知、3 mm独立測距ノイズ。現物木枠やセンサー固有の系統誤差は未検証。次は実機の同時収録でジグを置き直した際の面ごとの再現性を照合する。

### 2026-11-29　測距オフセットの静止測量への混入と既知面の選別

赤青トレンチ2.56 m、4.27 m/s相当、木枠一本のY±10 mmと逆符号の角度±0.4度、測量・走行で逆のジグ誤差、0.3秒のスキャン欠測。物理距離に校正時と走行時共通の定数を加えた。距離偏り0、±5、±10、±20 mmで、全候補を使用した走行中の水平最大は11.90、12.96、13.15、37.89 mm。±20 mmで超過した4/64はすべてジグから長辺材を測量できなかった条件。測量済み材だけで更新し、残りを遮蔽物として扱う診断では同64件中63件が20 mm以内、最悪20.56 mm。別の校正・走行ノイズで±20 mmを再試験し、全図面材27/32・最大22.42 mm、測量済み材32/32・最大18.25 mm。CPU 1コア。均一で時不変な加算バイアスの仮定で、実機の材質依存や測距バイアス値は未検証。試験用オプションのみ追加。

### 2026-11-29　独立した平面観測による定数測距偏りの切り分け

静止NPZの同一壁角度域に、未知の面距離・法線と加算バイアスを径方向残差で同時フィット。角度が狭く定数偏りを分離できない場合を棄却。0.85 mの平面、±58度、12走査、12 mm独立ノイズ・前景6ビーム、偏り−20/0/+20 mm×正面角3×ノイズ4の合成36条件で推定の最大絶対誤差4.02 mm。±12度は全件棄却。独立校正の固定値をジグ測量と走行の有効ビーム両方に適用し、測量済み材だけで更新。4.27 m/s相当・2.56 mの±20 mm条件は補正前63/64・最悪20.56 mmから64/64・12.45 mm。各符号で推定誤差最大の校正値を使い、別の走行・ジグノイズでは32/32・9.90 mm。一方、真の偏り0で壁に横1 m地点で±3 mmの二次曲率があると推定偏り−11.70/+10.06 mm。単独の壁の小残差は実機校正の正しさを証明しない。実機は平面性を独立確認できる基準面での収録が未実施。解析のみ・低優先度CPU 1コア。

### 2026-11-29　経路上の既知面を反対陣営の独立往復で評価

保存済みの大会接地シム28.6秒（赤4.63 m・最大0.376 m/s、青4.94 m・0.352 m/s）で2 m測距、往復・正逆旋回を連続再生。初回走査の2部材に固定すると赤/青最悪13.0/24.7 mm。図面の全材では13.0/14.6 mm、F405のみ33.2/88.3 mm。片側の既存走行で時刻×独立した法線軸のカバーが増える順に選び、180度対称の部材名へ変換して反対側へ適用。初期ずれ3条件×旋回時2秒欠測有無で各6件。事前上位2材は赤16.5／青17.7 mm、上位4材で13.0／14.6 mm。追加の異なるトレンチ2.56 m・4.27 m/s相当区間では上位2材で8/8条件とも区間内に到着した方位観測がゼロ。上位4材で8/8が2回観測。低速コースでの順位の他経路への適用は個別再評価が必要。真値は採点のみ、単一CPU、実機検証なし。

### 2026-11-29　走行中の実収録形式で既知面と無観測時間を追跡

F405 capture_usを遅延・時計倍率の明示した仮定でホスト時刻に対応させ、ROS LaserScanの先頭ビーム時刻・ビーム間隔・上下反転・マウントTFを使用して各ビームを終端F405姿勢へ歪み補正するオフライン経路を追加。選択部材と材別校正を使い、毎走査の採用面、方位観測回数、記録端を含む最長無観測時間を出力する。保存済み赤側28.6秒の瞬時走査・F405をROS CDRとCAN復号形式に変換した286走査で、独立側で選定した4材の使用面が直接シム再生と全件一致、方位観測286回・最大間隔0.10秒。別の4.27 m/s・0.6 rad/s・12.5 ms走査の理想平面テストで、反転スキャンの法線方向最大誤差は補正前39.75 mm、補正後5 mm未満。ホスト遅延・F405時計倍率と実走精度は未検証。GPU使用なし。

### 2026-11-29　独立位置基準の時刻とマーカー位置を含めた採点

保存済み赤側28.6秒・最高0.376 m/sのシム真値を200 HzのマーカーCSVに変換し、F405受信時刻で比較。車体前方150 mm・右50 mmのマーカー、照合遅延20 msの仮定、事前選定4材で2861件中2860件を採点し、半径誤差最大11.68 mm、RMS 3.45 mm、20 mm超過0件。末端1件は基準時刻範囲外。4.273 m/s等速の採点器単体テストで5 msの基準時計ずれが21.365 mmとして現れ、補正到着前と基準欠測中の扱いも確認。CPU 1コア、実機未検証。次は実測同期誤差・外部基準位置精度の分かる走行記録との照合。

### 2026-11-29　100 Hzの出力間を1 msごとに採点

2.577 mの発進〜停止ログでF405の遅延10 ms・走査補正の遅延50 msを仮定。100 Hzの各更新時刻まで外挿した位置を次の更新まで保持する場合と、同じ過去2フレームの地図変換前のXY速度を照会時刻まで外挿する場合を比較。赤青×走査欠測なし／0.4–0.9秒／0.7–1.2秒、単一ノイズseed。1 ms真値採点では、接地計算ログ（最高2.565 m/s）は保持30.86 mm・照会時外挿11.05 mm、同じ経路を4.273 m/s相当に時間圧縮したログは43.63 mm・10.51 mm。保持は各速度6/6条件で超過、照会時外挿は各0/6。最初の2枚がそろうまでは原点相対位置を保持。固定遅延、直進限定のオフライン比較。次は実際の制御側の照会時刻・遅延分布と照合。出力 tmp/field-stop/between-frames.json。

### 2026-11-29　F405受信ジッタと連続欠落時の現在位置外挿

2.577 mの発進〜停止ログで、100 Hz F405の受信遅延を5–15 msの一様整数乱数（固定seed・同じ系列、FIFO、初期姿勢は時刻0で既知）とし、照会時刻より前に届いた直近2件だけでXY速度を外挿。赤青×LiDAR欠測3条件、走査補正は50 ms遅延、1 ms間隔で真値採点。F405欠落開始は各走査時刻の10 ms後を100 ms刻みで走査し1走行につき1回注入、走査内の歪み補正に必要な時刻を避けた。接地計算（最高2.565 m/s）は0/1/2/3/4/5件連続欠落で水平最大11.29/11.50/12.79/13.35/14.71/16.14 mm。4.273 m/s相当への時間圧縮は同11.46/12.26/17.22/19.24/25.09/30.08 mm。4件欠落の最悪点は発進0.164秒、最新観測の経過64 ms。4/5件欠落で赤青×LiDAR条件すべてに超過する注入箇所があった。固定のLiDAR系列・直進のみ、シムの境界値を実機の判定閾値には採用しない。再現スクリプトと集計は tmp/field-stop/replay_f405_jitter_drop.py と f405-jitter-drop.json。実機の外部基準・共通時計での通信遅延は未収録。

### 2026-11-29　直進中のF405連続欠落を欠落前の加速度で補間する試験

オフラインの照会時刻予測で、直近10 msのXY平均速度とその前30 msの平均速度の差から加速度を推定し、最新速度区間の中心から照会時刻までの変化を加算した。連続した100 Hzの5点がそろわなければ従来の2点速度外挿。等速法と同じ走行・走査・欠落時刻では、4.273 m/s相当の4/5フレーム欠落時の最悪水平誤差25.09/30.08 mmが14.01/15.41 mm。走査後10/20/30 msに欠落開始を広げ、予測用XYをF405通信の0.1 mm分解能に量子化、LiDARノイズ・受信ジッタ2系列で走行全体を再評価。5件欠落の最悪は接地計算2.565 m/sで14.11 mm、最高速相当で17.28 mm。単一直進軌跡・走査中の欠落を除く。試験コード tmp/field-stop/replay_acceleration_quantized.py。実機制御には未適用。次は曲率変化・横滑り時の加速度予測の有効性確認。

### 2026-11-29　高速左右旋回で照会時の加速度外挿を独立再生

保存済みの左右旋回接地ログ（各8秒、最高4.078 m/s、方位幅約26–27度）で評価。30×8 m仮想室・6 m測距の保存済み壁照合付きAMCL補正と、F405の0.1 mm量子化位置・受信遅延5–15 ms・2系列を使用。走査補正到着50 ms、F405欠落注入は各100 msの+10/+20/+30 ms、各ケースを1 ms刻みで採点。5件連続欠落では走査正常時の定速／加速度外挿の最悪16.38/16.46 mm、走査0.5秒欠測時19.01/19.83 mm。各観測条件948通りの注入で20 mm超過なし。同じ軌跡と走査の反復で独立走行数は2本。旋回では加速度項は最悪値を少し押し上げ、20 mmまで約0.17 mmしか余裕がない。2 m測距・実機限界速での旋回は未検証。評価コード tmp/f405-speed-turn/predict_receipts.py、出力 predict-receipts.json。GPU使用なし。

### 2026-11-29　大会2 m測距・高速旋回で予測速度の平均区間を比較

赤青トレンチ、初期球と木枠を含む測距断面、左右旋回×2物理ソルバー由来の時間圧縮ログ。0.6秒約2.56 mの区間で最高4.269–4.273 m/s、方位幅8.30–8.51度。区間前50 msのF405履歴を保持。初期X+3 mm・方位+0.03度、走査補正50 ms遅延、F405の5件欠落、0.2–0.5秒の走査欠測。各乱数セット288再生。定速・従来の加速度（10 msと30 msの速度差）・変更案（連続2区間各20 msの速度差）で最悪11.54/22.10/8.15 mm。別の走査ノイズと受信ジッタでは14.06/23.40/10.35 mm。変更案は5点が連続でなければ2点の等速予測に戻す。直進の発進〜停止ログも再評価し、2乱数系列・5欠落時の最悪は接地2.565 m/sで11.75 mm、4.273 m/s相当で17.28 mm。実験スクリプト tmp/field-turn-receipts/replay.py、independent.py、tmp/field-stop/replay_window20.py。現時点では試験用予測で、実機・走査歪み補正と重なるF405欠落・長時間の高速旋回は未検証。

### 2026-11-29　走査中のF405欠落を木枠照合・制御照会の両方に反映

2 m測距・球を含む既存の最高4.269–4.273 m/s相当の短区間で、100 HzのF405を5件連続欠落させる時刻を12.5 msの走査と重ねた。0.1 mm／0.001度に丸めた生存フレームのみで各ビームの姿勢と照合アンカーを再補間し、上側フレームの到着後に50 msを加えてから補正を採用。補間幅は最大60 ms、走査終端から補正利用まで最大115 ms。赤青・左右・2ソルバー・受信ジッタ2系列で、走査0.3秒欠測併用・F405欠落ありは走査ノイズごとに400再生。2つのノイズで20 ms×2の加速度予測は最大9.33/11.39 mm、定速11.83/12.20 mm、10 msと30 msの加速度予測24.14/25.27 mm。再生コード tmp/field-turn-receipts/overlap.py。実収録のprepare_route_captureは現状の連番チェックでF405欠落を拒否するため、この結果はシムでの処理候補。実機運転側への反映・実測は未実施。

### 2026-11-29　収録経路でF405の短い通信欠落と世代変更を区別

prepare_route_capture に --allow-short-odom-losses を追加。前後の有効な姿勢が同一boot／frame epoch／設定版で、欠落5件以下・capture間隔60 ms以下なら走査の歪み補正を補間できる。既定の連番必須を維持、シーケンス折り返し・重複・逆順・上限・世代変更・無効姿勢をテスト。合成CDR＋CANの28.6秒ログで走査終端100 msを含む5フレームを除去し、最大60 msの補間幅と、上側F405受信時刻153 msまで最初の走査が利用不可であることを確認。286走査を再生し、低速の受信時刻採点は2855件・最大11.68 mm。欠落区間内には受信がなく、この採点には含まない。実機ログ未検証。

### 2026-11-29　外部基準の観測時刻でF405欠落中を採点

route_timber.py --at-reference-times を追加。外部基準の観測時刻までに受信したF405と利用可能な木枠補正だけでマーカー位置を予測する。20 ms×2の加速度予測を実収録形式の採点に接続。5件欠落を注入した28.6秒・最高0.376 m/sの合成CDR/CANでは200 Hz基準の5720点で最大11.68 mm、RMS 3.44 mm、欠落中12点だけでは最大0.62 mm、最新F405の経過最大60 ms。定加速度の単体テストで未来フレームの位置を100 mに改変し、受信前の60時点の予測に影響しないことを確認。実機外部基準による評価は未実施。

### 2026-11-29　収録形式の球候補除外をシムと共通化

prepare_route_capture.py に任意の --floor-ball（走査面高さ・球直径、m）を追加。反転を反映した取得順のビームで既存の球候補検出を使い、歪み補正前に該当範囲を除外する。各走査の候補数・除外ビーム数を保存。ROS環境にはSciPyがないため、GridMatcher専用のSciPyをその使用箇所で読み込むようにし、実際のCDR復号環境で処理。合成赤側28.6秒の286走査で258走査・1194候補・24034ビームを除外。4材による方位観測286回、基準時刻5720点で最大11.680 mm・RMS 3.444 mm、球除外なしとほぼ同じ。候補は物体の正解ラベルではなく、実球検出率は未判定。関連10テスト通過。GPU使用なし。

### 2026-11-29　球候補マスクを物体別ビームで採点

赤青の28.6秒の低速接地ログの姿勢で大会フィールドを水平断面から再描画し、2 m内の各ビームの最近接面を木枠・かご・球に分類。12 mm測距ノイズを加えた球候補検出は、球68589本中51219本を除外（74.68%）、除外ビームの球率98.79%、木枠175835本中551本（0.31%）とかご77本も除外した。元のPhysX収録は走査ごとの球ビーム数だけを保存しており、ここでの正解は断面再描画に対するもの。別のトレンチ0.6秒・4.27 m/s相当の左右・赤青・2ソルバー・ノイズ2系列で球ヒットは合計80本、マスク採用0本。現行／除外なし／正解球全除外の100 Hz位置採点はいずれも最大6.83 mm。高速トレンチ試験は球が強く遮る条件を代表しない。CPU1コア。tmp/field-ball-labels/score.py、course.py。次は高速で球が広い角度域を隠す配置での位置評価。

### 2026-11-29　走路脇の球列が木枠を大きく遮る高速旋回

大会モデルの球を走路両脇に70 mmピッチの静止2列へ再配置。トレンチの4.269–4.273 m/s相当・0.6秒の左右旋回、赤青、2ソルバー由来の時間圧縮軌跡。球なしなら2 m内の木枠に当たる24496ビーム中12064本を球が遮蔽（49.25%、単一走査最大91.63%）。F405の5件欠落を走査に重ね、LiDAR欠測0.2–0.5秒も加えた。20 ms×2予測の1 ms採点で、測距ノイズ3系列の最大10.72/22.39/17.02 mm。超過は0/400、19/400、0/400。木枠照合の方位情報閾値を3から6にした診断で同系列の超過19件が6件、最大21.13 mm。閾値変更だけでは解消せず、本体への採用は見送り。球は静止し接触・転がりは模擬しない。実験 tmp/field-ball-rows/replay.py、info6.py。GPU不使用。

### 2026-11-29　遮蔽・両センサー欠測時の方位補正の影響

球列の最悪条件（青側・負旋回TGS由来・5件欠落開始500 ms）では600 ms時点で使用可能な木枠補正は100 ms走査の1回だけ。地図X−9.75 mm、方位−0.385度を適用した後、次の補正が間に合わず最大22.39 mm。並進の補正を保ち方位更新だけ半量にする再生では同じノイズ系列の400条件の最大が15.81 mm、超過19件から0件。走査ノイズ5系列×400条件で半量の最悪15.81 mm・超過0件。独立の低速28.6秒では最大11.68→12.55 mm、RMS 3.44→3.80 mmと悪化。route_timber.py に比較用 --heading-gain を追加、既定1。実機設定は変更せず、速い0.6秒区間とジグの初期精度を仮定した結果。

### 2026-11-29　球列・両センサー欠測条件の区間入口方位誤差感度

2.56 mの高速旋回区間の入口で地図X+3 mmを固定し、方位を±0.1/0.25/0.5度に変更。各絶対角度・ゲイン別に2符号×3走査ノイズ×400再生。0.3秒の走査欠測と5件のF405欠落が重なる条件で、方位半量の水平最大18.89/22.62/28.83 mm、超過0/42/486件。全量は23.32/24.48/26.25 mm、超過115/171/290件。±0.5度では半量の最悪値と超過数が増加。区間に入った時点の方位誤差を独立に注入した結果で、始動ジグから区間までの方位ドリフトやジグ実測値は含まない。tmp/field-ball-rows/jig.py。GPU使用なし。

### 2026-11-29　ジグの方位誤差を発進時にだけ与えた2.577 m直進の連続採点

球2列配置で静止から発進〜減速停止までのF405・木枠補正を連続使用。地図X+3 mm、発進方位±0.1/0.25/0.5度、各軌跡の最高速90%に達する付近で0.3秒のLiDAR欠測、5連続F405欠落の時刻を変更。1 ms採点。ノイズ3571では接地2.565 m/sの全区間最大が方位半量12.69／全量12.75 mm（各1320再生）、4.273 m/s相当の時間圧縮で19.66／17.76 mm（各792）。別ノイズ4409・欠落位相変更・発進方位±0.5度で同14.62／19.08 mm、19.43／17.87 mm。全条件20 mm以内だが単一直進軌跡。最高速相当で発進誤差±0.5度のとき、最高速90%到達0.50秒の推定方位誤差はノイズ3571で最大0.985／1.074度。区間入口を±0.1度と仮定する根拠にはならない。tmp/field-ball-rows/launch.py、launch_check.py。実機未検証。

### 2026-11-29　球列沿いの高速走行を5.11 mへ延長

時間圧縮した左右旋回の接地ログを1.2秒連続再生。10 ms区間速度4.264–4.273 m/s、始終点距離5.113–5.117 m、方位幅11.37–11.72度。球列を両脇に置き、入口は位置X+3 mm・方位+0.03度。方位ゲイン0.5、F405予測20 ms×2で、5件欠落注入の各1056再生（2測距ノイズ・赤青・2物理ソルバー・左右・2受信ジッタ・33欠落開始時刻）。LiDAR欠測なし／0.2–0.5／0.5–0.8／0.8–1.1秒の走行中最大は14.48/15.00/14.48/14.48 mm、終端最大4.37/4.25/4.28/5.34 mm。5 m配置は軌跡の始終点を結ぶ向きでコースに合わせているため、旧2.56 m試験の後続走査をそのまま追加したものではない。車体接触・球移動・実機走行は未検証。tmp/field-ball-rows/long.py、long_late.py。GPU使用なし。

### 2026-11-29　同一配置の高速区間を延長し欠測復帰を採点

competition_speed_replay.py に --placement-yaw-deg（赤側地図内の配置角、青側は180度対称）を追加。球列・高速短区間の位置向きと測距ノイズ3571を固定し、1.2秒まで連続再生。元の0.6秒と共通する512条件で前半最大誤差の差は各ゲイン1e-12 mm未満。旧最悪ケースでは全量方位更新で600 msに22.394 mm、601 msに22.503 mm、613 msに21.431 mm、欠測後最初の木枠補正が届いた614 msに6.776 mm、終端1.204 mm。5件のF405欠落・走査0.2–0.5秒欠測の528再生で、全量／半量の走行中最大22.50／15.91 mm、20 mm超過13／0件、終端最大3.99／3.91 mm。真値は時系列採点、初期配置決定のみ。入口誤差+3 mm・+0.03度、時間圧縮、球静止の仮定。実機未検証。tmp/field-ball-rows/fixed.py、compare_fixed.py、fixed_detail.py。

### 2026-11-29　同期した照会時刻へのF405予測を共通Pythonコアに接続

Localizer.estimate(now, predict_to_now=True) から現在時刻の姿勢を取得可能にした。2点以上で速度予測、100 Hz連続5点でXYに20 ms×2の加速度項を使用。方位速度は±π折り返しを処理。単一フレームでは実観測の時刻を保持し、無効・期限切れ・世代変更時の既存判定を維持。外部基準採点も同じ予測関数へ変更し低速5720点の最大11.67975 mmが再現。4.273 m/s相当の直進・5件欠落（110–150 ms）・ジッタ1系列・LiDAR補正なしの経路で共通コアにフレームを順次投入し1 ms毎に照会。観測時刻の値を保持した場合109.14 mm、現在時刻予測17.88 mm。関連11テスト成功。Python APIまでの接続で、実機の制御呼出し・配備・時計同期は未検証。

### 2026-11-29　方位表現の境界をまたぐビーム歪み補正の回帰検証

F405 ODOM_STATE の規約は連続yawで、デコーダは181度もそのまま扱う。共通Localizerに同一運動の正規化済みyawを入力すると、±π境界の線形補間で点群の座標成分が連続yaw入力と最大2.499 mずれるケースを再現。4.273 m/s・0.5 rad/s、開始方位179.7度、100 Hzオドメトリ、12 ms走査、0.275 mマウント。履歴のyawを連続化してから走査時刻を補間するよう修正し、両表現の照合点群・予測方位が一致。現在時刻予測も境界を挟む2フレームから期待方位に一致。関連14テスト通過。点群の差であり実機の位置誤差ではない。GPU使用なし。

### 2026-11-29　公開済み実CAN到着系列で高速発進時の予測誤差・欠測を分離

このPCとマウント済みWindows側のプロジェクトで自由走行のLiDAR・F405・同期外部XYの組を特定できず。公開can-evidence.zipのconfig4/5と同一のCANログの取得・ホスト到着時刻のみを使い、2.577 m・4.273 m/s相当の時間圧縮した直進ログへ写した。世代内かつ取得間隔50 ms以下の短窓で、最速伝送を0または5 msと仮定し、最初の到着から最終取得まで1 ms採点。0.1 mm量子化、100 Hzの連続5点で20 ms×2予測、他は直近速度。実位置基準はなく、XYはシム真値、LiDAR補正なし。最速5 msの仮定で、観測年齢100 ms以内でも水平20 mmを超えた窓はconfig4で25/231（最大54.62 mm）、config5で7/273（51.82 mm）。年齢100 ms超による利用不可が発生した窓は19/231、3/273。最速0 ms仮定でも超過23/231、6/273。旧ベンチの収録・ホストスケジューリングを含むジッタで、現行Teensyの実通信遅延ではない。tmp/field-stop/swing_arrivals.py。GPU未使用。

### 2026-11-29　最初の20 mm超過・最大誤差時のF405と木枠観測の鮮度

外部基準スコアに first_over_20mm と peak_timing を追加。対象時刻のF405取得からの経過と、その時点で使用可能な最後の軸拘束あり木枠照合の走査終端・利用可能時刻を出力。軸拘束ゼロの後続スキャンを新しい補正として数えない回帰テスト含め4件成功。低速合成CDRログ5720点の最大11.68 mmはF405観測年齢5 ms、木枠走査年齢55 ms（補正利用可能から5 ms）で発生。別の実スイング受信系列を4.273 m/s相当直進へ写したLiDARなし診断では、最短遅延5 ms仮定で各窓の最初の20 mm超過の観測年齢がconfig4で51.33–96.82 ms、config5で53.98–97.69 ms。最大54.62/51.82 mm時は99.87/99.69 ms。実車XY未測定、観測年齢だけで運転閾値を決めていない。

### 2026-11-29　実CANの受信系列で木枠補正あり／なしを同時刻比較

公開スイングのconfig4/5受信時刻を4.273 m/s相当の加速〜停止軌跡へ適用し、赤側トレンチの2 m測距・初期球配置で歪み補正から再計算。最短伝送5 ms仮定、F405量子化、球除外、木枠方位ゲイン0.5。最終ビームの上側F405到着後50 msで走査補正を利用。初期地図姿勢既知、同一の観測年齢100 ms以内の1 ms点だけで対応比較。区間最大が半径20 mm超の窓はconfig4でF405単独25/231→融合26/231（解消2・新規3）、config5で7/273→6/273（解消1・新規0）。最悪54.62→53.06 mm、51.82→48.25 mm。融合最悪時のF405年齢99.87／99.60 ms、最後に木枠を拘束した走査年齢210／230 ms。実測要素は旧ベンチ受信タイミングで、走査・XYは合成。実機精度合格なし。tmp/field-stop/swing_fused.py・swing-fusion/paired.json。

### 2026-11-29　受信直後でも古いF405観測と同時点の他ストリーム

config4/5の実CAN到着系列を用いた木枠融合シムの20 mm超過窓の最大点で、同一boot／frame epoch／configのホスト受信済みIMU(0x314)とwheel(0x344)の最新captureを照合。最悪config4はF405年齢99.87 msのうち推定capture→受信94.13 ms、受信→照会5.73 ms。他2系列のcaptureはF405より0.45/19.08 ms古い。最悪config5では99.60=91.28+8.32 ms、他系列は0.88/1.21 msだけ新しい。26/6超過窓のうち、ピーク時点でF405より10 ms以上新しいIMUがあったのは2/0窓、wheelも2/0窓。窓内最短伝送5 msの時計対応仮定。取得時刻差は同一F405時計、遅延の発生箇所は判別できない。score_referenceのピーク・初回超過診断に観測年齢の内訳を追加、4テスト通過。tmp/field-stop/swing_peers.py。実機の自由走行未検証。

### 2026-11-29　CAN受信のホスト処理間隔と分割フレーム組立時間を収録

can_viewer／capture_scan_pose共通の取得ループで、CAN生フレームにホスト読み出し開始時刻・直前の呼出し復帰からの間隔を追加。空振りを含む最大呼出し時間と最大呼出し間隔はsummaryへ。デコーダに先頭フラグメントの受信時刻を追加し、最終フラグメントとの差を生ログと突合可能にした。擬似トランスポートを通常のacquire入口へ接続し、12フラグメント全件の時刻順、先頭・最終時刻の一致、正常終了を確認。既存デコーダ6テスト通過。旧ログの遅延内訳は未確定。実機バス・夜間試験を使用せず。

### 2026-11-29　絶対時計オフセットなしで実CAN配送遅延の下限を評価

DATA_MODEL_V2ではTIME_SYNCは将来拡張。F405とホスト時計の定数オフセットを消すため、同一世代の2観測の受信時刻差から取得時刻差の上限を引いた。F405時計が連続し相対レート差上限1000 ppmと仮定、先行観測の配送遅延は非負。直前1秒窓で下限が100 ms超の受信は旧スイングconfig4で767/41017、config5で102/48247、下限の最大436.69/214.88 ms。50 ms窓でも最大103.54/61.96 ms。最短遅延を何msと置くかには依存しないが基板・USB・ホストの内訳は未特定。tools/odom/arrival_delay_bounds.py を追加、時刻リセット・世代跨ぎ・窓切れ・既知ドリフトのテスト2件通過。自由走行・現行経路の遅延は未測定。

### 2026-11-29　Teensy USBモニタの周期と50 Hz取得列の予測

現行リリース記録のcentral-usb-monitor dev.4ソースでは最新ODOMを20 ms以上の間隔でUSB出力し、boot/sequence/中央受信後ageはあるが、F405 capture_us・frame_epoch・config_revisionは転送していない。中央モニタは出力禁止。100 Hz CAN記録と同じ時刻対応・サンプル数は仮定できない。共通Python予測に取得時刻20 ms間隔の3点から2区間加速度を計算する経路を追加。安定した50 Hz取得時刻・ジッタ5–15 msのシムで4.273 m/s相当の発進〜停止、2出力連続欠落時の定速33.89 mm→加速度18.24 mm、接地2.565 m/sは17.35→13.14 mm。LiDAR照合用オドメトリは従来の100 Hzで、50 Hzは照会側のみ。実USBでの収録・送信周期・絶対同期は未検証。関連14テスト通過。tmp/field-stop/central50.py。

### 2026-11-30　0時の直進試験の可視化
夜間サービスの起動と走行JSONの生成を確認。単一のheadless Isaac Simで条件を順次実行。先頭2走のforward_m／left_mから平面軌跡を tmp/straight-f405-night-first-runs.png に作成。次は完走後に条件別結果を比較できる。Teensy USB取得時刻の転送変更とビルドはfirmware/PROGRESS.mdに記録。

### 2026-11-30　50 Hzの同一F405受信列で走査歪みと照会時予測を検証
木枠trench経路の発進〜停止で、F405の0.1 mm／0.001°量子化後、20 ms周期の同一列をLiDAR点の補間、走査末尾の補正基準、1 msごとの姿勢照会へ使用。補正公開は走査末尾+50 msと補間右端のF405受信の遅い方。左右×測距ノイズ2系列×配送ジッタ2系列(5–15 ms)×欠落なし／指定6時点で2連続欠落。LiDAR欠測0.4–0.9 s、初期誤差3 mm／0.03°。物理シム由来2.565 m/sは56条件の最悪14.876 mm、時間伸縮4.272 m/sは56条件の最悪19.966 mm。後者の最大は青側で100、120 msのF405欠落後、発進170 ms時点。tmp/field-stop/shared50.pyとshared50.json（jitter 729）、shared50-187.json。定周期の取得時刻を仮定。次は非等間隔な取得列と実USB配送分布で検証。実機未検証。

### 2026-11-30　中央スナップショットが20/30 ms混在時の予測と欠落後の出力時刻
100 HzのF405から中央が20–24 ms間隔で最新値を選び、ホスト着はさらに5–15 ms遅れる合成試験。木枠trenchの発進〜停止、左右×測距ノイズ2×配送ジッタ2×欠落なし／指定6時点の2連続欠落。照会・走査歪み補正は同じ列。20/30 msの混在で等加速度推定が定速へ戻る問題を修正、実測間隔で2区間加速度を算出。予測式単体を使う融合リプレイの最大／20 mm超過条件は2.565 m/sで21.06→15.86 mm、4→0/56、4.272 m/s相当で37.23→23.67 mm、23→7/56。Localizer通常入口は別途、同じシナリオの790→860 msの欠落で履歴をクリアし、898 ms照会に860 ms時点の姿勢を返すことを確認。この間に真値が89.04 mm移動するため、リプレイ値は通常入口の現在位置精度を保証しない。次は取得時点の有効なF405車体速度を用いた欠落後初回の予測を検証。USB配送列は模擬、dev.5実USBログ未取得。関連10テスト通過。tmp/field-stop/irregular50.py、odom-gap-entry.py。

### 2026-11-30　欠落後の1サンプルからF405車体速度で現在時刻へ予測
共通LocalizerとCANデコーダ変換で有効なvx/vy/yaw rateを保持。履歴が1点で現在時刻の照会を受けた場合は定車体速度のSE(2)積分を使用。通常照会・世代・期限切れ・無効速度時の動作を維持。F405の1 ms姿勢増分からファームの積分を逆算して速度を模擬。全ての2連続欠落位置×配送ジッタ2系列で復帰1点目から次の受信までのXY絶対誤差を真値と比較（既知初期姿勢、LiDAR補正なし）。2.565 m/sは最大123.59→21.36 mm（2/254窓超過）、時間伸縮4.272 m/sは188.76→26.05 mm（10/148窓超過）。前回の860 ms復帰窓は95.08→5.56 mm。姿勢はwire量子化、速度は未量子化1 ms姿勢差を車体速度に戻しwire量子化。旧スイングCANでvalidかつ並進速度0.01 m/s以上、38–42 ms後の同世代F405位置との差はconfig4/5で95%点1.42/1.89 mm、最大4.46/4.94 mm、独立真値なし。関連11テスト通過。tmp/field-stop/twist-recovery.py。次は高速時の26 mm超過を取得時点の累積誤差とその後の予測誤差に分解し、LiDAR補正を含む通常経路で確認する。

### 2026-11-30　最高速相当で復帰時の26 mmを分解し速度の平均区間を比較
前回の最悪窓（500 ms取得、542 ms照会）の誤差ベクトルは取得時[-5.54,-1.10] mm＋予測区間[-5.25,-22.60] mm。取得時の位置・方位を真値に固定しても23.24 mm残る。欠落前後の速度差で加速度補償すると最悪36.37 mm。代わりに取得以前のF405姿勢1/2/5/10/20 msの相対変位からSE(2)車体速度を算出してwire量子化し、同じLocalizer入口を使用。5 msで欠落復帰後の最悪は接地2.565 m/sの254窓で9.31 mm、時間伸縮4.272 m/sの148窓で15.15 mm（両方超過0）。追加で各ログの全10 ms格子の取得（開始10 ms以降）と0–100 msの全1 ms照会を組み合わせ、5 ms平均の最高速相当で年齢50 ms以内の最悪18.64 mm、初超過54 ms、100 msまでの最悪52.03 mm。既知初期姿勢、LiDAR補正なし。5 ms平均は基板内の1 kHzデータを想定した候補で、現行の送信値・実機は未変更。次は同じ過去5 msの算出をファーム統合前に加減速・旋回の独立ログで確認し、LiDAR補正を含めて評価する。tmp/field-stop/twist-decomposition.py、twist-average.py、twist-envelope.py。

### 2026-11-30　独立の左右旋回軌跡で5 ms速度窓をLiDAR融合と同時評価
直進で選んだ5 ms窓を固定し、時間伸縮した左右旋回×PGS/TGSの4ログ、2.8–3.4 sの飛行区間（ピーク4.269–4.273 m/s、方位変化8.30–8.51°）で検証。赤青木枠trench、初期ずれ3 mm／0.03°、LiDAR欠測なし／0.2–0.5 s、F405は5通りの開始位置で2出力連続欠落。木枠面照合と歪み補正は同じ間引き取得列、50 ms超の履歴切断を跨ぐ走査を棄却。受信済みで利用できる補正だけを適用し、共通Localizerの照会出力を1 ms毎に採点。20 ms周期＋配送5–15 msは現行1 ms速度の最悪33.23 mm／66件超過→5 msで11.33 mm／0件（80条件）。中央20–24 msポーリング・20/30 ms取得混在＋別の測距ノイズと配送系列は31.91 mm／48件超過→9.27 mm／0件（80条件）。速度はF405姿勢増分の過去窓から逆算・wire量子化。実機での速度窓変更なし。次は送信値に対する5 ms速度推定をホスト上のファームcoreとエンコーダ入力で直接検証し、原点・無効化・サンプル時間ばらつきを確認する。tmp/field-turn-receipts/twist_fused.py、twist-fused{,-irregular}.json。

### 2026-11-30　現行F405の融合coreとODOM_STATE量子化を通した直進試験
ホストで実ソースodometry.c、odom_gyro.c、odom_main.cのpose_payload、sensor_codec.cを使用。スリップ注入済み3輪カウントと50 Hzジャイロを入力。現行の最終1ステップ車体速度と、経過時間で重み付けした直前5000 usの車体速度の試験版を同じpayloadで比較（位置3成分の出力は全件一致）。初期化・再初期化後の最初の有効速度と、ready前／タイミング故障時の無効出力を確認。周期1 msおよび1–1.25 msで、時間伸縮4.272 m/sのLiDARなし50 ms以内の最大水平誤差は1ステップ22.91/22.73 mm、5 ms平均23.11/23.18 mm。周期1 ms・中央50 Hzの木枠面融合、赤青×LiDAR欠測なし/0.5秒×6箇所のF405二連続欠落では両方式の全走行最大が接地2.565 m/sで12.66 mm、高速相当13.98 mm（各24条件）。前回の速度はガード・修復・距離ゲインを含む別の試験用姿勢列から逆算しており、前回の大幅な改善は現行coreでの直進では再現しない。バイアス校正済みを仮定、実機未検証。productionソース／リリース変更なし。次は左右旋回の元エンコーダでも同じcoreを評価する。firmware/build/odom-window-trial/replay.c、tmp/field-stop/window-core.py、native-window-fused.py。

### 2026-11-30　現行F405の左右旋回と独立直進からの距離スケール移植
前回と同じ時間伸縮・一輪誤差付加済みの旋回4ログの3輪カウントと50 Hzジャイロを現行融合C／実pose_payloadへ入力。木枠trenchの2.8–3.4 s区間、初期ずれ3 mm/0.03°、LiDAR欠測なし/0.3 s、F405二連続欠落5位置。現行速度の融合ピークは20 ms取得80条件26.34 mm（15件超過）、20/30 ms混在と別乱数80条件26.31 mm（48件超過）。5 ms平均でも全区間の最大と超過数は同じ。後者の最悪点では500 msの1軸照合時に地図X誤差+21.96 mm、その後100 msのオドメトリ+4.24 mm、照会時の予測+0.12 mm。別の2.565 m/s接地直進の端点変位（シム真値2.57655 m／現行F405 2.55940 m）から得た単一係数1.006700を固定し、ホスト側のオドメトリXYと並進速度に適用。旋回データでの係数調整なし。現行速度のピーク10.93/11.02 mm、超過0/160。物理的な輪径誤差と滑りの内訳は未同定。実機やファームへの係数設定なし。次は独立位置基準として停止時の木枠照合でこの係数を推定し、配置や路面を変えた場合の再現性を調べる。tmp/native-turn/{wire,fused,diag,calibrated}.py。

### 2026-11-30　静止LiDARの始終点照合から距離スケールを求めて別の旋回へ適用
2.565 m/s接地直進ログをフィールドに配置。未補正F405の想定軌跡と公称木枠地図から、始終点で独立2法線と方位が観測できるルートを探索し、中心線の最小余裕が最大の候補（開始x=1.5,y=.5 m、北向き）を採用。LiDAR高さ39.8 mm、範囲2 m、球・かご遮蔽と球除去あり。静止走査12回ずつ、木枠照合姿勢中央値間の距離／F405端点距離2.5594 m。シム真値は走査生成と採点のみ。3測距ノイズ系列で1.006989/1.007362/1.006390（全走査で2法線＋方位有効）。中央値1.006989を固定し独立の左右旋回4ログ（4.269–4.273 m/s相当、0.6 s）へ移植。現行F405速度・LiDAR融合、規則／不規則取得各80条件の最大10.41/10.49 mm、超過0/160。未補正は26.34/26.31 mm、63/160超過。始点でWest/Bay1、終点でWest/Bay3を利用。実地図と公称地図の差を模擬し、1区画をX/Y各±10 mmかつ±0.2°ずらすと同じ測距ノイズでも係数1.00480–1.00906。コース上の2区画の実配置を独立に拘束できるか、同じ木枠で両端の距離が取れるかが次の課題。係数は試験内のみ。tmp/endpoint-cal/{fit,transfer,map-shifts}.py。

### 2026-11-30　同じ北外周木枠面までの距離差でF405を校正
公称地図・F405軌跡だけで始終点から同じ木枠面と方位が見える候補を探索。2 m測距、0.35 mの中心余裕、法線方向0.8 m以上で2.56 m全長の候補は今回の探索格子では見つからず、1.20 m区間では(0.95,4.95)から北向きにNorth/southを共通利用。実停止動作ではなく切出し端点姿勢を固定して各12走査を合成。木枠面法線に沿うLiDAR変位とF405変位の比のみを使用。ノイズ3系列の中央値1.010903を選び、独立の4.27 m/s相当旋回で規則／不規則各80条件の最悪9.83/9.62 mm。木枠単体をXY各±10 mmかつ±0.2°動かしたとき同じノイズ系列での係数変化の絶対最大0.000105。校正に使う元ログの1.2 m区間を0–1.2/0.6–1.8/1.2–2.4 mに変えると同じ面・同じ配置でも中央値1.01090/1.00732/1.00349。元ログは1輪誤差を意図的に付加、荷重・滑り・輪径の個別同定なし。前半だけの係数を実機値には採用しない。次は複数区間の再現性を見て単一係数で扱える区間と滑りが疑われる区間を分けて評価する。tmp/shared-face-cal/{fit,segments,transfer}.py。

### 2026-11-30　同じ木枠での距離校正を片輪／両輪の誤差で比較
同じ接地直進ログで、0.45–0.95 sに誤差追加なし／J5のみ-1%／J6のみ-1%／両方-1%を作成。現行F405のC計算・同一の区間時刻・木枠面・測距ノイズに固定。0–1.2/0.6–1.8/1.2–2.4 mのLiDAR校正係数中央値は追加なし1.006880/1.004981/1.003494、片輪1.010903/1.007324/1.003494、両輪1.014873/1.009763/1.003494。片輪注入を除いても区間差0.003386が残る。別の旋回ログで100 ms窓（20 ms刻み、前後輪移動の平均絶対値50 mm以上）の左右輪差−160 mm×50 Hzジャイロ積分の比率上限0.08372%を決めた。直進で片輪注入内の全20窓が超過、外側0/47。共通モード両輪では内側0/20。別の3旋回ログでJ5/J6それぞれ注入内60/60、追加なしでは評価対象の合計1057窓のうち2窓超過。窓は重複、区間境界を跨ぐ窓は集計外。実機の閾値には未採用。次は同方向にずれる両輪をLiDAR独立変位と照合し、異なる走行位相に一つの係数を用いた時の残差を評価。tmp/wheel-scale-paired/{prepare,fit,score,holdout}.py。

### 2026-11-30　走行中の同一木枠による共通距離誤差と走行位相の比較
接地直進ログ（最高2.565 m/s）を0–0.4/0.4–0.9/0.9–1.1/1.1–1.8 sの4区間に分け、各区間を同じ北壁が見える初期位置に配置。各10 Hz走査は12.5 msで721光線、球除外、50 Hz F405で歪み補正、同じNorth/south面と方位を反復照合。区間始終の壁法線方向変位を現行F405×既定係数1.006989と比較。9ノイズ系列すべてで有効、LiDAR変位とシム真値差の全走査最大3.19 mm。加速区間0.89 mのF405−LiDARは追加誤差なし中央値−0.24 mm（−1.64〜+0.48）、J5またはJ6のみ−1%で−4.44 mm（−5.75〜−3.64）、両方−1%で−8.53 mm（−9.82〜−7.72）。減速区間1.00 mは誤差注入が終了しており、追加なし／両輪の中央値+4.63 mm（真値比+4.16 mm）。この条件では輪間差の出ない共通誤差もLiDARで検出可能だが減速時の通常残差まで校正値に反映すると過補正になる。1次元の独立区間試験で、全経路の半径20 mm判定ではない。次は実測可能な再現性を調べるため、別ログ・逆方向で同じ距離残差の分布を比較する。tmp/wheel-scale-paired/{moving.py,rolling.json}。

### 2026-11-30　独立の接地前進・後退ログに同じ距離係数を適用
tmp/f405-roller-contact/final.jsonの前進／後退（最高0.305/0.306 m/s、3.6 s）をそれぞれ独立に使用。機体方位を固定し、前進時は北壁へ近づき、後退時は同じ壁から遠ざかる配置。保存済みF405姿勢を50 Hzに間引いて12.5 msの走査を補正し、球除外後に北壁1面と方位を照合、10 Hz、9測距ノイズ系列。進行方向の距離残差（F405−LiDAR）の始終点中央値は前進−4.07→+1.02 mm、後退−3.84→+1.25 mm（倍率1→1.006989）。真値比は−3.53→+1.55 mm／−3.58→+1.51 mm。指令終了後200 msの移動は各18.8 mm、補正後の残差は両方とも真値比+0.25 mmで測距ノイズ内。前回2.565 m/sで見えた減速1 mあたり約4 mmの再現性はこの短い制動区間からは判定できない。1 ms真値で別採点した位置補正前のF405水平最大誤差（LiDAR軌跡補正なし）は前進4.08→2.13 mm、後退4.55→2.92 mm、左移動3.34→1.36 mm。その場旋回2.10→2.11 mm。元JSONは走行中のF405姿勢と3輪累積カウントを含み各tickの生差分なし、今回はCへの再入力なし。実機・高速後退は未検証。tmp/direction-scale/{compare.py,results.json}。

### 2026-11-30　高速後退の接地物理記録と最高速相当の融合試験
夜間systemd試験の正常終了を確認後、描画なしCPU PhysX、1コア低優先度で後退指令−4.273 m/sを2.5秒、続くゼロ指令2秒を新規記録。PGS 12/2、1 ms、3輪・ジャイロ・独立位置真値4500ステップ。10 ms差分の水平最高4.07568 m/s。別途エンコーダの累積カウントとジャイロを時間伸縮して4.27273 m/s。現行F405 Cと実payloadの50 Hz間引き、前進静止LiDAR校正1.006989固定、現行速度を使用。加速／最高速／減速中の0.6 sを各々3 mm・0.03°初期ずれで配置、赤青×LiDAR欠測0/0.3秒×F405二連続欠落5位置×規則/不規則取得。実時間速度の120条件最大8.31 mm、時間伸縮120条件9.00 mm。別に起点からリセットのない側壁レーン5.51/5.50 mで0/0.3/0.5 s走査欠測、各36条件の最大15.97/11.54 mm（区間最高4.069/4.266 m/s）。中心と障害物との最小距離0.234 mで車体全体の通過は未確認。トレンチ全長配置は中心線が障害物と交差したため経路検証から除外。床面の全4.5 sでLiDARなしのF405水平最大は無校正53.53 mm、校正後23.19 mm。結果はシムの範囲、実機の最高速後退未検証。tmp/reverse-high/{ground.json,wire.py,fusion.py,side.py}。

### 2026-11-30　横方向J4の高速左右走行と前進校正係数の移植
夜間試験終了後のCPU PhysX・PGS 12/2、1 msで車体+Y/−Yへ4.273 m/s指令を各2.5秒、ゼロ指令2秒。左右それぞれ4500点の3輪カウントと角速度を採取し現行F405 C・ODOM_STATEへ再入力。接地実現ピーク左4.06595/右4.06156 m/s、時間伸縮版4.27297/4.27283 m/s。前進で得た倍率1.006989を固定。木枠trenchで加速/最高速/減速各0.6 sに初期誤差3 mm／0.03°、赤青×走査欠測0/0.3秒×F405二連続欠落3位置×規則／不規則中央取得。全区間1 ms採点で接地左右の最大8.91/10.05 mm、時間伸縮左右9.61/10.08 mm、各72条件・計288条件で超過なし。床上4.5秒の既知開始・LiDARなしでもF405の水平最大は接地左44.3→19.1 mm／右43.1→18.7 mm。各短区間の照合結果であり、木枠コースに9 m横移動を連続配置した試験ではない。最大全条件は右の減速。機体・地図の実測誤差、混合並進・旋回での位相依存、実機は未検証。tmp/lateral-high/{capture,wire,fusion}.py。

### 2026-11-30　斜め並進と切返し旋回を重ねた高速走行
接地ベンチの通常CLIに --travel-angle-deg を追加。発見した試験側の横速度ゼロ上書きを解消し、旋回波形中も指定した両並進成分を保持。修正前の予備記録は成績から除外。CPU PhysX PGSで±45°に4.273 m/s、旋回±0.9 rad/sの正弦波を重畳、左右の独立ログで実現ピーク4.075/4.076 m/s。右斜めの旋回0.6秒の実移動は車体前1.717 m・右1.706 m・右旋回23.776°、現行F405と前進校正係数の成分誤差は前+4.20 mm・左−1.91 mm・方位−0.187°。通常CLIでも同じ運動を確認。木枠融合で赤青、LiDAR欠測0/0.3 s、F405二連続欠落3位置、規則/不規則取得、5つの0.6秒区間（真値上で角速度0.3 rad/s以上の最速付近を含む）。接地240条件最大15.486 mm、時間伸縮4.273 m/s相当240条件最大15.722 mm。各区間は初期ずれ3 mm/0.03°で開始。一部の区間は重なる。最小中心クリアランス0.242 mで全外形通過を保証しない。長時間の複合運動・実機は未認定。tmp/mixed-xy-turn/{wire,fusion,fastest,components}.py。

### 2026-11-30　斜め並進＋旋回を約20 m連続採点、短区間では見えなかった超過
左右の接地混合軌跡各7秒（19.81/19.63 m）と時間伸縮版を、22×5 mの合成通路へ配置。既知起点ずれ3 mm/0.03°を1回だけ与え、現行F405 C、前進距離倍率、低位置LiDAR 10 Hz、球列、20–24 ms中央取得、5–15 ms配送、F405二連続欠落3回とLiDAR欠測0/0.5 s。1 msごと採点。側壁だけ・有効距離2 mで2軸照合ゼロ、初期乱数群16条件すべて超過し最悪73.98 mm。両壁から直角に0.65 m突出する固定面を1.5 m間隔に配置しても2 m測距では従来の方位補正で最悪118.57 mm。試験用に受信済み角速度から50 Hzホールドの位相遅れを10 ms先行補償し、J4レバーアームを反映、壁方位ゲイン0.15で調整群16/16・最大19.824 mm、別4乱数群24/32・最大23.31 mm。4 mまで同じ12 mm標準偏差・欠損モデルで測れる仮定では、従来の推定と1.5 m間隔固定面で48/48・最大11.30 mm。調整群の2軸成立走査数は2 mで14–20回、4 mの成立数は別JSON参照。大会実フィールドのコースではなく、実機で4 m反射時の測距精度・欠損率は未確認。実機設定変更なし。tmp/long-turn/{run,heading,lead,holdout,range,range-holdout}.py。

### 2026-11-30　遠距離反射の欠測形態・バイアスへの感度と実収録の採点入口
約20 m混合走行、4 m測距、直角面1.5 m間隔、未調整4乱数×左右×接地/時間伸縮×LiDAR全欠測0/0.5 sの32条件ずつ。2 m超の理想斜距離だけに劣化を追加。各構成の20 mm以内条件数/32と最悪mmは基準32/9.09、独立測距ノイズ標準偏差12→24 mmで32/18.87、独立ビーム50%欠落32/13.30、毎秒0.5秒連続で遠距離全欠落27/27.85、遠距離バイアス+10 mmで30/20.04、−10 mmで28/21.59。ノイズ増加・遠距離+10 mm・独立50%欠落の同時注入0/31.32。遠距離誤差・欠測は合成仮定。現ワークスペースで既知距離の低い実LiDAR木枠収録は確認できず。実機で独立に測った垂直距離・方位と同一木枠面セクタを指定して生CDRから欠測率・全欠測の連続走査数・斜距離バイアス/標準偏差等を採点するtools/odom/measure_wall_returns.pyを追加。ROS 2の5走査CDR（角度逆順、既知+10 mm、2連続全欠測）で40%欠測、+10.00003 mmを復元。次は実木枠静止収録から距離・入射角ごとの分布を反映する。tmp/long-turn/stress.py。

### 2026-11-30　静止測距校正と木枠XY補正ゲインを独立乱数で検証
合成静止壁1.4/3.2 m・各30走査を既知距離から採点。近距離+0.066 mm／遠距離+9.751 mmを推定。走行時には真の距離を参照せず測距値2 mでこの2値を選択。約20 m混合走行・4 m測距、2 m超に+10 mm・ノイズ標準偏差24 mm・独立50%欠測の同時注入。調整用4乱数32条件と別4乱数32条件を比較。後者で現行補正は2/32以内・最大37.61 mm、距離校正だけ24/32・27.42 mm。方位ゲイン1のまま木枠XY補正35%とした場合は調整群32/32・18.33 mm、別群32/32・16.00 mm。遠距離の校正値にさらに±3 mmを加えた別群も全件以内、最悪16.64 mm。一方、上記の同時劣化に毎秒0.5 s遠距離の全反射欠落まで加えると23/32・28.71 mm。route_timber.pyとTimberFaces.replayへ任意のtranslation_gainを追加し既定1を維持。共有実装で別群結果を再現、3テスト通過、通常CLIで286走査を処理。時間伸縮・仮想反射材・位置既知の静止校正で、実機適用は未検証。tmp/long-turn/{static_bias,static-transfer,verify-translation,robustness}.py。

### 2026-11-30　遠距離反射が周期的に途切れる混合走行で方位遅れ補償を検証
約20 mの左右斜め旋回、同じ接地記録と4.273 m/s相当の時間伸縮版。静止校正、木枠XYゲイン0.35、遠距離バイアス+10 mm・σ24 mm・独立50%欠落と毎秒0.5秒の遠距離全欠落。補償前の調整群最悪では4.1 sに2軸成立、4.2–4.5 sの4走査は0/0/0/1軸、4.6 s走査の補正反映直前に超過。F405の受信済み角速度による10 ms方位先行補償とJ4レバーアーム補正を併用し、木枠方位ゲイン0.1を調整群で選択（32/32、最大17.33 mm）。固定設定で別8乱数64/64、最大16.57 mm。うち2乱数で欠落位相を1/3/5/7/9走査ずらした80/80、最大16.63 mm。追加のLiDAR全欠測0/0.5秒を含む。試験側の推定処理であり実機未適用。次は実測のF405方位遅れと木枠測距分布で検証。tmp/long-turn/burst-{timing,lead,check,phase}.py。

### 2026-11-30　F405方位10 ms先行補償を左右接地ログ・実スイングで照合
接地混合走行の10 ms配信格子で「真値とF405の相対方位差」を配信角速度の初期値からの差で回帰。左接地で10.444 ms、右接地で10.607 ms。左で得た係数を右へ固定してRMS 0.2272→0.0102°、最大0.4638→0.0215°。固定10 msでも右RMS 0.0161°。実機は既存公開config5のCAN実送信pose/角速度・RAM gyroと治具motor実角を既存評価と同じ時刻合わせで再解析。±45°連続往復1.0/1.25 rad/s各3走に固定10 msを適用、走別RMSの平均は0.538→0.387°／0.643→0.478°。この時刻合わせでの見かけ係数9.50–12.86 ms。開始時計の許容幅87–98 ms、比較時計を−10 msずらすと6走とも固定補正で悪化。実機絶対遅延の同定には独立同期した外部方位が必要。自由走行XYはこの治具データでは採点不可。実機設定変更なし。tmp/long-turn/{fit-yaw-lead.py,yaw-fit.json,fixture-lead.py,fixture-lead-results/results.json}。

### 2026-11-30　同一F405時計の輪角度で実効方位遅れを推定
保存接地左右・時間伸縮版のジャイロ入力だけに追加0/5/10/20 ms遅延を入れて現行Cを再実行。静止測距校正、XY/方位ゲイン.35/.1、遠距離連続欠落を含む32条件ずつ。先行補償固定10 msで20 mm以内は32/28/0/0件、各最悪16.57/21.18/37.09/72.72 mm。別途、同一時計のJ5/J6輪方位とF405配信方位差を配信角速度へ回帰（切片、時間、輪方位・前進距離の尺度項も同時推定）。左接地の1走だけから補償値9.50/14.53/19.53/29.51 msを得て固定、別4乱数×右接地/右時間伸縮×全欠測0/0.5秒、各16条件を採点。実スイングconfig5の6走では12.76–14.46 ms。最初の1.0 rad/sで得た13.87 msを他5走へ適用し、従来のgyro信号合わせでmotor対比方位RMSが各々低下。輪とジャイロの相対的な遅れの推定で、接触のねじれ・滑りには依存。時計同期した独立位置真値による自由走行検証、実機適用は未実施。tmp/imu-delay/{wire,apply,wheel-clock,check,fixture-verify}.py。

### 2026-11-30　方位先行補償と距離倍率を収録再生CLIへ接続
tools/odom/prepare_route_capture.pyに任意の--f405-yaw-lead-msと--f405-distance-gainを実装。先頭姿勢を保持し、連続した有効世代の配信角速度から各区間の並進・J4オフセットを補正、全ビームの歪み補正とodom_series双方に使用。既定0 ms/1倍では角速度フィールドのない旧ログでも再生可能。保存済み合成ROS CDR 286走査の既定処理で既存NPZのodom_series/odom/ranges/t/anglesが完全一致。角速度を追加した模擬ログも通常CLIで286走査を処理。共有関数で右旋回・遅れ4水準・各16条件の左右別校正試験を再実行。tools/odomの15テスト通過。実機設定/ファームへの適用なし。次は実測木枠走査と独立位置真値を伴う自由走行での採点。

### 2026-11-30　LiDAR近遠2区分の校正を木枠測量と実機収録の再生で共用
既知距離の静止測距から得た近距離偏り・切替斜距離・遠距離偏りを1つの校正JSONで指定可能にした。raw測距が閾値を超えた場合に遠距離補正を適用。走行CDRの歪み補正・静止木枠測量・大会フィールド再生で共用し、保存した測量と走行側の校正が不一致なら検出。合成CDRの12静止走査で測量、286走査で走行再生、遠距離校正だけ1 mm違う組み合わせを拒否。従来無補正CLIのNPZは全既存項目が一致。4.273 m/s相当を含む前回の右旋回・遠距離欠測・ジャイロ遅れ64条件で共有実装を使用し全成績一致、最悪14.04 mm。tools/odom 17件・nav2 11件通過。ここで使った校正は合成データで、実機の木枠距離別・入射角別の反射条件は未測定。

### 2026-11-30　木枠入射角に依存した反射欠落と固定面間隔の比較
距離校正・方位先行19.53 ms・木枠XY/方位ゲイン0.35/0.1を固定。2 m超のバイアス・ノイズ・独立/周期欠測、全走査欠測0/0.5秒、角速度入力追加遅延10 msを重ね、約20 mの斜め旋回を1 msごと採点。左右×接地/4.273 m/s時間伸縮×4乱数×全走査欠測の32条件/設定。1.5 m間隔の直角面、法線から45°超の反射に+20 mmと独立75%欠落で32/32・最悪16.29 mm。許容入射角超の木枠反射をすべて消すと、上限45/30/15°で32/26/0件が20 mm以内、最悪17.55/21.77/40.03 mm。球の反射は角度処理の対象外。仮想固定面の間隔を0.75 mにして同じ軌跡・乱数で比較するとcut15で0/32・41.09 mm、cut30で17/32・31.34 mm。競技場の実測条件とは異なる。静止壁の実収録を入射角別に集計する --incidence-edges-deg をmeasure_wall_returns.pyへ追加。ROS CDRで正面寄りの+3 mmと斜入射の+20 mm・50%欠測を復元。tools/odomの19テスト合格。tmp/incidence/summary.json。

### 2026-11-30　長手方向の距離倍率を終端壁1走査から校正
22×5 mの合成通路で木枠反射を法線から15°以内に限定した場合、旧乱数群の最悪時は推定誤差X+40.03/Y−0.28 mm。2乱数16条件でXYゲイン0.35/0.65/1と方位ゲイン0/0.1/0.35を交差させても全9設定で合格0/16。短い木枠面を並進だけに採用する試験変更も最大誤差が悪化し採用せず。別途、左接地走行の既知起点と既知終端壁X=22 mを使い、最後のローリング走査の258ビームからF405並進倍率1.00493954を推定（角速度遅れ補償19.53 ms固定、走行真値は測距合成/採点のみに使用）。別100測距乱数で倍率範囲1.004795–1.005065。固定候補を別4測距・配送乱数、左右・接地/時間伸縮4.273 m/s・全走査欠測0/0.5秒、既存の遠距離劣化と角度制限を重ねて再生。従来の短い前進校正1.006989→長距離倍率で、許容入射角45/30/15°の各32条件の最悪は18.54→10.59、21.83→12.03、41.40→15.63 mm。校正に使わなかった右軌跡のみでも15°条件16/16最大11.33 mm。校正走行の実距離・壁位置・初期姿勢はシム設定、速度/床/輪圧の異なる実機へ係数を移植しない。tmp/partial-faces/{chord,repeat,verify}.py、chord-final.json、tmp/incidence/paired.json。

### 2026-11-30　終端壁距離校正を実機収録の通常再生へ接続
calibrate_distance.pyに任意の --surveyed-wall NORMAL_DEG OFFSET_M と --wall-sector-deg LOW HIGH を追加。prepare_route_capture.pyがdeskewした最後の有効走査で、選んだ壁面ビームだけを既知面に投影し、出発ジグからの法線方向変位で絶対距離倍率を推定。地図方位・レーザーTF・入力の既適用倍率を反映。左接地軌跡由来の100 Hz模擬CANと最終ローリングLaserScanをROS CDRで再生。258本から事前選択した前回と異なり35–75°内の154本。入力1倍/1.006989倍から1.00490077/1.00490065を復元。後者を固定して入射角15°以内・遠距離反射欠落・全走査欠測0/0.5秒・左右・接地/4.273 m/s時間伸縮の32条件を評価し最大15.75 mm、校正と独立の右走行16条件は最大11.55 mm。逆方向・斜めの地図法線・取付TF・既適用倍率を含むnav2試験12件通過。実機のジグ姿勢と壁位置、距離別測距偏り、および第三者基準の走行精度は未検証。tmp/chord-route/{make,verify}.py。

### 2026-11-30　出発ジグ誤差・静止LiDAR初期合わせの感度
長距離倍率1.00490065を固定。約20 m混合走行で入射角15°制限、遠距離バースト欠落、左/右・接地/4.273 m/s相当・全走査欠測0/0.5秒・配送測距乱数4個。初期の推定姿勢だけを摂動（実軌道は共通）。乱数219/1701/440/939で初期ずれゼロ32/32、最大18.52 mm。XYを地図4方向の1軸に±1 mm、方位±0.01°で256/256、最大19.27 mm。3 mm・±0.03°で254/256・20.93 mm、10 mm・方位0°で121/128・26.54 mm、10 mm・±0.30°で221/256・29.29 mm。別4乱数で出発静止12走査の距離中央値を木枠合わせすると、発進位置では側壁のみ・長手位置観測0。3 mm/0.03°の元条件はジグだけで32/32最大15.75 mm、静止時の方位も補正すると30/32最大26.48 mm、方位を保持して壁の法線方向だけ補正すれば32/32最大15.75 mm。これらは仮想通路の離散摂動試験で実ジグの必要公差ではない。実機設定変更なし。tmp/jig-replay/{pool,position,sweep,tight,one}.py。

### 2026-11-30　木枠再観測時のゲインと位置・方位の共分散による補正比較
約20 mの左右混合走行・接地/4.273 m/s相当、終端壁校正、ジグずれ3 mm/±0.03°と10 mm/±0.3°の各4組、欠測・配送条件を固定して比較。観測のない方向の再取得時だけXYゲインを増やす方式は、調整2乱数128条件で固定35%と同じ123件以内・最大29.29→33.02 mm。位置2軸の分散だけを別々に更新しても改善しなかった。次にF405の相対移動に伴う地図上のXYと方位の共分散を伝播し、選択した面の法線残差・回転レバーアームと、観測できたときの壁方位を3状態EKFで更新する試験実装を評価。位置プロセス分散4 mm²/m、方位(.035°)²/mを固定。別6乱数（同一物理軌跡）で入射角15°以内の3 mm初期ずれ192/192、最悪18.51→15.62 mm。10 mm初期ずれで172/192→187/192、最大27.49→21.47 mm、20 mm超過時間の全条件合計20.439→0.783秒。45°以内では両方式384/384、最悪14.49→12.77 mm。試験用実装のみ。15°で5条件超過、相関ノイズ・実機自由走行未確認。tmp/obs-gap/{score,quality,ekfmatch,ekf,compare}.py。

### 2026-11-30　3状態EKFを木枠走行ログの通常再生へ接続
route_timber.py --ekf と TimberFaces.replay(...,ekf=True) を追加。共通の木枠照合が受理した各面の法線・回転レバーアーム・中央値残差とその分散を返し、F405相対移動で共分散を伝播、Joseph形式で更新。走査欠測/照合失敗時もF405相対運動を伝播。従来の固定ゲインを既定とし、EKFとの同時指定を検出。先の調整に使用しなかった6乱数、15/45°各384条件で試験実装と1 ms評価の超過時間・最大誤差を再照合。15°は379/384最大21.47 mm、45°は384/384最大12.77 mm。別の模擬大会コースROS収録286走査を通常CLIで200 Hzの基準点5720点に対し比較すると、固定XY.35/方位.1の最大5.57 mm・RMS1.65 mmに対しEKFは最大11.55 mm・RMS4.73 mm。両者ともこの記録では超過0。観測が毎回成立するコースでは固定ゲイン優位であり既定の切替根拠はない。nav2 13テスト通過。実機は未検証。tmp/obs-gap/{integrated-cut15,integrated-cut45,cli-ekf,cli-fixed}.json。

### 2026-11-30　EKF超過5件の時刻と低位置LiDARの視野を照合
前回の720間隔・前方180°試験で超過5件はいずれも初期X−10 mm/方位+0.3°、最大4.308–4.315秒、長手X誤差−17.41〜−19.38 mm。右4件は最後のX観測反映2.450秒、左1件は5.650秒までX観測なし。4.2秒にF405二連続欠落を含むためLiDAR要因だけに帰属できない。今回、0.25°間隔1081本・18.75 ms走査にそろえ、同じ生ビーム/ノイズ/時刻で180°、CAD固定部の開口−98.25°〜+95.50°、仮想225°・270°をdeskew前に遮蔽。入射角15°以内、4.273 m/s相当含む左右、既存6乱数・全走査欠測0/0.5 s、各384条件。180°/CAD/225°はいずれも375/384、最悪22.50 mm、270°無遮蔽は384/384、14.06 mm。初期X−10 mm/方位+0.3°・追加欠測ありの24ケースでCAD開口の初回X補正2.35–5.65秒、遮蔽なし270°で全て0.15秒。3 mm初期ずれはCAD開口でも192/192最大17.56 mm。CADはリンク139水平断面のみ（上半身・実配線・荷重は未確認）。270°無遮蔽は反事実比較。実機設定変更なし。次はCAD開口内で長手方向を早く拘束できる経路・木枠配置を比較する。tmp/obs-gap/peak-details.json、tmp/sector-width/{generate,cad,score,report}.py、summary.json。

### 2026-11-30　CAD開口で発進時の長手観測を狙ったジグ位置の探索と再生
22×5 mの合成通路・既存木枠配置で、左右各2565候補（位置9×15、向き19）を、公称F405経路との中心クリアランス0.45 mで事前選別。左261/右249件が残り、理想静止走査・入射角15°以内で長手Xを照合できたのは4 m測距で左25/右22、2 mでは両側0。走行誤差を使わず、視認可能な候補から(1)公称クリアランス最大、(2)経路上の理想長手未観測時間最短（遠距離全欠落の10位相）の2案を選択。選択後に距離バイアス/ノイズ/遠距離のビーム独立50%欠落と周期欠落、CAD開口、10 Hz/50 Hzで既存6乱数・8初期ずれ×左右×接地/4.273 m/s相当×全走査欠測0/0.5秒を再生。基準375/384・最大22.50 mmに対し(1)364/384・23.35 mm、(2)325/384・35.91 mm。追加の発進前12静止走査をビームごとに中央値統合して1回EKF更新しても(1)374/384・22.00 mm、(2)339/384・32.00 mm。(1)で初期X−10 mm/方位+0.3°の通常1走査ごとの発進前X照合は24組全て0、中央値統合で8/24。発進後の初回X補正は(1)5.05–5.75秒。(2)真値軌跡の木枠までの中心最小距離0.436 mで、公称値0.45 mは車体の実クリアランス保証には使えない。ジグ移動の採用なし。大会フィールドや実機での再現は未確認。tmp/jig-map/{search,search-gap,check_station,visibility_report}.py、tmp/jig-gap/。

### 2026-11-30　大会木枠の近距離反射で横移動の距離拘束を回復
大会USD断面39.8 mm、赤/青側方レーン、前進・後退・車体左/右横移動。球候補マスク、CAD開口、270°走査18.75 ms、入射角15°制限、4 m上限、遠距離劣化とバースト欠測、全走査欠測0/0.5秒、通信欠落を含む。各接地/時間伸縮版の最高速度2.565–4.272 m/s（左横区間4.001/4.206 m/s）。従来EKFで別3乱数左70/96・最大31.45 mm、2軸同時採用0。実際には赤側Bay1_West/Bay2_Westに距離0.254–0.261 mで47–91本が残ったが、面上の広がり0.076–0.140 mは既存の0.25 m方位基準に届かなかった。route_timber.py --short-face-positionを追加。頑健選別後の12本以上/広がり0.06 m以上/中央値0.75 m以下の短い反射群も法線距離へ使用し、方位の独立観測への寄与は0。既定のままでは無効。赤側接地の選定用2乱数から全観測軸を覆う5部材West/South/North/Bay1_West/Bay2_Westを得て、青側は地図鏡映。さらに別3乱数で左右陣地×接地/伸縮×4初期ずれ×欠測有無を1 ms採点。限定5部材の共有実装で全384条件20 mm以内、最悪19.544 mm。従来全木枠の左横72/96・最大30.176 mm→新規96/96・16.878 mm。外周3部材のみでは新方式でも左72/96。横右14.407→10.513 mm、後退18.697→18.781 mm。別CDRの通常CLIで286走査/5720基準点、nav2の14テスト通過。速度上限は時間伸縮を含む。1.7–2.85秒の区間、全身外形の通過・実機測距・実機速度精度は未認定。tmp/field-feature/{generate,lateral,hits,shared,stock}.py、{shared,stock}-scores.json。

### 2026-11-30　0時の直進試験をログから可視化
headless.kitのウィンドウ無効設定、単一Simでの順次実行、00:04の正常終了と走行JSON 150件を確認。独立確認3条件×2設定の走行ログから tmp/straight-f405-night-replay.gif を生成。横ずれはmmで拡大、試行開始時刻をそろえて表示。GPU試験の再起動なし。

### 2026-11-30　短距離木枠の地図ずれと静止再測量の感度
保存済みの大会側方レーン走行で走査・F405・時刻を固定し、赤Bay1_West/Bay2_Westを同時に地図X方向へ移動（青は鏡映）。左横96条件、0 mm時は既存結果と全件一致。正方向3 mmでは96/96、最悪19.196 mm、4 mmは93/96・20.414 mm、5 mmは85/96・21.632 mm、10 mmは48/96・27.954 mm、20 mmは0/96・40.687 mm。逆方向10 mmは96/96、20 mmは59/96。正負依存があり全木枠の許容差を表すものではない。
別の合成静止観測で4部材を各12走査し、法線距離を再測量。面中央正面では球が遮蔽する位置があり、長手方向125 mmずらした位置・距離300 mm・正面±14°で公称+20 mm地図に対応づけ。ジグ座標の想定誤差3通り（地図X方向−3/0/+3 mm、同符号で方位−0.3/0/+0.3°）、測量誤差最大4.019 mm。各測量結果の地図を4運動全384条件に適用し、各384/384・最悪19.544 mm。左横の最悪19.340 mm。静止ノイズは部材ごと1系列、外周・取付け・木枠角度は固定。既知姿勢と静止位置の物理的設置可能性、現物の反射、実機の独立真値は未確認。試験用コード/結果はtmp/field-map-error/。次は外周位置と部材角度の独立ずれ、実機静止測量の入力を検証する。

### 2026-11-30　外周壁の位置・角度感度と二地点からの再測量
大会側方レーン未調整3乱数・384走行条件、同一の保存走査とF405を1 msごとに採点。地図のみを赤基準で変更し青は鏡映。West外周を横へ+5/−5 mmで20 mm以内375/384・最大23.357 mm／384/384・19.791 mm、中心回り+0.1/−0.1°で377/384・21.656 mm／384/384・19.604 mm。いずれの超過も前進または後退。South/Northを互いに内側/外側へ各5 mmで384/384・19.544 mm／383/384・20.222 mm。Bay1_WestとBay2_Westを逆向きに各0.5°回す2組はいずれも384/384・19.544 mm。
選定5材にずれを重ねた場合（外周West 5 mm・0.1°、南北各5 mm内側、内側2材各20 mm・互いに逆方向0.5°）は263/384・37.733 mm。各材の公称長の58%離れた二地点から各12走査、測距300 mmで面内の法線距離と傾きを推定。ジグ既知姿勢が正確なら384/384・19.676 mm。両地点に逆向きのジグ座標誤差を注入（X/Yは逆符号で各1 mm＋0.1°、各2 mm＋0.2°、各3 mm＋0.3°）。符号を入れ替えた2組でそれぞれ383/384と384/384、378/384と382/384、378/384と372/384。最悪22.510 mm。1 mmと0.1°でも20.537 mmの例があり全条件保証はできない。比較用tmp/field-map-error/{geometry,two_station,two_score,two_fine,two_fine_score}.py。静止ノイズは各地点1系列、反射・全身クリアランス・現場ジグの絶対位置は未検証。次は独立地点による地図検証と実機で得られる静止姿勢精度を照合する。

### 2026-11-30　独立した静止確認点と多地点測量の比較
前回の2地点測量と異なる各材中心±36%長の2地点×5材から12走査ずつ取得し、地図法線方向の残差を集計。2陣地×8種の既存地図×8確認ノイズ系列で、確認ジグの姿勢が正確でも最大残差3 mm以下の48判定中8件で走行時20 mm超過、2 mm以下なら20判定中超過0だが走行合格地図の反復72件のうち52件を除外した。判定は地図・陣地単位の192走行に照合、走行を再利用した反復である。
新規8測量系列では地点ごとに独立して各軸±3 mm・方位±0.3°の一様ジグ誤差、独立測距ノイズを付与。各材2地点と、同じ2地点を含む6候補（中心±9,19,29%長）から法線距離・傾きを推定。Bay2側材は十分な反射が得られた4地点、他材は6地点でフィット。各方式8地図系列×384走行。2地点3058/3072、最悪21.637 mm、陣地別12/16地図が全条件合格。4–6地点3066/3072、最悪20.665 mm、陣地別14/16地図が全条件合格。残る6超過は青側時間伸縮の横左5件、後退1件（初期ずれ10 mmと0.3°）。当該新規地図32枚×8確認反復、確認ジグ誤差各軸±1 mm・±0.1°で静止残差3 mm以下の66/256判定中3件が走行超過、2 mm以下では5/256中0件。静止残差だけで走行合格を判定しない。試験コードと集計はtmp/field-map-error/{check_stations,multi_station,multi_score,pair_station,pair_score,check_new,check_report}.py。実機未確認。次は残る青側高速区間の超過時刻、初期誤差・観測面・F405欠測の重なりを分析する。

### 2026-11-30　青側高速6超過を時刻・地図角度・F405欠落で切り分け
多地点測量8系列の6超過を1 msごとの推定で再現。左横5件の最後のX/方位補正は1.450秒、Bay3_East/eastとNorth/south。全て次の1.950秒の走査反映直前1.949秒でピーク、超過7–22 ms。Bay3_Eastの地図角度誤差−0.488°を単独で真値に戻す比較で最大16.16–17.11 mm（中心ずれは保持）。中心ずれのみを戻すと19.33–19.70 mm。F405二連欠測を除いて走査のdeskewまで再生成しても20.18–20.63 mm。後退の1件は1.439秒に20.37 mm、26 ms超過。0.700秒の走査はF405欠落で棄却、0.8–1.3秒LiDAR欠測が重なり最終観測反映は0.650秒。F405二連欠測を除けば0.750秒にも両軸を補正し16.49 mm。同じ欠測のまま0.700秒走査だけを次の受信0.769秒に受理する反事実で16.40 mm。欠落時の補間精度は他の運動で未検証、既定の棄却条件は変更しない。
発進前のCAD視野の静止12走査を中央値1回でEKFへ入れても3066/3072合格・最大20.64 mm、左横発進は全て1軸かつ独立方位観測なし。別3乱数939/2201/5743、青側時間伸縮の左横・後退で初期位置10 mmを8方向に振り、初期方位±0.1°では1536/1536・最大17.887 mm、±0.3°では1526/1536・22.449 mm。8地図・欠測有無は共通。初期方位精度はジグへの候補条件、実機の取付け・再現性・高速走行の絶対精度は未確認。tmp/field-map-error/{peaks,components,launch_score,jig_envelope}.py。
試験実装で各走査の方位観測分散に短い採用面の測量角度分散（3 mm÷面長の58%を1σと仮定）を加えると、元の3乱数は3066→3063/3072、最大20.67→21.46 mm。別3乱数でも3064→3064/3072、最大22.49→23.00 mm。面長に応じて方位観測を弱める変更は不採用。tmp/field-map-error/{map_noise,noise_heldout,ablation_report}.py。次はジグの方位を独立に測定する方法、ならびに欠測をまたいだ走査の部分使用を他の高速・旋回条件で検証する。

### 2026-11-30　発進ジグの絶対方位と置き直し差の外部測定
tools/odom/check_jig_heading.py を追加。地図座標に同期した外部2点A/Bの静止CSVに対し、設置ごとの車体方位の目標との差、置き直し間の平均方位差の最大値、±0.1°の判定を出力。各点の半径誤差上限e・水平基線Lから asin(2e/L) に車体/地図軸校正誤差上限を加算し、測定限界をまたぐ場合は unresolved。フレーム欠落・重複、基線長と誤差の矛盾を検出。使い方はtools/odom/README.md。境界折返し・欠落等の2テスト通過。模擬2基線×各256設置・各5フレームで全512設置の真の絶対方位誤差が出力上下限に含まれた。500 mm基線・点誤差0.10 mm・軸誤差0.02°で角度上限0.04292°、合格47・超過120・未確定89。合成CSVで通常CLIを確認。現物ジグや外部測定系の精度を実測した値ではない。次は実機で校正根拠のある同時2点の設置記録を照合し、走行時は独立XY基準により評価する。

### 2026-11-30　F405二連欠測をまたぐLiDARの部分走査
大会側方の前後・左右の接地/時間伸縮、別3乱数、8測量地図・4初期姿勢・欠測有無の3072条件、および22×5 m合成通路の左右旋回・6乱数等384条件で比較。保存時の生ビームを同じ乱数で再現して球マスク後に再投影し、対象走査の通常deskewが保存済みの距離・有効ビンと一致することを確認。50 ms超のF405間隔に入るビームだけを捨て、最後の有効ビームの姿勢にそろえ、その補間に必要な受信と走査終了+50 msの両方を待って補正。従来の走査丸ごと棄却に比べ、部分走査で追加の面が採用されたのは大会1536/3072、通路192/384。20 mm以内は大会3066/3072（最大20.665 mm）、通路375/384（22.496 mm）のままで両方とも救済・新規超過0。青側後退の1件は部分走査で面が採用されず20.368 mm。欠測区間の全ビームを線形補間する比較は大会3067/3072・20.619 mm、通路376/384・22.449 mm。
走査を回復させた時刻で真値deskewとF405による反射点位置を同じ生測距から比較すると、大会で最大2.168 mm、通路1.085 mm（実反射あり各48走査）。ほかに12軌跡の純補間感度を、真値端点・10 ms刻みの欠測開始・3 ms刻みの走査終了・65方位のCAD開口内の仮想4 m反射で評価。20/60/80 ms補間で最大0.44/3.18/4.91 mm。仮想ビームの移動補償誤差は機体位置誤差とは別。実機収録prepare側には別の連続世代・シーケンス条件があり、実運用閾値の緩和は行っていない。tmp/beam-gap/{partial,score,report,phase}.py と scores.json、phase.json。次は欠測に依存しない横移動のX観測空白を短くできる観測時刻・面を調べる。

### 2026-11-30　走査周期・位相と側方木枠の観測空白
青側時間伸縮左横区間を5 ms刻みのローリング走査で幾何診断。4 m・CAD開口・入射15°、中心両端25 mmを除く木枠で既存の本数・面上の幅・距離条件を満たすX面は1.405秒を最後に消え、1.715秒にBay2_Eastが約0.26 mで現れる。球を取り除いてもこの再出現時刻は同じ。球ありでは1.800秒と1.850秒に同面の有効反射0、その前後1.750/1.825/1.875秒は各120本。反事実の8 m測距では1.45–1.65秒にも約5.27 mのWest/eastが見える。現物測距の仮定は変更しない。
25 msごとの個別走査を生成し、全ての従来100 ms時刻の走査・準備時刻と旧推定ピークの一致を確認。遠距離バーストは物理時刻固定。時間伸縮の左右陣地・左横/後退・6乱数・地図2枚・4初期ずれ・0/0.5秒欠測の384条件。10 Hzで開始位相0/25/50/75 msの20 mm以内は374/383/384/382件、最悪22.378/20.028/18.096/21.259 mm。位相0の20/40 Hzは384/384・18.525/18.039 mm。以前の左横超過例5059では次のX補正が1.950秒→1.800秒→1.775秒で反映され、最大20.665→15.611→14.379 mm。走査終了から反映までの最低50 msは共通。
route_timber.py に実収録形式の scan_host_ready とF405時刻による地図X/Y近傍法線・方位の補正反映回数と最長空白の開始/終了を追加。補正が間に合わず走行終了を過ぎた観測は除外。独立テスト含むnav2の15テスト通過、既存合成CDR由来NPZの通常CLIでも確認。開発PCの1コアで590走査の木枠照合単体CPU時間は中央値0.315 ms・99%点0.637 ms。USB/ROS・球マスク・deskew・EKF・待ち行列および実機mini PCはこの計測外。tmp/scan-phase/。
さらに既存の別3走査乱数939/2201/5743、8測量系列、前後・左右横移動、両陣地、接地/時間伸縮、4初期ずれと追加欠測有無の3072条件で、20 Hzを開始位相0/25 msの両方で再評価。既存10 Hzは3064/3072・最大22.494 mm。20 Hzは両方3072/3072、最大19.474/19.514 mm。初期ずれパターンや地図条件の再利用を含む。同じ大会短区間での結果、長距離旋回・現物走査供給と実機の絶対精度は未検証。次は長距離旋回と補正の配送遅延・ジッタに対する20 Hzの余裕を確認する。

### 2026-11-30　20 Hzの配送遅延・長距離旋回と木枠の誤対応
大会側方短区間の既存8測量地図・別3乱数・全4運動等3072条件×位相0/25 msを1 ms採点。20 Hzで走査終了から50/75 ms経過かつF405上側ブラケット到着後に反映すると両位相全件合格（最大19.474/19.514 mm）。100 msは位相0で全件、25で3071/3072・20.128 mm。独立一様50–100 ms/FIFOでは両位相全件、1秒ごと250 ms間だけ125 ms遅延なら最大19.474/19.905 mm。20 Hzの全1 ms評価点で、遅延50/100 msの累積反映件数差は高々1と確認。欠測系列・更新内容固定で古い順に配送するこの条件では、両端の最大値が任意の50–100 ms配送系列の最悪値を与える。唯一の超過は青側左横・接地・939・測量系列7・初期+10 mm/−0.3°・追加走査欠測なし。1 ms掃引で95 ms時19.976、96 ms時20.006 mm。待ち行列が無限に伸びる条件や実機遅延は未検証。
22×5 m通路の約19.6–19.8 m左右旋回、接地/時間伸縮、6乱数・8初期姿勢・追加欠測有無384条件。10/20/40 Hzの50 ms遅延（位相0）で375/373/379件が20 mm以内、最悪22.496/21.188/20.336 mm。20 Hz位相25は379件・20.948 mm。10 Hzは過去の全誤差と一致。元の20 Hz位相0例で2.300秒のX木枠の12対応が球の位置付近の10点と外周付近の2点に分かれ、予測入射角は約70°。物理モデルの15°制限と矛盾。route_timber.py --max-face-incidence-deg を追加し、手前の面との対応候補を予測法線方向で制限する。30°で同例の不整合なX更新が消え、最大21.19→19.01 mm。20 Hz両位相各379/384、最悪20.621/20.948 mm。仮の面上クラスタ分割は375/378件、最悪22.045/23.997 mmで不採用。別の合成CDRの独立基準5720点では入射制限で最大11.55→13.03 mmのため既定無変更。scan_input_timingに走査間隔と走査終了→入力準備の中央値/95%点/最大等を追加。合成CDRで286走査・100 ms間隔・30 ms準備を確認、nav2 17テスト通過。tmp/turn-phase/{generate,score,field,angle,threshold,report}.py。
共有実装の入射30°・20 Hzで初期位置を半径5/10 mmの8方向・方位±0.1°、長距離旋回の上記24ログ・欠測有無で再試験。半径5 mmは位相0/25 msそれぞれ768/768・最大16.934/16.808 mm、半径10 mmは757/768・20.815 mmと761/768・20.849 mm。50/100 ms両端の合否と最悪値は一致し、全1 ms時刻の可変遅延包絡でも同数。現場ジグの精度・実機の20 Hz反映はいずれも未確認。次は独立2点測量からジグの中心位置の誤差上限も評価し、通路地図のずれと組み合わせた場合の余裕を検証する。tmp/turn-phase/{jig-angle,jig-report}.py。

### 2026-11-30　独立2点測量でジグの半径5 mmと方位を同時判定
tools/odom/check_jig_heading.py に任意の目標中心XY、車体中心からA/B中点への車体座標ベクトル、取付・座標合わせ誤差上限を追加。測定中点から回転したオフセットを差し引いて中心を復元し、各点の半径誤差上限＋取付/位置合わせの上限＋方位誤差による弦長で半径5 mmを判定する。測定回数で上限を縮小しない。既存の方位statusを保持し、pose_statusで両条件を判定。基線500 mm・中点(.18,−.12) m・各点0.1 mm・角度校正0.02°・取付/位置合わせ0.4 mmの合成512設置（各5フレーム）で全ての中心と方位の真値が推定上下限内。通常CLIの全出力が計算結果と一致し、3テスト通過。実機のジグ記録・外部基準校正は未取得。次は通路地図のずれとジグ誤差の複合感度を評価する。

### 2026-11-30　独立走行基準の時刻・位置誤差を採点に反映
route_timber.py --reference-bounds POSITION_MM CLOCK_MS MARKER_MPS を追加。外部マーカーの半径誤差上限・同期誤差×マーカー速度上限を各採点時刻の誤差に加減して、観測された最大誤差の上下限と20 mm判定を出力。線形補間した参照点は両端時刻からの経過時間を時間重みで合算した移動上限も加算。既定出力は維持。模擬大会CDR由来286走査・5720基準点の従来ピーク11.55 mmに対し、位置0.5 mm・速度4.3 m/sを仮定すると、同期1 msでピーク上限16.35 mm、2 msでは20.65 mmで未確定。実機の校正値は未確認。マーカー位置で採点したサンプルに限る。nav2 18テスト通過、通常CLI2条件で確認。

### 2026-11-30　約20 m旋回における地図誤差とジグ誤差の重畳
既存24ログ（左/右・接地/時間伸縮・6走査乱数）、測量ジグ初期半径5 mm・方位±0.1°、20 Hz位相0/25・欠測有無を使用。8方位の初期位置を位相・欠測に割り付けて地図間で対応させた384条件/地図（全直積ではない）。50–100 ms配信遅延の両端ピークを採点。基準384/384・16.460 mm、以前の同一条件と全件一致。各部材の両端を個別に法線方向へずらし（独立一様、同一系列では誤差倍率のみ変化）、±3 mm/±5 mmの各4地図は各1536/1536、最悪18.178/19.378 mm、±10 mmの2地図は759/768・21.438 mm。通路全体を中心回りに回し長手端の横ずれを±5 mmにしても各384/384、最大18.004 mm。両側壁を各3 mm内側/外側は全件以内、各5 mm内側の幅−10 mmは382/384・20.360 mm、各5 mm外側は384/384・17.756 mm。
通路中央付近3地点×32測距/設置乱数で静止、走査上の両側の法線距離を同時に測り幅を推定。近遠補正・CAD開口・2 m超の劣化と周期欠測・球・±5 mm各軸/±0.1°の設置誤差込み。24走査の幅誤差−6.393〜+6.306 mm、120走査で−2.356〜+3.142 mm。中心線が正しいと仮定し、幅測量の正負の両極値で壁を対称に置いた地図を再生すると各384/384、24走査の最悪18.893 mm、120走査は17.328 mm。中間の全地図誤差や区間ごとの中心線誤差を保証しない。現物の距離偏り・同期・独立基準は未確認。追加で4.27 m/s円運動、最大0.8 msの基準時計ずれ・半径0.5 mm測距誤差の合成64軌跡×401点で真のピークが全件採点境界内。tmp/turn-map/{run,heldout,width,resurvey,report,verify_bounds}.py。次は幅計測で識別できない中心線の並進・曲がりと、実機の地図座標合わせを検証する。

### 2026-11-30　相対幅で識別できない通路中心線を外部基準から静止測量
tools/odom/survey_corridor.py 追加。stationary_scans.py形式のNPZ、外部測量した車体座標、LiDAR取付姿勢、地図法線、左右壁の公称オフセットを入力。各走査で同時に両側各12本以上を満たしたものから法線方向の中心線と幅を算出。USB/実機へのアクセスなし。通常CLIの120模擬走査中60走査採用・関数と全項目一致。回転した取付や片側欠測のテストを含めtools/odom 23テスト通過。
実際の壁形状を使った静止レイキャストで、平行移動/折れ線の中心ずれ10 mm、CAD開口・球・遠距離劣化/周期欠測・測距校正・各点半径0.5 mm以内の独立2マーカー測定を合成。各地点120走査・12乱数、x=1/11/21 mのうち2地点または3地点を測り、別の3地点/別乱数で照合。x=11 mに頂点を持つずれでは2→3地点で確認点の真の最大偏差7.47→1.27 mm、頂点がx=8.25 mだと9.81→4.68 mm。一定+10 mmのずれを3地点で測ると最大1.26 mm、同じ外部系に+3 mmの共通横ずれを加えると4.26 mm。確認点も共通にずれていれば測定同士の残差は変わらない。tmp/turn-center/survey-shared.py、survey-shared.json。実機の中心線・座標登録精度は未確認。
約20 m走行再生（前回と同じ384条件/地図、被測定側の物理と幅は固定）。地図全体をY±5 mmに平行移動すると+側382/384・最大20.360 mm、−側384/384・19.752 mm。±10 mmは339/384・24.664 mmと297/384・23.911 mm。地図の両端を固定し中央x=11 mのYだけ±5 mmとした折れ線は+側384/384・19.653 mm、−側374/384・23.589 mm。比較用の曲がりゼロ・線分分割ありは384/384・19.728 mm、元の一本線は384/384・16.460 mm。右時間伸縮3691の同一走行は分割だけで14.963→19.728 mm、3.525/3.575秒の面法線の軸数はいずれも1だが独立方位が採用から棄却に変化。幾何ずれと照合面の分割効果を区別する。
実装した静止測量の真っ直ぐな物理通路に対する3地点中心推定を地図に反映。走行誤差を見ずに測量12系列中の最小・最大の地点値を含む2地図を選び、384条件ずつ再生。両地図384/384・最大19.712/18.736 mm。外部測定系全体を−3/+3 mmずらすと382/384・22.080 mmと384/384・19.715 mm。斜め法線と前景混入テスト追加後tools/odom 24テスト通過。次は同一壁の分割だけで方位観測を失う現象を修正し、物理的に別の木枠・角の区別を維持して検証する。tmp/turn-center/{run,corrected-shared,seam,report}.py。

### 2026-11-30　同一物理面の地図分割で消えていた方位観測を修正
timber_faces.join_wall_segments で、明示的に同じ物理面名を持ち端点共有・無分岐の共線区間を照合前に再結合。区間順・端点順の反転に対応し、別名・間隙・角・折れを維持。route_timber.py の通常再生で適用。NPZにedgesとface_namesがあれば収録側の名前付き地図を使い、既存の無名大会ログは従来のCAD断面を使う。nav2の20テストを通過。既存大会CDR由来286走査・5720基準点のCLI出力は修正前と全項目一致。
長距離旋回ログ24本・384条件、中心線が直線で地図のみx=11 mで分割した場合は全条件のピークが元の一本線に一致。最悪19.728→16.460 mm。問題例の右時間伸縮3691は19.728→14.963 mmで、通常CLIでも3.525/3.575秒の両方の方位採用を確認、全走査traceが一本線と一致。実際に折れた地図の中央±5 mm各384条件も旧折れ線の結果を全件再現（+5 mm最大19.653 mm、−5 mm最大23.589 mm）。実際の曲がりと実機の地図登録誤差が残る。tmp/turn-seam/。次は小さな物理的折れがある連続壁について、各区間の法線を保ったまま同じ走査で得られる方位情報を検証する。

### 2026-11-30　長い側壁の継ぎ目をまたぐ方位観測

保存ログで、同じ壁の接続する2区間を、各区間の法線・距離残差を保持して共通の壁法線変位とヨー角で照合する試験版を評価。22 m模擬通路の中央x=11 mで地図だけを横に±5/±10 mm移動。各384条件で既存方式のピークを個別に再現し、同一入力で1 msごとに比較。走行全体の半径20 mm以内件数／最大水平誤差は、−5 mmで374件／23.589 mm→379件／20.280 mm、＋5 mmで384件／19.653 mm→384件／19.760 mm、−10 mmで322件／27.710 mm→315件／24.873 mm、＋10 mmで353件／23.581 mm→355件／23.711 mm。−5 mmの従来最悪では方位を観測した走査が61→63、ピーク23.589→18.438 mm。継ぎ目両側の25 mm除外を残しても18.717 mm。−10 mmでは新たに9条件が超過し、既定実装への採用は保留。実験・比較値は tmp/turn-curve/。次は地図の調査誤差を同じ壁に共通する位置バイアスとして扱い、異なる向きの独立面で拘束できる場合を分けて評価する。時間伸縮を含む合成走査の結果で、実機の独立基準測定は未実施。

### 2026-11-30　側壁の測量ずれを走行中に推定する効果

継ぎ目をまたぐ照合に、長い左右の壁それぞれの中央測量点のy偏差を静的なEKF状態として追加。事前標準偏差は独立に5 mm、端点固定・区間内線形。位置・方位の両観測に各反射点の寄与を入れ、同じ壁の繰り返し観測で共通偏差が平均化されないようにした。CPU 1コア、4.08 m/s接地ログと4.27 m/s相当の時間伸縮を含む。点列・入力・初期値を揃えた固定地図→偏差推定の半径20 mm以内件数／最悪mm（各384条件）は、中央−10 mmで315/24.87→322/25.27、−5で379/20.28→382/20.97、0で384/16.46→384/17.55、＋5で384/19.76→382/20.53、＋10で355/23.71→359/24.32。反対側の壁が観測されない最悪群では、その壁の偏差標準偏差は事前値5 mmのまま。

独立の3地点静止測量を模した地図4種でも比較。従来の区間別照合は全1536条件中1534条件が20 mm以内、最悪22.08 mm。測量地図を固定して継ぎ目をまたいで照合すると1536/1536、最悪19.68 mm。さらに走行中に偏差推定すると1534/1536、最悪20.77 mm（外部基準＋3 mmの地図）。この検証では走行中の地図補正を採用せず、既知地図を使う継ぎ目照合を次の候補とする。次は大会コース上の接続・分岐・見切れで適用範囲を検証する。試験コード・結果は tmp/turn-survey-ekf/。独立した実機測量と実走真値は未取得。

### 2026-11-30　大会コースの継ぎ目・球遮蔽・分岐

39.8 mm高の大会USD断面は64辺すべて別の面名。join_wall_segmentsが同名の端点だけ数え、別部材が同じ端点に接したT字でも直進側を連結するケースを修正。全名の端点から分岐を判定。同じ狭い反射列の中央に手前物体を置き、単純な継ぎ目だけ採用、T字では不採用となる回帰試験を追加。nav2の21件合格。

模擬大会CDRの286走査・5720基準点で、長い材の中央を法線方向に±3 mmずらして地図だけを分割。同じ名前・接続端点次数2・折れ角0.5°以内の20継ぎ目で、各区間の法線を保った固定地図照合を試験。0.30 m先のφ65 mm球に相当する移動角マスク追加時、別々照合→継ぎ目使用の方位観測は両符号とも277→286走査、ピークは−3 mmで13.06→12.79 mm、＋3 mmで13.58→10.37 mm。遮蔽追加なしの−3 mmでは12.75→12.96 mmと微増。

別の高速大会レーンで赤青・前後左右・接地／時間伸縮4.27 m/s相当・20 Hzの2位相・0/0.5秒欠測・ジグ4条件を固定乱数1組、測量地図1組で比較。各地図256条件。未分割の既存結果を個別に完全再現。−3/0/＋3 mmの最悪は17.85/17.85/17.94 mmで両方式とも各256条件全て20 mm以内。高速で最悪値の改善は確認されず、曲がった継ぎ目の照合は引き続き試験版。結果は tmp/field-seam/。次は誤差が残る長距離走行に対し、反対方向を向く面・独立した絶対位置観測が実際に可視になる区間を確認する。実機精度未確認。

### 2026-11-30　長距離誤差ピーク前後の地図X/Y観測

22×5 mの長距離ログで乱数939/3691、±5/±10 mmの地図中央ずれ、左右・接地/時間伸縮・位相・欠測・ジグ摂動の512条件。既存ピークを個別再現。20 mm超過の38条件すべてが、走行開始からピークまでに地図長手Xの採用候補ゼロ。最悪（−10 mm、右4.27 m/s相当、100 ms配送）は3.674秒で27.710 mm、X/Y成分−13.27/−24.33 mm。側壁は3.525秒取得・3.625秒利用、次が3.575/3.675秒。長手面の初回は5.525/5.625秒。最後に届いた走査の取得時刻で既に−11.54/−20.93 mm、そこからの増分−1.73/−3.40 mm。真値での各走査終了時の幾何と保存済み反射を照合すると、ピークまでに利用可能な60走査のうち、4 m以内・視野内・法線から15°以内の長手面予測ビームは最大30本、測距差70 mm未満の反射は1走査最大11本（候補1面の必要数12）。位置だけに使う短い反射パッチの距離上限を0.75→4 mにしても超過38件。X向きの面のみ最低4本まで許す試験では最悪走行のX誤差は−6.16 mmへ減るが、全512条件の超過は38→150件。採用せず。

route_timber.py の --trace と --reference-csv 併用で最大／初回超過時に各軸の前後の採用面名、走査取得・補正利用可能ホスト時刻を返すようにした。22テスト合格。大会模擬CDRの5720基準点で従来の最大11.549 mmを再現し、その時刻にWest/eastとBay1_North/northが双方受信済みと確認。結果は tmp/turn-visible/。実走未検証。次は独立した走査で同じ短い面が再観測されたときだけ位置補正する方法を評価する。

### 2026-11-30　長手の疎な短面の連続確認と軸別誤差

22 m通路、地図中央±5/±10 mm、測距・配送6乱数、20 Hz・入射角30°照合、4.27 m/s相当を含む長距離ログで4本以上・広がり60 mm以上のX向き短面を評価。50 ms間隔の直前走査と面IDが同じで、法線残差中央値の差が10 mm以内のときだけ当該走査の位置観測を採用。欠測をまたいだ履歴は破棄。短面観測の標準偏差下限10 mm。真値姿勢を入れた独立の残差診断では24ログで候補272件、確認60件すべてが2 m超で、確認後の絶対法線残差95%点21.40 mm。確認だけでは位置精度を保証しない。

既調査の512条件で、半径20 mm超過は従来38・単発採用150・連続確認38（9条件改善／9条件新規超過）。残り4乱数の1024条件で従来65→67、最悪24.769 mm。短面更新を面法線方向だけに投影してヨー更新を除いた比較は512条件で37、別1024条件で65（4条件改善／4条件新規超過）、最悪24.769 mm。通常経路への採用は保留。全1536条件の従来推定を1 msごと・配送50/100 msで両軸に分解。水平超過103条件に対しXだけで20 mm超は0（最大14.984 mm）、Yだけで超過46（最大24.327 mm）。Xを完全に直せてもYを同じに保つ限りこの46条件が残る。次の優先は側壁測量と方位・横並進伝播の切り分け。保存ログと結果は tmp/turn-repeat/。CPUのみ、実機精度は未検証。

### 2026-11-30　側壁測量と方位・並進の寄与を分離、変形した実形状から走査を再生成

前回のY単軸20 mm超46条件のY最大時刻を再現し、同じ1 ms真値、配送順序で、最後に利用されたY壁の取得時点の位置誤差、同時点の方位誤差によるそれ以降の横変位、真の開始方位で回したF405並進・時刻予測残差に分解。絶対値の中央値は各14.15、5.58、1.50 mm。最悪は3.674秒に−24.327 mm＝−20.927−2.737−0.663 mm（最後のY走査3.525秒）。区間の分割を保って地図ずれだけを戻すと同時刻−14.996 mm、分割も取り除くと−7.521 mm。測量位置と継ぎ目の扱いそれぞれに差がある。

別検証として、22×5 mの通路の側壁・短材・球を長手11 m地点で横に＋10 mm変位させた形状で、時刻ごとの走査を再生成。球遮蔽・入射角15°・遠距離偏りと欠測・CAD開口・走査歪みを維持。直壁対照の4走行で保存範囲配列を再現、変形版の全24ログでF405入力・真値・配送時刻の一致を確認。接地約4.08 m/sと時間伸縮約4.27 m/s、左右、6乱数、2位相、0/0.5秒欠測とジグ摂動で384条件／地図。直壁地図を使うと304/384・最大24.692 mm。独立の静止測量シムで1/11/21 m地点を観測した測量地図2枚（測量誤差の両極端を採用）を固定し、区間別の既存照合は両方384/384・最大19.780 mm、壁の実法線を保つ継ぎ目照合の試験版も両方384/384・最大16.326 mm。試験版に地図の共通誤差をそれぞれ−3/+3 mm追加しても両方384/384、最大18.536 mm。切り分けに使わなかった4乱数に限っても各256/256。合成地図・静止測量・仮定した通信/反射条件の結果。実機測量または外部真値での確認は未実施。再生と結果は tmp/turn-y-error/。次はこの照合を任意の名前付き測量地図に適用する際の分岐・候補選択・区間端の扱いを実走ログ用入口で検証する。

### 2026-11-30　測量した壁の継ぎ目照合を走行ログ用入口へ接続

route_timber.py --survey-seams と TimberFaces.use_survey_seams(names) を追加。同一物理面名・端点一致・接続次数2・折れ角0.5度以内の照合候補をまとめる。ビームごとに実際に当たった平面の法線で距離残差と方位の偏微分を計算し、共通の法線方向に投影。内部端点だけ25 mm除外を解除する。線分順序・向きが異なる際も端点で接続し、隙間、別部材、T字と未分割の交差材、対象外の区間で止める。--only に対応し、採用トレースには残差フィルターを通った線分の面名を記録。使い方は tools/odom/README.md。追加2件を含むnav2の24テスト合格。

前回の＋10 mm変形模擬通路で新実装を最終コードから再生。2枚の測量地図とそれぞれに±3 mmの基準ずれを重ねた合計4地図×384条件。試験版の各条件の最大水平誤差を全1536件で一致確認（最大差0 mm）。測量地図で最大16.326 mm、追加ずれ込みで18.536 mm。模擬大会CDRを実際のCLIから、地図中央0/±3 mmと球相当の追加遮蔽あり/なしで6通り採点、それぞれ5720基準点で試験版のピークと一致。--only Bay1_West の採用面はBay1_West/westのみ。オプションなしの元の大会CLIのJSONも保存結果と完全一致。CPU再生のみ、実機精度未検証。次は実機用の複数地点静止測量結果から名前付き地図を生成する経路と、独立測量点でその地図を検証する経路を接続する。

### 2026-11-30　静止測量ログ→独立地点照合→走行再生

tools/odom/build_corridor_map.py で、名前付き公称地図と複数の survey_corridor.py 出力JSONから、指定した平行2壁の法線座標を左右別々に補間した地図専用NPZを生成する。測量範囲外は最寄り駅の値、接続部材端点は対応する公称面とともに移動。別収録を --check に渡し、未使用地点の左右残差をmmで出力。route_timber.py --face-map で同一地図座標の走行への再利用と距離補正メタデータ一致検査を追加。使い方は tools/odom/README.md。

22 m通路の中央が10 mm変位する模擬形状で、生相当の静止距離列を各120走査×6地点生成し、既存距離校正を適用して静止測量CLIを実行。1/11/21 mの3地点から作った地図を5.5/8.25/16.5 mの別乱数の走査で照合し、左右各3点の絶対残差最大1.240 mm。保存地図を --face-map --survey-seams --ekf で使用し、代表走行134走査の採用面を計算コアと照合。距離補正不一致も拒否。6乱数の接地・時間伸縮ログ、左右・2位相・0/0.5秒欠測・ジグ摂動の384条件、1 ms刻み配送50/100 msで全384条件が半径20 mm以内・最悪15.522 mm。既存の直壁公称地図は同一条件304/384・24.692 mm。tools/odom 26件・nav2 24件テスト合格。生成物は tmp/turn-station-map/。静止・走行とも合成で実機精度は未確認。次は測量点間の未検出の局所的な壁の変形が、独立地点照合と走行の両方にどう現れるかを確認する。

### 2026-11-30　測量点の間に局所的な15 mmの曲がりがある通路

22 m通路で、5.5〜11 mの間だけ両側壁と付属形状が横にずれ、8.25 mで＋15 mmとなる三角形の変位を設定。形状から静止・走行スキャンを生成し直し、前回の保存F405、真値、走査時刻、配送系列との一致を全24ログで確認。地図作成1/11/21 mの場合、当初の独立確認5.5/8.25/16.5 mの左右最大絶対残差は2.07/13.98/0.64 mm。8.25 mの誤差が際立つ。別の5点（3.25/6.875/9.625/13.75/18.75 m）を全方式の確認専用として確保。静止測量による最大壁残差は、3点地図9.65 mm、8.25 mを追加で2.89 mm、5.5 mも追加で2.21 mm。

最大4.27 m/s相当の時間伸縮と約4.08 m/s接地ログを含む384条件／地図、走行中の半径20 mm以内／水平最大は3点で360/384・22.247 mm、8.25 m追加で384/384・17.381 mm、5.5 mも追加で384/384・16.673 mm。いずれも同じ20 Hz走査・配送50/100 ms・ジグ・遮蔽・欠測条件を1 ms刻みで評価。追加地点はこの模擬形状に関するもので、一般の推奨間隔は未確定。build_corridor_map.py のJSONに測量区間ごとの独立確認点数、観測最大残差の壁側と位置、確認の空白区間を追加。tools/odom 27件のテストが合格。CPUのみ、実測走行未確認。ログは tmp/local-wall/。次は片側だけが変形する場合と、確認点で局所変形を見落とす場合を比較する。

### 2026-11-30　片側壁だけが曲がり、独立確認点が変形区間を外す場合

22 m通路の低座標側だけを5.5〜11 mで変形（8.25 mで内向き15 mm）。高座標側の壁と付属形状は公称位置。全24走行のF405・真値・走査終端・配送系列を元ログと照合。初期の地図測量1/11/21 m、確認3.25/13.75/18.75 mでは左右の最大絶対残差は2.214 mmだが、地図照合EKFの半径20 mm以内は363/384・最大22.247 mm。この確認配置の最長空白は長手3.247〜10.995 m。中点付近7.125 mで新たに測量すると低側−9.951 mm、高側＋0.256 mm、地図幅−測量幅＋10.207 mm。ここだけを地図に加えると384/384・最大16.662 mm。変形の始点と頂点を測量した5点地図は左右独立で384/384・16.673 mm、同じ測量の中心だけ反映して幅を公称に固定すると384/384・18.132 mm。地図作成に使わなかった5地点での最大壁残差はこの2方式で2.214/5.277 mm。接地約4.08 m/sと時間伸縮約4.27 m/s、20 Hz・2位相・欠測・ジグ・6乱数を含む。中点の効果は今回の変形に対する実測で、任意の局所変形の検出保証ではない。

build_corridor_map.py の確認点JSONに幅と中心の符号付き残差を追加、tools/odomテスト27件合格。結果 tmp/one-wall/。実機精度未確認。次は競技場寸法の走行で独立測量誤差と実際に利用する木材面の対応を調べる。

### 2026-11-30　競技場レーンで測量すべき材の優先順位を独立条件で検証

保存済みの大会コース20 Hz走査（赤青・前後左右・接地/時間伸縮）で、5材をすべて照合候補に保ち、個別に地図のみ測量前の配置へ戻して比較した。初回128条件（乱数939、測量地図0）で全材測量は超過0・最悪17.852 mm。赤側呼称でBay2_Westだけを戻すと33件、Bay1_Westで31件、外周Westで4件、South/Northで各0件が20 mm超。青側は180度対称。これらの超過ではすべて該当材をピークまでに照合していた。赤側の測量前の面端法線偏差は各Bay約24 mm、West約11 mm、South/North各5 mm。同じ量での感度も別途検証し、全材測量後の1材に法線方向±8 mmの一定並進を追加すると、Bay1_Westの最悪21.868、South 20.931、West 20.232、Bay2_West 18.312、North 17.852 mm。優先度は材自体の感度と設置誤差の両方に依存する。

初回で優先したBay2_West・Bay1_West・West（青側Bay2_East・Bay3_East・East）を、別の走査乱数2201/5743と別の6地点測量地図3/7、初期ずれ4種・位相2種・欠測0/0.5秒で固定検証。各512条件。未測量377/512以内・最大33.055 mm、Bay2/Bay1のみ506/512・22.896 mm、外周を加えた3材は512/512・19.460 mm、全5材も512/512・19.460 mm。すべて地図の測量対象を変えた比較で、未測量材の照合も継続。1 ms刻み真値評価。元の全材採点を個別に再現。CPUのみ、実機の設置偏差・位置真値未確認。結果 tmp/field-priority/。

### 2026-11-30　大会3材測量で残る前進ピークとF405欠測復帰の採点

既出512条件のピークを各条件で再現。最悪19.4599 mmは赤前進・接地・発進821 ms、LiDAR欠測あり／なしで同値。ピークまでに採用したのはWestが13走査のみで、Y法線材は0。最新F405は780 ms取得・800 ms受信、照会時は41 ms齢。地図XY誤差［+2.018,−19.355］mmのうち、その41 msの予測と実際の移動との差は［+0.292,−4.461］mm（照会時に有効な地図変換を固定）。未観測Yの誤差の大半は外挿以前から残っている。

走査・照合・地図は固定し、現行の受信済み姿勢履歴外挿と、F405速度のみ、速度＋直前の受信速度差からの等加速度（間隔31 ms超では加速度ゼロ）、速度と現行の半々を比較。既出群512条件の半径20 mm超過／最大は順に0/19.460、24/29.709、0/19.014、4/20.615 mm。別乱数・別測量地図128条件では0/17.852、12/26.558、0/18.078、0/19.942 mm。速度＋加速度は一貫した改善にはならず、通常推定に採用しない。

比較時に独立基準採点の履歴が欠測復帰をまたいでいた差異を確認。score_reference.py の基準時刻採点を50 ms超で履歴切断、単一フレームは有効body twistがあれば共通の等速旋回式、なければ姿勢保持、100 ms超は推定対象外に修正。prepare_route_capture.py は速度3成分が有効なフレームの車体速度をNPZへ保存。ROS CDR＋模擬CAN経由で286走査・2861フレームの単位、速度倍率、無効行を確認。姿勢のみの従来CDRの5720点採点JSON一致。nav2 25件、localization 13件、odom 27件のテスト合格。CPUのみ、実機未確認。結果 tmp/field-predict/。

### 2026-11-30　大会発進ジグのY位置・方位を独立に変え、設置ずれから走査を再生成

優先3材の測量地図、赤青前進、接地/4.27 m/s相当、測距・配送3乱数と測量地図0/3/7、20 Hzの2位相、欠測0/0.5秒で発進時の推定Yを0/±5/±10 mm、方位を0/±0.1/±0.3度に振り、全1200条件を1 ms刻みで評価。公称の真の出発姿勢でY初期誤差0のとき方位0→±0.3度で水平最悪14.764→15.197 mm、方位0のときY誤差0→±10 mmで14.764→19.434 mm。地図Y法線材の初回補正が利用できたのは接地の前進で1.575–1.600秒、時間伸縮で0.850–0.875秒（欠測あり1.575–1.600秒）。全4走行方向・初期位置半径5 mmの8方向×方位±0.1度（推定種のみ変更）も3072/3072・水平最悪15.570 mm。

さらに実際の出発姿勢を地図Y±5 mm・方位±0.1度またはY±10 mm・方位±0.3度の全符号組合せだけ動かし、CAD開口・球・入射角制限を含む走査と真値を再生成して公称ジグ姿勢から推定。F405相対運動・配送は共通、全12件のゼロずれ対照で元の走査列と一致。前進は各192/192条件が20 mm以内で最大15.475/19.543 mm。後者の最悪は青側接地821 msで初Y補正1575 ms。青側左横4.27 m/s相当でも機体を地図X/Yの4軸方向±5 mm、方位±0.1度ずらした64/64条件で最大13.769 mm。接地挙動は保存ログを剛体変換したもので、実際の置き直しによる滑りの変化は未検証。

check_jig_heading.py の各設置に目標からの符号付き平均地図XY偏差（mm）を追加。既存の合成512設置で半径判定を照合、odomテスト27件合格。再生結果 tmp/field-jig-axis/ と tmp/field-jig-side/。実機ジグの位置・方位精度および実走精度は未確認。

### 2026-11-30　独立した外部A/Bマーカーから走行中の車体中心を採点

route_timber.py --reference-csv と --reference-pair-xy AX AY BX BY で、同時刻の外部A/B点のみから車体中心を復元し、推定した中心と比較できる。ジグ判定と車体中心幾何・不確かさ計算を共通化。--reference-bounds の点位置上限・同期上限・中心速度上限に --pair-setup-bounds の中点取付/地図登録上限・軸角度上限を組み合わせる。点の誤差から方位とオフセットの不確かさも伝播。片側のみは計数して基準から除外し、同時刻重複・有界評価での基線長不整合を検出する。既存単一マーカーの模擬大会CDR 5720点の採点JSONと完全一致。半径0.5 mの単一マーカーに3度の姿勢誤差を打ち消す並進を与えた回帰試験では、そのマーカー誤差0に対し車体中心26.18 mmを検出。

保存4.27 m/s相当赤前進ログ（実際の初期配置Y+5 mm、方位+0.1度、0.5秒走査欠測）から200 Hz模擬外部トラックを作り、実コマンドで採点。各マーカーに独立半径0.5 mm以内の雑音、2時刻で片側欠落、車体中心の判定339点。真値中心トラックで最大14.736 mm、外部2点からは14.839 mm。校正済み基線0.5 m、中点車体座標(0.18,−0.12) m、取付/登録上限0.4 mm・軸上限0.02度で位置上限1.408 mm。中心速度上限4.3 m/s・時計誤差上限0.5 msなら採点点の最大誤差上限18.397 mm、1 msなら20.547 mmで未確定。時計誤差は仮定を変えた評価で実機計測ではない。nav2 27件、odom 27件合格。使い方 tools/odom/README.md、再現 tmp/paired-track/。実機の独立位置トラックは未取得。

### 2026-11-30　外部基準の時計同期を含む高速走行の採点

外部トラッカーの共通イベントをホスト単調時計の上下限で記録し、両時計の相対レート上限から各露光時刻を換算する処理を追加。赤前進4.27 m/s相当、ジグY+5 mm・方位+0.1度、LiDAR欠測0.5秒の保存再生に模擬外部時計を適用。レート上限100 ppm、追加時刻誤差ゼロ、中心速度上限4.3 m/s、前節と同じマーカー・取付誤差を仮定。0.4秒間隔で幅0.4 msの同期イベント5回なら時計換算上限0.167 ms、339点の水平最大14.768 mm、上限16.893 mm。開始時1回なら338点・上限17.844 mm。5回でも幅3 msなら338点・最大14.843 mm、上限20.602 mmで合否未確定。旧ホスト時刻CSVの採点JSON一致、odom 30件・nav2 27件合格。再現 tmp/marker-clock/demo.py。次は採点点間・欠測区間を含めた上限の評価。実機の露光・同期イベント・独立位置基準は未取得。

### 2026-11-30　高速再生の採点点間を含む車体中心誤差

前節の赤前進4.27 m/s相当・LiDAR欠測0.5秒で、200 Hzの真値採点を1 msずつ5位相にずらすと最大14.720–14.753 mm。F405受信・走査補正切替の直前直後を追加して50 µs間隔で採点した全34,473点の最大14.762 mmは発進約1.618秒。受信区間全体1.700秒に予測失効なし。1 ms真値間の位置を線形補間するモデルでは、真値速度最大4.274 m/s。中心予測の区間内速度上限は、F405位置差分の最大速度Vと最小・最大時刻差から保守的に72.605 m/s以下（単一フレームの有効twistも包含）。補正・受信で区間を切って同じ区間の採点位置から50.001 µs以内の移動を両側に見込み、連続時間の最大水平誤差上限18.606 mm。tmp/subsample-peak/check.py で再現。真値の補間方法に条件付き、実機や他経路への上限ではない。次は旋回や横移動で同じ切替時刻評価を行う。

### 2026-11-30　青側左横移動の補正切替・受信直前を含む連続時間上限

保存した青側左横の時間伸縮走行で、XYの4方向に5 mm・方位±0.1度の8設置と公称設置、2乱数、20 Hz走査2位相、0/0.5秒欠測の全72条件を照合。優先壁3材は青側に鏡映。1 ms真値を線形補間し、F405受信・地図補正の切替刻みで古い状態の左極限と新しい状態の両方を評価。区間内は中心予測の加速度上限A（定加速度の速度差分または等速旋回の速さ×角速度）から、端点を結ぶ直線との差 AΔt²/8 を加算。全条件の既存1 ms誤差と一致。最大は刻み上13.769 mm、切替直前込み13.789 mm、連続上限13.843 mm。0.5秒欠測あり群の上限13.139 mm。真値の水平最高速は4.208 m/sで幾何上限4.27に未達。tmp/field-jig-side/continuous.py、continuous.json に記録。次は横移動の不足速度域および旋回を個別確認。実走は未検証。

### 2026-11-30　横移動4.27 m/s域を含む観測欠測の検証

前回の2.0秒窓は速度ピークより早く終了していた。同じ生エンコーダ由来の時間伸縮ログ・F405ネイティブ出力を使用し、真値・予測・走査・使用可否・配送時刻が旧窓と全18ファイルで完全一致することを確認して、2.4秒まで走査を生成。1 ms真値差分の最高4.27435 m/s、4.27 m/s以上は合計64 ms。青左横9設置×2乱数×2走査位相×欠測なし/早期0.8–1.3 s/後期1.9–2.4 sの108条件で、線形補間真値・受信補正直前直後を含む走行全区間の最大水平誤差上限13.843 mm。4.27 m/s以上の区間だけの上限は欠測なし10.762 mm、早期欠測8.354 mm、後期欠測11.620 mm。欠測指定は走査終了時刻基準。時間伸縮した同一走行で、実機接地・最高速の持続・高速旋回を実証するものではない。再現 tmp/lateral-envelope/。

### 2026-11-30　並進4.27 m/s以上で旋回角速度が最大になる時刻に欠測を重ねた試験

22×5 mの模擬通路で壁に10 mmの曲がりと測量誤差を含む左右旋回の時間伸縮ログを使用。1 ms真値差分で並進4.27 m/s以上だったのは左202 ms、右312 ms（合計）。この速度域で絶対角速度が最大となる左3.599秒（28.97度/s）・右3.720秒（38.79度/s）を中心に、走査終了時刻で幅0.5秒の欠測を設定。左右・測距配送2乱数・測量地図2種・20 Hzの2位相・位置半径5 mmと方位±0.1度・欠測有無で128条件、各条件は50/100 msの補正遅延のうち最大を使用。全走行の1 ms採点最大17.010 mm以下。4.27 m/s以上の区間終端で欠測なし/ありの最大は左13.975/16.288 mm、右11.426/11.856 mm。結果 tmp/turn-high-window/result.json。各輪の実現可能速度および実機での滑りは未検証。次は旋回時の各駆動輪速度と速度飽和を照合する。

### 2026-11-30　旋回ログの各駆動輪速度と接地シムでの採点

現行USDの操舵軸3点をベース原点・LiDAR前方座標に変換し、各時刻の真値姿勢で各軸の地上位置を求め、1 ms差分から無滑走時に必要な輪速を算出。φ68 mm・1200 rpmの幾何上限と比較した。時間伸縮で4.27 m/s以上の左202 ms／右312 ms中、全輪上限以内は左5 ms／右2 ms。前節の欠測中心では第3輪が左4.368、右4.402 m/s必要で、同じ曲率のまま全速度を一様に下げた瞬時中心上限は左4.177／右4.145 m/s。時間伸縮前の接地ログは中心最高4.078/4.079 m/s、各輪の必要速度は全区間上限内、全輪最大4.242/4.236 m/s。接地ログの並進4.0 m/s以上で最大角速度の時刻（左44.85/右44.09度/s）に0.5秒の走査欠測を重ね、前節と同じ128条件・1 ms刻みで再採点。全条件の最大15.437 mm以下、欠測あり群は左13.471、右15.230 mm以下。輪速は幾何学的要求値でモータ回転数や実機の滑りは未測定。再現 tmp/turn-high-window/wheels.py、actual.py。次は旋回中の各輪速度を制限した最高速域の評価。

### 2026-11-30　各輪の幾何上限に合わせて区間別に時間伸縮した左右旋回

1 ms真値の並進・方位を区分線形とし、現行USDの3操舵軸ごとの要求速度を角速度ベクトルの区間内変化込みで抑えるよう元の高速ログを局所的に減速。再サンプル後の各区間でも全3輪上限4.272467 m/s以下を検算。元の輪エンコーダ累積カウントの終点一致を検証し、時間換算したジャイロの区間角を使いネイティブF405出力と球を含む曲がり壁通路の走査を再生成。左/右で走行時間は約71/69 ms増加、中心最高4.27141/4.27161 m/s。4.27以上は左13 ms/右8 ms、4.0以上は左3.448秒/右3.379秒。20 Hz、2乱数・2測量地図・2位相・4発進ずれで、欠測なしと、4.0または4.27以上で最大角速度の時刻を中心とする0.5秒欠測の計192条件（重複する欠測なしを1回と計数）。50/100 msの補正遅延を両方評価、全走行1 ms刻み最大14.971 mm。4.0以上で欠測中心の左4.066 m/s・45.24度/s、右4.069 m/s・44.55度/s。4.27以上での欠測試験の同速度域最大左11.475/右9.687 mm。輪速は平面幾何モデル、電流・操舵速度・荷重下の滑りの再現や実機達成は未検証。tmp/turn-wheel-limited/ に再現用スクリプト・結果を保存。

### 2026-11-30　高速旋回中の単一計測輪カウント減少に対する感度

前節の欠測あり最悪条件（右旋回・測距配送乱数2201・survey0・位相0・発進X−5 mm/方位+0.1度）に固定。2.308–2.808秒の500 msだけF405入力の1チャンネルの符号付きカウントを0.5/1/2%縮小、累積を整数丸め。真値とジャイロは共通、ネイティブF405を再実行しオドメトリ依存の走査歪み補正も再生成。中心は約4.07 m/s・44.55度/s。20 HzのLiDARを同区間で欠測させ、1 ms採点の全走行最大水平誤差（0.5/1/2%順）は入力1で19.556/26.066/41.731 mm、入力2で16.708/18.655/22.637 mm、入力3で16.776/19.048/23.101 mm。0%対照は前節の14.970 mmと一致。欠測なしでも入力1の1%で24.770 mm。入力1のカウント感度が高い当該姿勢・走路で、実際の滑り率・発生頻度は未測定。次はジャイロと三輪の整合残差で検知可能か確認。再現 tmp/turn-slip/。

### 2026-11-30　横計測輪J4の滑りは輪ヨー対ジャイロの診断から観測できない

前節の全10入力（0%対照＋各輪0.5/1/2%）を現行odometry.cとodom_quality.cのネイティブ実装へ再入力。ジャイロは20 msごと、走行前に静止100サンプルでゼロバイアス取得、加速度ノルム二乗1・故障なしを仮定。LiDAR欠測2.308–2.808秒と滑りは共通。50/100 ms補正遅延の早い方の20 mm初回超過と判定フラグを比較。J4（横輪、入力1）は1%で滑り開始335 ms後、2%で178 ms後に超過、どちらも警告なし。対照との残差差は全窓でゼロ。輪ヨー=(右−左)/160 mmにJ4が入らないため、しきい値調整でJ4単独の誤差を検出することはできない。J5/J6の2%は各470/457 ms後に超過、J5は警告なし、J6は開始212 ms後に警告（超過の245 ms前）。現在の警告フラグ単独による20 mm保証は不可。再現 tmp/turn-slip-quality/。次はJ4並進と独立な横方向観測の可用性を点検する。試験はCPUのみ・実機未検証。

### 2026-11-30　J4滑り時の横方向壁観測とEKFの横方向プロセス雑音

右旋回の前節J4条件で、採用壁法線と推定車体横軸の内積絶対値、走査終了時刻、補正利用可能時刻を照合。100 ms補正遅延・1%カウント減少・0.5秒欠測の初回20 mm超過は2643 ms。投影0.5以上の直近観測は2300 ms、投影0.638、その後のJ4計測距離1.022 m。投影0.8以上はその時点まで利用なし。欠測なしでも2814 msに超過、投影0.8以上の直近観測は2650 ms（0.818）、その後のJ4距離0.487 m。単一法線の投影だけでは横成分を並進・方位から分離できず、観測以後の距離だけでも残存誤差を捉えきれない。

参考としてJ4移動量相当に比例した車体横方向プロセス分散をEKFに追加する案を、同じ入力・0/0.5/1/2%外乱で比較。追加標準偏差係数0.005 m/√mでも、滑りなし・欠測なしの最大14.905→20.35 mm、1%滑り・欠測なし24.770→27.54 mm。0.01/0.02でも悪化し通常推定への採用は見送り。再現 tmp/turn-slip-wall/。次は複数時刻の独立した法線方向と方位の情報から、横成分の拘束を評価する。実機は未検証。

### 2026-11-30　旋回時の壁観測で区別できる位置・方位成分

前節のJ4入力を再生し、EKFが実際に採用した距離・方位の各線形観測行を、利用可能時刻までに限って同一座標のXY・方位へ移送。1%滑り、100 ms補正遅延、欠測なしで初回20 mm超過（2814 ms）前の250/500/1000 msには2/7/17走査があり、採用面はすべてwall2/face。位置・方位3自由度に対する観測行列のランクはどれも2で、壁に沿う並進が残った。滑り開始・終了を既知とした1%損失の線形予測信号から初期XY・方位に吸収可能な成分を除くと、独立観測雑音を仮定した重み付きノルムは0.266/1.073/2.019。検出確率や実機の信頼区間ではない。欠測ありの初回超過（2643 ms）では各窓0/4/14走査、滑り発生後の観測なし。短い壁面を位置だけに使う既存オプションでも、この右旋回で採用面・最大誤差は全8組同じ。次は独立した法線がセンサーから見える経路・方向を選べるか検証する。再現 tmp/turn-slip-rank/、CPUのみ。

### 2026-11-30　同じ高速右旋回を模擬通路内の4配置で再走査

元の開始位置・方位から（地図X m,Y m,角度）=(0,+0.2,0°)/(0,−0.2,+2°)/(0,−0.4,+4°)/(+0.65,−0.4,+4°)へ配置変更。モデル上の壁と機体中心軌跡との1 ms最小距離は順に0.548/0.661/0.730/0.708 m。機体全体の3D衝突は未判定。曲がり壁・直交リブ・球の走査を再生成し、同じJ4カウント減少0/1%、2測距配送乱数、補正遅延50/100 ms、欠測0/0.5秒で全64条件を採点。滑りなし全条件最大15.21 mm。滑り1%では、各条件の初回20 mm超過（超過なしはピーク）前の1秒の採用面が全て同一長壁で、位置・方位の行列ランクは2。最終配置は欠測なしの最大が16.61–24.96 mmと乱数・遅延依存、欠測あり24.47–25.51 mm。4配置すべてで滑り＋欠測時は20 mmを超過。前回の仮説に対して配置変更だけでは別向きの面を採用できず。次は直交リブが走査のどの段階（視野・入射角・点数・面の長さ）で消えるかを特定する。再現 tmp/turn-placement/。

### 2026-11-30　通路の直交リブが位置補正に残らない理由

右旋回4配置・乱数2201・J4の1%減少で、2.300–2.750秒に終了した各10走査をビーム単位で追跡。15度入射上限の既存走査は全4配置で保存済みの歪み補償レンジ列と完全一致。4 m以内の直交リブへの理想ヒットは1配置当たり2955–3146本、機体視野内1849–1991本、入射15度以内184–314本、遠距離欠測・測距条件後36–100本。点を同一面ごとに照合すると、外れ値除去前に12本・幅0.25 mを満たしたのは全40走査中2走査、最終採用0。既存マッチャの入射制限30度は固定して、センサーモデルの有効入射角だけ30度までとした反実仮想では、直交面を40走査中14走査で採用。全走行1 ms刻み・50/100 ms遅延の水平最大は欠測なし各配置11.025–12.398 mm、0.5秒欠測あり18.342–19.936 mm。変更は長壁の斜入射点にも効くため、改善分を直交面だけに帰属できない。現物の材・高さ・距離で15–30度の戻り率と測距誤差は未計測。通常設定変更なし。再現 tmp/rib-loss/。次は直交リブだけの寄与を分離し、複数乱数で再評価する。

### 2026-11-30　直交リブと長壁の有効入射範囲を個別に変更

右旋回の発進変更(+0.65,−0.4 m,+4度)、J4カウント1%減少0.5秒、測距配送乱数2201/5743/8111、補正遅延50/100 msで因子比較。端壁は15度に固定。対照の保存レンジ再現一致。LiDAR全欠測なしの6条件で水平最大誤差／20 mm以内件数は、全15度25.908 mm・2/6、直交リブのみ30度16.191 mm以下・6/6、長壁のみ30度23.975 mm・2/6、両方30度14.783 mm・6/6。0.5秒欠測ありでは順に28.621 mm・0/6、22.674 mm・2/6、26.976 mm・0/6、23.928 mm・2/6（丸め）。端壁の角度固定が前節の全材30度と異なる。J4誤差注入は0.5秒に固定し、旋回角速度最大時刻を中心に走査を無効化する窓だけ縮小。直交リブのみ30度で100/250/350 msの各最大16.191/18.204/21.144 mm以下、両方30度で14.783/18.134/22.924 mm以下。全20 mm以内はどちらも250 msまでの試験点。連続的な安全時間ではなく同一経路・同一配置のシム結果。再現 tmp/rib-factor/。次は実測した木枠の角度・距離別反射率と偏りをこの試験に反映する。

### 2026-11-30　静止木枠の反射率と測距偏りを斜距離×入射角で集計

tools/odom/measure_wall_returns.py に --range-edges-m を追加。距離と角度の各セルにビーム数・有効反射数・欠測率・斜距離の平均誤差/標準偏差を出力。測量距離と面法線から計算した予測斜距離で分類するため、欠測や測距偏りで分母・セルが移動しない。未観測セルと全欠測を区別し、従来の入射角別出力を維持。距離境界上、欠測、非有限境界・既存出力一致を含むodom 31件合格。使い方 tools/odom/README.md。現機のLiDAR高さで材・距離・面方位が独立に分かる静止木枠収録を今回の作業で特定できず、実測に基づく15〜30度の有効化や実機精度は未判定。

### 2026-11-30　直交面の15–30度の反射で、ビーム単位・走査単位欠測と測距偏りを比較

前節のJ4 1%滑り、同じ高速右旋回・3乱数・2補正遅延で、既存の距離依存欠測に加えて直交リブの15–30度帯だけを退化。対照3走査列の完全一致を確認。LiDAR全体を250 ms欠測させた条件で、追加劣化なし6/6・最大18.204 mm、各ビーム独立に確率0.5で追加廃棄6/6・17.699 mm、同じ確率で走査ごとに同帯域を一括廃棄4/6・21.548 mm。帯域だけ+10 mmの系統偏りでは2/6・24.577 mm（全体欠測なしでも4/6・22.316 mm）、−10 mmは6/6・16.190 mm。ビーム廃棄と+10 mmの併用は2/6・23.548 mm。誤差の符号効果は同一配置での結果。実測なしに有効角を拡大しない。tmp/rib-return/run.py に再現条件。静止収録ツールの距離×角度セルに全反射欠落走査数と最長連続回数を追加し、欠測率が等しく時間構造が異なる合成入力で検証。odom 32件合格。実機で同帯域の符号付き偏り・欠測連続性と走行中の独立位置基準を確認する作業が残る。

### 2026-11-30　推定姿勢と測量地図で対象ビームを選んだ入射角別測距補正

走行の真値を参照せず、走査終了姿勢の予測と測量地図でレイが最初に当たる面・入射角を算出。直交リブの法線から15–30度に対応したビームだけ、歪み補償済み測距から既知の模擬バイアスを減じて照合。前節の全5プロファイルでゼロ補正時に旧採点JSONと完全一致。J4 1%・0.5秒滑り、250 ms全走査欠測、3乱数・2遅延の全走行1 ms採点。survey0/位相0、+10 mmで補正0/+7/+10/+13 mmの最大24.577/19.851/18.107/16.853 mm、−10 mmで−13 mm補正は最大20.186 mm（4/6以内）。校正値を変えず別測量地図survey1/位相25 msで+10 mm補正時19.227 mm（6/6、補正前22.994で0/6）。同条件で対象ビームを50%追加廃棄すると+10 mmを正しく補正しても最大20.300 mm・4/6。追加廃棄なしの両符号で正しい補正は両地図・位相とも6/6だが、特定走路・既知の模擬偏りであり実測・標準設定変更はなし。再現 tmp/rib-calibrated/run.py と heldout.py。次は少数反射＋欠測条件の超過位置・採用面を診断する。

### 2026-11-30　残る20.30 mm超過は走査補正の処理時間を縮めても解消しない

survey1/位相25 ms、斜入射リブの追加50%欠測、J4 1%滑りと250 ms全走査欠測で20.300 mmだった乱数8111を追跡。発進後2806–2808 msの3採点点が超過。最後の受信F405取得時刻2770 ms・受信2785 msで、2808 msの外挿年齢38 ms。2809 msに取得2790 msの新F405が届き18.202 mmに低下、その時刻の新しい壁補正はゼロ。20 Hzのまま処理遅延0/25/50/75/100 msで評価しても3乱数最大20.300 mm。取得時刻2710/2730 msのF405欠落のため、2700/2725/2750 msの走査は歪み補償に必要な履歴が不足した。

同じ保存済み走査で20 Hz位相0と40 Hz全位相を再生。+10 mm偏りを正しく補正し半数ビーム欠測のとき全体最大19.090/18.568 mm、−10 mmなら19.577/18.839 mm。追加欠測・偏りなしでは40 Hzで19.691 mm（20 Hz位相25は19.124 mm）。別にF405の選択周期20–24→10–12 msへ変更し、各バーストの欠落取得窓を保ち、同じ5–15 msの配送分布で位置・走査を再生成。+10 mm・半数欠測で3乱数最大は20 Hz位相25で20.492 mm・40 Hzで20.549 mm。F405周期のみの改変では保証できず、本番周期は変更しない。CPU再生 tmp/rib-recovery/。実機取得・配送の実測、独立位置真値は未取得。

### 2026-11-30　F405欠測復帰の2フレーム目だけ車体速度でXYを外挿

50 ms超の取得欠測後、姿勢履歴が2点だけのときに位置差分の平均速度で外挿すると、加減速・旋回中の古い速度が残る。最新の有効な車体速度・角速度を使う等速旋回のXY予測に変更。方位外挿は従来の姿勢差分、速度がない場合は位置も従来通り。起動時と復帰3点目以降は従来の予測。オンラインLocalizerと独立基準採点score_reference.pyの両方に適用。通常／高速取得×3乱数で全時刻のオンラインXYが評価予測と一致。localization 14、nav2 27、odom 32テスト合格。

旋回・直交面の半数欠測＋10 mm偏り補正・通常の取得周期で3乱数×走査周期位相3種×欠測有無×補正遅延50/100 msの36条件、超過2→0、全体最大20.300→19.144 mm。追加反射劣化なしの36条件は19.691→18.349 mm。一方高速取得の別配送列は超過14/36・最大21.799 mmで変化なし。大会前後左右の接地・時間伸縮・測量誤差・ジグずれを含む従来640条件でも全条件ピークの悪化なし（1 µm差基準）、群別最大17.852→17.418 mm、19.460→18.493 mm。実機未確認。tmp/two-frame/ に比較と照合。次は高速取得で残る超過の時間帯を調べる。

### 2026-11-30　高速配送列の超過を取得時点と取得後の運動予測に分解

前節の高速取得36条件の超過14件はピーク2時刻に集中。現在の地図補正をそろえ、取得時点の位置誤差と外挿した変位の誤差をベクトル分解。2754 msの最大21.799 mmは取得2680 ms（外挿74 ms）時点10.622 mm・変位誤差11.321 mm。4282 msの20.760 mmは取得4190 ms（外挿92 ms）時点8.517 mm・変位誤差15.150 mm。各ベクトル和のノルムが総誤差と一致。受信が古くなる25/35/45 ms以後だけF405車体速度で等速旋回予測を続けると、高速配送列は全36条件以内・最大19.118 mm。しかし大会フィールド独立128条件でそれぞれ12/8/8件、512条件で24/16/16件が20 mm超過（45 ms切替でも両群最大20.861/23.222 mm）。一律切替を通常実装に採用しない。現行の大会フィールド640条件全数が以内、両群最大17.418/18.493 mm。tmp/aged-frame/。実機目標は未確認。
自己位置推定の区切り。大会フィールド640条件最大18.493 mm、高速配送で最大21.799 mm。再開点は上記高速配送列の外挿誤差。ローカル保存先 /home/posaka/localization-checkpoints/f405-lidar-20261130-rcxJq9.tar

## 2026-11-30 夜間のF405直進性比較を6時間に拡張

- 12月1日0時〜6時JSTの一回予約をUbuntuのユーザーsystemdへ登録し、タイマー待機を確認。前回と同じ足回りモデルで4速度×前後×4摩擦×3初期舵角を1ブロックとし、F405模擬ジャイロ50/100 Hzと標準/候補ステアの4設定を同じ乱数で比較する。次ブロックは別seed。
- 実行は simulation/isaac_sim/overnight_straight_trials.py、保存先は tmp/straight-f405-20261201-night/。走行波形を圧縮して4走単位でSQLiteに保存し、方向・回転数別summary.jsonを更新する。予備8走＋再開4走で全12波形と比較組を照合。本試行の実績は翌朝の集計待ち。

## 2026-11-30 夜間F405試験の定時監視と引き継ぎ

12月1日0:05〜6:05 JSTの毎時、別のユーザーsystemdタイマーが simulation/isaac_sim/overnight_review.py で集計を読み、試験出力の monitor.jsonl に状態・走数・前回差分を追記する。API利用時は前回記録と今回の集計から日本語の比較と次回確認候補を生成。試験条件は事前に定めた共通seed順を維持する。予備12走の集計で連続2回のローカル記録と差分0を確認。予約と待機は確認済み。監視サービスは任意の環境ファイル %t/dsd-f405-review.env から OPENAI_API_KEY を受け取れる。今回のセッションにキーがなく実APIは未検証。次はKeePassXCからキーを受け取った端末で監視用環境を設定し、翌朝の最終記録を確認する。

KeePassXC経由のAPI疎通確認では、Codexプロセスと実行シェルに `OPENAI_API_KEY` が見つからず、APIへの送信は0回。次はキーが引き継がれたCodexセッションで1回だけ確認する。

## 2026-11-30 Claude Tandemのローカル接続

Ubuntuのユーザー領域にtmuxを導入し、Codexに `tandem-local` を登録。Claude Codeのみを有効にし、セッション開始先をこのリポジトリ配下に限定した。Claude Code 2.1.326の入力欄とステータス行の間に入る空行をTandemが扱えるよう、ローカルの判定条件を修正。登録済みのMCP設定を使ってClaude Codeの起動、セッション一覧、`OK` の応答、試験セッション終了まで確認。判定とハーネスの既存テスト4339件合格、3件スキップ。次回のCodexセッションでは `tandem-local` を使う。既存のTandemプラグインは接続先一覧の取得で内部エラーを返しており、この作業では別のローカル接続を追加した。

2026-11-30 追記。KeePassXCのOpenAI項目でResponses APIの疎通を確認後、予備12走のsummaryをgpt-4.1-miniに送り、前進600 rpm・100 Hz候補ステアの再試験案を取得（入力1780・出力225トークン）。横ずれ4.35 cm、ピークヨー角3.07°を元集計と照合。各設定1走。夜間サービスへの認証設定は別途必要。

2026-11-30 夜間監視の認証設定を完了。ユーザーruntime内の専用EnvironmentFile（0600）を設定し、本番と同じ読み込み方式・監視スクリプトで予備12走を1回処理、API要約の保存とタイマー待機を確認。次は12月1日の本試験・最終監視記録を確認。
2026-11-30 ユーザー指定で夜間監視モデルを gpt-6.2-sol に更新。予備12走を本番の認証設定で再解析し、要約保存とタイマー待機を確認。
2026-11-30 GPT-6.2 Solの試験レビューを単独で1回実行。初回レビューとして予備3条件×4設定のピーク横ずれ・ヨー角を全12走で元集計と照合。反復候補は前進600 rpmの両周波数と後退900 rpmの50 Hz。

2026-11-30 10:35:28 JST、夜間と同条件の1時間試行を開始。最初の4設定各1走のSQLite保存を確認。11:35:28終了予定、11:05頃の中間レビューと11:37頃の最終レビューを別途systemdへ登録。試行とレビューの保存先 tmp/straight-f405-hour-20261130-103528/。次は最終記録の件数、終了状態、レビューを確認。
2026-11-30 1時間試行は期限到達。579組・2,316走、6全ブロックを保存し、11:37のSol最終レビュー成功。50 Hz前進300 rpmは候補ステアで平均ピーク横ずれ8.08→9.14 cm、ヨー2.35→4.26°。次は夜間結果で同条件を照合。

### 2026-11-30　Isaac Simの手動走行を起動

既存のキーボード操作を既定の車輪指令上限200 rpmで起動。Isaac Simのウィンドウが前面にあり、停止状態とシム速度1.00倍を確認した。DualSenseは未接続。実機操作なし。次はウィンドウでSpaceを押しながらW/A/S/DまたはQ/Eで操作できる。

### 2026-11-30　大会フィールドのキーボード手動走行

既存の手動走行に `--field red` / `--field blue` を追加し、各色のスタートゾーン中央でLiDAR正面をフィールド内側に向ける。赤側で起動し、Space＋Wで約0.28 m前進、キー解放で停止指令、Rで機体がスタートに戻ることを確認。赤側の画面を開いたまま、平床セッションは終了した。青側のGUI走行は未確認。次は赤側の画面から手動操作できる。

### 2026-11-30　大会フィールドの手動走行と自己位置推定の同時実行

`--field red --localization` で赤側を起動。PhysXのJ4/J5/J6と模擬ジャイロをF405のCコアに渡し、180°・10 Hzの瞬時LiDARで木枠を照合。画面に推定XY・方位、照合状態、シム真値との差を表示する。赤側の前進・旋回で推定値が更新され、前進後にLiDAR照合の採用を確認。スタート付近では低い重なりで照合が棄却され、F405単独にフォールバックした。共通coreの14テスト通過。赤側の画面を稼働継続し、次は任意の走路で照合採否と誤差を確認できる。

手動画面の座標指定の対応状況を確認。現在の画面は推定座標を表示し、走行指令はキーボード入力から作る。別の自動走行ベンチでは事前設定した目標で赤青の0.85 m往復を確認済み。手動画面への目標入力・開始・取消と、指定点への走行は未接続。

## 2026-11-30 夜間シムの並列数実測と定期予約

Ryzen 9 9900X・RAM 60 GiB・RTX 5070 Ti 16 GiBで、昼の単独実績2,316走/時・127 MiBを基準に、Isaac Sim / PhysXの独立プロセスを同時起動。Kit既定の90秒比較は2/4/6/8並列で64/64/48/64走。Kit各2スレッド上限の95秒比較は1/2/4/8並列で60/64/64/64走。2並列のCPU中央値9.5%、GPU中央値93%、VRAMピーク1,636 MiB、利用可能RAM最小48.3 GiB。8並列はCPU中央値36.2%、VRAMピーク4,476 MiB。各測定は起動を含み、完了した4走単位をカウント。

採用した2並列・Kit各2スレッドで4分再確認。各80走・計160走、DB 8.8 MiB。終了処理を含む245秒で2,351走/時。全設定別の合算値を独立したSQLite集計と照合し、Solレビュー成功。今夜6時間は約1.4万走・DB約0.8 GiBの見込み。単独比の差は小さい。保存先 tmp/parallel-bench/confirm/ に300 rpm前進の同一seed4走の上面リプレイも作成。Isaac Labのベクトル環境は未計測。

今夜から毎日0〜6時に本試行、0:05〜6:05に計7回の合算レビューを行うユーザーsystemdタイマー2本を有効化した。単発予約2本は無効化。各日・各ワーカーを別seed系列とし、結果は tmp/straight-f405-YYYYMMDD-night/。次は12月1日の実績で所要時間・容量を校正し、50 Hz前進300 rpmの傾向を確認する。

## 2026-11-30 Isaac LabのF405直進比較・4台ライブ表示

既存のLab専用環境（IsaacLab-6.1）で lab_straight_compare.py を実行。昼の2並列確認 worker-02/group 2（前進300 rpm、摩擦0.65、初期舵角オフセット0°）の同じUSD・制御ライブラリ・seedと指令で、Lab SimulationContext / PhysxCfg・USDクローンを使用。CPU/CUDA各々で4設定の逐次1環境と同時4環境を完走。各環境が独立の基板・方位保持・F405状態を持ち、全環境のトルクを設定して10 ms進める。各360時刻で位置・ヨー・車輪rpm・車輪目標を比較。

100 Hzのピーク横ずれ（標準/候補）は昼7.33/2.72 cm、Lab CPU単独3.13/5.76 cm、CPU4環境3.32/5.76 cm、CUDA4環境2.87/1.76 cm。この1条件ではベンチ間で順位も変化。4設定の実行区間（アプリ起動を除きシーン構築・終了処理を含む）はCPU単独順次2.38 s・並列1.70 s、CUDA単独順次12.69 s・並列6.09 s。ホスト側制御とのデータ転送を伴う試作の単発計測。原因未特定、夜間方式の移行は保留。次はシーンの接触・ソルバー設定、ワールド原点からの配置の影響を分けて検証する。

tmp/lab-f405/ に波形・CPU4台×30リンクの姿勢・CADメッシュの実時間再生動画を保存。Kit GUI試行は起動中に終了コード137、別の軽量3DビューでCPU版Labのライブ姿勢ストリームと画面表示を確認した。

## 2026-11-30 RTX 5070 TiのIsaac Lab 1〜32環境とIsaac Sim波形の照合

昼の摩擦0.65・前後×300/600/900/1200 rpmの各1 seed、50/100 Hz×標準/候補で32走。昼以降にF405ライブラリのハッシュが変わったため、現行ライブラリでIsaac Sim参照を再取得。全360時刻の前進距離・横ずれ・ヨー・車輪実測/目標rpmは昼と完全一致。Labではホスト側の独立した制御状態を維持し、全環境の状態取得・トルク送信を一括化。4環境で旧転送経路との差も全5波形でゼロ。

同じ32走を1/4/8/16/32環境で各2回（昇順・降順）計測。ウォームアップとアプリ起動を除き、シーン構築・解放を含む合算完走数/秒は順に0.39/1.68/3.18/5.72/9.29。32環境は3.515秒と3.378秒。2巡目途中に元プロセス終了、同じ設定・参照DBで完了済み区間から再開した。共有PCでの短時間測定。測定中のLabプロセスのGPUメモリは約3.5 GiB。探索範囲上限が32で、最適数・長時間速度は未確定。

各走のワールド座標を固定した場合、並列数間・反復間で全32走の全5波形の差がゼロ。32環境とSimの走行3秒のピーク横ずれ絶対差は中央値3.31 cm・最大32.75 cm。候補対標準の優劣は横ずれ9/16、ヨー6/16一致。各走を原点へ移して1台ずつ計算してもSimと同じ順位になる件数は横ずれ9/16、ヨー6/16。同じLab内でも配置を変えると波形は変わる。例：前進300 rpm・50 Hzの標準→候補のピーク横ずれはSim 3.48→25.12 cm、Lab32固定レーン36.24→3.99 cm、Lab原点7.49→4.18 cm。今夜の基準シムは引き続き予約済み。次は相対配置の差を除いた原点条件で、前進300 rpmの初期姿勢・最初の接触・速度とヨー補正の分岐を照合する。
計測・リプレイ・図は tmp/lab-gpu-sweep-143255/、Sim参照は tmp/lab-f405/reference-current/、実行入口は simulation/isaac_sim/lab_gpu_sweep.py。

## 2026-11-30 12月1日未明の直進試験をIsaac Lab GPU 32環境に予約

12月1日0〜6時JSTの既存タイマーを日付指定でLabへ切替。32レーンで摩擦をそろえ、各条件の50/100 Hz×標準/候補は同じワールド座標・同じseedで4走する。128走をまとめてSQLiteに保存し、全360点の車体・車輪波形を保持する。00:05〜06:05の毎時SolレビューはLab専用ディレクトリを参照する。12月2日からは従来の2ワーカー設定。夜間経路の72秒試運転で384走（96組）を確定し期限終了。128走時点のSolレビュー成功。起動・保存を含む短時間実績から6時間換算は約11万走。長時間の実測はこれから。

前進300 rpm・50 Hzの原点1台で接地待ち0.75秒後、制御開始前から第2ユニットのステア角がSim −89.00°、Lab GPU −91.36°。標準設定の走行中は車輪実測rpmが最初の標本で異なり、目標rpmの差は指令開始後110 msで初出。反発閾値0/0.5と外力適用頻度の2×2では全設定で順位の逆転が残った。Labのリセット後に追加する物理1ステップを除く比較でも逆転が残る。今夜のゲイン比較はLab内の探索。次に、初期接触の姿勢・関節速度をそろえた再生でピーク差への寄与を測る。比較記録 tmp/lab-cutover-144256/。

本番日付のseedによる追加試験で512走・全96条件を一巡。ホームディレクトリを起動位置として同じDBから再開し、640走・160組まで追記できた。全組の4設定が同一seed・同一レーン、640波形すべて360点×9列を復号し、SQLite整合性検査も成功した。

## 2026-11-30 パラメータ探索と並行する作業の整理

- 夜間の直進試験とレビューの次回予約が12月1日0:00・0:05 JSTであることを確認。固定配置のLab内の再現性は確認済みだが、Isaac Simとの候補順位の一致は横ずれ9/16、ヨー6/16。次は前進300 rpm・50 Hzを共通条件にして、接地待ち後の舵角・車輪速度と指令直後の波形を照合する案。
- 並行候補は、静止球のカメラ＋F405による制動中追従（04b）、大会シムの座標指定・取消への既存往復ベンチの接続、接地時の駆動・自己位置推定を照合する実機ログの準備。最初は04bを現行ゲインで小規模に試す案。今回は進捗と仕様の確認までで、試行設定・実装・実機操作の変更なし。

## 2026-11-30 仮シーケンスに入る停車姿勢の試算

- 静止球回収とキャンプ投入の部分シーケンスは実装済み。回収後に保持を引き継いでキャンプまで走行する通し試験は未接続。
- Blue08の既存開始座標から、旧停車点の周囲XY±30 mmを10 mm刻み、CAD方位±10°を5°刻みで評価。0°以外の4方位は開始位置の保守的な外接箱判定で除外。0°の49点中26点で、定方位接近、停止後のZ展開、合成RGBでの再検出、F405共有Cコアの吸着経路を確認した。停止点の中心・辺・角を5 mm刻みの幅で試し、通過幅が最大の候補のうち接近距離が最短の点は、大会USD座標の base_link (5.4957, 4.3008) m、CAD +X方位0°。接近は直線0.261 m、停止XY誤差の試験点は各軸±10 mmまで合格。選定点に停止した状態から既存の回収シーケンスを再生し、模擬保持の中心誤差0.58 mmを確認。実機や接地制動、吸着力、ターゲット球に対する吸着口以外の接触は未検証。
- キャンプ投入は仮定の原点高85 mmで現行ベンチを再実行し赤青各4球を収納。接地シムの原点高33.8 mmでは、保持球中心の最大高364.1 mm、球底331.6 mm。350 mmの縁に従来余裕5 mmを加えると23.4 mm不足し、既存の縁越し投入はXY・方位で解決できない。投入を接続する前に、搭載時の床からの車体原点高・吸着口の保持球中心・かご縁高を同じ基準で照合する。
- 再現は `tmp/sequence-entry/evaluate.py`、結果は `tmp/sequence-entry/result.json` と `legacy-camp.json`。既存の回収・投入テスト15件合格。実機操作・ファーム変更なし。

### 2026-11-30 Vortex Catcherの保持高さの再確認

接地シムの車体原点高33.8 mmでCAD順運動学を再計算。Zソフト上限+200 mmで吸着口の先端面中心は床上396.6 mm、吸着軸はほぼ真下。球半径32.5 mmだけ軸方向に離れて接する仮モデルでは球中心364.1 mm・球底331.6 mmとなる。縁350 mmまで18.4 mm、5 mmの余裕を含めると23.4 mm不足する。CAD推定の上側スイッチ作動点+201.508 mmとの差は約1.5 mm。実球が口へ入り込む量と荷重下の原点高が未測定のため、実機の投入可否は未判定。

同じ仮モデルでは床球への吸着高さがZ＝−131.6 mmになり、上限までの実効持ち上げ量は331.6 mm。Z全ストローク356 mmで床球を拾って球底を355 mmまで上げるには、拾う時のZが−156〜−155 mmの範囲にある必要がある。実球を保持してZ上限で床から球底までを直接測れば、縁越え条件を照合できる。旧投入ベンチの車体原点高85 mmは別の仮定。今回はCAD・ベンチ値のみ確認。

### 2026-11-30 保持寸法約109 mmを使ったキャッチャー断面照合

ユーザー実測の保持球底〜キャッチャー上端約109 mmを現行USDの吸着軸断面と照合。φ65 mm剛体球を軸に沿って近づけた初接触では、印刷ハウジング上端から球底まで109.94 mm、EDFの外装上端からは128.69 mm。測定値は印刷ハウジング上端と約0.94 mmで整合するため、その面を暫定基準とした。Z上限+200 mm・接地原点高33.8 mmで同面は床上461.4 mm、実測109 mmを引くと球底352.4 mm。縁350 mmに名目+2.4 mm、従来の5 mm余裕には2.6 mm不足。剛体初接触だけからは球底351.5 mm、縁に+1.5 mm。いずれも旧先端接線モデルの球底331.6 mmより高い。現行ベンチの解放球中心397 mmと5 mm縁余裕に対し、修正見積もりの球中心上限は384.9 mm。実機荷重下の床基準寸法・縁を横切る全経路は未検証、ベンチ設定は未更新。断面と再現は `tmp/sequence-entry/catcher-section.png`、`catcher_section.py`。

### 2026-11-30 キャッチャー取付をシムで3 mm上げた

- ユーザー指定により、アルミ支持部に対して樹脂ハウジングとEDFを3 mm上へ移した。URDF/Xacroの固定TF `vortex_catcher` は `r_link_3` 基準で (0.093, 0, 0.00925) m。USDの11,074表示頂点、対応する2つの衝突形状、Cプランナー用モデル、保持球座標を照合した。アルミ支持部とカメラは従来位置。現行モデルは `exports/urdf/CURRENT.json` で識別する。
- 保持寸法109 mmと接地原点高33.8 mmでは、床球を拾うZが−155.4 mm、下限側の余裕は約0.6 mm。Z上限+200 mmで球底は床上355.4 mm、縁350 mmに名目+5.4 mm。実測値の丸め・荷重・追従の影響は未計測。
- 回収ベンチの寄せ直しは、低いZで車体ガードに当たる場合にRとθの候補を追加。回収・投入の単体15件、共有Cコアのアーム経路と原点出し、原点高85 mmでの赤青各4球投入を確認。Blue08の従来の定方位接近は、新しい低Zの捕球姿勢では競技障害物を含む経路が取れなかった。方位変更を含む再計画と、接地条件の解放高さ・投入掃引の確認が次。実機の取付変更・書込みなし。

### 2026-11-30 開幕4球の停車位置探索

- 赤側を先に評価。Red10〜13を公称列へ残し、Red09/14/15が作業域外へ移動したと仮定。5°刻み、XY 20 mm刻みの323,208姿勢で、関節上限、固定車体、Cコアの回収姿勢、かご上の解放候補を照合。固定で処理候補になったのはRed10のみ。周囲の赤球をさらに除く有利な条件でXYを10 mm刻みにした1,292,832姿勢でも、Red10以外と投入点を共有する停止姿勢は得られなかった。
- 既存の片側押しの試行（36°、転がり摩擦0.001 m、seed 0）の停止後配置では、同じ20 mm格子に共通作業姿勢なし。この試行では対象列の一部も押し動かされており、両側押しの再現には使えない。回収専用・投入専用に分ければ、名目列で4球それぞれの回収姿勢候補はあった。4球分の移動経路と最短性は未検証。
- 仮定した退避配置で赤側の1球目候補を確定。大会フィールド座標で `base_link=(1.520, 2.960) m`、CAD +X方位 `75°`。据え置きで上方から視野に収め、下降・模擬保持・上昇・縁越え・解放・退避の掃引を確認し、MuJoCoでRed10の収納を確認した。両側押し後の実測配置や現物の停止余裕は未検証。再現と詳細 `tmp/four-ball-entry/`。

### 2026-11-30 赤側1球目の作業位置へ自走

- 両端の球が退避済みという仮定の大会シーンで、赤側の退出後の位置 (1.550, 2.481) m から、F405＋LiDAR推定と共有駆動制御で自走。最初のCAD方位75°目標では位置誤差4.2 mm・方位誤差2.2°となり、到着姿勢での捕球経路が通らなかった。そのため同じXYで方位80°へ変更。
- ゴール (1.520, 2.960) m・80°、停止真値 (1.5155, 2.9565) m・77.78°。位置誤差5.7 mm、方位誤差2.22°、停止後速度0.70 mm/s、シム時間12.83秒。Isaac Simを到着状態で前面に表示。
- 停止真値のXY・方位を接地高さ33.8 mmの幾何モデルに戻し、Red10の視野、回収から投入・退避までの経路、およびMuJoCoでの収納を別実行で確認。GUIでは自走・停止まで実行。4球連続収録と実機運転は未実施。再現 `tmp/four-ball-entry/autodrive.py`、結果 `autodrive-f405-80.json` と `arrival-release.json`。

### 2026-11-30 赤側4球の移動順と保持搬送の探索

- Red10を前回確認した実際の停止姿勢から投入するところを固定。残る3球の全6順序を比較した。車体のXY 30 mm・方位10°格子で、回収・解放姿勢、取得済み球の除外、車体・アーム・保持球の掃引を照合。使用した候補はRed11/12/13で37/47/27回収姿勢、61投入姿勢。Red01〜08を公称配置に残した条件ではこの候補群に全行程がつながる経路はなかった。
- 赤の脇球が作業域外という条件では Red10→Red13→Red12→Red11 が成立。1球目の停車からの並進5.83395 m、累積方位変化12.219°、空車・保持を合わせて6区間。並進を優先した別経路は5.80910 m・282.219°。並進差約25 mmで方位変更が270°少ない方を実行候補とした。後半の共通投入姿勢は (1.440, 3.870) m・CAD +X方位90°。Red13/12/11の回収姿勢はそれぞれ (0.720, 3.480)/(0.720, 3.600)/(0.720, 3.450) m・同90°。
- 選定経路の175区間を連続掃引で再照合。Red01/05は公称位置に残せる。Red02〜04、Red06〜09、Red14/15の公称位置は選定経路の掃引に掛かるため、押し後に実際にその掃引域を空けられるかが次の確認事項。MuJoCoで同じかごに4球を連続収納し、全4球が残ることを確認した。足回りは幾何軌跡、捕球は模擬保持。PhysX閉ループでの全行程走行と実機は未実施。
- `tmp/four-ball-entry/sequence_nodes.py`、`sequence_drive.py`、`sequence_replay.py`。選定軌跡 `four-ball-cleared-sides-less-turn.json`、物理試験 `four-ball-cleared-sides-less-turn-physics.json`、上面図 `four-ball-route.png`。

### 2026-11-30 物理シム統一と可視化資料の置き場

- 大会の一連動作はIsaac Sim／PhysXの同一ステージを基準にする。既存の経路とCアームの区間サンプルを使う `simulation/isaac_sim/four_ball_physx.py` を追加。保持中の球位置を拘束し、解放後は大会USDのかご・床・球をPhysXで連続計算する。
- 標準接触設定の静置対照で、機体や球の運搬を行わなくてもかごが移動。5秒時の横移動約50.6 mm。接触オフセットを2 mmにした試験では初期に約15.1 mm移動した後、2〜5秒の測定で停止。オフセット2 mm・初期静置2秒で先行案（Red10→Red13→Red12→Red11）を再生し、同じかごに4球が残った。既定モデルのかご安定性と本番接触値は未確定。今回の車体・アームは計画軌跡を再生し、閉ループ運転の通し検証は未実施。
- ユーザー指定で人が確認する画像・動画・図表・比較資料は `output/sim-review/` に集約する。索引を `AGENTS.md` のシム作業の必読項目と `docs/software/README.md` に追加。キャッチャー断面、先行経路、PhysX比較を集約済み。生データと再現コードは各作業ディレクトリに保持。

### 2026-11-30 赤側04・09・10・11の南側経路に更新

- ユーザー提案のRed04→Red09→Red10→Red11を、同じ退出位置 (1.550, 2.481) m から評価。先行案は同位置からの自走サンプル約0.493 mと後半5.834 mの合計約6.33 m。南側案では足回り2.2548 m、CAD方位の累計変更90°。比較は各案の対象外球の退避を仮定したもの。
- 最初に得た2.32 m案は縁の高さが通る一方、静置後の実際のPhysXかご中心に対するRed04の水平余裕が不足。静置したかご位置で解放点を絞り、南側の投入候補を追加して選定経路を更新。Red04は (1.530, 2.670) m・80°から回収。Red09の投入とRed10の回収・投入は (1.500, 2.970) m・90°を共有。Red11だけ西側で拾い、斜めにキャンプへ寄る。
- 選定した2.25 m案をPhysX同一ステージで再生。従来の5 mmの縁上限余裕、球の収納・速度の判定を全4回で通過し、終端でも4球がかご内に残った。接触オフセット2 mm・初期静置2秒、球保持は模擬、車体・アームは計画経路を再生。標準接触値の修正採用、押しから閉ループ走行までの連続試験、実機は未実施。経路の掃引では少なくともRed02/03/12/13/14/15の公称位置が障害になる。
- `tmp/four-ball-entry/four-ball-south-native-lane.json`、`south-native-lane-sites.json`、`four-ball-south-native-lane-physx.json` に記録。比較図は `output/sim-review/four-ball-south-comparison.png`。

### 2026-11-30 左右を先に退避し、04の外側を回り込む

- ユーザー指定の順序は、キャンプ正面の左右の障害球を床上で退避させ、Red04を残して外側を回り込み、04→09→10→11を投入する。前回の2.25 m案は退出後からだったため、今回の進入を追加した。
- 赤側は南への押し出し終了点 (0.530, 2.420) m・CAD方位90°から中央へ戻らず、Red04のX座標1.088 mをY約2.445 mで南から横切る。回収姿勢は (1.530, 2.670) m・80°。回り込みは1.113 m、04との保守的な最小離隔は約7.1 mm。退避終了から4球目投入までの足回りは計画上3.174 m。
- 簡略車体によるPhysXの押し出し試験では、評価した3条件で04・09・10・11の対象球位置が維持された。1条件の押し出し後の球配置で、搬送・回収・投入を再照合して全経路が通った。残り2条件は11の保持搬送で球が経路に残った。図は `output/sim-review/opening-around-red04.png`。
- 選定押し出しを同じPhysXステージで再実行し、球を残した状態で回り込みを開始。駆動区間ごとに観測位置と短時間の等速予測で掃引を再照合し、Red04の下降・保持・解放まで通った。解放後のRed04はかご内に入ったが、4秒の静止判定に未達。6秒の原因調査でも未達のためRed09へ進まず停止した。接触オフセット2 mm、押しは簡略キネマティック車体、後半の車体・アームは計画軌跡。前回の退避済みシーンでは同じ順の4球収納を確認済み。次は押し後のかご姿勢を基準にRed04の解放位置を再評価する。
- 再現と証跡は `tmp/four-ball-entry/around_red04.py`、`opening-push-physx.py --complete --south`、`around-red04-south.json`、`opening-native-clearance.json`、`opening-combined-physx-south-guard4s.log`、`opening-combined-physx-south.log`。

### 2026-11-30 開幕の足回りアニメーション

簡略車体のPhysX押し出し試験を再実行し、成立候補の車体と赤球15個の位置を25 Hzで記録。押し出し結果を保持した上面図に、Red04の南側回り込みと04→09→10→11の足回り計画を重ねた約32秒のMP4を `output/sim-review/opening-drive-sequence.mp4` へ保存し、可視化資料の索引に追加。押し出しと計画再生は画面上で区別。通し試験は04をかごに落とした後に停止したため、09〜11の表示は計画。再現元 `tmp/four-ball-entry/opening-push-trace-south.json`、`four-ball-around-red04-south.json`、`render_opening_drive.py`。

### 2026-11-30 退避対象を01〜03・05〜07の6球に訂正

前の動画は11の北側搬送路を空けるため、北側の押し軌道をキャンプ寄りへ延ばして08と12〜15を巻き込んでいた。ユーザー指定に合わせて、押し出しはX=0.530 mで前後に横移動させる形へ変更。簡略車体のPhysX試験で位置が変化したのはRed01/02/03/05/06/07のみ。Red04/08/09/10/11/12/13/14/15の変位は0 mmだった。

11の保持搬送を北側から南側の往路を戻る経路に変更。押し出し後の実測配置で4球分の車体・保持球・アーム掃引を確認。退避終了からの足回りは3.445 m、累積方位変化20°。別のPhysX再生で08・12〜15を残した状態から04→09→10→11の4球収納を確認。押し出しと回収を続けて行う実機・閉ループ試験は未実施。

`output/sim-review/opening-drive-sequence.mp4` を修正版へ差し替え、可視化索引の旧図を区別した。再現は `tmp/four-ball-entry/opening-push-six.py --south --record-push`、`six-south-return.py`、`render_opening_drive.py --six`。証跡は `opening-native-push-six.json`、`six-south-return-clearance.json` と `four-ball-six-south-return-physx.json`。

### 2026-11-30 開幕の差動スワーブ向け曲線経路を試算

6球の退避後から04→09→10→11を投入する経路について、各回収・投入時の車体位置・方位を固定して、区間の短絡と2次ベジェ曲線を比較した。退避後の記録配置で車体・保持球・アームの掃引を再確認し、全区間で通過した。移動距離は3.445 mから3.254 m。差は主に11番の回収・搬送で出た。

Isaac Sim機体の3輪配置と輪径から求めた並進中・旋回中の舵角変化の絶対値合計は、区間内だけで約2,198°から598°。仮の速度・加速度・舵速を使った走行時間は20.21秒から15.53秒。停車中の舵合わせとアーム動作は含めていない。曲線案の閉ループ追従は未検証。次は同じIsaac Sim機体と共通制御で、停車中の舵合わせ、走行誤差、最小離隔、4球収納を含めて比較する。

比較図は `output/sim-review/opening-drive-curve-comparison.png`。試作と集計は `tmp/four-ball-entry/drive_curves.py`、`opening-drive-curve-comparison.json`。図は `render_curve_comparison.py` で再生成できる。

### 2026-11-30 押し出し終了から04へのオンライン進入補正を試作

回収姿勢 (1.530, 2.670) m・80°と南側の曲線を事前計画から使用。開始時に車体姿勢のずれを手前18・26・34 cmのいずれかで吸収し、押し出し後の球配置で車体掃引を再照合する。経路が塞がれた場合や観測が欠落・期限切れの場合は経路を返さない。対象球の移動が試験上の5 mmを超えた場合は回収姿勢を再計画する結果を返す。

Isaac Simの押し出し記録を入力に、名目およびX +35 mm・Y −25 mm・ヨー +3°の開始姿勢から同じ回収姿勢へ接続できた。経路の前後を塞ぐ球、04の移動、古い姿勢、球の欠測も分岐を確認。全経路が通った場合のこのPCでの評価は約110〜130 ms。試作は `tmp/four-ball-entry/opening_entry.py`、結果は `opening-entry-check.json`。

次はIsaac Simの走行入口に接続し、計算中は停止、発進時に観測の鮮度を再確認し、オンライン補正した経路を押し出し直後の足回り状態から共通制御で追従する。実機向けには進路の観測で自由空間を確認できる範囲と、停止距離を含む監視範囲を検証する。

## 2026-11-30 赤側の手動走行シムを再起動

- 22:58 JST、大会フィールドの赤側を自己位置推定付き・車輪指令上限200 rpmで起動。X11で入力待ちの停止ログと、前面のシムウィンドウを確認した。起動ログは `tmp/isaac-keyboard/manual-red-launch.log`。
- ウィンドウを開いたままにした。次はSpaceを押しながらWASD／Q・Eで操作できる。

