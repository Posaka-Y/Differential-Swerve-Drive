# プロジェクトの現在地

**試験・判定変更前に必読**　[試験を進めるための判断方針](docs/testing/TEST_POLICY.md)。

更新 2026-12-20。作業の入口は [AGENTS.md](AGENTS.md)、詳しい資料は [文書索引](docs/PROJECT_DOCUMENT_INDEX.md)。

| 分野 | 現状と次の作業 |
|---|---|
| 駆動制御の再開点 | 12/20、作業版 `0f66795`。実機は駆動A `88922300` ×3、中央 `91fa9b2e`。最終記録は出力OFF、24 V物理隔離の再確認は未取得。C `bbd6fe80` は未配備、D/E/Fはホスト限定、D＋Cは未実装。[Dの反証](output/sim-review/stop-d-20261220/README.md)で新規再回転なし、再発進遅れの一貫した偏りなし。ID3は未解消。D以降のSILは打ち切り、**実機優先**。次は現行Aの[複数条件・1励磁往復](docs/testing/V3_MULTI_TRIAL.md)（R1保持なし、mini PC配備済み）。hold は3本とも未完走・出力OFF（3往復、発進前、1往復目で中止）。走行した2本の再回転12件中10件がID1の操舵側。次はID1の操舵の重さ・ガタを無励磁で点検し、候補Dの隔離ビルドを検討。その後 hold → repeat30 → speeds → 8の字。[経緯](PROGRESS.md#drive-handoff-20261220)。 |
| V3 実機 | 12/20 [単発RPM対策A・30 rpm](docs/testing/V3_REPEAT_C.md)は2往復目の帰着でID1静止不成立、出力OFF。3往復目なし。[保持60区間を比較](output/sim-review/stop-hold-20261220/README.md)。[D・E・FのSIL](output/sim-review/stop-sil-20261220/README.md)で条件付き再現。Dの低速発進は確認済み、ID3の再回転とモデルの過大予測は残る。C未配備。 |
| 関連資料 | [駆動圧縮比較](docs/testing/V3_DRIVE_COMPRESSION.md)・[中央圧縮比較](docs/testing/V3_LOG_COMPRESSION.md)・[無励磁点検](docs/software/DSD_READINESS.md)・[旧JSONL集計](docs/software/RUN_LOG_FORMAT.md) |
| アーキテクチャ刷新・ROS 2ハイブリッド | 2026-12-19、**WP0〜WP6（正本4 STM32ターゲット ARMビルド＋ROS 2ハイブリッド層＋旧ファーム隔離＋肥大MD分割）までオフライン全完了**（`b338f86`→`53e1ec5`→`6de2e5c`→`6e5bb6f`→`9d027f8`、[境界契約書 v3](docs/communication/CENTRAL_HOST_BOUNDARY_V3.md)、[正本ファーム](firmware/canonical/README.md)、[ROS 2層](ros2_ws/README.md)）。全34検証合格（定数・通信8/8、CTest 14/14、Jazzy ROS 2実結合8/8、STM32 ARM 4/4ゼロヒープ）。Stage 1（10 ms遅延・8の字2 m/s）417.8→**7.7 mm RMS**、実ROS 2 DDS結合**4.7 mm RMS（停止込み10.8 mm）**、Stage 2（12/18実ログ）誤検知0/14・`h2r` 306.6 ms前検知・縮退差3.24 mm、CAN1占有率**5.85%**。その後mini PCでのcolconビルドと中央V3のUSB接続を確認。実走は未実施。 |
| OB会デモ | [旋回試験](docs/testing/V3_ROTATION_TRIAL.md)は5枚のARM模擬で給電確認・台上・床上・異常停止を確認。実機は開始操作前に中止。現地の測位CANとロジック給電の点検、候補の反映と無励磁再点検が残る。3輪の原点は放射状。実極性・実回転は未確認。[手順](docs/software/OB_DEMO_HANDOFF.md) |
| 床球・かごカメラ | 12/16、統合ファーム `5c09dce8` の既知 Z（`20..349 mm`・7 高さ）× ArUco 4 枚（108 コーナー）の同時同定で `ak_camera.py` に Z 連動床高（`H0=158.51 mm`、上限 `518.01 mm`）と傾き補正 `world_slopes()`（`f=1420.66 px`, `cx=1345.26`, `cy=781.34`, `tilt=(-0.313°, +0.851°)`）を追加。330 mm 昇降での床 XY ドリフトを `4.1〜4.8 mm → 0.63〜0.86 mm` へ圧縮（perception テスト 11 件全通過）。次は任意の Z 高さでの実かご上縁検出と R オフセット照合。[記録](PROGRESS.md#2026-12-16-zスイープ既知高さによるak-camera内部外部同時同定) |
| 上半身・Z試験 | 12/17、モデル同定基盤を実機投入。統合駆動 **`6e8ee084`**（16728 B, CRC32 `9af2ec22`, R CAN2 `TME1` 待ち・追いつき tick 保護・DM3519 `d[0]==2` フィルタ修正）を無通電 CAN 書込みし、空荷 `z-basic` 14 本・`r-basic` 20 本・`posture-z` 24 本・かご把持 `basket` Z 16 本の計 **74 キャプチャ** を収録完了（`--burst 64 --pace-us 1200` で高速回収、安全順ホーミング `Z_max→R_min→Z_min`、サーボ極性 `500 us=閉 / 1600 us=開` を実機確定）。オフライン 3 段階同定（[upper_sysid.py](simulation/isaac_sim/upper_sysid.py)）で **Z 軸は未学習ホールドアウト位置 RMSE `0.57 mm` / 速度 RMSE `3.89 mm/s` で PASS**（R 軸 `6.26 mm` / `44.61 mm/s` は要詳細解析、`upper_actuators.json` は未更新）。[記録](firmware/PROGRESS.md#2026-12-17-上半身zr実機sysid収録74本とz軸057mm同定合格) |
| 上半身・動力 | 12/16、θ（故障の申告あり）とLEDを外し、R・Zで励磁。R（C610 ID 1）・Z（DM ID 2、返信0x12）ともCANで応答。Zの＋方向は下（手で動かして確認）。電流の遮断は合計20 Aを2回、電圧は1.2 V低下で停止。上側リミット（J504／PC3）は手押し再試験で解放Low・押下Highを確認。先のHigh張り付きの原因は未特定。[再試験](firmware/PROGRESS.md#2026-12-16-z上限スイッチの再確認)上半身は位置監視版 `6621f1d0`。中央V2は給電1回ごとに書込みなしの再起動が必要。[実機記録](firmware/PROGRESS.md#2026-12-16-zのエンコーダー方向手で下へ動かす) |
| 地図経路 | 実用目標は駆動輪が瞬間的に900 rpmに到達すること。維持時間は参考値。実機未確認。12/13に実測地図と大会USDで迂回・入口閉塞・逆経路と固定経路11条件の速度配分をオフライン確認。[経路シミュレーター](output/sim-review/map-route.html)。次は実測外形を反映し、基準と段階1の追従・停止余裕をシムで比較。実機未接続。 |
| 8の字（上半身装着） | 12/18、0.8 m/s・t420。ばね換装後はh1rが完走、h2はU3のJOG_BUS、点検後のh2rはJ4の計数急減と追従差150.3 mmで中断。静止・出力OFFを確認しmini PCを停止。次は機構修正後、無励磁でJ4両方向とU3を確認し低速評価。[結果とファーム改善案](output/sim-review/odom-recal-20261218/imu-odom.md)・[12/17の比較](output/sim-review/fig8-upper-20261217/README.md) |
| LiDAR物体検出 | 12/18、[lidar_objects.py](tools/localization/lidar_objects.py) でボールとかごの中心を推定した。ボールは静止時のばらつき約 2.5 mm で、位置はユーザー確認済み。0.2 m/s の走行中は両方とも検出率 100 %、ばらつきは前後約 10 mm・横約 3 mm。距離に応じて約 2 % の前後のずれがあり、LiDAR と ODOM のどちらが原因かは未切り分け。かご（メッシュ）は、仮定する半径で中心が約 28 mm 動く。**今後はシムで開発する**（メッシュのかご、走査高さ約 40 mm、混在画素、距離の偏りの再現）。 |
| 足回り・手動RC | 12/11にmini PCの並進・旋回合成と並進中の方位保持を実走。ID1の逆転報告時はその場旋回で輪速追従が弱かった。次は同一基準で舵角の位相と低速正逆を照合する。[RC記録](PROGRESS.md#2026-12-11-手動rcと正常性モニターの同時起動) |
| 実機軌道・測位 | 12/18、F405 dev.14。横往復後の前後差はLiDAR−ODOMで+8.5 / +20.5 / +24.3 mm。定数倍率だけでは改善せず公称半径を維持。IMUとの不一致をログ再生で中断307 ms前に検出。制御反映・書込みなし。12/19、[駆動3輪FKを再生で照合](output/sim-review/odom-fk-20261219/README.md)。直交方向の取りこぼし補正には使えず、J4の急減の検出（IMU判定と同時刻）と短時間の代替に限って有効。次はジャイロ倍率を180°往復で校正し、LiDARの部分観測EKFを検討。[記録](output/sim-review/odom-recal-20261218/imu-odom.md)・[12/17の測位と極性確認](PROGRESS.md#2026-12-17-動作前極性プローブを仮説試行方式へ変更しランダム反転から自動補正して往復完走) |
| ファーム・基板 | 駆動・中央V2・F405の配備や検証範囲は [ファームの現状](firmware/STATUS.md)。基板の正本は [電気設計](docs/electrical/) と [基板案内](hardware/README.md)。 |
| OB会上映 | 12/19、[本編88.4秒・30秒版と説明メモ](output/sim-review/ob-20261219/README.md)を作成。走行は1 kHz版8の字と48走の並列比較、競技は11/30の開幕4球。フルHD・字幕付き・無音。実機の達成値と区別する。 |
| Sim-to-Real | 12/19、上半身装着・2 m/sの8の字。[50 Hzでの288走](output/sim-review/nightly/2026-12-19-50hz/evidence.md)を保全し、0時18分に[実機dev.14相当の1 kHz入力](docs/testing/NIGHT_SIM_WORKFLOW.md#gyro-20261219)で別集計を開始。姿勢は100 Hz。[同条件180組](output/sim-review/imu-gyro-20261219/README.md)では発進後2秒の方位誤差が低下。全条件成立の増加は確認できず。次は1 kHzで未使用条件を採点。候補の自動反映なし。 |
| 競技シーケンス | 測位は既設LiDAR・固定木枠とF405を使い、設置と投入はフィールド固定座標で計画する。上半身を含む離脱・投入余裕は荷重をかけて実測する。[設計判断](docs/ARCHITECTURE_DECISIONS.md#確定事項) |

過去の条件・試行・結果は [進捗ログ](PROGRESS.md) と [ファーム履歴](firmware/PROGRESS.md) を検索する。現在地が変わったら該当行を更新する。
