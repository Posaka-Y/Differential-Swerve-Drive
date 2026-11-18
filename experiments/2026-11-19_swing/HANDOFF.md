# スイング試験 引継ぎ（2026-11-18 セッション終了）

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

> **最新（CAN表示・機体表示まで実施）:** 取付変更後のログは計24動作完走（r400fixed1=9、r400acc1=3、r400fast1=3、r400hs05q=1、r400hs10q=1、r400hsrep1=5、r400actual1=2）。0.5/0.75/1.0rad/sは各3。全て生ログを保持。1.0の旧指令追従gate停止は動作完走後の判定で、ユーザー指摘に基づき以後`evaluation_reference=measured_motor_angle`へ変更。指令追従誤差だけでは打切らず、実角/速度/電流/通信/stall/外部STOPを監視。実加速度は直接取得ではなく角度微分推定。実測motorとの比較`analysis/compare_actual_motion.py`は開始時刻bracket内の信号合わせ（ハード同期ではない）。最終RS02原点+.019845deg/OFF0A/gain30/5/.02。回転ジョブなし。
>
> **現F405:** `odom-swing-0.1.0-dev.2`/build`4f4de930`、config2をSWD書込み・画像読戻し一致・自己test/fault/posefault0・IMU47確認。3輪raw50Hz、100ms平均の輪/gyro診断、累積countと分散を使う静止bias判定。wheel尺度は未補正/poseはwheel-only。候補係数は自動適用していない。旧全Flash退避/画像/sector1〜10不変/journal追記確認は`.local/firmware/tests/odom-swing-can-quality-2026-11-18/`。最初の静止確認はboot52→53の再起動を挟んで失敗（原因未確定）、再試行250点/missed0/全輪変化0。portable CURRENTは旧公開候補を維持、今回の個体benchは本節を優先。
>
> **CANable/表示:** user接続、COM15/USB serial<LOCAL_CANABLE_SERIAL>、firmware`16e7497-dirty normaldotcom/canable2`。新FWのpose100Hz/IMU・count50Hz/health・quality10Hzを実受信。ホスト時計を15.625ms分解能のmonotonicからperf_counterへ修正し、strict10秒で5kind全てgap/組立/CRC0。受信は描画と別プロセス。旧live約330秒には組立失効/少数gapがあるため無欠落保証にはしない。現在は`tools/odom/can_viewer.py`のBODY数値(x/y/θ/vx/vy/|v|/ω)とθ曲線を追加した画面を起動中、user目視あり。保存先`.local/firmware/can-view/quality-config2-live-body-01/`、旧画面ログ`quality-config2-live-01/`は終了・保存済み。ウィンドウを閉じると購読/記録を終了。LiDAR viewerへ変更なし。
>
> **次の設計:** user最新指定で中央Teensy→G474へ変更。責務はF405ローカル推定、中央G474位置/協調制御、mini PC外部定位を推奨。案`docs/control/LOCALIZATION_FEEDBACK_ARCHITECTURE.md`。中央G474移植、融合、外部補正、位置閉ループは未実装。左右輪軸と横輪中心の前後ずれは既存機体座標式で扱い、機体中心〜横輪200mmと治具400mmを区別。ログ処理はPython/C、AI追加分析を委譲する場合は軽量モデル・必要区間のみ。

> **再開・r400fixed1取得中:** ユーザー「再開」に基づきSTOPを退避し、OFF0A/gain確認後に保存原点へ低速復帰。新geometry`config/fixture-geometry-400mm-post-remount-20261118.json`（400mm仮定・具体的修正内容未確認）でS0/Q1/Q2/Q3/B3/E3/S1を全て取り直し。動作9セット完走し終了静止S1を取得中。旧r400a/b/c/dは混ぜない。初期S0の0〜10sにcount変化、10〜60sは3輪変化0。後処理biasには後半50sを明示して使用。生ログ保持。解析器`analysis/assess_relative_scale.py`はBだけで相対尺度を求めEへ固定適用し、係数はファームへ反映していない。新E03にJ5低応答があり機構/尺度の原因は未確定、ユーザー指定により観察だけで停止しない。ログの定型処理はPython、AIに追加分析を委譲するなら軽量モデルを使い必要な集計/異常区間に限定する。

> **最新・明示停止:** ユーザーが400mm試験中の取り付けミスを特定し「止めて」と指定。r400d-E-03を中断、888点/missed0を回収。最終DISABLE mode0/current0A、基準gain30/5/.02復元、保存原点から**−10.940965deg**。自動帰零なし。`raw/STOP_REQUESTED`ラッチ、試験プロセス終了確認。根拠`raw/motor-r400d-E-03/stop-readback.json`、申告`raw/batch-r400d/incident-user-mounting-error-stop.json`。具体的な取付ミス内容・修正完了は未確認。今回の400mm系列r400a/b/c/dは修正前条件として保持し、正常取付の尺度校正/機構固有特性と断定しない。旧480mmデータへ今回の取付ミスを遡及適用しない。
>
> 今日のユーザー目標はログ取得→CAN配信→CANable受信→グラフ可視化。現F405ロガーc05fd9b1にも既存OD2購読CAN配信が含まれるため、再書込みが必要かは接続後に確認する。今回Flash書込みなし。受信/表示候補`tools/odom/sensor_v2.py`・`can_viewer.py`、CRC/欠落/世代/sequence wrapの4テストPASS、構文確認済み。CAN実受信とGUI表示は未検証。専用Python環境`.local/firmware/can-viewer-venv/`。ユーザーは「ある程度ログ取得後にファーム」を指定、CANable接続は未確認。再開指示までは回転/帰零/STOP解除を行わない。

> **最新の扱い:** ユーザー「今回は400mmとして進めて」により、取り付け直接実測を必須にしない。400mm＋既存相対配置を仮定し誤差未測定として進行。詳細`SHORT_ARM_400_REVIEW.md`先頭。新低速manifest`config/experiment-conditions-400mm-20261118.json`（S0/Q1/Q2/Q3）はdry-run確認済み、実機未実施。停止ラッチは維持しており、現在の原点/出力/干渉状態は未読戻し。

> **再開追記 2026-11-18:** ユーザーが腕長を**400mm**に指定。新しい長さ未定という以下の記録は旧方針。詳細は[400mm短腕化の再開記録](SHORT_ARM_400_REVIEW.md)。回転中心〜J4中心の定義をユーザー確認後、300mmから400mmへ訂正。別配置版を作成（改造後実測は未確認、実行用へ未接続）。旧480mmデータは保持。19セットの角度幅比較と400mm速度要求を再集計済み、時計同期残差は未完了。今回モーター/Flash操作なし、STOPラッチ維持。以下の終了状態は前回記録で、現在状態の読戻しではない。

## 最初に読む結論

**実機の接続・MCU記録・自動スイングは成立。低速試験19セットを取得したが、本番相当の速度試験・センサー校正は未完了。**
ユーザーは「本番はもっと高速」「幾何上限での試験は危なそう」と指摘し、今回はセッションを切って記録を残すよう依頼した。
次回は既存データ解析と試験速度・治具設計の見直しから始める。旧matrixをそのまま再開しない。
**追加のユーザー方針: 治具剛性を優先し、腕長を今より短くする。新しい長さは未定。** 高速化のために腕を延長する案を推奨しない。今回取得済みデータの480mm配置は変更せず残す。

## 終了時の状態

- RS02は保存原点へ自動帰零済み。最終位置0.3096661568rad、原点誤差**+0.053866deg**。
- DISABLE読戻しmode0、電流**0A**。基準ゲインlocKP30/spdKP5/spdKI.02へ復元済み。
- 根拠: `raw/motor-home-scope-speed-change-01/stop-readback.json`と同名jsonl。
- **`raw/STOP_REQUESTED`はラッチしたまま。** 理由は本番速度へ試験を組み直すため。外部停止後に自動で次の試験や帰零へ再enableしない実装。今回の帰零は旧ジョブ終了・OFF確認後に別の明示コマンドで行い、再ラッチした。
- 実行中のRobstride matrix/帰零プロセスは終了確認済み。電源スイッチをOFFにしたという意味ではない。
- F405はロガー版のまま。今回後半の制御・計画改修でMCU Flashを追加書込みしていない。
- Git commit/pushなし。多数の既存変更・別セッションのLiDAR変更を保持。旧ローカル変更は`stash@{0}: codex-before-pull-2026-11-18`に残る。勝手にapply/drop/restoreしない。

## ハードと確定済み配置

| 項目 | 現在の情報 |
|---|---|
| Robstride | RS02、純正CH340/AT USB-CAN、COM13/921600baud、motor ID1/host255 |
| 電源 | ユーザー設定24V、過去のmotor読戻し約23.33V。USBだけでモーター給電はされない |
| 停止手段 | ユーザーの非常停止スイッチ。治具装着、障害物除去後±30degクリア確認済み |
| F405 | unit4、ST-Link V3、SN`<LOCAL_STLINK_SERIAL>`、SWD1MHz |
| IMU | ICM42688、WHO_AM_I47、raw取得。ロガー/IMU読取は現在最大50Hz |
| LiDAR | UTM-30LX、COM14、SN<LOCAL_LIDAR_SERIAL>。別作業のviewer/ログ状態は本セッションで停止確認していない |
| 保存原点 | `config/fixture-zero-02.json`、q0=0.3087260127067566rad。内部zero/Flash設定は変更しない |

回転中心を原点、設計X左/Y前、mm:

| 輪 | X | Y | 測定方向 |
|---|---:|---:|---|
| 左J6 | +80 | 472.858 = 480−7.142 | 前後Y |
| 右J5 | −80 | 472.858 | 前後Y |
| 横J4 | 0 | 480 | 左右X |

500mmの初報は480mmへ訂正済み。正本`config/fixture-geometry-20261118.json`と`docs/control/ODOMETRY_GEOMETRY.md`。
縦輪の純回転に対する転がり有効腕長は80mm。472.858mmや中心までの直線距離で割らない。
径58mm、直結1:1、8192count/rev、左右間160mmは前回ファーム実装済みの**設計値**。機体中心基準の横輪200mmと、治具中心基準480mmを混ぜない。
符号も前回確認済み: J6前進raw+、J5前進raw−、J4右旋回相当raw+。再マッピングをやり直す必要はない。
J5は今回動いている。未接続と断定しない。

## 取得済みデータと除外理由

正本の機械可読まとめ: **`processed/session-close-20261118.json`**。

| 用途 | 使用データ | 結果 |
|---|---|---|
| 初期静止60s | mvp03-S0-01 | 1500点/missed0/3輪変化0、gz平均−.357747deg/s |
| 小振幅確認 | mvp04-Q1/Q2 | ±5/±15deg、.1rad/s/.2rad/s²。max誤差.486/.943deg、RMS.120/.176deg |
| ±25deg確認 | mvp05-Q3 | .1/.2、完走。max.588deg/RMS.116deg |
| 基準B | mvp05-B-01〜05 | ±25deg/.2rad/s/.4rad/s²、5完走。max.533〜.722deg/RMS.140〜.153deg |
| 独立検証E | mvp05-E-01〜05 | Bと同条件、5完走。max.600〜.986deg/RMS.151〜.176deg。校正係数のfitに混ぜない |
| 中間静止60s | mvp05-S1-01 | 1500点/missed0/3輪変化0、gz平均−.347087deg/s。mvp06のbias基準に再利用 |
| 速度比較V1 | mvp06-V1-01〜03 | ±25deg/.1rad/s/.4rad/s²、3完走。max.537〜.607deg/RMS.127〜.132deg |
| 速度比較V3 | mvp06-V3-01〜03 | ±25deg/.3rad/s/.4rad/s²、3完走。max.648〜.734deg/RMS.154〜.160deg |

選定した動作19セットは全てsequence_complete、MCU missed0、flags1。**暫定の厳しい駆動品質目標を全て満たしたセットは0**（位置最大.5deg/RMS.2degとmotor/gyro ripple上限）。完走を理想駆動/校正合格としない。
実測モーター角度を比較基準候補として使い、指令角度を真値扱いしない。

除外・未完了:
- mvp01: 自動帰零コマンドのport/ID引数不足、駆動前エラー。修正済み。
- mvp02: 旧PowerShell5でUTF-8 toolchainをparseできずMCU開始前エラー。pwsh7使用へ修正済み。
- mvp03-Q1/Q2: 初期補正cap.15/accel.5、Q2最大1.936degで後続停止。改善比較用に保持。
- mvp04-Q3: 高電流停滞で停止。**ユーザーが物との接触を確認**。`raw/batch-mvp04/incident-contact-note.json`。生ログ保持、通常データへ混ぜない。障害物除去/手離し/非常停止解除の確認後、同じ3Aでmvp05-Q3完走。
- mvp06-A1-01: 本番速度への方針変更で外部STOP、中断時+22.4deg。通信や機械故障とは扱わない。帰零済み。
- 加速度比較A1残り/A3、mvp06終了静止は未実施。旧低速計画を埋めるために再開しない。

低速B/Eの角度幅: motor約50.2deg、J4換算約51.7〜52.1deg、左右輪yaw約41.2〜42.9deg、初期静止bias補正gyro約49.4〜49.9deg。
実効径/実PPR/軸方向/滑り/時刻ずれ等は未分離。単に係数を合わせてファームへ適用しない。

## 本番速度の訂正と次の方針

ユーザー値: **駆動輪径68mm・1200rpm・機体中心から270mmの3輪配置**。
周速度`π×.068×1200/60=4.272566m/s`、純旋回の幾何上限`4.272566/.270=15.824319rad/s=151.111rpm=906.667deg/s`。
駆動輪を接線向きにでき、1200rpmを負荷下でも出せる前提。到達済み実機速度でも、直ちに回す試験指令でもない。最大並進と旋回の同時達成ではない。

旧.3rad/sはこの約1/53。治具での輪速度はJ4=.144m/s、縦輪=.024m/sにとどまり、本番相当を評価できていなかった。
現在の正弦加速度軌道で±25degの各移動に15.824rad/sを押し込むと、ピーク加速度約901.47rad/s²が必要。ユーザーも試験には危なそうと認識。
**現治具の速度・電流上限だけを増やさない。** 詳細正本`HIGH_SPEED_REQUIREMENTS.md`、数値`config/deployment-speed-target-20261118.json`。

次の順序:
1. 本ファイル→両PROGRESS→`HIGH_SPEED_REQUIREMENTS.md`→必要なraw/processedだけ読む。長いチャットを再探索しない。
2. **モーターを回さず**、19セットの時計対応・輪/gyro/モーター角の残差・再現性を解析。Bで候補を作る場合はEへ混ぜず検証する。
3. **腕を短くして剛性を上げる方針**で治具を検討する。長さ決定後、回転中心基準の全輪座標を実測し、新しいgeometry版を作る（旧480mm記録を上書きしない）。モジュール内部配置を変えない場合、横輪半径Rに対して縦輪Y=R−7.142、X=±80mmという関係を再確認する。
4. 幾何上限と実際に必要な試験速度域を区別し、計測輪m/sとgyro rad/sで実験仕様を作り直す。短腕化は同じ線速度に必要な角速度を増やすので、それを無理な高速回転で補わず、取付角変更/大きい角距離の定速区間/直線・ローラ試験等を比較する。
5. 現在50Hzの制御・IMU・MCUロガーを高速確認済みとしない。必要ランプ時間/点数/1700点RAM容量から周期と収録方法を設計する。
6. 高速試験を行う前に治具・配線・慣性・加速/制動・電源を具体化する。`STOP_REQUESTED`を説明なく消さず、旧matrixの--executeをコピペ再開しない。

## 実装と再現入口

- 制御`tools/experiments/robstride_cascade.py`: 位置P＋速度FF→RS02 mode2速度PI→電流/FOC。外側50Hz、電流3A、外P8、内速度P7.5（終了後5へRAM復元）、watchdog4000ticks公称200ms。各回速度0で350ms無通信後OFFを実機確認（正確な停止時間測定ではない）。
- 新軌道`swing_profiles.py`: 正弦加速度＋定速、独立のv/a到達を検証。参照のamaxと補正用amaxは別。
- matrix`run_swing_matrix.py`: 既定dry-run。Q補正cap.3/accel1.2、B/E/V比較cap.4/accel1.2。帰零→MCU→駆動→回収→停止/gain確認→解析。再利用した静止/Q/Bの証拠もbatchへ記録。
- 記録`firmware/scripts/swing-capture.ps1`: **pwsh7**で実行。50Hz×33秒=1650点、25Hz×60秒=1500点。MCUとmotorの時計同期は未完了。開始コマンドのhost時間範囲はconfig/start-*.json。
- MCU Flash: `odom-swing-0.1.0-dev.1`/tagc05fd9b1、RAM control0x20000100、1700×64byte。成果物`output/firmware/releases/odom-swing-0.1.0-dev.1/`。
- 元全Flash`.local/firmware/tests/odom-swing-2026-11-18/before-flash.bin`、SHA256 acc8dab038b2e0ca9a37bedbe800fc853a791ee75656a016319267c78cebc6ff。portable CURRENT.jsonは変更していない。
- rawは`raw/motor-TAG-*`/`raw/sensor-TAG-*`、コマンド/設定/配置は`raw/batch-TAG/`。mvp05/mvp06にsource snapshot/hashあり。既存raw/解析の上書き禁止。
- 集計`analysis/summarize_matrix.py`、波形図`plots/mvp05-B-01-tracking.png`。速度/加速度微分はSG窓に依存する推定値。
- offline tests: 新規8件＋既存21件PASS。最後の追加は再利用/記録補助。新しいMCUファーム書込みなし。
- Claude/Tandem: `local:swing-review-20261118`を保持。以前のCSP/ABBA実装はClaude、今回のcascade/matrixはroot実装。追加review依頼はautocompact画面で返答を取得できていない。今回の新制御をClaudeレビュー済みと称さない。
- LiDARは`docs/software/HOKUYO_LIDAR_SETUP.md`が別作業の正本。COM14やそのソース/ログを巻き込まない。

次回の依頼例: 「スイングのHANDOFF.mdから再開。高速回転はせず、取得済み低速データの解析と本番速度向け試験設計を進めて」。
