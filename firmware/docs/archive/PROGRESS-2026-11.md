# Firmware progress アーカイブ（2026-11）

## 2026-11-26 QF1611の高速6ステップ・ボール吸着

- 24 V・120 kHzの6ステップで30,000 rpm指令のボール吸着を確認。35,000 rpm指令は電源の電流制限を緩めた再試験で終盤平均34,978 rpm。30,000 rpm再運転で基板過熱保護が作動し、停止とPWM主出力無効を確認した。
- 吸着を確認したファーム設定、選定ログ、次のFOC・CAN作業は[高速6ステップ・吸着試験記録](../docs/testing/QF1611_SUCTION_BENCH_2026-11-26.md)。
- 40,000 rpm指令対応版を書き込み、外部冷却ありの38,000→40,000 rpm試験を完走。40,000 rpm指令で終盤平均40,117 rpm、PWM最大486/520 tick、基板最高41 ℃。

## 2026-11-26 QF1611センサレスFOCの反復試験

- Ke 0.177の生成値は途中の整数化で逆起電力の係数C3が0になっていた。初段加速とC3の24試行で、現行係数は維持0/6回、非ゼロの条件は7/18回。初段1,600 ms・同じKe 0.177相当のC3=922は2/2回で維持した。ファームの書き換えは行わず、係数をRAMで比較した。
- 1,600 ms固定の追加12試行を3秒間隔で実施。前の比較と合算してC3=922は閉ループ到達5/5回、維持4/5回。切り捨てを避けた修正版のロードイメージもC3の2バイトだけが変わることを確認した。修正版は未書き込み。

- ESCに12 V向け低速加速版を書き込み、照合済み。始動ランプと速度推定の一致判定回数をRAM上で変更する一括試験を作成した。
- 加速時間の12試行で1,600 msは2/2回、1,500 msは1/2回で閉ループに到達。一致判定回数の12試行では既定の2回で1/3回が到達し、4・8・16回では0/9回。比較試験24件で閉ループを試行終了まで維持した例は0件。
- 始動再現性と推定回転の崩れ方をログで比較できる。Profilerの相抵抗・相インダクタンスは暫定値で、Keは未確定。最新結果、ログ、再開方法は[FOC始動・切り替え試験](../docs/testing/QF1611_FOC_STARTUP_2026-11-26.md)。

## 2026-11-25 QF1611ファン用ESCの単体試験

- B-G431B-ESC1のセンサレス6ステップで、24 V・1,398 rpm指令の120秒試験を完走。基板温度37→57 ℃。PWM上限1.0%の30秒試験では、1,698 rpm指令に対して終盤の平均推定1,676 rpm。回転方向は目視で確認済み。
- 12 VのセンサレスFOC初回は、羽根が動かず始動エラーで停止。駆動出力オフを読み戻し済み。位置合わせと低速加速を見直した次版はビルド済み。書き込みと回転試験は次回。Keは未確定。
- 設定・現物の書き込み状態・次の作業・選定ログは[ファン用ESC試験記録](../docs/testing/QF1611_ESC_BENCH_2026-11-25.md)。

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

## 2026-11-18 ログ反映config2を書込み・CAN可視化（最新）

- F405 swing/CAN `0.1.0-dev.2`/build4f4de930/config2を書込み。source `odom_quality.c/.h`を共通化し、累積count静止判定・gyro分散・100ms残差/2窓判定・raw count50Hzを追加。wheel poseの尺度/融合は変更せずnominal表示を維持。native C自己test/実ログreplayとARM全build成功。新版bin14868B、sector0内。release`output/firmware/releases/odom-swing-0.1.0-dev.2/`。
- 旧全Flash退避、画像読戻し一致、sector1〜10不変、journal boot52追記、runtime自己test/fault/posefault0/IMU47。確認中にboot53となり初回静止capture失敗（原因未確定、USB切替時期）。再試行は250点/missed0/全輪変化0、bias有効。詳細`.local/firmware/tests/odom-swing-can-quality-2026-11-18/`。別基板/モーターへFlash変更なし。
- COM15 CANableで5kind実受信、QPCへ時計修正後strict10秒gap/組立/CRC0。host codec5test PASS。長時間GUIには少数失効があり生ログへ保持。現在BODY x/y/θ/vx/vy/|v|/ωを追加したlive GUI起動中、停止は画面を閉じる。記録`.local/firmware/can-view/quality-config2-live-body-01/`。
- ログは取付変更後24動作、0.5/.75/1rad/s各3。user指定でIMU評価の基準は実測motor角、指令追従は診断値。新中央G474への移植/融合/自己位置制御は未実装、案は`docs/control/LOCALIZATION_FEEDBACK_ARCHITECTURE.md`。個体benchの現版は本節、portable CURRENTは未更新。

## 2026-11-18 400mmログ取得・ユーザー取り付けミス申告で停止（最新）

- F405 swingロガーc05fd9b1をSWD HOTPLUGで照合し、既存RAMを退避後に400mm仮定配置の静止/Q1/Q2/Q3/B5/E計3完走を取得。Flash変更/再書込みなし。r400c-E-02は観察時の一時停止、r400d-E-03はユーザーの取り付けミス申告と明示停止で中断。後者888点/missed0を回収。ログは正常取付の校正/機構固有性能へ一般化しない。
- 最終RS02 mode0/current0A、gain30/5/.02復元、保存原点−10.940965deg。STOP_REQUESTEDラッチ、自動帰零なし、試験プロセス終了確認。取付修正/再開指示待ち。実機根拠`experiments/2026-11-19_swing/raw/motor-r400d-E-03/stop-readback.json`、最新入口同フォルダ`HANDOFF.md`。
- ユーザーの今日の目標はログ→CANファーム→CANable→可視化。現odom_swingにもOD2購読の既存CAN配信が含まれることをソース確認。CAN工程はログ取得後というユーザー指定。ホスト受信/表示候補`tools/odom/`はcodec4テストPASS、実CAN/GUI未検証。不要な書込みを避け、修正後のログ取得後に現版の配信を試す。

## 2026-11-18 セッション終了・低速実験19セット保存／本番速度へ再設計（最新）
- 再開入口`experiments/2026-11-19_swing/HANDOFF.md`、集計`processed/session-close-20261118.json`。以下の「準備・実機未実施」節より本節を優先。
- 新軌道/連続記録を実機実行。mvp04 Q1/Q2、mvp05 Q3/B5/E5、mvp06 V1/V3各3の計19動作セットを選定、全てsequence_complete/missed0/flags1。S0/S1各60sも取得。基準B maxerror.533〜.722deg/RMS.140〜.153deg、独立E max.600〜.986/RMS.151〜.176。厳しい全品質目標PASS0、理想駆動やセンサー校正合格としない。輪/gyroとmotor角の不一致・時計対応を次回評価。
- mvp03 Q2は追従判定停止、補正cap.15→.3/accel.5→1.2で改善。mvp04 Q3は接触由来stall（ユーザー確認）、生ログを除外保存。除去/手離し/非常停止解除確認後、同じ3Aのmvp05 Q3完走。mvp01/02はCLI引数とPowerShell5の準備エラーで修正済み。
- 本番は駆動輪径68mm/1200rpm/半径270mm→4.273m/s、純旋回幾何上限15.824rad/s=151rpm。userが低速条件の不足を指摘し、mvp06 A1-01を外部STOP、残りA1/A3比較とmvp06終了静止は未実施。低速19セットは初期評価に限定。高速度域へ設定上限だけを上げない。
- 最終別コマンドで原点へ自動帰零。`raw/motor-home-scope-speed-change-01/stop-readback.json`: zero+.053866deg、mode0/current0A、gain30/5/.02。`raw/STOP_REQUESTED`は再ラッチ済み。matrix/帰零プロセス終了確認。今回後半はMCU書込みなし、ロガーc05fd9b1を維持。
- 新規8＋既存21 offline tests PASS。実行scriptはpwsh7を使用、既存静止/資格条件の証拠検証・再利用とsource snapshotを追加。raw既存上書きなし。
- 次回は解析/試験再設計から。**user追加指定: 腕を短くして治具剛性を上げる方向、新長未定**。短腕化後は全輪座標を再計測、旧480mmデータと区別。計測輪m/sとgyro rad/sを分け、50Hz制御/IMU/loggerの必要周期・治具/配線・加速/制動を決めてから高速の実機試験を検討する。

## 2026-11-18 本試験条件と独立ピーク軌道・matrix実行を準備（実機未実施）
- 条件正本`experiments/2026-11-19_swing/EXPERIMENT_CONDITIONS.md`、機械可読`config/experiment-conditions-20261118.json`。固定幾何480mm/左右Y472.858mm、振幅25deg。S0静止60s→Q1/2/3振幅5/15/25deg(.1rad/s/.2rad/s²)→B25deg/.2/.4を5回→速度.1/.2/.3@加速度.4、加速度.2/.4/.8@速度.2各3回→独立E5回→S1静止60s。取付角/半径/床材変更は別ブロック。
- `tools/experiments/swing_profiles.py`に正弦加速度＋定速軌道を追加。旧quinticでamax変更が同一軌道になる問題を避け、各条件で速度と加速度の両ピーク到達を検証。動作13.64〜27.64s、MCU50Hz33s/1650点に3s以上余裕、静止25Hz60s/1500点。
- `robstride_cascade.py`にsmooth-trapezoid、dry-run、明示extended envelope(振幅<=25deg/travel<=28deg/速度cap<=.4/軌道accel<=.8/補正accel<=1.5)を追加。既定小振幅制限は維持。参照と補正制限を分離。拡張設定は実機未確認。dry-runはserialを開かず出力dirも作らない。
- `run_swing_matrix.py`は既定計算のみ。--executeで前提順序検証→帰零→MCU→駆動→回収/停止・gain読戻し→ripple/品質判定を反復。motor abort/外部stop後は再enableしない。欠落/無効/大きい追従誤差で後続停止、品質目標のみ未達のbounded試験は非理想と記録して比較継続。校正合格扱いはしない。
- 新規profile/matrix8件＋既存21件PASS、全条件参照計算とV3 CLI dry-run PASS。新profile/拡張envelope/実行scriptの実機試験は未実施。MCUファーム再build/書込みなし、直前実機最終状態OFF0A/原点+.019845deg/工場gain復元。
- 次: S0→Q1→Q2→Q3で実機確認してからB以上へ。実測ピーク/振動/時計対応/左右輪yaw不足を評価し、計算参照を実機能力と混同しない。

## 2026-11-18 カスケード11試験・補正余裕改修・治具寸法480mm
- userが治具回転中心基準の配置を追加確定: J4=(0,480)、J6=(+80,472.858)、J5=(-80,472.858)mm、前後差7.142mm。正本/fixture configへ保存。縦輪の純回転時の測定方向有効腕長は±80mmで、Y=472.858mmを輪移動量の換算へ流用しない。新配置のメタデータ付き集計はprocessed/cascade-batch-summary-fixture-positions.json（角度換算値は直前480mm版と同じ）。
- GUI不要、純正USB/COM13への直接APIでhost位置P＋速度FF→RS02速度PI→電流FOCのカスケードを実装。50Hz、0x7028 watchdog4000ticks=200msをRAM設定。速度0で350ms無通信後にOFFとなる実機確認を各試験で実施（正確な停止時間計測ではない）。Flash/モーター原点は変更なし。
- 初期P3/P8は完走、P20はソフト±7deg範囲を超え停止。OFF/0Aを確認し、保存原点へ自動復帰済み。P20は採用しない。
- user指示で上限3Aまで許容し、2/3A×外側P4/8・内側P5/7.5の6条件(cb01)を自動実行。内側P7.5が良好、電流増のみの改善なし（実電流peak約0.94〜1.19A）。全条件で停止ACK/基準ゲイン復元を読戻し確認。帰零を2A/.02rad/sへ短縮。
- 速度.05→.1の2条件(cb02)は最大誤差1.77/1.97degへ悪化。軌道amax.2と補正側の加速度上限を分離し、補正/モーター側.5、速度補正上限.15としてcb03を3試験。±5deg/.1/P8/内側7.5/3Aの反復でmaxerror .49248/.48785deg、RMS .14930/.14171deg。旧同速度条件比最大誤差約75%減。ただしIMU rippleは.01566/.01578rad/sで旧.01132より大きく、振動改善/理想駆動とはしない。軌道・電流・速度・角度・watchdog guard維持。制御21テストPASS。
- 全11試験sequence_complete、MCU missed0。raw motor/sensor-cb01/02/03、集計processed/cascade-batch-summary.json。最終home-cb03-finalでzero+.019845deg、state0/current0A、locKP30/spdKP5/spdKI.02へ復元。候補は設定ファイルのみ、Flash恒久採用なし。
- 今回はJ5も変化（初期3条件span430〜491count）。既存wheel対応/径58mm/8192count/左右160mmを引継ぐ。userが回転中心→J4中心を500→480mmへ訂正、fixture config/正本へ反映し、機体中心基準200mmは維持。480mm改修後高速試験ではJ4換算span10.211/10.262deg対motor10.190/10.212deg、左右輪yaw8.40〜8.60degで不一致が残る。旧500mm集計は保持、訂正版processed/cascade-batch-summary-geometry480.jsonを優先。接線配置/実効径/DIP/滑りは未校正、補正係数を強制適合しない。gyroは初期静止1秒median biasを除いた診断値で独立校正ではない。
- 次: 保存済み候補で必要な振幅条件を実行し、480mm治具幾何と時刻対応を使ってIMU/輪の残差を評価。今回の動作改善をセンサ校正完了と扱わない。

## 2026-11-18 Claude制御候補の実装・ABBA比較と方針変更
- Tandem local:swing-review-20261118でClaudeが制御/解析候補を実装。制御17/解析2テストをrootでもPASS。50/100Hz、lean、type2ログ、RAMゲイン試験と復元、read/restore CLI。rootが外部stop latchと停止ACK retry、gain試験でのSTOP連送廃止を統合。
- ±5deg/2A/CSP.05でvelocityKP5→7.5→7.5→5のABBAを実機実行。processed/controller-ab-summary.jsonへ集計。モーター速度揺れは両Bで減少、IMUは範囲が重なり位置最大誤差も一様改善しないため、理想駆動合格/候補恒久採用としない。工場ゲイン30/5/.02へ復元、最終state0/current0A/zero誤差-.02552degを確認。
- B1自動復元の通信失敗は独立restore-gainsで全値の復元読戻し確認。連送STOPの後に応答が乱れた可能性があり、gain試験はACK付きSTOPから直接復元する形へ修正。B2自動復元正常。raw失敗記録は保存。
- user指示で独自ゲイン探索を中断し既存実装を基準とする。公式Python_Sample/RobStrideSPC、Seeed RobStride_Control、masayuki-kono/robstride_driverを調査。後者はRS02/純正USB/100Hzで実測例あり（Linux、無負荷4rad/s条件）。現在Windowsでは既存MotorStudio/標準PPが最短。READMEにリンクと条件差を記録。新しい回転試験は停止。
- user指摘を受け前回wheel対応/方向実証を再確認。右縦J5=PA6/PA7 TIM3、前進raw負で過去に大変化あり。現source/runtime設定は同じ。J5反応僅少を未接続/未マッピングと断定しない。

## 2026-11-18 2Aで治具スイング成立、制御改善をClaudeへ実装依頼
- user要請で手戻しを減らすため電流上限2A/軌道vmax.05/モーターlimit_spd.1で±5degを再試験。1006点で完走、実角-5.0296〜+5.0183deg、maxerror.43965deg、戻り.01134deg、peak1.16985A。1Aは余裕不足だった。追従誤差単独停止をやめ、平均|I|90%以上+0.5秒の移動.2deg未満+誤差.25deg超で実停滞を検出。角度/位置由来速度/瞬時電流/故障guardは維持。
- userが原点へのモーター復帰を明示依頼。return-onlyを追加、保存原点へ低速指令.005rad/s/actuatorcap.05/I1Aでhome-03完走、原点誤差+.08222deg、state0/I0A。途中home-01は速度読戻しノイズで誤停止、速度guardを100ms位置差分へ修正。home-02は追従遅れ停止。原点の書換えなし。
- 確認済±30deg範囲に停止余裕を取り、±25deg/vmax.1/amax.1/actuatorcap.15/I2Aを39.78秒実施。1990点、実角-25.01197〜+25.04316deg、maxerror.37434deg/RMSE.14418deg、戻り-.01701deg、peak1.08526A。state0/I0A。sensor25Hz1500点/missed0/全IMU有効。J5は0..1のままで接続/幾何は未解決。
- 理想駆動を前提にしない検証として速度波形も分析。位置を50Hz補間/SavGol21点poly3微分した推定ではvmax.11991rad/s、速度RMSE.007685rad/s、加速度RMSE.056516rad/s²。微分推定/平滑化依存の値で真値ではない。約4Hzの揺れあり、理想駆動PASSとしない。
- PP mode1/7024/7025で±5deg/vmax.05/amax.05/I2A比較。902点、maxerror.42263deg/RMSE.18548deg、戻り-.02268deg、peak1.10621A。state0/I0A。PPの優位は未確認。ゲインread-only: locKP30/spdKP5/spdKI.02/filter.1、未変更。
- userがClaudeによる挙動改善の実装を明示依頼。Tandem local:swing-review-20261118へ実装委譲、cursor993125。Claude所有はtools/experiments/robstride_swing.py/test_robstride_swing.py（rootは編集停止）。ハード操作は禁止し、rootが候補をレビュー/実機A/Bする。既存sourceは.local/.../robstride_swing-before-claude.pyへ退避。実測ログ保全/CLI互換/guard維持/一度に測れる変更/主張は検証後を依頼。詳細は.local/.../claude-control-session.json。

## 2026-11-18 治具1Aは+5deg到達、復路追従ガード停止
- userの滑らかな手回し確認/1A再試験許可後、CSP同じ±5degでIlimit1A。+5.021104deg到達、peak0.941110A。334点で追従誤差>1deg/.5秒により停止。停止時cmd+1.348791deg/actual+2.710431deg/I-.411035A。復路遅れを1A飽和と断定しない。
- DISABLE応答state0/I0Aを確認、停止後+2.758631deg。自動原点復帰なし。sensor856点/missed0/IMU有効で保存。次は電流を増やさずvmax.05rad/sへ下げ、0deg合わせ後±5degを再試験。user準備待ち、30deg未実施。
- ClaudeレビューはTandemで再開、1A再試験GO/応答対応正常を独立確認。30degには余裕範囲が必要、時刻分解能の指摘を反映し制御/guardへperf_counter採用、host高分解能ログとMCUstart bracket記録を追加。blocked-fixture模擬テスト含む3テストPASS。

## 2026-11-18 治具付き小振幅は追従不足、30deg試験を保留
- userが取付け/0deg/±30deg可動範囲を確認、報告角0.3199092448radをfixture-zero.jsonへ保存。治具付き±5degを0.5A制限で試したが実角-0.555697〜+0.232484deg、最大誤差4.836294deg、最大電流0.556561A。約49%で|I|>0.45A。sequence完了でも追従PASSとしない。
- ±30degへ拡大せず停止。DISABLE応答state0/電流0Aを実読戻し。センサ1330点/missed0/全IMU有効で保存。ログmotor-fixture-5deg-01/sensor-fixture-5deg-01、図plots/motor-fixture-5deg-01.png。
- 引掛りと負荷に対する電流不足を切分けるため、動力OFF手回しの感触をuserへ確認中。追従誤差1deg超0.5秒停止guardを追加。次は機械確認→必要電流選定→小振幅追従→30deg。30deg軌道46.28秒、記録25Hzを準備（未実行）。

## 2026-11-18 RS02無負荷±5deg初回スイング完了
- user開始許可後、CSP50Hz/相電流上限0.5A/vmax0.1rad/s/amax0.1rad/s²で0→+5deg→0→-5deg→0を実行。802点/16.032秒、sequence_complete。相対角-5.021106〜+5.038117deg、最大追従誤差0.320833deg、戻り誤差-0.017011deg、最大電流0.397605A。
- 終了後DISABLE応答0x020001FF（状態0）/電流0Aを実読戻し。F405は同時開始1398点/missed0/全IMU有効で回収。MCU/motor時計同期は未実装、治具付きセンサー校正/機械精度のPASSではない。
- 保存はexperiments/2026-11-19_swing/raw/motor-free-swing-01とsensor-free-swing-01、READMEへ追記。次は3輪を独立手回しして反応/符号/CPR確認→治具装着寸法/角度範囲→低速小振幅で同期計測。モーターは出力OFFのまま。

## 2026-11-18 RobStride RS02通信復旧・無負荷スイング直前
- 挿し込み確認後、純正CH340 COM13/ID1の応答を確認。user型番RS02/電源設定24V。内蔵VBUS23.334Vは外部実測未照合。位置安定・電流0A、速度値はノイズのため静止判定を位置レンジへ修正。
- DISABLE正常応答、CSP mode5/current_limit0.5A/velocity_limit0.1rad/sのreadback一致。現在位置を目標へ事前設定、出力OFF維持。ゼロ点/Flash保存なし。
- ±5deg・約16.04秒の無負荷1セットを準備済み。初回ENABLE直前の周囲/非常停止準備確認をuserへ依頼中。実回転は未実施。ログと詳細はexperiments/2026-11-19_swing/README.md。

## 2026-11-18 スイング用ST-Link RAM記録とRobStride準備
- 計画`sensor_module_swing_experiment_plan_2026-11-19.md`を読み、USB不足のためMCU内蓄積を採用。F405 1MiB/STLink V3/IMU WHO_AM_I0x47を実機確認。元ac71d16cとportable BIN一致、全Flash退避を`.local/firmware/tests/odom-swing-2026-11-18/before-flash.bin`へ保存。
- 別ターゲット`odom_swing_f405.elf`、RAM control/1700点×64byteの記録とST-Link開始/停止/回収スクリプトを追加。ロガー版0.1.0-dev.1/buildc05fd9b1をsector0へ書込み/verify。全ビルドPASS（既存F303 3ターゲットのPOST_BUILD絶対パスを相対名に修正）。自己診断0/fault0、50Hz3秒150点/25Hz60秒1500点を回収、missed0・全点IMU有効。車輪カウント変動0、手回しでの各輪動作/方向/CPRと機械精度は未検証。
- Hokuyo実機VVでUTM-30LX/SN<local>/SCIP2.0をCOM14から確認。RobStride純正MotorStudio v1.0.3をDownloadsへ保存/展開。CH340 COM13は認識、921600bps ID1〜16/127のreadに応答なし。型番/モーター給電は確認待ち。user申告は非常停止スイッチあり・出力軸フリー。
- `tools/experiments/robstride_swing.py`にread-only probe/制限付きquintic軌道/CSP1セット候補を追加。フレーム分割と軌道上限の2テストPASS、構文検査PASS。ライブ制御は未実施。±5°初期軌道16.04秒。モーター型番・ID・角度比・相電流制限等を実機で確認してから進める。通信断/PC停止時のmotor watchdogは未確認、非常停止を使用。
- 詳細/生ログは`experiments/2026-11-19_swing/README.md`。成果物は`output/firmware/releases/odom-swing-0.1.0-dev.1/`、portable CURRENTは維持。MCUとモーターログの時計対応は未実装、現段階で同期比較を合格としない。
- ClaudeへTandemレビュー依頼を送ったがLogin expired。session local:swing-review-20261118/cursor8957を保持。ログイン後レビュー再開。次はRobStride型番/本体電源/DIP/応答確認、各輪単独手回し、モーター無負荷±5°、その後治具付き同期試験。

## 2026-11-05 mini PC引継ぎ用ソース・portable releaseを整理（最新）
- Git保存対象をfirmware/central_firmware/USB tools/関連仕様とLinux手順へ整理。`docs/software/MINIPC_FIRMWARE_HANDOFF.md`と`firmware/releases/CURRENT.json`を入口に追加。駆動0.3.0-dev.3/中央monitor0.1.0-dev.4/ODOM0.1.0-dev.3/LED0.1.0-dev.3の元HEX/BINをhash照合してportable配布へ抽出。ELF/MAP・個体Flash/原点・生ログは含めない。
- .gitattributesでshのLFとrelease byte列保持を指定。元の検証済みimageと別OS/toolchainの再buildを同一と扱わず、新変更の配布ではdev番号とartifact hashを更新する。Windowsの未commitハード/CADは別作業として保持。実機にはこの引継ぎ作業による追加書込みなし。
- 次はminiPCでpull→USB serialポート確認→出力禁止monitor。入力はdiagnostic probeで、本番DualSense/operation_controller/駆動v2 sessionの統合が残る。下の最新通信検証/各基板の原点保持を引継ぐ。

## 2026-11-05 CAN3 DAR設定を修正・全3枚＋ODOM同時通信PASS（最新）
- **原因確定/修正:** `fdcan_fd_bench.c`のDRIVE_JOG_BENCH分岐が共有FDCAN1にもDAR=1を設定していた。STM32 RM0440のDARでは仲裁負けも再送されず、queue受付成功でも線上へ出ない。unit1最低IDは欠落0、2/3は欠落。TeensyとCANable共通区間でunit2生成78frame中2件、unit3生成88frame中1件を双方で観測。終端61Ωはuser実測正常、抵抗値を原因とはしない。
- `DRIVE_CLOSED_BENCH`を導入し中央FDCAN1だけDAR解除（実機CCCR0x340→0x300）、C620側は0x40維持。0.3.0-dev.2/buildbd3a33ecをID3だけに入れ20秒4003件/gap0、旧ID2は欠落が残るA/B確認。中央monitorや期限判定を変えて劣化を隠す修正ではない。
- STATE/IDENT/DIAGと同時にINFO/bootを送ると3entry TX FIFO満杯でmetadataが常時捨てられる別問題も修正。metadata queue受付時だけ周期/交互bitを進め、失敗時は次tickで再試行。最終駆動**0.3.0-dev.3/build189f01a4/config2**。制御/設定12source hashは0.3.0-dev.1と一致、入力期限/電流制限/開始条件変更なし。
- ID3→ID2→ID1の順でST-Linkをuser差替え、各DIP/debugID/旧tagをguard。全512KiB backup、書込み/停止全画像読戻し一致、同一halt区間のboot+calibration4KiB不変/原点CRC・sequence保持、selftest0/fault0/active0/current1=0/current2=0を確認。最終boot: ID1=65/ID2=9/ID3=11。ST-Link最終ID1。途中ID3 dev.2の比較でboot pageだけ差分が出た件は、backup後resumeで旧FW boot9が1record追記された正常差分で確認済み。以降のinstall helperは同一halt内で前後比較。
- 最終Teensyは**central-usb-monitor0.1.0-dev.4/build28efc1a1/COM10**を維持。全3枚同版の約1分（55秒steady＋USB test区間）でSTATE **ID1=11750、ID2=11754、ID3=11744、合計35248、欠落/失効/拒否0**。live build全189f01a4、ODOM pose gaps/CRC assembly/reject0、IMU/health/raw/qualityもfresh、中央overrun/TX失敗/USBdrop0、USB protocol13群PASS（意図的な不正入力error返信は正常）。motor_en/status_r0/自己test0。
- CANableはDFUからuser通常モードへ復帰しCOM11。標準SLCAN L非対応で初回比較受信0となったため証拠から除外、公式拡張M1＋O silentで再取得。CANable自身には追加取りこぼしがあり完全基準器とはしない。新CANable FW書込みはしていない。TeensyとCANable双方が共通の長い欠落を持つこととsource DAR設定、片側A/B、全3枚修正後を合わせて原因判定した。
- 原因資料`docs/communication/CAN3_RETRANSMISSION_FIX_2026-11-05.md`、raw/Flash/host tests `.local/firmware/tests/drive-can-retry-2026-11-05/`、current `.local/firmware/deployments/drive-can-retry-2026-11-05/`、旧currentはsupersededへ更新。source/artifact/config/hashと検証要約は`output/firmware/releases/drive-closed-0.3.0-dev.3/evidence/`、公開要約`output/firmware/tests/can3-retry-2026-11-05/REPORT.md`。50Hz SI snapshot11796行/metadataを`.local/firmware/datasets/sim2real/2026-11-05/can3-integration/`へ保存（全200Hz payload記録ではなく、モーター非駆動の通信検証ログ）。
- **次:** miniPC DualSense USB adapterと中央operation_controller、本番駆動v2 session/周期軌道を接続。現在はoutput-disabled USB/CAN observer、input_probeは非駆動診断。ODOMは今回user指定CAN2、正本通常割当CAN1とは別。専用制御周期とIRQ時刻の本番30ms監視、モーター回転/接地/3輪走行は未検証。最終foreground RX時刻間隔はID1max35ms、ID2/3max6ms、欠落0とリアルタイム制御周期の保証を混同しない。

## 2026-11-05 CAN3終端61Ωをユーザー実測・抵抗値正常（追記）
- ユーザーがCANH–CANL間61Ωと報告。約60Ωの狙いと一致し、終端不足/過多を原因とする前提を外す。CAN3フレーム欠落自体はまだ未解決。次はCANable listen-onlyとTeensyの同時受信比較で、線上/送信側か中央受信側かを切分。最後の確認時モーター電源OFF、回転指令なし。

## 2026-11-05 Teensy出力禁止USB/CAN monitor導入・CAN3未解決（最新）
- Teensy4.1/COM10へ`central-usb-monitor-0.1.0-dev.4` **build28efc1a1**を書込み済み。user指定でsensorはCAN2 Classic1Mbps、driveはCAN3 FD nominal1M/data2M/BRS。元設計のODOM CAN1割当は維持し、PlatformIO `central_usb_monitor_can2`を今回のbench設定とする。GPIO2/8 LOW固定、CAN TX whitelist=JG1 0x6A1..3/OD2 0x6B4のみ。START/UPDATE/電源許可なし。
- `usb_monitor_main.cpp`/`monitor_codec.h`を追加。最大768byte JSONL/100ms行期限/未知型拒否/16桁hex ID、診断用probe_token・150ms失効・再送拒否、null/validity、SI単位、50Hz状態/10Hz中央状態。操作INPUT/運転sessionではなく`host-usb/1-monitor`。MCU自己testはCRC/再構成/invalid/時計wrap/失効保持等、live0を確認。途中保存operation_controllerは未接続。
- dev1はCAN1でODOM未受信、ユーザーがCAN2と申告しdev2で合わせた。dev2でUSB実機13群成功/全4node受信、ただしODOM組立10error/30s。dev3で両CANを割込みring＋foreground復号へ変更、ODOM55sと40sでpose欠落/組立error0、IMU/health/raw/qualityも受信。駆動2/3は100ms超の間隔で失効ラッチになり、後着が毎秒約200件拒否。monitor_resetで明示再初期化を実装、失効解除で欠落を隠す案は採用していない。
- dev4でraw受信数/連番/最大間隔/失効時差を追加。8s計測: drive1 gaps0/max6ms、drive2作成済み22frameが未受信/max79ms、drive3作成済み91frame未受信/max391ms、失効時差100ms。ソフト表示だけの問題ではない。CAN ECR瞬時0/中央overrun0/USBdrop0。drive3 SWD read: fault0/最大tick1ms/mainECR0/AMTbad62/IDENTdrop2。未使用debugword10/11の0はTX成功/失敗の計数ではなく証拠に使わない。
- **終端が原因と未確定、CAN3通信欠落は未解決。** ユーザーが終端設定を確認中、電源OFFのCANH–CANL約60Ω（120Ω×2）を案内、測定値未報告。次は終端の実測結果・RX queue高水位・sender TX schedulingを切分。unit2 build tag未受信だけを物理故障の根拠にしない（INFOと周期送信のTX slot競合も候補）。全4node安定PASS/本番走行可能とはしない。
- Claude独立review session18fd0353-49e8-4fa8-bb67-8cccc131dd24、runs bf8337ef-0aa8-4386-8e8c-4db471629afa/a8a82223-a60b-4b02-9124-02c64c5231fa、拒否なし。byte/単位照合、固定LOW確認。追加指摘のFIFO whitelist/非blocking TX/失効再初期化/検査順を反映。後続のqueue overflow仮説は未検証、単なるラッチ解除では実欠落未解決として保持。
- 版別HEX/ELF/source/config/hashは`output/firmware/releases/central-usb-monitor-0.1.0-dev.{1..4}/`。Teensy loaderはprogram/boot成功とlive build一致で検証、SWD全Flash読戻しをしたとはしない。Win32 loader自身のsoft-rebootは非対応のため別`teensy_reboot -s`を利用、USB再列挙後にloader実行。CDC open直後の最初のOUT競合はホストで初期状態読取り後HELLOとして修正。
- raw/protocol tests/Flashlog/review/checkpoint `.local/firmware/tests/central-usb-monitor-2026-11-04/`、current `.local/firmware/deployments/central-usb-monitor-2026-11-04/current.json`。host `tools/usb/teensy_monitor.py`。診断monitor_resetのsubscription_afterは既知のJG1 high-water markより後へ再開する手段、production sessionではない。CANableは現在接続を検出せず、PC↔Teensy COM10で検証。駆動ID1/2/3は引続き0.3.0-dev.1。motor回転試験なし、最後の確認時motor_en0。

## 2026-11-04 Teensy認識・DualSense mini PC USB操作を採用（最新）
- Teensy 4.1を専用`teensy_ports -L`とWindows PnPでUSB16C0:0478/HID bootloader認識。COMが無いのはbootloader状態。今回Teensy書込みなし。ユーザー構成ではTeensy USBから他基板へ給電している。
- ユーザー指定はDualSense→mini PC→USBシリアル→Teensy。旧ESP32/Wi-Fi/CAN2必須経路を置換する決定をADR/関連入口へ反映。共通coreの責務は維持し、将来自律走行も機体速度要求vx/vy/omegaを操作元adapterで接続する案。
- `docs/communication/MINIPC_USB_CONTROL_V1.md`へUSB JSON Lines/host-usb1、boot/token、入力50Hz/状態50Hz/詳細購読、Options/○/R1とage/中立、設定OFF時変更の実装案を保存。wire/周期は提案、codec未実装。既存運転仕様の150ms/再接続/操作負担を増やさない方針を引継ぐ。
- 次はUSB codec仕様固定と途中保存operation_controllerの動作テスト、Teensyの出力OFF受信/返信。その後、駆動3枚の有限benchから本番v2 HELLO/PREPARE/許可/周期軌道/COMMITへ移行。Teensyへbenchを単純中継して本番実装済みとはしない。今回コード/Flashの変更なし、ID1/2/3最新制御版は下記のまま。

## 2026-11-04 ID3も原点保存/ID1同一制御FW導入完了（最新）
- 最新対象ID3。ジグ/AMT22準備済みのユーザー回答後、SWDでDIP4を読み書込み前に拒否（`identity-dip4-no-write.log`）。SW3の1/2ON・3OFFへユーザー変更、DIP3を再読取りし、G474 device0x469/rev0x2003/512KiBとLED dev.2画像を確認して全Flash退避。
- 出力禁止commission 0.1.0-dev.1でunit3/selftest0/fault0/AMTerror0/boot1、原点raw242の安定とCAN FD応答確認。ARM/COMMITでzero242/sequence1を保存、重複拒否・ジグ角0mdeg。zero-save STATE800/gap0/復号error0。
- 最終Flash=`drive_closed_g474` **0.3.0-dev.1/buildf9d6f57d/boot2/ID3**。ID1/ID2と同じ不変HEX hash照合、全画像halt読戻し完全一致、末尾boot+calibration4KiBの書込み前後不変、原点record magic/version/CRC/commit検証。再起動後CAN STATE787/DIAG198・gap/復号error0、live unit3/tagf9d6f57d/校正有効/ジグ0mdeg、MCU selftest0/fault0/AMTerror0、active0/current1=0/current2=0。
- ジグ装着中。START/UPDATE/回転指令なし、motor feedbackは未取得invalid。ID2/3のモーター試験・3輪同時バス/運転試験は未実施。最新個体台帳上はID1/2/3とも同じ制御release。補助LED初期化修正はLED専用画像のみで、この既存制御releaseへ混ぜていない。
- raw/Flash/結果`.local/firmware/tests/drive-id3-control-2026-11-04/`、個体current`.local/firmware/deployments/drive-id3-control-2026-11-04/`、全3枚の最新記録索引`.local/firmware/deployments/drive-control-current-2026-11-04.json`、公開要約`output/firmware/tests/drive-id3-control-2026-11-04/REPORT.md`。旧ID3 LED currentはsuperseded。最終ST-LinkはID3/CANable COM11。次は中央operation_controller途中保存節のテスト/本番I/O統合へ戻れる。

## 2026-11-04 ID2原点保存・ID1同一制御FW書込み完了（最新）
- ユーザー指定0.3.0-dev.1/ID1同一artifactを導入。対象呼称は当初ID3→DIP読戻し2を報告→ユーザー「ごめん2だったわ」と訂正。対象は**ID2**、ID3には今回制御版を書いていない。最終SWDはID2。CANable COM11を接続し共有バスからID2の応答確認。
- LED dev.2全Flash退避後、出力禁止commission 0.1.0-dev.1を一時書込み。DIP2/selftest0/AMTerror0、CAN readonly598件/gap0、ジグ位置raw1950安定。boot1へARM/COMMITで原点1950/sequence1を保存、ジグ角0mdeg、重複COMMIT拒否でsequence不変。zero-save STATE799/gap0/復号error0。
- 最終Flash=`drive_closed_g474` **0.3.0-dev.1/buildf9d6f57d/boot3/ID2**。ID1検証releaseのHEX hash一致、全画像停止読戻し完全一致、書込み前後のboot+calibration末尾4KiB不変、原点record magic/version/CRC/commit検証。再起動後CAN STATE798/DIAG200・gap/復号error0、live tag f9d6f57d/校正有効/ジグ0mdeg、MCU selftest0/fault0/AMTerror0、active0/current1=0/current2=0を確認。
- ジグ装着中、START/UPDATE/回転指令なし。モーターfeedbackは未取得のinvalid、0rpm測定としない。LED専用版のPB10/11初期化変更はこの同一制御releaseへ混ぜていない。SWD単独zero保存を一度提案したが、CANable接続により未実装のまま検証済みCAN手順を採用。
- SWD 1MHz examination失敗から低速100kHz指定（実50kHz）/under-resetで復帰。connect_assert_srst後haltのみではtimeoutしたためreset haltへ修正、失敗時はwrite前で原点保存済みpageへの変更なし。boot3は最終4秒monitor中安定。raw/Flash/結果`.local/firmware/tests/drive-id2-control-2026-11-04/`、個体台帳`.local/firmware/deployments/drive-id2-control-2026-11-04/`、公開要約`output/firmware/tests/drive-id2-control-2026-11-04/REPORT.md`。旧ID2 LED currentはsupersededへ更新、ID1とID3の記録は維持。

## 2026-11-04 追加駆動ID3/ID2・初期動確完了（最新）
- ID3→ID2の順で試験完了。いずれもdevice0x469/rev0x2003/512KiB、初期Flash全0xffを各512KiB退避。`drive-led-0.1.0-dev.2`/build46f0c7b3・848byteを書込み、halt中の全Flash読戻しでBIN完全一致・先頭2KiB外不変、CPU CFSR/HFSR0。ユーザーが両方のRUN約1秒周期点滅/ERR消灯を確認、「動確完了」と申告。
- ID3のdev.1でERR点灯を発見、blink専用のCOMM PB10/ERR PB11を明示LOW出力初期化するdev.2で解消、ID2も同版。制御core/共通gpioへこの試験用点灯方針を波及させていない。CAN/SPI/C620送信なし。モーター等未接続。導通の実測結果は未報告、DIP値読戻しは未実施でID2/3はユーザー呼称。
- 個体証拠`.local/firmware/tests/drive-id2-initial-2026-11-04/`と`drive-id3-initial-2026-11-04/`の`result.json`/Flash/log、各deployment currentへ保存。artifact/source/config/hash`output/firmware/releases/drive-led-0.1.0-dev.2/`、公開要約`output/firmware/tests/drive-led-initial-2026-11-04/REPORT.md`。最終SWD接続はID2、LED firmware実行中。追加2枚のCAN/センサー/原点/モーター試験は未実施。次は下の中央途中保存節のテスト/本番I/O接続を再開できる。

## 2026-11-04 新規駆動ID3のLED初期書込み・ERR初期化修正（最新）
- ユーザー訂正で接続対象ID3、次はID2。今回の範囲はモーター等未接続で導通/書込み/LED点灯のみ。MCU device0x469 rev0x2003/512KiBを認識、全Flash退避は全0xff。DIPはLED画像で読まないためID3はユーザー呼称として記録。導通のテスター実測結果は未確認。
- 既存最小blinkを`drive-led-0.1.0-dev.1`として保存・書込み、RUN PA5/D8の正常点滅をユーザーが確認。ERR点灯を申告。PCBでERR=PB11/R22/D10、COMM=PB10/R21/D9、いずれもactive high/GND cathodeを確認。最小blinkはPB10/11を設定していなかったため、blink専用でclock/latch-low/push-pull/outputを明示する修正を追加。共通gpio/controlは変更せず、`drive-led-0.1.0-dev.2`/build46f0c7b3（848byte）へ版を分けて保存・書込み。
- dev.2は全Flash停止読戻しでrelease BIN完全一致、先頭2KiB外は初期backupから不変、GPIOB MODER=0xff5ffebf/ODR0、CFSR/HFSR0、ms進行を確認。RUN点滅継続、修正後RUN正常点滅・ERR消灯はユーザー目視確認済み。PB11の出力LOW初期化でERR点灯は解消。基板全体/導通/CAN・sensor・motorのPASSとは区別。
- 動作中Flash dumpが画像不一致となったため採用せず、halt中の再取得2回（dev.1/2）が画像一致。`after-flash.bin`は無効なlive dumpとして残し、証拠は`after-flash-halted.bin`/`dev2-flash-halted.bin`を使う。初期blank実行のlockupはreset/write後にFault0、実機RUN確認済み。
- raw/log/result`.local/firmware/tests/drive-id3-initial-2026-11-04/`、個体current`.local/firmware/deployments/drive-id3-initial-2026-11-04/`、不変artifact/source/config/hash`output/firmware/releases/drive-led-0.1.0-dev.1/`と`dev.2/`。全STM32 build成功。ID2は未接続/未書込み。ID1の最終制御版0.3.0-dev.1を上書きしていない。

## 2026-11-04 中央途中保存・追加駆動2枚の導通/書込み/LED確認へ（最新）
- 最新ユーザー指定: 残り2枚（ID2→ID3）を確認。**モーター等は未接続、導通・書込み・基板ライト点灯に限定**。センサー/CAN/C620/校正/回転試験は行わない。ユーザーがID2へ差替え中。導通実測/LED目視/追加2枚のSWD書込みはまだ未実施。
- 中央`include/control/operation_controller.h`/`src/control/operation_controller.cpp`を新規保存、CMake登録。OFF/PREPARE/STARTING/READY/RUNNING/STOPPING/FAULT、Options解放後押下、中立確認、R1再保持時中立、入力boot/token/連番/150ms失効ラッチ、開始/停止期限、停止取消なしを実装途中。M7向けC++11/-Wall/-Wextra/-Wpedantic/-Werrorコンパイル成功。**動作テスト・本番I/O接続・実機書込みは未実施**。次回は状態遷移/149・150・151ms/期限/旧token/再接続/clock wrap試験から再開する。
- 旧`drive_can`監視はtimeoutをラッチし、時計一周後の再fresh化と新statusだけの復帰を防止。再初期化が必要。`drive_can_test.c`へ周回後失効維持と明示再初期化のケース追加、status monitorは毎loop poll。STM32全build・Teensy central_status_monitor build成功、hostテスト未実行。既存release成果物は上書きせず、書込みなし。
- 調査レビューsession=`399811e7-0da0-4433-86cd-5a30ea515f82`、ツール拒否なし。現ESP32はBluetooth→UART単体試験版で設計書のminiPC UDP→ESP CAN→中央とは未整合。○停止/入力v2/中央TX実行target/v2非周期handshakeは残件。Optionsのlevel入力から新規押下を判定する責務は新中央coreに置く。
- build/doctor/差替え前read-only probeログは`.local/firmware/tests/rc-*-2026-11-04.*`と`new-drive-probe-2026-11-04.json`。probeの3.263V/Cortex-M4応答だけでは追加基板の同定/導通/点灯合格にはしない。ID1最終実機版は下の0.3.0-dev.1、今回のcore/監視修正を実機検証済みとしない。

## 2026-11-04 Isaac Sim用200Hzログ取得完了・停止中（最新）
- 現Flash=`drive_closed_g474` **0.3.0-dev.1/buildf9d6f57d/boot57**。全Flash退避・write/verify・MCU codec自己test成功。同一software snapshotの参照角/速度/加速度・電流指令・rotor rpm/電流feedback raw・生encoder・温度・受信ageをIDENT CAN FD 64byte/200Hzへ追加。時間精度は1ms、電流feedbackをA/Nmと仮定しない。
- 修理後の空走で速度sweep90秒18,614行、操舵/複合90秒18,615行、各active18,000行を記録。両方全目標受理・終了reason2、native間隔全5ms・sequence欠落/無効sample0。旧200Hz STATE/50Hz電流保持の比較18,408行を含め計55,637行/270秒。初回native試行のhost時計による終了誤判定をnode時計へ修正、初回ログはunverifiedで別保存し既定ZIPから除外。
- 保存先`.local/firmware/datasets/sim2real/2026-11-04/`。配布用`drive-sim2real-2026-11-04-v1.zip`は4,803,946byte、SHA256=`16989d431d00b9ba0622db60271d4206d808886e1c40b558c391b107cbdd4523`。SI CSV/metadata/単位辞書/program/生CAN/共通core/export tools/hashを同梱、ZIP CRC・内部hash・行数検証済み。今後のnative成功ログも自動export。
- Python dataset test（SI変換/invalid/時計wrap/gap/完了判定）成功、独立Claude reviewでbyte配置/単位確認。IDENTとSTATEの相対位相2ms固定という文書記述を訂正、release ERRATAへ記録（実測IDENT間隔は5ms）。空走のみ、Kt/慣性/接地・負荷パラメータは未同定、200Hz記録は1kHz全指令履歴ではない。正本`docs/communication/DRIVE_IDENT_DATASET_V1.md`。
- 最終読戻し: 両motor0rpm/active0/current1=0/current2=0、fault0/selftest0、最大control period1ms、IDENT TX drop0、原点Flash全2KiB不変。raw/Flash/停止証跡`.local/firmware/tests/drive-ident-2026-11-04/`、個体台帳`.local/firmware/deployments/drive-sim2real-2026-11-04/`、公開用要約`output/firmware/tests/drive-sim2real-2026-11-04/REPORT.md`。他基板書込みなし。下の旧「現在Flash」「次」は本節で更新する。

## 2026-11-04 再開・修理後90秒完走／Isaac Sim用ログ拡充中
- ユーザーが再開指示、周期的な引っかかりを修正したと申告。停止指示は解除され、同じ浮かせた条件で実用速度の連続運転を再開。機構の旧80〜235deg局所補償を現在benchではgain0へ無効化、一般friction FF200は維持。旧Flash既定用のgain1は共通configで保持。
- 現Flash=0.2.0-dev.2/builda28efa20/boot54、全Flash退避・write/verify・MCU自己test0。90秒連続runを途中resetなしで完走、全10UPDATE受理、STATE18408/DIAG4602、欠落/CANerror frame/STATEerror0、control period最大1ms、温度最大29℃。wheel±500rpm、steer offset±90deg、正負逆転まで実施。+500平均500.300rpm/−500平均−500.227rpm、同時走行の定常角偏差最大0.439deg。終了後rotor両0/出力OFF、原点Flash全2KiB不変。
- 修理前はユーザー中断で完走扱いせず、比較は別条件として保存。修理後は機構修正と局所補償無効化の両方が変わっているので、差をソフトだけの効果と断定しない。ログ`.local/firmware/tests/drive-resume-2026-11-04/`、FW成果物`output/firmware/releases/drive-closed-0.2.0-dev.2/`。
- ユーザー「Isaac Simでモデル化するためログをどんどん取得」と指定。最初の修理後90秒はSI CSV/メタデータ/単位辞書/hash付きで`.local/firmware/datasets/sim2real/2026-11-04/repaired-mixed-legacy/`へexport。STATE200Hz/電流50Hz保持、参照nativeなしという限界を明示。
- 次の0.3.0-dev.1は同時snapshot200Hzの参照/指令電流/実測/生encoder/温度/ageを別ID0x2F0+idへ追加。codec自己test・台帳bounds/衝突検査・ARM build成功、**この時点では未書込み**。速度単体と操舵＋走行の90秒ログを追加する。正本`docs/communication/DRIVE_IDENT_DATASET_V1.md`。native Windows host test制限は回避していない。

## 2026-11-04 ユーザー指示で連続運転を中断・再開しない（最新）
- ユーザー「機構に問題ありそう」「一旦止めて」。連続運転hostプロセスを停止し、駆動unit1へSTOPを送信。購読だけで読戻し、両rotor0rpm/active false/flags124/errors0を確認。モーター電源の物理OFFは未確認で、触る前の電源OFFを案内。**追加START/UPDATE・再試験はユーザーの再開指示まで実施しない。**
- 現Flash=`drive_closed_g474` **0.2.0-dev.1/build756e7c1b/boot53**。write/verify・MCU自己test0確認済み。90秒の途中更新対応版だが、今回の連続運転は機構問題の申告でユーザー中断、完走/PASS扱いしない。原因の診断はしていない。
- 直前の制御洗練: 五次軌道/FF、角度一周の摩擦補償修正、減速窓の完結、連続gain schedule（profile11、停止P90/Ki100→30rpm以上P60/Ki50、floor0）。41本/STATE56025件の空走比較は欠落/CANerror0。選択版0.1.0-dev.5では±45deg整定0.505/0.580s、最大overshoot1.406deg、最終偏差最大0.176deg。±30rpm統合RMS約4.22→3.35rpm。同時動作の走行中角度偏差最大0.176deg。ただし速度を含む厳密整定は同時動作では停止後のみ成立、接地/3輪は未検証。証跡`output/firmware/releases/drive-closed-0.1.0-dev.5/evidence/`。
- ユーザーの「ちまちまより実用速度の連続運転」指定で、0.2.0-dev.1へUPDATE/ACKと固定90秒deadlineを追加。wheel上限600rpm/rotor guard6000rpm、電流4000raw/steer60rpm、入力150ms/IWDG/停止ラッチを維持。計画は60→150→265→500→0→逆方向、操舵±90deg、途中resetなし。UPDATEで積分と元の期限を維持、参照がrestの区間境界だけ受理、重複は再適用しない。基板上selftestで途中/重複/期限/停止後拒否を確認。連続更新の追加独立レビューは実行中、完了扱いしない。
- 現版成果物`output/firmware/releases/drive-closed-0.2.0-dev.1/`。中断点/生ログ/停止読戻し/旧Flashは`.local/firmware/tests/drive-continuous-2026-11-04/`の`interruption.json`/`user-stop-confirmation.json`等。current個体記録は`.local/firmware/deployments/drive-continuous-2026-11-04/`。機構の状態はユーザー確認待ち。これより下の「次」は本節の停止指示で保留。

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


## 2026-11-02 最終引継ぎ：ODOMと駆動の両方を確認

- **今ST-Linkで見ているのは駆動G474**。SN001C00363033511735393935、約3.26V。`unit_diag_g474.hex`書込済み、AMT22正常・中央Classic CAN返信正常・C620 ID1/2の独立受信正常。モーター指令なし。
- C620 ID修正後は0x201/0x202が約1kHzずつ増加。累積seen mask07には設定変更時のID3履歴が残るが、ID3カウントは停止、現在の活動はID1/2のみ。rpm0、温度27℃、ECR0。対応ログc620-id-corrected.log/c620-all-ids.log。
- 駆動の診断RAMはunit_diagnostic=0x20000000、milliseconds=0x20000100。ソース先頭に各word定義。AMT22チェック正常11899回/エラー0を観測、手回し依頼前後4044→2998。全周精度/ゼロ校正/安全制御は未評価。
- ODOMは別個体で`odom_diag_f405.hex`保持。三輪対応・符号とIMU識別正常、CAN単体10/10合格後に同時診断へ復帰済み。
- 再開はdoctor→対象MCU ID確認→該当診断を使用。本番mainにはV2 DIP/固定UNIT_ID等の未対応があり、そのまま書き込まない。各基板の残確認と11月中旬のURDF/WebUI目標はルートPROGRESS.md先頭を参照。
- **本節を下のODOM中心サマリーや途中経過より優先する。** ログ・画像・ソースの保存先はoutput/bringupの各2026-11-02フォルダ。

## 2026-11-02 再開サマリー（最新）

- **追記：CAN最小双方向試験も合格。** USB-CANとの1Mbpsで10/10返信一致、heartbeat10、PC error frame0。基板TXOK20/RX10。試験後は同時診断へ戻して実行確認済み。待機/対向停止時ACKエラー履歴と評価限界は末尾のCAN試験結果を参照。

- ODOM実機、STLINK-V3 SN `001C00363033511735393935`。現在の書込画像は`odom_diag_f405.hex`。AMT102三系統とICM-42688-Pの識別を同時監視。CPU fault=0、IMU ID=0x47、通信不一致/timeout=0を確認。
- 左端縦輪=J6/TIM4（前進+）、右端縦輪=J5/TIM3（前進-、差替えなし）、接線輪=J4/TIM2（右旋回相当+）。これはraw符号。姿勢推定・距離換算・符号補正を本番実装したわけではない。
- SRAM: AMT診断16word=`0x20000000`、IMU診断12word=`0x20000040`。ビルド`./firmware/scripts/build.ps1`。通常のG474用flash.ps1で書き込まない。独立F405画像のみ使用。
- ログ原本`firmware/build/bringup-2026-11-02/`。ビルド消去に備え、ログ/書込画像/対応ソースのコピーを`output/bringup/odometry-2026-11-02/`へ保存。
- 合意した次作業は、全輪静止時の安定性・各輪1回転countを確認して一区切り→他基板の組立/単体試験→最小通信ファームとWebUI/URDF統合。目標2026年11月中旬、具体日は未確定。
- 未評価: 小振幅揺れの原因、1回転count、IMU加速度/角速度と軸方向、CAN長時間/高負荷/本番統合と計測精度。HSEとCAN最小送受信は確認済み。電源低下は復旧したが修理内容未申告。以下の9月時点の「書込済み」情報より本サマリーを優先。

## 2026-11-02 ODOM基板単体・STDC14初回診断

- ユーザー申告: 製作したODOM基板をST-Link経由で接続、外部センサ等なし。V2想定だが現物版の明示確認は未了。
- STLINK-V3 SN 001C00363033511735393935、FW V3J17M11、USB/WinUSB正常、VCP COM9。OpenOCD 0.12.0-7、Arm GCC 14.2.Rel1、CMake 4.4.4、Ninja 1.13.2を導入。toolchain.ps1へwinget portable CMakeの探索パスを追加。
- SWD接続時VTref 3.258V、CPUID 0x410fc241、DBGMCU_IDCODE 0x101f6413、Flash容量1024KiB。起動時lockupあり。全Flash 1048576 bytesを読み出し保存し、全byte=FFを確認。未書込ベクタによる起動失敗と整合。
- build.ps1成功。既存のF405専用blink_f405.hex（RUN/COMM/ERR常時点灯）をwrite/verify/reset成功。G474イメージは書き込んでいない。bin SHA256: 465B2B5EF442EC371EEEB6E29F3D435B41A243DAE4E76663D87CE970DB3F802E。元ソースHEAD 641ed56、既存未コミット変更を保持。
- CPU実行確認: SRAM magic F405B11A、seconds 23→25（2.2秒間隔）、mask=7、fault=0、CFSR/HFSR=0。GPIOA ODR=0x20、GPIOB ODR=0xC00。ユーザーも一度全LED点灯を確認。
- その後ユーザーが消灯を報告。リセットなしの読取でVTref 1.452V、再確認1.382V、両方SWD接続失敗。ユーザーが「電源来てない」と確認。電源経路/電源装置/電流/実基板3V3測定は未確認、故障箇所の確定はしていない。
- 現在: 最小全点灯診断を書込済み、給電復旧待ち。次: 5V供給経路と基板3V3を確認→SWDと秒カウンタ再確認→LED目視→基板単体の次段階。AMT102/IMU/CAN/HSEは今回未評価。
- 記録: firmware/build/bringup-2026-11-02/ にflash-before.bin、backup.log、build.log、flash.log、execution.log、led-off.log、recheck.log。build配下のローカル生成物。

### 2026-11-02 給電復旧後・AMT102診断へ移行

- ユーザーが復旧を報告（修理箇所は未申告）。基板単体と再確認。VTref 3.259773V、全点灯ファームのseconds 14→16、fault/CFSR/HFSR=0で実行再確認。
- 既存amt102_f405.hexを書込・verify・reset成功。BIN SHA256 0B6BF928B281A7B47C170327DFA9D289342A7BC7FED580CB6BD04893C57D1546。
- 未接続時6回観測: uptime 17011→22062ms、fault/CFSR/HFSR=0。TIM2/3/4はいずれもCR1=1、SMCR=3、CCMR1=0x3131、CCER=0x11、ARR=0xFFFF。
- J4/J5/J6 raw=0,0,1、AB=0,0,0、changes=0,0,1で観測期間中固定。J6の起動〜初回観測までの1countは原因未特定であり、センサ読取成功とは扱わない。
- 現在のLED仕様: RUN約1Hz点滅、COMMはカウント変化時200ms点灯、ERRは例外時点灯。全点灯版から変更済み。
- 次: ユーザーが外部機器接続へ。電源/ST-Linkを外してAMT102をJ4に1台から接続し、手回しと符号を確認後に他チャネル・IMU・CANへ進める案内。接続完了・手回し試験はまだ。
- ログ: power-restored.log、amt102-flash.log、amt102-baseline.log（同bringupフォルダ）。

### J4接続後の初回監視

- ユーザーが接続完了を報告。約30秒・30sample監視、uptime 29722→59036ms、magic正常、fault=0。
- J4はraw/accumulated/changesすべて0のまま、AB=2（A=0/B=1）。J5/J6はraw 0→1、changes 2→3、AB 3→2が同時に観測されたが原因未確定。センサの接続本数・端子と監視期間中に手回ししたかは未確認。
- 次: 手回し実施と接続ポートをユーザーに確認し、実際の操作中に再監視。まだAMT102動作成功とは判定しない。
- ログ: amt102-j4-handturn.log。

### 全接続申告後の再監視

- ユーザー「全部繋いでる」後に30sample監視。uptime 220883→250263ms、fault/CFSR/HFSR=0。
- 全期間J4/J5/J6 raw=0,1,1、changes=0,3,3で不変。AB全チャネル=2（A=Low、B=High）。回転検出は確認できず。実際の手回し実施はユーザー確認待ち。
- 次: 回したか確認し、回していたならセンサ側5V-GND電圧とハーネス配列を確認。入力固定だけでセンサ/バッファ/MCU故障は断定しない。
- ログ: amt102-all-handturn.log。

### ICM-42688-P識別成功

- 新規独立ターゲットimu_f405を追加（src/platform/imu_f405_bringup.c + F405専用startup/linker）。HSI16MHz、SPI3 mode0/125kHz、PC10/11/12 AF6、PD2 CS。J7実PCBネットと照合: 1=3V3、2=GND、3=MISO、4=MOSI、5=SCK、6=CS、7/8=INT。
- TDK DS-000347 rev1.6のSPI/WHO_AM_I/REG_BANK_SELとST公式F405 CMSISを照合。bank0選択後にWHO_AM_I(0x75)を500ms間隔で読む。センサ測定モードは未起動。LED: RUN約1Hz、COMM=ID一致、ERR=不一致/通信失敗。
- build.ps1成功、追加ターゲット警告なし、1288byte。write/verify/reset成功。BIN SHA256 43F365433AD84539B952F6E81BC2EBF4E95C13C8C6FDDCABDA1B6088CBC7CCF3。
- 実測VTref3.258172V。SRAM magic F4051C4D、elapsed 7786→11816ms、WHO_AM_I=0x47。attempts/matches 16→24、mismatch=0、timeouts=0、exception/CFSR/HFSR=0。SPI接続とデバイス識別成功。
- 現在のFlashはIMU識別専用。AMT102診断から切替済み、加速度/角速度・軸方向・割り込み・精度・CANは未評価。次はIMU測定初期化と静止/傾斜/回転データを確認し、AMT102入力固定の調査も継続。
- ログ: imu-build.log、imu-flash.log、imu-identity.log（firmware/build/bringup-2026-11-02）。
- 仕様資料: https://product.tdk.com/system/files/dam/doc/product/sensor/mortion-inertial/imu/data_sheet/ds-000347-icm-42688-p-v1.6.pdf

### AMT102＋IMU同時診断

- odom_diag_f405ターゲットを追加。AMT102の既存処理＋IMU識別を500ms間隔で併用。imu_f405の初期化/ポーリングを共用関数へ分離。単独ターゲットもビルド成功。リンク診断領域はAMT=0x20000000/64byte、IMU=0x20000040/48byte、bss終端=0x20000070をnmで検証。
- build.ps1・diff check成功。1836byteをwrite/verify/reset成功。BIN SHA256 07B3DCC8A1BDB189F41E20C9EAA5F9AB8A2C23CE2092A4AE5A1DF789CFD9E91A。現在のFlashはこの同時診断。
- 約30秒監視: uptime9265→38611ms、fault/CFSR/HFSR=0。IMU matches19→78、WHO_AM_I=0x47、不一致/タイムアウト0。複数wordのライブ読取は同時スナップショットではない。
- J4/J6は大きく正負変化、終盤J4=15254、J6=4861で一定。J5は積算0/1のみ、changes0→5、ABは1/3（観測時A=High固定）。入力の変化は検出したが、操作との対応・1回転count・ノイズ・方向・J5動作は未確定。ユーザーがJ5も回したか確認待ち。
- RUN約1Hz、COMM=カウント変化から200ms点灯、ERR=IMU識別不一致/通信失敗またはCPU例外。同時診断は手回し用、SPIタイムアウトでポーリング周期が延び得るため最大速度/周期精度評価には使用しない。IMUは識別のみで加速度/角速度未読取。
- ログ: combined-build.log、combined-flash.log、combined-handturn.log。

### 左・進行方向に平行な測定輪の前進回転

- ユーザーが「ユニット左、進行方向に平行、前進方向に回す」と指定。25sampleでJ6積算0x65BE→0x49A16が全サンプル単調増加。今回の操作との対応から左縦輪=J6/TIM4、前進=正を暫定対応として記録（1回転量・逆転照合未了）。
- J4も0x3B7D〜0x3BB0の範囲で揺れ、changes13435→16038。J5は1→0の1count変化。非操作輪が実際に静止していたか未確認。振動/機械的連動/入力ノイズ等は切り分け前で、全入力正常とは判定しない。
- IMU識別一致306→355、不一致/タイムアウト0、CPU fault=0。
- 次: 全輪を止めた時の安定性、右縦輪/横輪の端子対応と符号、各1回転のcountを順に確認。ログleft-forward.log。

### 右端の前進回転・初回

- ユーザーが大きく変化したJ6を左端前進として了承。現物対応は左端縦輪=J6、前進=正として記録。小振幅揺れは別の未解決事項として保持。
- 続けて右端前進を25sample監視。J4積算0x3CDC→0x3BF7（-229）、J5 1→0、J6 0x5D531→0x5D546（+21）。J4は減少傾向だが前回左のような大きな連続変化はなく、右端=J4/前進負は候補に留める。監視中の操作確認・再試験が必要。
- CPU fault=0、IMU ID47、不一致/timeout0。ログright-forward.log。ファーム変更なし。

### 右端再監視・J5で大きな負方向変化

- J6への差替えを提案後、ユーザー「どう？」を受け20sample監視。ただし実際に差替えたかは未確認（起動カウンタは前回から継続）。
- 今回大きく動いたのはJ5/TIM3: signed積算0xFFFFF15E→0xFFF67F66、全sampleで減少。J4/J6は小振幅変化のみ。右端を前進回転した場合、現接続は右端=J5・前進=負と対応する。
- IMU ID47、mismatch/timeout0、CPU fault0。配線差替えの有無と操作方向を確認して最終対応を確定する。J5入力固定の前回結果から回復した原因は未確定。
- ログright-swap-check.log（名前は提案した試験由来で、差替え実施の証明ではない）。

### 三輪の物理対応・符号確認

- ユーザーが右端試験でケーブルは差し替えていないと明示。右端縦輪=J5/TIM3、前進=raw負を確認。前回の右端=J4候補は撤回。
- 続けて接線方向の輪を右旋回相当方向に操作。25sampleでJ4積算0x2BDBE→0xB541Eが全sample単調増加。接線方向輪=J4/TIM2、ユーザー指定の右回転=raw正と対応。
- 現物マッピング: 左端縦輪J6/前進正、右端縦輪J5/前進負、接線方向輪J4/右旋回相当正。前進正へ揃える場合は左+raw、右-raw。接線輪の車体座標符号・幾何配置・旋回半径は別途確定し、raw符号だけでyaw算出しない。
- IMU ID47、不一致/timeout0、CPU fault0。J5/J6にも小振幅変化あり、静止/振動/配線ノイズの切り分け、1回転count・距離換算は未了。回転方向対応の確認と精度合格は区別する。
- ログtangent-right-turn.log。実装符号・オドメトリ計算コードの変更なし、同時診断ファーム継続。

### CAN短時間試験の準備（USBドライバ待ち）

- ユーザーがUSB-CAN/ODOM接続済みと回答。gs_usb VID1D50/PID606F SN003800394633500E20303035を認識したが、Interface0はCode28（ドライバなし）。Interface1にもCode28あり、対象はCAN Interface0のみ。
- Zadig2.9.788、uv0.13.6導入。firmware/build/can-hostにPython3.12.16、python-can4.6.1/gs-usb0.3.1/libusb-package1.0.30.0等を準備。
- Zadig画面操作が反映されず、ユーザーへcanable2 gs_usb Interface0（1D50/606F/00）にWinUSBをInstall Driverする手順を案内。導入完了未確認。
- 現在のFlashを既存can_f405.hexへ変更、write/verify/reset成功。SRAM magic F405CA01、phase3、fault0、loopbackOK1、HSEready1。内部CANと8MHz水晶・通常モード移行成功。外部通信の合格ではない。
- 次: WinUSB確認後、firmware/build/can-host/Scripts/python.exe firmware/scripts/test-can-f405.py --count 10。0x6E4→0x6E5全payload一致、0x6E6 heartbeat、MCU tx/rx/errorを確認。USB送信echoは成功に数えない。
- 重要: 先頭サマリーの同時診断画像からCAN専用へ切替済み。CAN評価後に同時診断へ戻すか明記する。ログcan-flash.log/can-before.log。外部CAN試験はまだ実施していない。

### 2026-11-02 CAN外部最小試験合格・同時診断へ復帰

- ユーザーがWinUSB導入完了を報告、canable2 gs_usb Interface0はStatus OKに復帰。Classic CAN 1Mbpsでtest-can-f405.py --count 10成功。
- PC結果: sent10、matchedReplies10（0x6E4→0x6E5全8byte一致）、heartbeat10（0x6E6）、errorFrames0。USB自身のtx echo10は合格判定から除外。
- 基板の事後確認: phase3/fault0/loopback1/HSE1、TXOK20、RX10、FIFO overrun0、echo drop0。TXFAIL100、ESR0x00840033（TEC132/REC0/LEC3=ACK error、warning/passive）も記録。ドライバ待ちとUSB-CAN停止後も1Hz送信が続いた区間を含む事後値であり、対向停止時ACK不在と整合する。試験中MCUエラー増加0の証明はしていない。短時間双方向通信合格、長時間/高負荷/再起動再現性は未評価。
- USB-CANはホスト試験finallyでstop。その後odom_diag_f405.hexへ戻しwrite/verify/reset成功。AMT magicF405A102、IMU magicF4051C4D/ID47、fault0、uptime1383→2393msで復帰実行を確認。現在はエンコーダ＋IMU識別診断でCAN送信しない。
- ログcan-host-test.log/can-after.log/restore-combined.log/restore-execution.log。CAN画像/ソース/ホスト試験コードもoutput/bringup/odometry-2026-11-02へ保存。

## 2026-11-02 駆動基板の初回SWD・RUN点滅試験

- ODOMから駆動基板へ移行。ユーザーが接続済みと回答。C620/モーター/AMT22/USB-CANの個別接続状態は回答が包括的だったため未確定。
- doctorでツール/ドライバ正常。STLINK SN001C00363033511735393935、probe stm32g4x成功、VTref3.264〜3.266V。DBGMCU IDCODE20036469（G47/G48系）、Flash512KiB/dual-bank/RDP0。
- 全Flash524288byteを退避、全byteFFを確認。PCBのPA5=LED_RUNを照合。build.ps1成功、既存blink.hexをwrite/verify/reset成功。CAN/SPI/モーター出力なし、HSI16MHz、RUN 200ms ON/800ms OFF。
- blink.bin SHA256 7F9CCFB5409B8710E1D7B93AD10496ACEA14DBBA01099B1BD56EC35DA51DE2E7。nmでmilliseconds=0x20000000を確認し、実機RAM370→1908ms進行を観測。ユーザーもRUN点滅を確認。
- WFI中のSWD周辺読出しはGPIO ODRが直前のRAMカウンタ相当になる不自然な値を返したため、その値をGPIO状態の証拠にはしない。短時間halt時MODER=ABFFF7FF（PA5出力）、ODR0、CFSR/HFSR0、PC0800022E、resume済み。
- 現在駆動基板にはblink診断を書込済み。ODOM基板の保存済み画像と区別。次: 実装済み周辺/接続を確認し、AMT22、DIP/電源監視、中央CAN/C620 CANを段階試験。本番mainはUNIT_ID固定等V2対応未了で、そのまま書き込まない。
- ログfirmware/build/unit-bringup-2026-11-02/、退避output/bringup/unit-2026-11-02/。

### 駆動基板：AMT22・中央CAN・C620受信診断

- ユーザーが全接続、C620は給電中、初回AMT22監視時は軸を回していないと回答。C620各IDは未回答。
- 独立unit_diag_g474を追加。既存AMT22/FDCAN/clock/GPIOを使用し、本番main/制御/c620電流指令コードはリンクしない。送信先は中央CANのみ、0x6E4→0x6E5 echoと要求後2秒間の0x6E6 heartbeat。C620バスは受信/ACKのみ。HSI16MHz、両バスClassic1Mbps（本番中央CAN FDではない）。
- build.ps1成功（既存system_stm32g4xx.oのGNU-stackリンカ警告あり）。2752byte、write/verify/reset成功。BIN SHA256 FCA8521C153C67BBD7857F42694CB4D7A938BC610C79B86F2CC881200E51F5DC。unit_diagnostic=0x20000000、milliseconds=0x20000100をnm確認。
- AMT22: 初回位置4044（raw FF30）、正常3233回以上、parity/転送失敗0。ユーザーへ手回し依頼後、位置2997〜2998へ変化、正常5228回時点でもエラー0。継続回転/全周/絶対角校正は未評価。
- 中央CAN: 10/10全payload返信一致、heartbeat11、PC error frame0、USB TX echo10は除外。基板central RX/echo queued各10。監視中両CAN ECR0。
- C620: 0x201のみ、ID mask01、数万フレーム継続受信。角度4184〜4203、rpm0、温度27〜29℃の観測。2台が別IDで見えることは未確認。約1〜2kframe/sの変動あり、ID重複か片側未通信かは断定しない。各C620のID設定/給電/配線を次に確認。
- ホスト停止後のheartbeat再送を残さないため基板を一度reset run。要求を受けるまで中央CAN送信しない状態へ戻し、再度magic/init3/fault0/AMT正常を確認。その後センサ監視を継続。
- 現在Flashはunit_diag_g474.hex（RUN点滅、AMT22と両CAN診断）。モーター駆動指令は送っていない。DIP/5V ADC/HSE/中央FD/駆動制御は未評価。
- ログdiag-build.log/diag-flash.log/diag-baseline.log/central-can-test.log/diag-handturn.log/diag-reset-idle.log/amt22-motion.log。output/bringup/unit-2026-11-02に画像/ソース/ログを保存。

### C620 ID修正後：ID1・ID2の独立受信確認

- ユーザーID修正後、ID1(0x201)受信数169553→173636、ID2(0x202)22395→26488と両方約1kHzで継続増加を確認。両方rpm0、温度27℃、ローター角4184/4196。C620 ECR0、CPU fault0、AMT正常11899回/エラー0。
- 累積seen maskは07でID3の履歴もあったため全8IDを追読。ID1 0x2C932→0x2CDF4、ID2 0x8A7D→0x8F43、ID3は0x5046で固定、ID4〜8は0。現在増加するのはID1・ID2のみ。ID3の過去履歴を現在の3台接続とは扱わない。
- ID1しか見えなかった前段階の未確認事項は、今回の独立受信で解消。ID重複が完全にないことの個体別切断試験やモーター駆動は未実施。診断ファーム/配線変更なし。
- ログc620-id-corrected.log、c620-all-ids.logを保存。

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

## 2026-11-04 LEDステータスv1 書込み・CANable確認

- ユーザー提示「春ロボ2027 LEDステータス表示v0.3」を優先。既存コンタクタ上流のLED専用保護付き給電を維持。非常停止は赤2連点滅、通信断は最終追加指定により橙の奇数/偶数区画交互点灯（各500ms）。仕様/CAN byte配置/競合処理はdocs/communication/LED_STATUS_V1.md。
- led_status_f303を追加。共通led_status core（host/MCU共用）＋platform adapter、HSE8→PLL64MHz/APB1 32MHz、Classic CAN1Mbps、TIM3/DMA 800kbps/40fps。19表示と6校正対象、イベント重複拒否/割込破棄、500ms state timeout、ESTOP保持、新接続後の明示STATEで復帰。暫定9区画/64区画送信、RGB合計64上限。
- 最新FW=0.1.0-dev.2、purpose=bench、protocol=led-bench/1、build tag=5ca4715f。boot64/運転epochとの本番v2統合、実電池計測連携、watchdogは未実装。現物区画数は未確定。製造ハード版unknown。
- doctor→F303 ID0x438/64KiB確認→全Flash退避→dev.1 write/verify→SRAM marker/描画進行→CANable全19表示・重複拒否・timeout/ESTOP保持・再接続PASS。ユーザーが両端→中央を確認後に奇数/偶数交互へ変更希望、dev.2を別成果物としてbuild/write/verifyし、再度19表示と再接続PASS。dev.2 Flash4504B/RAM3968B、IDENT=5f71a45c00010001で一致。
- CANable errorFrames=0（両版試験中）。dev.1のCANable stop後はSRAM TXFAIL4/TEC40/LEC=ACK error、無対向でlease失効までの送信によるもの。全時間帯エラー0とは主張しない。FIFO overrun0、MCU fault0、試験送信終了後は通信断表示。
- ユーザーがdev.2交互表示を目視採用。「0.04A」と報告。今回表示条件の実測報告で計器/測定点/供給電圧は未記録。全白最大・他表示・増設時の消費へ転用しない。
- hostテスト: 優先度/イベント/重複/不正値/timeout境界/ESTOP保持/時刻wrap/全19描画の途中版PASS。最終boot待ちtimeoutラッチと奇数偶数描画の追加testはWindowsアプリケーション制御がnative exe起動を拒否し未実行。回避操作なし。全ARM build成功、Python構文検査成功。実機結果とhost未実施を分離。
- 成果物: output/firmware/releases/led-v1-0.1.0-dev.1 と dev.2。ELF/HEX/BIN/MAP、source snapshot/hash、config/hash、manifest、CHANGELOG、validation.json、公開可能な試験ログ。ELF/MAPにローカルbuild pathが含まれ得るため公開配布前の除去は別作業。既存診断ターゲットと旧artifactは維持。
- 個体・旧Flash・SWDログ・deployment JSONL: .local/firmware/deployments/led-v1-2026-11-04/（Git除外）。current=dev.2。中央/駆動/ODOMへの書込みなし。
- 次: 全表示の見え方/物理上下・正確な区画数を確認、電池情報供給元と閾値/残量テーブルの実測設定、中央本番v2との接続。独立Claude読取レビューは依頼済み、結果は追記する。
- 独立Claudeレビュー追記: 600秒でタイムアウト、wrapperがプロセスツリーを停止。完了レビュー結果なし・再送なし。ログはユーザー側Claude bridge runsに保存。Codexによるソース照合/ARM build/実機CANable検証は上記の通りで、独立レビュー済みとは扱わない。

## 2026-11-04 LED v1 dev.3 末端の点灯範囲を拡張
- ユーザーが末端未点灯を指摘し「もう2,3ブロック分」を希望。点灯対象を9→12区画へ増加。波形送信64区画、橙の奇数偶数交互/各500ms、RGB合計64上限を維持。正確な現物区画数は未確定。
- FW0.1.0-dev.3/profile revision2/build tag c75fd0b2、Flash4564B/RAM3968B。packageの設定値はheaderから抽出しmanifest/configと揃える。dev.1/dev.2は保存。
- doctor正常、SWD MCU0x438/64KiB確認、release HEX hash照合、write/verify成功。SRAM marker4c535631、ms2392→2593、frames95→103、fault0、active11、build tag一致。CANプロトコル変更なし、全19状態のCANable再試験は今回は実施せず前版結果を維持。native host testは前回Windows制限のため再実行なし。
- 成果物output/firmware/releases/led-v1-0.1.0-dev.3/、個体ログ/追記deploymentは.local/firmware/deployments/led-v1-2026-11-04/。current Flash=dev.3、通信断の交互点灯中。末端まで点灯するかユーザー目視確認待ち。
- 目視確認追記: ユーザーが「ついた」と末端まで点灯したことを確認。12区画をこの600mmテープの運用設定として採用。正確な物理区画総数を数えたという意味ではなく、末端到達を確認済み。dev.3 validation/manifestへ追記、バイナリ・config hashは維持。

## 2026-11-04 ODOM推定ファームの準備・最大分解能採用
- ユーザー希望: 設計値を供給し、3輪オムニの回転から位置/姿勢/速度の推定結果を出力するまで進める。手で輪を操作できないため、既存方向確認を引継ぎ、模擬入力と通信試験を主体に自律的に進める。今回の「自走」は作業進行の要望でありロボットの無人実走指示とは扱わない。
- 既存の物理対応: 左縦J6は前進＋、右縦J5は前進−、接線J4は右旋回相当＋。回転方向の再確認をユーザーへ要求しない。
- 分解能はユーザー指定で最大2048 PPRを採用。メーカーAMT102-V製品ページ https://www.sameskydevices.com/product/motion-and-control/rotary-encoders/incremental/modular/amt102-v で最大値確認。TIMのx4でエンコーダ軸8192count/rev。AMT102本体DIPの現在設定と1回転実測は未確認、ソフトから変更可能とは扱わない。輪への減速比が1:1以外なら別途換算。
- 次: ユーザーからオムニ径/配置寸法/減速比を受領し、既存診断と分離した共通推定coreとCAN出力を実装。現在はdocsへ方針反映のみ、ODOMへの書込みなし。

## 2026-11-04 ODOM設計寸法受領
- ホイール径58mm。設計座標+Y前/+X左、左J6=(+80,+193)mm、右J5=(-80,+193)mm、両輪の軸はXと平行、前後Y方向を測定。左右間隔160mm。途中のX±100はユーザー訂正で撤回。
- 中央J4はYと平行な軸、左右X方向を測定、Y=+200mm。X=0は中央という説明からの仮置きで未確認。
- 正本の寸法記録: docs/control/ODOMETRY_GEOMETRY.md。制御座標+X前/+Y左との変換を明記。回転比/IMU方向は未受領。IMU位置は輪＋ジャイロ初版では必須にせず、加速度を中心の並進推定へ使う段階で必要。
- ファーム変更/ODOM書込みなし。既存の方向確認を引継いで推定coreを準備する。
- IMU方向の追加申告: 取付基準に対しX逆/Y同方向/Z逆（Y軸まわり180°）。同じ基準へ揃えるgyro/accel変換は(-x,+y,-z)として寸法記録に保存。設計座標から制御座標への変換とは分離し、設計Zの正方向が未明示のためyaw符号の最終確定/実データ照合は未実施。

## 2026-11-04 ODOM推定・CAN出力 v1書込み成功（最新）
- ユーザーの設計値と前回方向確認を引継ぎ、左J6=(設計X+80,Y+193)、右J5=(-80,+193)、横J4=(0,+200)mm、径58mm、直結1:1、2048PPR×4を採用。車軸は左右輪X平行/中央輪Y平行。制御座標+X前/+Y左へ変換、Δyaw=(R-L)/160、Δx=(L+R)/2、Δy=T-200Δyaw、SE(2)積分。輪軸前方193mmは前後輪の観測式には現れない。
- 共通core=src/odometry.c、共通codec=src/protocol/sensor_codec.c、F405 adapter=src/platform/odom_f405.c、app=src/odom_main.c。既存odom_diag/can_f405は保存。最終target odom_state_f405、FW0.1.0-dev.3、build tag ac71d16c、Flash12448B/RAM928B。画像はsector0の16KiB内、sector11はboot journal専用。
- doctorとSWD ID0x413/Flash1024KiB、旧Flash全1MiB退避を実施。dev.1/2/3を個別manifest/source/config/artifact hash付きで保存し各write/verify/marker/ID一致を確認。現在Flash=dev.3。MCU起動自己testは全版0=PASS（前進/後退/横移動/純旋回/円弧/異常count/異常周期、CRC referenceと分割/padding）。native host testは前回Windows制限のため実施せず、基板上の共通code自己testを使用。独立レビュー未実施。
- dev.1はHSE8MHz。配信時の最大取得間隔3877usを観測したためdev.2/3はHSE8→PLL48MHz、APB1=24MHz、CAN BRP3/8TQ/75%、SPI750kHzへ変更。最終10秒観測max1376us、積算拒否0。
- CANはv2 32byte header+payload+CRC/5byte断片。0x304 pose100Hz、0x314 raw IMU50Hz、0x324 health10Hz、0x344 raw counts10Hz、0x354 ODOM_QUALITY kind6/24byte10Hzを追加。schema11layout/16bus-IDのbounds/overlap/衝突検査PASS。HELLO/本番購読との統合は未実装、bench0x6B4 OD2要求で500ms lease、0x6C4 IDENT。これは本番運転許可の経路ではない。
- dev.3 CANable10秒: pose999/IMU499/health100/raw100/quality100、CRC/形式/CANerror/連番gap=0、IDENT6cd171ac02014700一致、validity63。静止pose範囲x/y0.0mm・yaw0.0deg、raw3輪カウント0。dev.2ではyaw最大0.008degの微小変化あり。静止観測であり動的精度/有効径/実PPR/滑りの合格ではない。
- ICM WHO_AM_I47、実gyro/accel/tempを読取。加速度Z約-9.7m/s²、取付のZ下向きと整合。IMU_SAMPLE frame1はセンサー固有軸、3軸機体変換/重力除去なし。ジャイロyaw補助診断は-gz。静止100samples/約2秒条件付きbias約0.0047rad/sを取得。poseへは融合せずGYRO_USED0、nominal/degradedを明示。設計説明の+X左/+Y前/+Z上は右手系でないため、XY入替を3D回転とみなさず取付図の照合は今後。
- 品質: 500〜5000us外/AMT102最大7500rpm相当超過を積算拒否しpose invalid/faultラッチ。gyroとの旋回差0.8rad/s超200msは不整合疑い、浮き/滑り確定ではない。全輪停止だけで浮き判定しない。中央輪だけの浮き等は検出保証なし。実機閾値/機体速度上限との比較は未調整。
- 永続boot IDはsector11へ16byte record追記、自動eraseなし。旧Flashでsector11全FFを確認して開始、boot1→2（reflash）→3（reset）→4（最終reflash）を確認。満杯/書込失敗は送信不開始、全Flasherase時の履歴管理は別。power-cut故障注入は未実施。
- dev.2のCANable停止後にlease残期間中TXFAIL1076/TEC128を観測。dev.3で最初の送信失敗から購読/queue失効へ修正。停止後TXFAIL1、その後counter不変/lease inactiveを確認。試験中エラー0と対向終了時ACK失敗1を区別する。FIFO overrun0、MCU fault0。
- 保存: output/firmware/releases/odom-0.1.0-dev.{1,2,3}/（manifest/source snapshot/config/hash/artifacts/validation/CANログ）。個体・旧Flash・SWD/deploy履歴=.local/firmware/deployments/odom-v1-2026-11-04/。中央/駆動/LEDへの書込みなし。CANableはfinally stop、F405は推定/IMU取得継続・購読待ち。
- 次: 中央CAN1→USB/WebUI受信へ接続、取付軸の3D最終照合、実PPR/有効径/走行精度の実測、閾値設定とIMU融合。ホイール手操作を今回の完了条件にしない。
Static trial interrupted on user request (not level); awaiting repositioning.

## 2026-11-04 ODOM 60秒静止試験（傾斜姿勢）
- ユーザー承認で水平でない姿勢のまま60秒取得。モーター指令なし。途中の水平確認で一度中断、再開初回は旧USBバッファ混入でcaptureに78秒gapがあり除外。test-odom-state.pyへ購読前650msのdrainを追加し取り直し。ファームはdev.3のまま。
- 有効記録IMU59.981s、pose5997/IMU2999/health・raw・quality各600件。CRC/CAN/連番gap0、最大IMU間隔20.053ms。J4/J5/J6 count変化全0、pose x/y/yaw変化全0、invalid/health error0。
- gyro sensor平均(deg/s): x -0.043877、y -0.424182、z -0.281377。body yaw=-gz平均0.281377deg/s、既存起動bias0.267342deg/sとの差を積分すると+0.841947deg/約60秒。これはgyro単独の診断で、wheel poseには融合しない。前半/後半yaw平均0.281878/0.280876deg/s。
- 温度平均24.73℃、24.41〜25.03℃。加速度大きさ平均9.73350m/s²、見かけ傾き約3.12°。水平加速度校正には使用しない。
- 公開可能な要約はoutput/firmware/tests/odom-static-*/REPORT.md / analysis.json / transport-summary.json。生ログと除外理由は.local/firmware/tests/。今回平均のgyro bias候補は.local/firmware/config/*-gyro-bias-candidate.jsonへ未適用で保存。同一記録の平均差引きを独立検証済みとは扱わない。
- 次: ウォームアップ後のゼロ点再取得と別の記録で残留ドリフト評価。wheel/gyro融合は誤差特性を測ってから。FW書込み/既存補正値更新なし、CANable finally stop済み。

## 2026-11-04 暖機後の再ゼロ点取得・独立60秒評価
- ユーザー「すすめて」で実施。F405のID/build ac71d16c確認後reset run、boot4→5。温まった状態で既存約2秒/100sampleの自動gyro bias取得、wheel原点0へ。FW書換えなし、動力指令なし。
- 新しいbody yaw bias=0.276509deg/s（RAMのgyro診断へ適用、wheel poseには融合なし）。取得sampleと分離した59.979868秒の評価で残留gyro yaw積分+0.426422deg。前回+0.841947degから今回観測では49.35%減。
- 位置/向き/3輪count変化0。pose5996/IMU2999/health・raw・quality各600件、CRC/CAN/連番gap0、invalid/health error0。前半/後半のbody yaw平均0.283588/0.283603deg/s。
- 温度平均24.306℃、24.06〜24.61℃。前回平均24.73℃と異なる条件であり、暖機効果だけに因果を限定しない。2秒取得の推定ばらつき等が考えられるが残留偏りの原因未確定。
- 記録=.local/firmware/tests/odom-warm-zero-*/、公開要約=output/firmware/tests/odom-warm-zero-*/REPORT.md / comparison.json。次は長めのbias取得窓（例20秒）と別記録での検証を候補とする。今回は取得窓変更/gyro融合/永続bias保存は未実施。CANable停止、F405は既存dev.3で購読待ち。

## 2026-11-04 温度/gyro記録を外乱混入疑いで中断
- ユーザーからキーボード操作や机/機体への接触の動きも測っている可能性を指摘。180秒の自然温度/gyro記録を停止し、.local/firmware/tests/odom-temp-*/EXCLUDED.txtへ外乱混入疑いを記録。ゼロ点校正対象から除外し、補正値の算出/適用なし。F405ファームとRAM biasは変更なし、CANable停止。
- 同じ机の振動/接触は実運動としてIMUへ入り得る。前回の0.84/0.43deg/分も完全な機械静止を独立確認した値ではないため、純粋な温度ドリフトと断定しない。取付支持と接触条件を揃えた記録で再評価が必要。

## 2026-11-04 支持台を離して180秒のgyro/温度観測
- ユーザーがキーボード操作の机から支持台を離したと申告。10秒hands-off待ち、180秒取得。完全な機械分離の独立測定ではない。FW dev.3/build ac71d16c、boot5、reset/書換え/モーター指令なし。
- 有効IMU179.959439s、pose17987/IMU8993/health・raw・quality各1799。CRC/CAN/連番gap0、invalid/health error0、maxIMU間隔20.058ms。J4/J5/J6 count変化全0、pose変化全0（既存原点からの値はx0/y0.1mm/yaw-0.016degで一定）。
- 最初20秒でbody yaw bias候補0.285820deg/sを求め固定。非重複の20〜80sで残留+0.044631deg/59.981783s（0.044645deg/分）、80〜140sで+0.040332deg/59.982099s（0.040344deg/分）、140〜180sで+0.017437deg/39.949256s（0.026188deg/分）。すべて輪count変動0。同一session内の別区間評価であり別起動/別温度の検証ではない。
- 同じ20〜80sを既存2秒bias0.276509deg/sで計算した値は0.603278deg/分。今回20秒平均候補で残留が小さくなった。FWへ候補は未適用、wheel poseにもgyro融合なし。
- 温度瞬時24.06〜24.74℃だが20秒平均の変化幅は0.047586℃のみ（平均24.389〜24.436℃）。瞬時温度ばらつきと区別。自然温度の範囲が小さく温度補正モデルは同定/適用しない。
- 以前の0.84/0.43deg/分にはキーボード/机/接触の外乱が混ざった可能性があるため、純粋な温度ドリフトの基準にはしない。外乱疑いの途中180秒試行はEXCLUDEDとして保持。
- 保存: output/firmware/tests/odom-isolated-*/REPORT.md, temperature-analysis.json, temperature-windows.csv, static-analysis.json, transport-summary.json。生ログ/条件=.local/firmware/tests/odom-isolated-*/、未適用bias候補=.local/firmware/config/*-20s-bias-candidate.json。解析tool analyze-odom-temperature.py追加、購読toolの最大記録時間600秒へ拡張。FW成果物不変。
- 次: 20秒静止平均をFWのゼロ点取得へ採用する場合は版を上げて実装/別起動で検証。温度補正にはより広い安定温度範囲のデータが必要。今回CANable finally stop、F405 dev.3購読待ち。
## 2026-11-04 駆動G474 初版監視・原点保存 / CANable FD化
- 駆動基板unit1へ `drive_commission_g474` FW `0.1.0-dev.1`（build `7a2e51ac`）をSWD書込み・照合、MCU上selftest/fault=0。事前に全Flash退避。仕様入口は `docs/communication/DRIVE_COMMISSION_V1.md`。
- 中央向けは本番と同じCAN FD nominal1Mbps/data2Mbps/BRS。DRIVE_STATE_V2 64byte約200Hz、診断約20Hz。監視3秒・原点保存3秒・再起動後3秒で連番欠落/復号エラー0。原点をジグ固定中に1回保存、再起動後の角度0・CRC/sequence保持を確認。二重COMMITで追記なし、古いbootのARM/COMMITと未ARM COMMITを拒否。
- 今回は出力禁止の立上げ版。C620向け送信を禁止し、本番boot/epoch handshake、軌道追従、局所制御との統合は未実装。試験中はC620の新鮮なfeedbackがあり両motor rotor RPM=0（電装は給電されていた）。実運動/角度符号/精度は未検証。
- CANableを公式canable2-fw b158aa7のFD対応CDC/slcanへ更新。旧128KiB退避、新25296byte全読戻し一致。出力禁止G474診断を相手に8/12/16/20/24/32/48/64byte各10回、80/80 FD/BRS/内容一致。最大負荷試験は未実施。旧gs_usb向けLED/ODOMホストtoolはslcan backend対応が別途必要。
- 成果物: `output/firmware/releases/drive-commission-0.1.0-dev.1/` と `canable2-slcan-fd-b158aa7/`。manifest・source/config/artifact hash・validation保存。個体の原点値/識別情報/書込み履歴/生ログ/退避Flashは `.local/firmware/deployments/` に分離。
- ユーザーがジグを外すと申告。モーター用電源を切って取り外すよう案内済み。取り外し完了は未確認。現FWは取り外し/通信復帰で自動始動しない。次は取り外し後の角度・速度符号確認と本番運転契約/制御core統合。運転試験は未実施。

## 2026-11-04 駆動の有限パルス試験版を準備（動作試験前）
- ユーザー「動作までいこか」。ジグ取外し済み・浮かせて安定支持・回転部周囲クリア・非常停止へ即アクセス可能を明示確認。旧監視版の3秒再取得で599状態/欠落0/復号error0、角度0、両rotor0rpmを確認。
- 独立bench target `drive_jog_g474` FW0.1.0-dev.1/build bd434de6を追加。最大raw1000/300ms、1起動1回、boot＋直近heartbeat sequence照合、150ms lease、AMT10ms/C62020ms、60℃未満、rotor760rpm/角度114countガード、停止ラッチ、IWDG公称100ms。core自己testはMCUで0=PASS。仕様 `docs/communication/DRIVE_JOG_V1.md`。本番RUN/軌道/閉ループ制御とは未統合。
- 全Flash524288byte退避→SWD MCU0x469/512KiB/DBANK確認→release hash確認→write/verify→marker444a4f31/tag一致/fault0/selftest0/boot3確認。原点Flash全2KiBは退避と完全一致。4秒出力ゼロ監視799状態/欠落0/CANerror0、両rotor最終0。購読停止後は対向ACK失敗検知でreason8/used1にラッチ、再試験は明示resetが必要。
- 現Flashは上記jog版、C620ゼロ指令継続。非ゼロSTARTはまだ送信なし。Claude読取り独立レビュー待ち。成果物 `output/firmware/releases/drive-jog-0.1.0-dev.1/`、作業ログ/旧Flash `.local/firmware/tests/drive-motion-2026-11-04/`。次はレビュー確認後、小電流wheel/steer有限パルス。

## 2026-11-04 駆動の閉ループ動作確認まで到達（最新）
- ユーザーが前回の浮かせた試験の再利用を指示。初動をraw電流からやり直した手順は遠回りだったため終了し、**7月31日のunit_controller.cを変更せず**、main.cの既定initializerを`config/unit_control_defaults.c`へそのまま抽出して両appで共有。Git HEADの元initializerとの全文一致を検証（29field、値/式/コメント不変）。Flash既定のsteer60rpm/600rpm/s、current4000raw、PI120/50・30/20、I1200、LPF2ms/observer50ms等。GUI/RAMの300rpm/4500raw候補と区別。
- 新target `drive_closed_g474`、FW0.1.0-dev.1/build **aacc66b0**、Flash12700B/RAM700B。G474自作基板・FD1M/2M/BRSへadapter接続、rotorRPM/19で同一coreへ渡す。START0x661はboot/heartbeat照合32byteの有限目標、最後1秒wheel0へ減速、steer目標保持。150ms lease/IWDG/STOPは維持。本番epoch/中央3輪運転は未統合。
- 全Flash退避→release hash→SWDwrite/verify→marker44434c31/tag一致/fault0/selftest0、boot6→7確認。MCU自己testで相対目標初期化、電流上限、期限/時計wrap、重複/異常ラッチを検証。native host testは従来Windows制限のため未実施。全ARM build成功（旧UART設定の未使用関数とGNU-stack警告）。追加closed adapterの独立Claudeレビューは実行中で結果待ち、完了扱いしない。
- **wheel30rpm指令4秒**: 状態1202/diag301、欠落/CANerror0。両motorの回転を確認、最後1秒の減速後rotor両0・出力OFF。中盤平均31.498rpm、範囲-0.229〜45.397rpm（摩擦/過渡の変動を含み、速度精度合格とはしない）。steer最終保持誤差-0.352deg、指令電流per-motor最大966raw、温度最大27℃。
- **steer相対+45deg指令4秒**: -21.621→+23.466deg、目標+23.379degに対し最終+0.087deg。途中peak31.640deg、overshoot8.261deg。状態1199/diag300、欠落/CANerror0、最終rotor両0/出力OFF、最大指令1973raw、27℃。旧hostの軌道profile/FFはこの有限endpointへまだ繋いでいないので、前回の完成済み応答性能を再現済みとはしない。
- 最終SWD: fault0/AMTerror0/selftest0/max tick1ms/issued current両0/active0。原点Flash全2KiBは作業前と完全一致。CANableはfinally shutdown、購読終了後のACK失敗でreason8へラッチ（試験中CANerror0と区別）。現Flashは**closed版aacc66b0/boot7**、追加STARTでも同じ起動内で再始動しない。物理電源OFFの申告は未受領。
- raw pulse履歴: 300raw/200msは微小応答のみ。600rawではmotor2が先に回り速度guardで出力停止、coast込みsteer-21.269deg、最終両0。動作差を障害確定とはせず、既存速度PIへ戻して補正。raw pulseは以後使わない。Claude初回review完了・拒否なし。TX枠の指摘はST HALの固定3枠/CMSISのTXBCがTFQMのみ/実機TXBTO7で確認。最初のレジスタ読取りは誤baseのため除外、書込みなし、正しいFDCAN2=0x40006800で再取得。
- 成果物 `output/firmware/releases/drive-closed-0.1.0-dev.1/`（manifest/source/config/artifact hashes/evidence）。raw旧releaseは保存。個体deployment追記/currentは`.local/firmware/deployments/drive-motion-2026-11-04/`、生ログ/全Flash/校正は`.local/firmware/tests/drive-motion-2026-11-04/`。他基板への書込み/接触器操作なし。
- 次は既存host軌道profile/FFとWebUIのFD/slcan対応をつなぎ、前回と同じ操作と追従評価へ戻す。今回の「動作まで」はwheelとsteerの実回転・停止確認まで完了。接地/3輪/本番中央統合は未検証。


## 2026-11-20 中央V2の初回USB DFU書込み・読戻し試験

- Windows WinUSB/dfu-util 0.11でST ROM DFUを認識。対象の512 KiBを退避して全域空白を確認し、0x08000100に8バイト書込み。全512 KiBの読戻しが元画像＋8バイトに一致。使用した先頭2 KiBページのみ消去し、全読戻しが事前画像とSHA-256で一致。全体消去・オプションバイト変更・アプリ実行なし。
- 個体ログと試験結果はGit外 .local/firmware/tests/central-v2-dfu-2026-11-20-171536/。次は中央V2向けの出力禁止ファームでクロック設定と起動・USB通信を検証する。


## 2026-11-20 中央V2 RUN LED点滅ファーム書込み

- ユーザー申告でY201水晶は実装済み。初回起動判定には既存STM32G474 blinkターゲットを使い、回路図で中央V2のD701/R701=PA5・High点灯を照合。HSI 16 MHz、点灯200 ms/消灯800 ms。CANやコンタクタ励磁出力の初期化は含まない。
- USB DFUで空の512 KiBを確認後、Flash先頭に848バイトを書き込み、全512 KiBの読戻しが期待画像と一致。個体の証跡はGit外 .local/firmware/tests/central-v2-blink-2026-11-20-171821/。次はBOOTを放した状態でRESETし、D701の目視点滅を確認する。
- ユーザーがRESET後のRUN LED点滅を目視確認。USB DFUによる書込み、全Flash読戻し、アプリ起動の一連をPASS。今回のファームはHSI使用のためHSE発振とアプリのUSB通信は未検証。


## 2026-11-20 中央V2 CANable疎通試験の準備

- 初回はシルクCAN1（J301、FDCAN2 PB12/PB13）をCANableへ1対1で接続し、Classic CAN 1 Mbpsを確認する。電源制御は触らない診断用central_v2_can_echoを追加。ID 0x7A0の8バイト（CV2?と4バイト照合値）だけにID 0x7A1（CV2!と同値）で返信。全体DebugビルドPASS、bin 1636 B。
- DFU書込みとSLCAN確認の手順・ログは .local/firmware/tests/central-v2-can-echo-2026-11-20-172026/。中央V2の既知DFU個体とCANableがWindowsで未検出の間は書込み・CAN送信を保留。接続後に既存LED画像を照合して書込み、相互疎通を確認する。
- USBハブ経由でDFU未検出のあと、中央V2がDFU再認識。前のLEDイメージを全Flashで照合後に書込み。1636バイト版の末尾直後にROM DFUの余分な4バイトが出たため、FFパディングで1640バイト（8バイト境界）へ揃えて再書込みし全512 KiB一致。Classic CAN送受信はCANableのUSB認識待ち。
- 中央V2をUSB直挿しで再認識・CANableは別ポートのCOM13（SLCAN 16e7497-dirty）。RESET後のRUN点灯をユーザー目視確認。シルクCAN1/J301でClassic CAN 1 Mbps、0x7A0要求10件に0x7A1応答10件、4バイトの照合値一致。CAN FDとCAN2は未実施。USBハブの原因切り分けも未実施。
- CAN2/J401（FDCAN3 PA8/PA15 AF11）を診断ファームへ追加、各ポートで受けた要求に同じポートから返信。全体DebugビルドPASS、bin 1672 B。USB DFUの初回接続断後に再試行して全512 KiB読戻し一致。RESET後RUN点灯、ユーザーがJ401接続を確認。CANable COM13とClassic CAN 1 Mbpsで要求10件／照合値一致応答10件。個体証跡 .local/firmware/tests/central-v2-can2-2026-11-20-172902/。CAN1は前版でPASS、両ポート同時/FDは未試験。


## 2026-11-20 中央V2 MATEK I²C疎通試験の準備

- MATEK I2C-INA-BMを対象。J511/I2C3はPC8/PC9、J512/I2C4はPC6/PC7、各AF8・オープンドレイン。中央側GHは1=5V・2=GND・3=SCL・4=SDA。MATEK現物の信号印字とハーネスを照合し、BAT+/ESC+未接続で試験する。
- CAN診断0x7A2/0x7A3で、既定0x45（変更時0x44/0x41）からTIのメーカーID・デバイスID（0x3E/0x3F）を読めるようにした。全体DebugビルドPASS、bin 2204 B、DFU用2208 Bに揃えた。準備記録は .local/firmware/tests/central-v2-i2c-2026-11-20-173257/。配線とDFU確認後に書込み、各ポートでIDを照合する。
- DFU再認識後に中央V2へI²C診断イメージ2208 Bを書込み、全512 KiB読戻し一致。使用前に両CAN診断イメージとの一致を全域で確認した。MATEK再接続とJ511/J512の選択待ち。
- MATEKの接続先はユーザー訂正でJ512。DFU離脱後、J512のI²C ID要求はCAN応答なし。既知CANエコーも0/10で、I²C NACKや配線不良を判定できる段階ではない。MATEKを一時的に外した状態でCANベースラインを再確認する。
- ユーザーからCAN物理配線を外していたと訂正あり。0/10はCAN伝送路未接続時の結果であり、MATEKを外す切り分けは不要。MATEKはJ512に置いたままCANableをJ401に戻してからIDを読む。
- ユーザー指示でCANなしの単独J512/I2C4→RUN LED表示版を追加。1回=該当アドレスNACK、2回=TI INA228のID一致、3回=TI INA238のID一致、4回=バス・ID異常。DebugビルドPASS、実体1344 B。旧試験イメージを全Flash照合後、DFU 2208 Bを書込み、全512 KiB読戻し一致。証跡 .local/firmware/tests/central-v2-i2c-led-2026-11-20-174615/。
- RESET後、J512試験のRUNはユーザー目視で4回点滅。単独ファームの起動は確認、MATEK IDは未確認。次はMATEK電源LEDとJ512の5V/SCL/SDAを測定する。
- MATEK電源LEDは点灯（ユーザー申告）。RUN診断を細分化して再書込み・全Flash一致。1=NACK、2=INA228、3=INA238、4=SCL Low、5=SDA Low、6=両方Low、7=転送異常、8=ID不一致。証跡 .local/firmware/tests/central-v2-i2c-lines-2026-11-20-174755/。
- J512の新診断ではRUN 7回（線は開始時に両方High、転送側の異常）。SCL/SDA配線一致をユーザー確認。I²Cクロック約20 kHzに落とし、タイムアウト表示を9回へ分離。全Flash読戻し一致。低速版の目視反応待ち。証跡 .local/firmware/tests/central-v2-i2c-slow-2026-11-20-174929/。
- 約20 kHzのI2C4版はRUN 9回（転送タイムアウト）。同じPC6/PC7をオープンドレインGPIOで約16 kHz駆動する診断版へ変更、外部プルアップを使用し内部プルアップなし。DFU全Flash一致。証跡 .local/firmware/tests/central-v2-i2c-gpio-2026-11-20-175118/。
- J512 GPIO版はRUN 1回（0x45/0x44/0x41でNACK）。ArduPilot公式 AP_BattMonitor_INA2xx.cpp と照合し、0x40も追加、0x3E=0x5449と0x3F上位12 bit=0x228/0x238で照合。両GHを同じGPIO実装で確認できる版へ更新。RUN長1/長2でJ511/J512、後続短点滅で結果。DebugビルドPASS、DFU全Flash一致。証跡 .local/firmware/tests/central-v2-i2c-dual-2026-11-20-175314/。
- 両ポート版のJ512（長2＋短1）をユーザー目視確認。0x40/41/44/45の4アドレスすべてNACK。J511の同じMATEKとの比較は接続待ち。
- 2台目のMATEKをJ512へ接続した際、中央V2のLEDが消えたとユーザー報告。I²C結果は取れていない。USBを抜き、2台目を外してから中央V2単体でRUN復帰を確認する。電源保護動作かどうかは未確認。

## 2026-11-25 上半身基板の初期SWD疎通

- 上半身基板の実装後、J201側のST-LINKからSWD 1 MHzで応答確認。VTref約3.27 V、CPUID 0x410FC241、デバイスID下位12 bit 0x413、Flash 1024 KiB。書込み前に全1 MiBを読み出し、全バイトFFを確認。
- 上半身基板のRUN/COMM/ERRがPA5/PB10/PB11であることを回路資料と照合し、既存のF405用全点灯診断 blink_f405（704 B、HSI、CAN/PWM初期化なし）を使用。Debugビルド、書込み時ベリファイ、書込み後の全1 MiB読戻し照合が成功。
- リセット後にSWDでSRAM magic 0xF405B11A、秒カウンタ0→2、mask=7、fault/CFSR/HFSR=0を取得。GPIO出力ラッチは3灯分High。実LEDの目視と上位CAN J301の送受信は未確認。
- 証跡はGit外の .local/firmware/tests/upper-swd-2026-11-25-100023/ に保存。

## 2026-11-25 上半身 J502 リミット入力診断

- J502（θ MAX/CCW）は①信号・②GND。外付け10 kΩプルアップのPC1を監視し、接点閉（Low）が10 ms続くと黄COMM点灯、接点開（High）で消灯。緑RUNは常時点灯。安定した開閉の回数をSRAMに記録。CAN/PWMは初期化しない。
- upper_limit_f405（732 B）のDebugビルド成功。前回イメージを全1 MiB照合後、SWD書込み・リセット・全Flash読戻し照合に成功。起動後のPC1はHigh、接点開、COMM出力Low、fault=0。接点の手動操作とLED目視の結果待ち。
- 証跡はGit外の .local/firmware/tests/upper-j502-2026-11-25-100211/ に保存。

## 2026-11-25 上半身 J501〜J506 リミット入力診断

- PC0〜PC5で6口のNO（常開）接点を個別に監視。各入力を10 msデバウンスし、1口以上が閉じると黄COMM点灯、全口開で消灯。緑RUNは常時点灯。
- SWD診断の識別子は `LIM6`（0x20000000）。閉接点のマスクは0x20000008のbit 0〜5、閉回数は0x20000010、開回数は0x20000028からJ501〜J506順に32 bitずつ。
- Debugビルド成功（828 B）。J201側SWDで直前のJ502版を退避し、書き込み・リセット・全1 MiB読戻し照合に成功。起動後に6入力High、緑RUN出力High、黄COMM出力Low、fault=0を確認。証跡はGit外の .local/firmware/tests/upper-limits-2026-11-25-100548/ に保存。
- 約29秒間のSWD監視（110サンプル）では全入力が開で、全開閉カウンタは0。次は各コネクタを手動で押して離し、黄COMMと個別の開閉カウンタを確認する。
- 配線修正後にユーザーが反応を目視確認。SWD監視ではJ503（PC2）の開閉と黄COMM出力の切り替えを取得。J504（PC3）は監視開始前に閉9回・開9回を記録済み。J501/J502/J505/J506の開閉は未確認。証跡は同ディレクトリの `rewired-101740.log`。

## 2026-11-25 上半身 J301 CAN疎通

- J301（UPLINK）のCAN1 PA11/PA12と8 MHz HSEを照合し、既存の `can_f405` 診断ファームを使用。Debugビルド、J201側SWDでのリミット版退避、CAN版の書き込み、全1 MiB読戻し照合に成功。
- CANable COM13でClassic CAN 1 Mbps。アダプタを開いた状態でリセットし、ハートビート0x6E6、要求0x6E4への応答0x6E5を10/10件で確認。8バイト全一致、SWDでRX=10、TXエラー=0、ESR=0、fault=0。
- 実機はJ301 CAN診断版。リミット診断版と試験ログはGit外の `.local/firmware/tests/upper-j301-can-2026-11-25-101944/` に保存。J401は未試験。
- 実機試験はFPU有効化追加前のF405共通起動コードでビルドしたイメージで実施。最新mainでのDebug再ビルドは成功し、リミット版・CAN版は実機試験時よりそれぞれ24 B増加。再ビルド版の実機試験は未実施。

## 2026-11-28 制御コードの進捗確認

- やったこと: G474の単輪制御とTeensy向け3輪協調制御コアを確認。ホスト試験はG474が2件、中央が1件通過。
- 現在の状態: 中央のCAN/USB/安全I/O統合は未実装。駆動ファームのUNIT_IDは1固定。ローカルmainは手元のorigin/mainと一致。GitHubは認証・アクセスの問題で最新状態とPR一覧を確認できなかった。
- 次の作業: TeensyのI/Oを接続し、各駆動ユニットに別々のIDを割り当てて3輪浮上・接地試験へ進む。


## 2026-11-28（Isaac SimでSTM32制御コアを共用）

- やったこと: `src/main.c` の起動時ユニット設定を `include/config/unit_controller_defaults.h` へ移し、シミュレーター用ホストライブラリから同じ設定と `unit_controller.c` を使えるようにした。
- 現在の状態: NUCLEO-G474 DebugビルドをLinux Arm GCC 13.2.1で実施し、変更前後のファームBINはバイト単位で一致。ユニット制御・ステア校正のホスト試験もPASS。実機への書き込みは未実施。
- 次の作業: シミュレーターの仮想モーターと実機の電流・トルク・ステア符号を照合する。

## 2026-11-28（シミュレーターを新しいRC制御のコミットに切替）

- やったこと: シミュレーターは `6a7fdfa` の `drive_rc_configure` と上流の `unit_control_defaults.c` をホストビルドで使用するよう変更。前回のシミュレーター専用設定ヘッダーを退役し、`src/main.c` は現行mainと一致。
- 現在の状態: 上流のSTM32ホスト試験10件はPASS。実機への書き込みは行っていない。
- 次の作業: 現場ログを使ってIsaac側の電流からトルクへの換算と摩擦を照合する。

## 2026-11-29 上半身F405の先端経路生成コア

- 上半身のグリッパーリンク原点XYZを受けて、車体と非隣接可動リンクへの干渉を調べ、直接経路またはZ上限経由の経路を生成する共有Cコアを追加。同期補間用の時間計算・サンプリングAPIを用意した。
- ホストシムとF405の出力なしベンチELFをビルド。詳細USDで直接・迂回を含む4経路を照合し、既知のRレール干渉を簡略形状でも拒否。固定乱数200姿勢の照合では詳細メッシュで禁止の18姿勢をすべて拒否、簡略形状・余裕込みでさらに24姿勢を拒否した。
- 実機書込みなし。次はF405で計算サイクルを測定し、原点・軸符号、工具中心、追従誤差を確認してから通常の上半身制御と接続する。

## 2026-11-29 上半身3軸原点出しとモーターCAN制御コア

- メーカー資料からDM-S3519-1ECの出力軸角・速度とMITトルク指令、C610のローター8192カウント・rpmと電流指令を実装。速度PIと接触方向の出力制限を設けた。Z上端・R収納・θ時計回りの順で低速接触、離脱、再接近、原点取得、最終退避する。原点確定後の換算とソフト端減速APIも追加した。
- F405静的ライブラリをクロスビルド。ホストで模擬CANを通す3軸閉ループ2条件、エンコーダー折返しと速度換算、接点固着・チャタリング・両端同時押下、通信失効・異常フレーム、原点後の端方向抑止を確認。試験値を実機既定値にはしていない。
- 次はJ401の受信、実機CAN設定・極性・作動点、負荷保持を照合し、運転許可・出力停止と原点未知時の干渉条件を統合。基板書込み・通電動作は未実施。

## 2026-11-29 PhysXで上端押下中のZ荷重保持を修正

- 固定台USDの重力・慣性・伝達をモーターCAN閉ループへ接続。修正前はJ504押下状態の起動でZ支持トルクが切れ、77 msで28.39 mm落下してエンコーダー異常停止。モデルが求めた静止補償は出力軸0.625 Nm（鉛直36.81 N）。
- 接点で制限する対象を静止荷重補償を超える押し込みトルクに変更。接点が30 ms以内に安定しない場合、または確認中に退避幅を超えて動いた場合は異常停止する。F405ライブラリとホスト閉ループ回帰が通過。Z上端押下から始める同じPhysX試験で、10 msの確認中は高さを保ち、15.882秒でZ・R・θの参照を確定した。実機の負荷・スイッチ特性は未実測。
- 同じ共有コアで端近傍4.409秒、R伸長・グリッパー開35.033秒も完了。詳細車体メッシュと非隣接URDF箱の5 mm離隔条件を試験軌道で照合し、既知のRレール干渉姿勢は開始前に棄却。CAD接点と通常プランナーのθ範囲の整合は未完了。

## 2026-11-29 F405の原点座標から先端経路計画への引き渡し

- `home_drive_plan_tip` を追加。原点確定後の新規要求で3軸の帰還時刻と校正状態を確認し、オフセット適用済みの連続角を直接使う。通信失効・異常・運転域外は経路0件。通常のθソフト端はCAD接点から1°内側。
- ホストCAN閉ループ試験、両ソフト端と禁止側の逆変換、5経路・200姿勢の詳細メッシュ照合が通過。PhysXで原点出し完了から先端XYZ経路生成・照合まで確認。F405向けライブラリ・ベンチELFをビルド、実機書込みなし。次は電気作動点と実機動特性を照合する。

## 2026-11-29 低位置LiDARの衝突メッシュ・上半身進入禁止領域を更新

- CAD由来の固定4箱と可動3箱をURDF/Xacro・PhysXへ追加。現行車体の詳細形状と固定4箱からCコアの20 mm高さマップを再生成し、1,190セル中38セルを更新。可動側の詳細42箱、5 mm離隔、15 mm下方追従余裕を使用。
- Z下限・θ = −270°の全伸展をURDF、詳細CAD、ホストCコアが拒否。Z = −60 mmの同経路と従来の迂回経路は通過。既存200姿勢回帰のほか、10,125姿勢中でCAD距離5 mm未満の623姿勢を簡略URDF・ホストCの双方が拒否した。PhysXホーム姿勢と7個のコライダーを照合。
- UbuntuのCMake/Arm GCCでF405用 upper_path_bench.elf をビルド。基板未書込み・実機未検証。次は荷物・配線を含む実体の寸法と追従余裕を照合する。[シムの形状と再生成手順](../simulation/isaac_sim/README.md#低位置lidarに対応する衝突メッシュと進入禁止領域)

## 2026-11-29 上半身F405の外部障害物判定と出力なし計測ベンチ

- 車体座標の外部AABBを最大8個受ける経路・区間APIを追加。原点・帰還鮮度を確認する home_drive_plan_tip_near から利用できる。旋回柱・吸着部の追加3箱を含めた可動外形で全区間を照合。箱の不正・上限超過を拒否。既存APIは障害物なしの呼出しとして維持。
- 出力なしF405 ELFをArm GCCでビルド。DWTサイクルと1 ms SysTickの最大開始間隔を記録する。既存の直接・退避・拒否に、8箱での退避成功と最終下降区間での拒否を追加。ホストで両端が安全でも途中で拒否することを確認。上半身原点出しのCAN閉ループ回帰は2初期条件で成功。
- この端末のUSBに対象F405のSWDプローブは見えず、書込み・実機時間測定なし。次は対象を照合して計測し、通常運転クロックで実際の1 ms制御とCAN負荷を重ねた際の最大遅れを確認する。生産ファーム・実機リリースへの反映なし。

### 2026-11-30　Teensy USBモニタでF405の取得時刻を転送
dev.5のODOMへcapture_us（16桁hex）、frame_epoch、config_revisionを追加。CAN1/CAN2モニタ両環境のビルド成功。ホストで64 bit値、未受信・fresh・期限切れを確認。実機書込み前でCURRENTはdev.4。次は実USBログで配送遅延を確認する。

### 2026-11-30 キャッチャー3 mm移設の衝突モデルを再生成

現行USDとURDFに合わせて `upper_body/arm_model.inc` を再生成。ホストの `upper_arm_path` ビルド、詳細USDとの照合を含む経路テスト、上半身原点出しホスト試験は通過。基板への書込みは未実施。

